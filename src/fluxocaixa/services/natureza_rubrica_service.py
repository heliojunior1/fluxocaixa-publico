"""Correspondência natureza da despesa → rubrica (desembolso R47–R48, CH-45c).

Validação, cadastro e resolução. A resolução é usada pelo detalhe do lote
pendente (pendências "sem rubrica") e pela aprovação do lote (45d).
"""
from __future__ import annotations

from dataclasses import dataclass

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..utils import relogio
from .classificacao_obrigacao_service import casa_mascara
from .validacao import RegraNegocioError

MSG_MASCARA_VAZIA = "Informe a máscara da natureza."
MSG_MASCARA = "A máscara da natureza aceita só dígitos e _."
MSG_MASCARA_LONGA = "A máscara da natureza tem no máximo 20 caracteres."
MSG_RUBRICA_VAZIA = "Informe a rubrica."
MSG_SEM_PLANO = "Não há plano de rubricas cadastrado."
MSG_ORDEM = "Informe a ordem de avaliação (inteiro de 0 a 9999)."
MSG_CONTROLE = "O texto não pode ter caracteres de controle."
MSG_NAO_ENCONTRADA = "Correspondência não encontrada."
MSG_INATIVA = "Correspondência inativa não pode ser alterada."
MSG_JA_INATIVA = "A correspondência já está inativa."

SEM_CORRESPONDENCIA = "sem correspondência"


def msg_rubrica_inexistente(codigo, ano) -> str:
    return f"Rubrica {codigo} não encontrada no plano de {ano}."


def msg_rubrica_folha(codigo) -> str:
    return f"A rubrica {codigo} precisa ser folha ativa de despesa."


def msg_mascara_repetida(mascara) -> str:
    return f"Já existe correspondência ativa para a máscara {mascara}."


def _texto(valor) -> str:
    return valor.strip() if isinstance(valor, str) else ('' if valor is None else str(valor).strip())


def _folha_de_despesa(q) -> bool:
    return q is not None and q.ind_status == 'A' and q.is_folha() and q.tipo_fluxo == 'despesa'


def _raiz(q) -> int:
    return q.cod_rubrica_raiz or q.seq_qualificador


def regras_em_ordem() -> list:
    from ..models import NaturezaRubrica as N

    return N.query.filter_by(ind_status='A').order_by(N.num_ordem_avaliacao, N.seq_natureza_rubrica).all()


class PlanoRubricas:
    """O plano do exercício carregado UMA vez (revisão M1): raiz → nó ativo
    (o mais alto, depois o menor código — a regra de `alertas.execucao.no_da_raiz`)
    e o conjunto dos pais ativos, para resolver muitas naturezas sem consulta
    por linha."""

    def __init__(self, ano: int | None):
        from ..models import Qualificador
        from ..models.qualificador import chave_codigo
        from .qualificador_service import resolver_exercicio_do_plano

        self.ano = resolver_exercicio_do_plano(ano) if ano is not None else None
        do_plano = Qualificador.query.filter_by(num_ano_exercicio=self.ano).all() if self.ano is not None else []
        self._por_id = {q.seq_qualificador: q for q in do_plano}
        ativos = [q for q in do_plano if q.ind_status == 'A']
        self._pais_ativos = {q.cod_qualificador_pai for q in ativos}
        self._por_raiz: dict = {}
        for q in sorted(ativos, key=lambda q: (self._nivel(q), chave_codigo(q.num_qualificador))):
            self._por_raiz.setdefault(_raiz(q), q)

    def _subir(self, q):
        vistos = {q.seq_qualificador}
        while q.cod_qualificador_pai in self._por_id and q.cod_qualificador_pai not in vistos:
            q = self._por_id[q.cod_qualificador_pai]
            vistos.add(q.seq_qualificador)
            yield q

    def _nivel(self, q) -> int:
        return sum(1 for _ in self._subir(q))

    def rubrica(self, raiz):
        return self._por_raiz.get(raiz)

    def folha_de_despesa(self, q) -> bool:
        if q is None or q.ind_status != 'A' or q.seq_qualificador in self._pais_ativos:
            return False
        topo = q
        for topo in self._subir(q):
            pass
        return topo.num_qualificador.startswith('2')


