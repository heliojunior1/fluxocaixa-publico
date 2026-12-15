"""Painel da programação financeira (desembolso R78–R89 e R102; CH-48 e CH-49e).

Lê a fila (última posição até a data de corte, sem outra conta), o caixa e
o liberado em aberto da trava (`trava_lote_service.componentes`), o já
liberado no mês dos lotes e as cotas do mês. As contas são funções puras:
`calcular_projecao`, `faixa_de`, `grupo_de`, `cobertura`, `ler_dias`.
Agregado no banco: a fila não é carregada item a item.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..utils import relogio
from .validacao import RegraNegocioError

ZERO = Decimal("0.00")
PARAMETRO_DIA = 'DIA_PAGAMENTO'
MAX_DIAS = 6
MSG_DIAS = ("Informe os dias de pagamento como números de 1 a 31, separados por vírgula, sem repetir (no máximo 6). "
            "Vazio = sem dias de pagamento.")
PARAMETRO_TOLERANCIA = 'TOLERANCIA_CONCILIACAO_FILA'
MSG_TOLERANCIA = "A tolerância da conciliação deve ser um valor em reais maior ou igual a zero."
MSG_SEM_POSICAO_PERIODO = "sem posição importada no período"
MSG_SEM_EXECUCAO = "Sem execução orçamentária importada."
SEM_FONTE = "sem fonte"
MAX_CREDORES = 10
MSG_PROJECAO_SEM_FILA = "Sem posição da fila de documentos: a projeção não foi calculada."
MSG_MES_ENCERRADO = "lotes pendentes e documentos em lote: posição de hoje, não do mês consultado"
ATRASADAS, OUTRAS = 'ATRASADAS', 'OUTRAS'
OBRIGATORIAS, RESTOS, DISCRICIONARIAS = 'O', 'RP', 'D'
NOMES_GRUPO = {OBRIGATORIAS: "Obrigatórias", RESTOS: "Restos a pagar", DISCRICIONARIAS: "Discricionárias"}
SEM_CLASSE = 'NAO_CLASSIFICADA'


def msg_repasses(total) -> str:
    from ..utils.formatters import reais

    return f"Pago e previsto não incluem os repasses a beneficiários cadastrados ({reais(total)} pago no mês)."


def msg_sem_programacao(ano: int, mes: int) -> str:
    return f"Sem programação de desembolso cadastrada para {mes:02d}/{ano:04d}: a projeção não foi calculada."


# ------------------------------------------------------------------ funções puras


def cobertura(caixa: Decimal, fila: Decimal) -> Decimal | None:
    """R79: caixa × 100 ÷ fila, 1 casa, meio para cima, piso 0; fila ≤ 0 → None."""
    if fila is None or fila <= 0:
        return None
    valor = (Decimal(caixa) * 100 / Decimal(fila)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return valor if valor > 0 else Decimal("0.0")   # revisão B1: nunca "-0,0"


def cobertura_texto(valor: Decimal | None) -> str:
    """'1.234,5%' (revisão B2); None → '—'."""
    if valor is None:
        return "—"
    return f"{valor:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".") + "%"


def calcular_projecao(caixa: Decimal, previsto: Decimal, pago: Decimal, atrasadas: Decimal) -> tuple:
    """R82: (a pagar do previsto, projeção) = (max(previsto − pago, 0), caixa − a pagar − atrasadas)."""
    restante = max(Decimal(previsto) - Decimal(pago), ZERO)
    return restante, Decimal(caixa) - restante - Decimal(atrasadas)


def _dia_no_mes(dia: int, ano: int, mes: int) -> int:
    return min(dia, calendar.monthrange(ano, mes)[1])


def faixa_de(programacao: date, posicao: date, ano: int, mes: int, dias: list) -> str:
    """R80: ATRASADAS (antes da posição) → 'DIA_N' (dia de pagamento no mês) → OUTRAS."""
    if programacao < posicao:
        return ATRASADAS
    if (programacao.year, programacao.month) == (ano, mes):
        for dia in dias:
            if programacao.day == _dia_no_mes(dia, ano, mes):
                return f"DIA_{dia}"
    return OUTRAS


def grupo_de(tipo: str, restos: str) -> str:
    """R81: O → obrigatórias; D com restos a pagar → restos; demais → discricionárias."""
    if tipo == 'O':
        return OBRIGATORIAS
    return RESTOS if restos == 'S' else DISCRICIONARIAS


def ler_dias(texto) -> list:
    """'14, 21,28' → [14, 21, 28]; vazio → []; recusa fora de 1–31, repetido ou mais de 6."""
    texto = texto.strip() if isinstance(texto, str) else ""
    if not texto:
        return []
    dias = []
    for parte in texto.split(','):
        parte = parte.strip()
        if not (parte.isascii() and parte.isdigit()) or len(parte) > 2 or not 1 <= int(parte) <= 31 \
                or int(parte) in dias:
            raise RegraNegocioError(MSG_DIAS)
        dias.append(int(parte))
    if len(dias) > MAX_DIAS:
        raise RegraNegocioError(MSG_DIAS)
    return sorted(dias)


# ------------------------------------------------------------------ parâmetro


def _linhas_dias():
    from ..models import ParametroDesembolso as P

    return (P.query.filter_by(cod_parametro=PARAMETRO_DIA, ind_status='A').filter(P.cod_grupo.is_(None))
            .order_by(P.val_parametro).all())


def dias_pagamento() -> list:
    return sorted({int(Decimal(l.val_parametro)) for l in _linhas_dias()})


def definir_dias(texto) -> list:
    """R80: inativa as linhas vigentes e insere uma por dia (trilha)."""
    from ..models import ParametroDesembolso as P

    dias = ler_dias(texto)
    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    for linha in _linhas_dias():
        linha.ind_status = 'I'
        linha.dat_alteracao, linha.cod_pessoa_alteracao = hoje, pessoa
    for dia in dias:
        db.session.add(P(cod_parametro=PARAMETRO_DIA, cod_grupo=None, val_parametro=Decimal(dia), ind_status='A',
                         dat_inclusao=hoje, cod_pessoa_inclusao=pessoa))
    db.session.commit()
    return dias


# ------------------------------------------------------------------ leitura


@dataclass
class Faixa:
    chave: str
    rotulo: str
    documentos: set = field(default_factory=set)
    valor: Decimal = ZERO
    de: date | None = None    # R86: atalho para a fila pelas datas de programação
    ate: date | None = None

    @property
    def quantidade(self) -> int:
        return len(self.documentos)


def _fila(posicao: date) -> list:
    """[(órgão, documento, programação, tipo, restos, classe, fonte, situação máxima, valor)] da posição, sem outra conta."""
    from sqlalchemy import func, tuple_

    from ..models import DocumentoPagar as D
    from .fila_documentos_service import _de_outra_conta

    outra = _de_outra_conta(posicao).subquery()
    return (db.session.query(D.cod_orgao, D.cod_documento, D.dat_programacao, D.cod_tipo_obrigacao,
                             D.ind_restos_a_pagar, D.dsc_classe_obrigacao, D.cod_fonte, func.max(D.cod_situacao),
                             func.sum(D.val_documento))
            .filter(D.dat_posicao == posicao, D.ind_status == 'A',
                    ~tuple_(D.cod_orgao, D.cod_documento).in_(db.session.query(outra.c.cod_orgao,
                                                                               outra.c.cod_documento)))
            .group_by(D.cod_orgao, D.cod_documento, D.dat_programacao, D.cod_tipo_obrigacao,
                      D.ind_restos_a_pagar, D.dsc_classe_obrigacao, D.cod_fonte).all())


def _documentos_em_lote_vivo(posicao: date) -> set:
    """Documentos DA POSIÇÃO com item vivo (revisão M1: não carrega o histórico)."""
    from sqlalchemy import tuple_

    from ..models import DocumentoPagar as D
    from ..models import LoteDocumentoItem as I

    da_posicao = (db.session.query(D.cod_orgao, D.cod_documento)
                  .filter(D.dat_posicao == posicao, D.ind_status == 'A').distinct())
    return set(db.session.query(I.cod_orgao, I.cod_documento)
               .filter(I.ind_vivo == 'S', tuple_(I.cod_orgao, I.cod_documento).in_(da_posicao)))


def sem_repasse(coluna_qualificador, raizes):
    """desembolso R102 (CH-49e): condição "não é rubrica de repasse" sobre a
    coluna do qualificador — pela RAIZ; sem rubrica continua; sem raízes,
    nenhuma condição (nada de `NOT IN ()`)."""
    from sqlalchemy import func, or_

    from ..models import Qualificador as Q

    if not raizes:
        return None
    de_repasse = (db.session.query(Q.seq_qualificador)
                  .filter(func.coalesce(Q.cod_rubrica_raiz, Q.seq_qualificador).in_(sorted(raizes))))
    return or_(coluna_qualificador.is_(None), ~coluna_qualificador.in_(de_repasse))


def pago_no_mes(inicio: date, corte: date, raizes=None) -> Decimal:
    """R82: pagamentos ativos não cancelados de `inicio` até o corte, menos as
    devoluções deles até o corte; sem os repasses a beneficiários (R102)."""
    from sqlalchemy import func, or_

    from ..models import DevolucaoPagamento as Dv
    from ..models import Pagamento as P

    if corte < inicio:
        return ZERO
    validos = (P.ind_status == 'A', P.dat_pagamento >= inicio, P.dat_pagamento <= corte,
               or_(P.dat_cancelamento.is_(None), P.dat_cancelamento > corte))
    filtro = sem_repasse(P.seq_qualificador, raizes)
    if filtro is not None:
        validos = (*validos, filtro)
    pago = db.session.query(func.coalesce(func.sum(P.val_pagamento), 0)).filter(*validos).scalar()
    devolvido = (db.session.query(func.coalesce(func.sum(Dv.val_devolucao), 0))
                 .join(P, (P.cod_orgao == Dv.cod_orgao) & (P.cod_documento == Dv.cod_documento_pagamento))
                 .filter(Dv.ind_status == 'A', Dv.dat_devolucao <= corte, *validos).scalar())
    return (Decimal(str(pago or 0)) - Decimal(str(devolvido or 0))).quantize(Decimal("0.01"))


def _ordem_das_classes() -> dict:
    from ..models import RegraClasseObrigacao as R

    ordem: dict = {}
    hoje = relogio.hoje()   # revisão B8: só regra vigente
    for classe, prioridade in (db.session.query(R.dsc_classe_obrigacao, R.num_prioridade)
                               .filter(R.ind_status == 'A', R.dat_inicio_vigencia <= hoje,
                                       (R.dat_fim_vigencia.is_(None)) | (R.dat_fim_vigencia >= hoje))):
        ordem[classe] = min(prioridade, ordem.get(classe, prioridade))
    return ordem


# ------------------------------------------------------------------ conciliação (48c)


def divergente(qtd_importada: int, qtd_ativa: int, diferenca: Decimal, tolerancia: Decimal) -> bool:
    """R87: quantidade diferente, ou |diferença de valor| acima da tolerância."""
    return qtd_importada != qtd_ativa or abs(Decimal(diferenca)) > Decimal(tolerancia)


_TOLERANCIA = None


def ler_tolerancia(texto) -> Decimal:
    """Valor em reais no formato pt-BR (revisão B1 da 48c): '1.234,56', '1234,5',
    '1234.56' (ponto só como decimal, com até 2 casas) ou inteiro; recusa
    negativo, notação científica, separadores estranhos e mais de 13 dígitos
    inteiros (revisão M2: nada de exceção do Decimal)."""
    import re

    global _TOLERANCIA
    if _TOLERANCIA is None:
        _TOLERANCIA = re.compile(r"^(\d{1,3}(\.\d{3})+|\d{1,13})(,\d{1,2})?$|^\d{1,13}\.\d{1,2}$")
    texto = texto.strip() if isinstance(texto, str) else ""
    if not texto.isascii() or not _TOLERANCIA.match(texto):
        raise RegraNegocioError(MSG_TOLERANCIA)
    milhar = _TOLERANCIA.match(texto).group(2) is not None   # "1.000" é mil, não um
    if "," in texto or milhar:
        texto = texto.replace(".", "").replace(",", ".")
    valor = Decimal(texto)
    if valor.adjusted() >= 13:
        raise RegraNegocioError(MSG_TOLERANCIA)
    return valor.quantize(Decimal("0.01"))


def _linha_tolerancia():
    from ..models import ParametroDesembolso as P

    return (P.query.filter_by(cod_parametro=PARAMETRO_TOLERANCIA, ind_status='A').filter(P.cod_grupo.is_(None))
            .order_by(P.seq_parametro_desembolso.desc()).first())


def tolerancia() -> Decimal:
    """R88: ausente = 0,00."""
    linha = _linha_tolerancia()
    return ZERO if linha is None else Decimal(linha.val_parametro).quantize(Decimal("0.01"))


def definir_tolerancia(texto) -> Decimal:
    """R88: inativa a linha vigente e insere outra (trilha)."""
    from ..models import ParametroDesembolso as P

    valor = ler_tolerancia(texto)
    linha = _linha_tolerancia()
    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    if linha is not None:
        linha.ind_status = 'I'
        linha.dat_alteracao, linha.cod_pessoa_alteracao = hoje, pessoa
    db.session.add(P(cod_parametro=PARAMETRO_TOLERANCIA, cod_grupo=None, val_parametro=valor, ind_status='A',
                     dat_inclusao=hoje, cod_pessoa_inclusao=pessoa))
    db.session.commit()
    return valor


def _conciliacao(p, limite: Decimal) -> SimpleNamespace:
    diferenca = (Decimal(p.val_importada) - Decimal(p.val_ativa)).quantize(Decimal("0.01"))
    return SimpleNamespace(data=p.dat_posicao, qtd_importada=p.qtd_importada, val_importada=Decimal(p.val_importada),
                           qtd_ativa=p.qtd_ativa, val_ativa=Decimal(p.val_ativa), diferenca=diferenca,
                           sem_programacao=p.qtd_sem_programacao,
                           divergente=divergente(p.qtd_importada, p.qtd_ativa, diferenca, limite))


def conciliacoes(posicao: date | None, inicio: date, fim: date, limite: Decimal | None = None) -> tuple:
    """(conciliação da posição ou None, [conciliações do mês, mais recente primeiro])."""
    from ..models.documento_pagar import PosicaoDocumento as P

    limite = tolerancia() if limite is None else limite
    do_dia = None
    if posicao:
        linha = P.query.filter_by(dat_posicao=posicao, ind_status='A').order_by(P.seq_posicao_documento.desc()).first()
        do_dia = _conciliacao(linha, limite) if linha else None
    mes = (P.query.filter(P.ind_status == 'A', P.dat_posicao >= inicio, P.dat_posicao <= fim)
           .order_by(P.dat_posicao.desc(), P.seq_posicao_documento.desc()).all())
    return do_dia, [_conciliacao(l, limite) for l in mes]


# ------------------------------------------------------------------ detalhe órgão × fonte (48b)


def fonte_stn(codigo) -> str | None:
    """Os 3 dígitos da fonte; None se não der para ler."""
    from .fonte_recurso_service import parsear_codigo

    if not codigo:
        return None
    try:
        _ident, fonte, _det = parsear_codigo(codigo)
    except RegraNegocioError:
        return None
    # revisão B7: só os 3 dígitos do catálogo; o resto vira "sem fonte"
    return fonte if fonte and len(fonte) == 3 and fonte.isascii() and fonte.isdigit() else None


@dataclass
class LinhaDetalhe:
    cod_orgao: int
    fonte: str | None
    documentos: set = field(default_factory=set)
    textos_fonte: set = field(default_factory=set)
    fila: Decimal = ZERO
    previsto: Decimal = ZERO
    pago: Decimal = ZERO
    aberto: Decimal = ZERO
    divida: Decimal | None = None
    selecionaveis: int = 0

    @property
    def quantidade(self) -> int:
        return len(self.documentos)

    @property
    def rotulo_fonte(self) -> str:
        return self.fonte or SEM_FONTE

    @property
    def liberavel(self) -> bool:
        """Revisão M1: a linha "sem fonte" não tem filtro de fonte que a fila aceite."""
        return self.fonte is not None and self.selecionaveis > 0


class Detalhe:
    """Acumula as medidas por (órgão, fonte STN)."""

    def __init__(self):
        self._linhas: dict = {}

    def _linha(self, orgao, fonte) -> LinhaDetalhe:
        return self._linhas.setdefault((orgao, fonte), LinhaDetalhe(orgao, fonte))

    def fila(self, orgao, fonte, texto_fonte, documento, valor) -> None:
        linha = self._linha(orgao, fonte)
        linha.documentos.add(documento)
        linha.textos_fonte.add(texto_fonte)
        linha.fila += valor

    def medidas(self, campo: str, valores: dict) -> None:
        for (orgao, fonte), valor in valores.items():
            linha = self._linha(orgao, fonte)
            atual = getattr(linha, campo)
            setattr(linha, campo, valor if atual is None else atual + valor)

    def linhas(self, selecionaveis: set) -> list:
        for linha in self._linhas.values():
            linha.selecionaveis = len(linha.documentos & selecionaveis)
        return sorted(self._linhas.values(), key=lambda l: (-l.fila, l.cod_orgao, l.fonte or ""))

    def por_fonte(self, so_com_fila: bool = False) -> list:
        """Consolida por fonte as linhas (todas, ou só as com fila — revisão M3)."""
        consolidado: dict = {}
        for linha in self._linhas.values():
            if so_com_fila and not linha.quantidade:
                continue
            c = consolidado.setdefault(linha.fonte, LinhaDetalhe(0, linha.fonte))
            c.documentos |= linha.documentos
            c.fila += linha.fila
            c.previsto += linha.previsto
            c.pago += linha.pago
            c.aberto += linha.aberto
            if linha.divida is not None:
                c.divida = (c.divida or ZERO) + linha.divida
            c.textos_fonte |= linha.textos_fonte
        return sorted(consolidado.values(), key=lambda l: (-l.fila, l.fonte or ""))


def total_do_detalhe(linhas: list) -> SimpleNamespace:
    """Linha de total (revisão M3): soma das linhas dadas; dívida "—" se nenhuma tem."""
    dividas = [l.divida for l in linhas if l.divida is not None]
    return SimpleNamespace(
        linhas=len(linhas), orgaos=len({l.cod_orgao for l in linhas}),
        quantidade=len(set().union(*(l.documentos for l in linhas))) if linhas else 0,
        fila=sum((l.fila for l in linhas), ZERO), previsto=sum((l.previsto for l in linhas), ZERO),
        pago=sum((l.pago for l in linhas), ZERO), aberto=sum((l.aberto for l in linhas), ZERO),
        divida=sum(dividas, ZERO) if dividas else None)


def previsto_por_orgao_fonte(ano: int, mes: int, raizes=None) -> dict:
    """Cotas do mês por (órgão, fonte), sem as rubricas de repasse (R102)."""
    from sqlalchemy import func

    from ..models import FonteRecurso, ProgramacaoDesembolso as C

    filtros = [C.num_ano == ano, C.num_mes == mes, C.ind_status == 'A']
    filtro = sem_repasse(C.seq_qualificador, raizes)
    if filtro is not None:
        filtros.append(filtro)
    linhas = (db.session.query(C.cod_orgao, FonteRecurso.cod_fonte_stn, func.sum(C.val_cota))
              .outerjoin(FonteRecurso, FonteRecurso.seq_fonte_recurso == C.seq_fonte_recurso)
              .filter(*filtros)
              .group_by(C.cod_orgao, FonteRecurso.cod_fonte_stn).all())
    return {(o, f): Decimal(str(v or 0)).quantize(Decimal("0.01")) for o, f, v in linhas}


def pago_por_orgao_fonte(inicio: date, corte: date, raizes=None) -> dict:
    """A mesma regra de `pago_no_mes`, por (órgão, fonte), sem os repasses (R102)."""
    from sqlalchemy import func, or_

    from ..models import DevolucaoPagamento as Dv
    from ..models import FonteRecurso
    from ..models import Pagamento as P

    if corte < inicio:
        return {}
    validos = (P.ind_status == 'A', P.dat_pagamento >= inicio, P.dat_pagamento <= corte,
               or_(P.dat_cancelamento.is_(None), P.dat_cancelamento > corte))
    filtro = sem_repasse(P.seq_qualificador, raizes)
    if filtro is not None:
        validos = (*validos, filtro)
    saida: dict = {}
    pagos = (db.session.query(P.cod_orgao, FonteRecurso.cod_fonte_stn, func.sum(P.val_pagamento))
             .outerjoin(FonteRecurso, FonteRecurso.seq_fonte_recurso == P.seq_fonte_recurso)
             .filter(*validos).group_by(P.cod_orgao, FonteRecurso.cod_fonte_stn).all())
    devolvidos = (db.session.query(P.cod_orgao, FonteRecurso.cod_fonte_stn, func.sum(Dv.val_devolucao))
                  .join(P, (P.cod_orgao == Dv.cod_orgao) & (P.cod_documento == Dv.cod_documento_pagamento))
                  .outerjoin(FonteRecurso, FonteRecurso.seq_fonte_recurso == P.seq_fonte_recurso)
                  .filter(Dv.ind_status == 'A', Dv.dat_devolucao <= corte, *validos)
                  .group_by(P.cod_orgao, FonteRecurso.cod_fonte_stn).all())
    for linhas, sinal in ((pagos, 1), (devolvidos, -1)):
        for orgao, fonte, valor in linhas:
            saida[(orgao, fonte)] = saida.get((orgao, fonte), ZERO) + Decimal(str(valor or 0)) * sinal
    return {k: v.quantize(Decimal("0.01")) for k, v in saida.items()}


def aberto_por_orgao_fonte(corte: date) -> dict:
    """Liberações confirmadas menos o consumo até o corte, nunca negativo por
    liberação — a mesma regra do liberado em aberto da trava."""
    from ..models import FonteRecurso, AutorizacaoDesembolso
    from ..models.liberacao import SITUACAO_CONFIRMADA
    from .liberacao_service import consumo_por_liberacao

    linhas = (db.session.query(AutorizacaoDesembolso.seq_liberacao, AutorizacaoDesembolso.cod_orgao, FonteRecurso.cod_fonte_stn,
                               AutorizacaoDesembolso.val_liberacao)
              .outerjoin(FonteRecurso, FonteRecurso.seq_fonte_recurso == AutorizacaoDesembolso.seq_fonte_recurso)
              .filter(AutorizacaoDesembolso.ind_status == 'A', AutorizacaoDesembolso.cod_situacao == SITUACAO_CONFIRMADA).all())
    consumos = consumo_por_liberacao((seq for seq, _o, _f, _v in linhas), ate=corte)
    saida: dict = {}
    for seq, orgao, fonte, valor in linhas:
        aberto = max(Decimal(valor) - consumos.get(seq, ZERO), ZERO)
        if aberto:
            saida[(orgao, fonte)] = saida.get((orgao, fonte), ZERO) + aberto
    return {k: v.quantize(Decimal("0.01")) for k, v in saida.items()}


def maiores_credores(posicao: date) -> list:
    """R85: os dez maiores credores da fila (sem outra conta)."""
    from sqlalchemy import String, cast, func, tuple_

    from ..models import DocumentoPagar as D
    from .fila_documentos_service import _de_outra_conta

    outra = _de_outra_conta(posicao).subquery()
    linhas = (db.session.query(D.cod_credor, func.max(D.nom_credor), func.sum(D.val_documento),
                               func.count(func.distinct(cast(D.cod_orgao, String) + '/' + D.cod_documento)))
              .filter(D.dat_posicao == posicao, D.ind_status == 'A',
                      ~tuple_(D.cod_orgao, D.cod_documento).in_(db.session.query(outra.c.cod_orgao,
                                                                                 outra.c.cod_documento)))
              .group_by(D.cod_credor).order_by(func.sum(D.val_documento).desc(), D.cod_credor)
              .limit(MAX_CREDORES).all())
    return [SimpleNamespace(credor=c or "", nome=n or "", valor=Decimal(str(v or 0)).quantize(Decimal("0.01")),
                            quantidade=q) for c, n, v, q in linhas]


def _contar_duplicidades(ano: int) -> int:
    from .liberacao_origem_service import contar_duplicidades

    return contar_duplicidades(ano)


def painel(mes: str | None = None) -> SimpleNamespace:
    """R78–R88."""
    from . import programacao_service, trava_lote_service
    from .documento_pagar_service import ultima_posicao
    from .lote_documento_service import _mes, totais_do_mes

    ano, numero_mes = _mes(mes)
    inicio = date(ano, numero_mes, 1)
    ultimo = date(ano, numero_mes, calendar.monthrange(ano, numero_mes)[1])
    # revisão M4: o liberado em aberto é calculado UMA vez (por órgão × fonte) e o
    # cartão é a soma — a mesma regra de `saldo_liberado_pendente(ate=corte)`
    aberto = aberto_por_orgao_fonte(trava_lote_service.data_de_referencia(inicio))
    c = trava_lote_service.componentes(corte=inicio, liberado_aberto=sum(aberto.values(), ZERO).quantize(Decimal("0.01")))
    corte = c.data_referencia
    posicao = ultima_posicao(corte)
    dias = dias_pagamento()
    linhas = _fila(posicao) if posicao else []
    em_lote = _documentos_em_lote_vivo(posicao) if linhas else set()
    hoje = relogio.hoje()

    total, documentos, pendente, docs_pendentes = ZERO, set(), ZERO, set()
    faixas = {ATRASADAS: Faixa(ATRASADAS, "Atrasadas")}
    for dia in dias:
        faixas[f"DIA_{dia}"] = Faixa(f"DIA_{dia}", f"Dia {dia}")
    faixas[OUTRAS] = Faixa(OUTRAS, "Outras datas")
    if posicao:   # R86: atalhos (atrasadas: até a véspera da posição; dia N: o próprio dia)
        faixas[ATRASADAS].ate = posicao - timedelta(days=1)
        usadas = set()
        for dia in dias:
            data = date(ano, numero_mes, _dia_no_mes(dia, ano, numero_mes))
            # revisão M2: dia antes da posição é atraso (a faixa conta zero) e
            # dois dias no mesmo último dia do mês só ligam a primeira faixa
            if data >= posicao and data not in usadas:
                faixas[f"DIA_{dia}"].de = faixas[f"DIA_{dia}"].ate = data
                usadas.add(data)
    proximos: dict = {}
    grupos: dict = {g: {} for g in (OBRIGATORIAS, RESTOS, DISCRICIONARIAS)}
    por_documento: dict = {}   # (órgão, documento) → [valor, tudo disponível]
    detalhe = Detalhe()
    for orgao, documento, programacao, tipo, restos, classe, cod_fonte, situacao, valor in linhas:
        valor = Decimal(str(valor or 0))
        chave = (orgao, documento)
        doc = por_documento.setdefault(chave, [ZERO, True])
        doc[0] += valor
        doc[1] = doc[1] and situacao == 'D'
        detalhe.fila(orgao, fonte_stn(cod_fonte), cod_fonte, chave, valor)
        total += valor
        documentos.add(chave)
        if chave not in em_lote:
            pendente += valor
            docs_pendentes.add(chave)
        faixa = faixas[faixa_de(programacao, posicao, ano, numero_mes, dias)]
        faixa.documentos.add(chave)
        faixa.valor += valor
        if programacao >= hoje:
            p = proximos.setdefault(programacao, Faixa(programacao.isoformat(), f"{programacao:%d/%m/%Y}"))
            p.documentos.add(chave)
            p.valor += valor
        linha_classe = grupos[grupo_de(tipo, restos)].setdefault(
            classe, Faixa(classe, classe))
        linha_classe.documentos.add(chave)
        linha_classe.valor += valor
    ordem = _ordem_das_classes()
    blocos = []
    for g in (OBRIGATORIAS, RESTOS, DISCRICIONARIAS):
        classes = sorted(grupos[g].values(), key=lambda f: (f.chave not in ordem, ordem.get(f.chave, 0), f.chave))
        blocos.append(SimpleNamespace(chave=g, nome=NOMES_GRUPO[g], classes=classes,
                                      quantidade=len({d for f in classes for d in f.documentos}),
                                      valor=sum((f.valor for f in classes), ZERO)))

    # desembolso R84/R86 (CH-48b): selecionáveis = fora de lote vivo, disponíveis em todos os itens, valor > 0
    selecionaveis = {k for k, (v, disponivel) in por_documento.items() if disponivel and v > 0 and k not in em_lote}
    from .execucao_orcamentaria_service import divida_por_orgao_e_fonte

    divida = divida_por_orgao_e_fonte(ano, corte)
    from .beneficiario_repasse_service import raizes_de_repasse

    raizes = raizes_de_repasse()   # desembolso R102 (CH-49e)
    previsto_detalhe = previsto_por_orgao_fonte(ano, numero_mes, raizes)
    pago_detalhe = pago_por_orgao_fonte(inicio, corte, raizes)
    detalhe.medidas('previsto', previsto_detalhe)
    detalhe.medidas('pago', pago_detalhe)
    pago_sem_repasse = sum(pago_detalhe.values(), ZERO).quantize(Decimal("0.01"))   # revisão 4: sem nova consulta
    repasses_pagos = cotas_de_repasse = ZERO
    if raizes:   # revisão 3: o aviso só sai se algo foi excluído (pago ou cota)
        repasses_pagos = pago_no_mes(inicio, corte) - pago_sem_repasse
        cotas_de_repasse = (sum(previsto_por_orgao_fonte(ano, numero_mes).values(), ZERO)
                            - sum(previsto_detalhe.values(), ZERO))
    detalhe.medidas('aberto', aberto)
    if divida is not None:
        detalhe.medidas('divida', divida.por_chave)

    projecao, aviso_projecao = None, None
    if not posicao:   # revisão B5: sem fila, as atrasadas não são conhecidas
        aviso_projecao = MSG_PROJECAO_SEM_FILA
    elif numero_mes not in programacao_service.meses_programados(ano) or not previsto_detalhe:
        # revisão 2: mês só com cotas de repasse também é "sem programação"
        aviso_projecao = msg_sem_programacao(ano, numero_mes)
    else:
        previsto = sum(previsto_detalhe.values(), ZERO).quantize(Decimal("0.01"))   # R102: sem os repasses
        pago = pago_sem_repasse
        atrasadas = faixas[ATRASADAS].valor
        restante, valor = calcular_projecao(c.caixa, previsto, pago, atrasadas)
        projecao = SimpleNamespace(previsto=previsto, pago=pago, atrasadas=atrasadas, restante=restante, valor=valor)
    return SimpleNamespace(
        mes=f"{ano:04d}-{numero_mes:02d}", ano=ano, numero_mes=numero_mes, corte=corte, posicao=posicao,
        encerrado=ultimo < hoje, aviso_encerrado=MSG_MES_ENCERRADO if ultimo < hoje else None,
        componentes=c, total=total if posicao else None, quantidade=len(documentos),
        pendente=pendente if posicao else None, quantidade_pendente=len(docs_pendentes),
        liberado_mes=totais_do_mes(f"{ano:04d}-{numero_mes:02d}").liberado_mes,
        cobertura=cobertura(c.caixa, total) if posicao else None,
        cobertura_texto=cobertura_texto(cobertura(c.caixa, total) if posicao else None), dias=dias, faixas=list(faixas.values()),
        proximos=[proximos[d] for d in sorted(proximos)], grupos=blocos, projecao=projecao,
        aviso_projecao=aviso_projecao, divida=divida,
        tolerancia=(limite_conciliacao := tolerancia()),
        conciliacao=(conc := conciliacoes(posicao, inicio, ultimo, limite_conciliacao))[0], conciliacoes_mes=conc[1],
        msg_sem_posicao_periodo=MSG_SEM_POSICAO_PERIODO,
        duplicidades=_contar_duplicidades(ano),   # desembolso R89 (CH-48d)
        aviso_repasses=(msg_repasses(repasses_pagos) if repasses_pagos or cotas_de_repasse else None),   # R102
        msg_sem_execucao=MSG_SEM_EXECUCAO,
        detalhe=(linhas_detalhe := detalhe.linhas(selecionaveis)),
        total_detalhe=total_do_detalhe(linhas_detalhe),
        total_detalhe_fila=total_do_detalhe([l for l in linhas_detalhe if l.quantidade]),
        detalhe_fonte=(fonte_todas := detalhe.por_fonte()), detalhe_fonte_fila=(fonte_fila := detalhe.por_fonte(True)),
        total_fonte=total_do_detalhe(fonte_todas), total_fonte_fila=total_do_detalhe(fonte_fila),
        credores=maiores_credores(posicao) if posicao else [])