def rubrica_da_raiz(raiz: int, ano: int):
    """Qualificador ativo da raiz no plano do ano — None fora do plano."""
    return PlanoRubricas(ano).rubrica(raiz)


@dataclass
class Resolucao:
    regra: object | None
    rubrica: object | None
    motivo: str = ''


def resolver(natureza: str, ano: int, regras: list | None = None, plano: PlanoRubricas | None = None) -> Resolucao:
    """D3: primeira correspondência ativa que casa; a rubrica tem de ser folha
    ativa de despesa no plano do ano. Para muitas naturezas, passe `regras` e
    `plano` carregados uma vez."""
    digitos = ''.join(c for c in _texto(natureza) if c.isascii() and c.isdigit())
    regras = regras_em_ordem() if regras is None else regras
    regra = next((r for r in regras if casa_mascara(r.txt_mascara_natureza, digitos)), None)
    if regra is None:
        return Resolucao(None, None, SEM_CORRESPONDENCIA)
    plano = plano if plano is not None else PlanoRubricas(ano)
    rubrica = plano.rubrica(regra.cod_rubrica_raiz)
    if rubrica is None:
        return Resolucao(regra, None, f"rubrica fora do plano de {plano.ano or ano}")
    if not plano.folha_de_despesa(rubrica):
        return Resolucao(regra, None, "rubrica não é folha ativa de despesa")
    return Resolucao(regra, rubrica)


def validar(dados: dict, seq_atual: int | None = None) -> dict:
    from ..models import NaturezaRubrica as N
    from ..models import Qualificador
    from .qualificador_service import exercicio_corrente

    for campo in ('txt_mascara_natureza', 'num_rubrica', 'num_ordem_avaliacao'):
        if any(ord(c) < 32 or ord(c) == 127 for c in _texto(dados.get(campo))):
            raise RegraNegocioError(MSG_CONTROLE)
    mascara = _texto(dados.get('txt_mascara_natureza')).replace('.', '')
    if not mascara:
        raise RegraNegocioError(MSG_MASCARA_VAZIA)
    if not all(c == '_' or (c.isascii() and c.isdigit()) for c in mascara):
        raise RegraNegocioError(MSG_MASCARA)
    if len(mascara) > 20:
        raise RegraNegocioError(MSG_MASCARA_LONGA)
    ordem = _texto(dados.get('num_ordem_avaliacao'))
    if not (ordem.isascii() and ordem.isdigit()) or len(ordem) > 4:
        raise RegraNegocioError(MSG_ORDEM)
    codigo = _texto(dados.get('num_rubrica'))
    if not codigo:
        raise RegraNegocioError(MSG_RUBRICA_VAZIA)
    plano = exercicio_corrente()
    if plano is None:
        raise RegraNegocioError(MSG_SEM_PLANO)
    codigo = codigo[:60]
    do_codigo = Qualificador.query.filter_by(num_ano_exercicio=plano, num_qualificador=codigo).all()
    if not do_codigo:
        raise RegraNegocioError(msg_rubrica_inexistente(codigo, plano))
    rubrica = next((q for q in do_codigo if q.ind_status == 'A'), None)
    if not _folha_de_despesa(rubrica):   # inativa existe, mas não é folha ATIVA (revisão R3)
        raise RegraNegocioError(msg_rubrica_folha(codigo))
    repetida = N.query.filter(N.ind_status == 'A', N.txt_mascara_natureza == mascara)
    if seq_atual is not None:
        repetida = repetida.filter(N.seq_natureza_rubrica != seq_atual)
    if repetida.first() is not None:
        raise RegraNegocioError(msg_mascara_repetida(mascara))
    return {'txt_mascara_natureza': mascara, 'cod_rubrica_raiz': _raiz(rubrica), 'num_ordem_avaliacao': int(ordem)}


def obter(seq):
    from ..models import NaturezaRubrica

    regra = db.session.get(NaturezaRubrica, seq) if isinstance(seq, int) and 0 < seq <= 2 ** 31 - 1 else None
    if regra is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADA)
    return regra


def criar(dados: dict):
    from ..models import NaturezaRubrica

    regra = NaturezaRubrica(**validar(dados), ind_status='A', dat_inclusao=relogio.hoje(),
                            cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(regra)
    db.session.commit()
    return regra


def alterar(seq: int, dados: dict):
    regra = obter(seq)
    if regra.ind_status != 'A':
        raise RegraNegocioError(MSG_INATIVA)
    for campo, valor in validar(dados, seq_atual=regra.seq_natureza_rubrica).items():
        setattr(regra, campo, valor)
    regra.dat_alteracao, regra.cod_pessoa_alteracao = relogio.hoje(), cod_pessoa_atual()
    db.session.commit()
    return regra


def inativar(seq: int):
    regra = obter(seq)
    if regra.ind_status != 'A':
        raise RegraNegocioError(MSG_JA_INATIVA)
    regra.ind_status = 'I'
    regra.dat_alteracao, regra.cod_pessoa_alteracao = relogio.hoje(), cod_pessoa_atual()
    db.session.commit()
    return regra


def listar(situacao: str = 'ativo') -> list:
    """Correspondências com a rubrica do plano corrente (código e descrição),
    ou "fora do plano"."""
    from ..models import NaturezaRubrica as N
    from .qualificador_service import exercicio_corrente

    consulta = N.query
    if situacao == 'ativo':
        consulta = consulta.filter_by(ind_status='A')
    elif situacao == 'inativo':
        consulta = consulta.filter_by(ind_status='I')
    ano = exercicio_corrente()
    plano = PlanoRubricas(ano) if ano is not None else None
    saida = []
    for regra in consulta.order_by(N.num_ordem_avaliacao, N.seq_natureza_rubrica):
        rubrica = plano.rubrica(regra.cod_rubrica_raiz) if plano else None
        saida.append((regra, rubrica, plano.folha_de_despesa(rubrica) if plano else False))
    return saida


def pendencias_do_lote(lote) -> dict:
    """D4: {(órgão, documento): [naturezas sem rubrica]} dos itens ativos do
    lote pendente, resolvidas no ano de hoje (o da aprovação)."""
    from sqlalchemy import tuple_

    from ..models import DocumentoPagar as D
    from .fila_documentos_service import natureza_com_pontos

    itens = [i for i in lote.itens if i.ind_status == 'A' and i.cod_situacao != 'A']
    if lote.cod_situacao != 'P' or not itens:
        return {}
    ano = relogio.hoje().year
    regras, plano, cache, saida = regras_em_ordem(), PlanoRubricas(ano), {}, {}
    chaves = sorted({(i.dat_posicao, i.cod_orgao, i.cod_documento) for i in itens})
    linhas = []
    for inicio in range(0, len(chaves), 500):
        linhas += (db.session.query(D.dat_posicao, D.cod_orgao, D.cod_documento, D.cod_natureza)
                   .filter(D.ind_status == 'A',
                           tuple_(D.dat_posicao, D.cod_orgao, D.cod_documento).in_(chaves[inicio:inicio + 500]))
                   .distinct().all())
    for _dia, orgao, documento, natureza in sorted(linhas):
        if natureza not in cache:
            cache[natureza] = resolver(natureza, ano, regras, plano).rubrica is not None
        if not cache[natureza]:
            faltam = saida.setdefault((orgao, documento), [])
            rotulo = natureza_com_pontos(natureza) or "(sem natureza)"   # revisão R1
            if rotulo not in faltam:
                faltam.append(rotulo)
    return saida
