"""Classificação obrigatória × discricionária dos documentos a pagar
(desembolso R30–R31, CH-44b).

Porte da implementação de referência: a primeira regra ATIVA e VIGENTE na data da posição, pela ordem
de avaliação, vence; campo vazio na regra = qualquer valor; sem regra, a linha
é "não classificada", tratada como obrigatória. A natureza local (categoria,
grupo, modalidade, elemento) vira uma MÁSCARA de dígitos e `_` comparada do
início da natureza sem pontos (design D1). Na referência as regras vêm por
script; aqui há tela (o ente precisa cadastrar).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..utils import relogio
from .posicao_contabil_service import msg_tamanho
from .validacao import RegraNegocioError

NAO_CLASSIFICADA = 'NAO_CLASSIFICADA'
TIPOS = {'O': 'Obrigatória', 'D': 'Discricionária'}

MSG_DESCRICAO = "Informe a descrição da regra."
MSG_TIPO = "Informe o tipo da obrigação: O (obrigatória) ou D (discricionária)."
MSG_CLASSE = "Informe a classe da obrigação."
MSG_PRIORIDADE = "Informe a prioridade (inteiro de 0 a 9999)."
MSG_ORDEM = "Informe a ordem de avaliação (inteiro de 0 a 9999)."
MSG_INICIO = "Informe o início da vigência."
MSG_FIM = "O fim da vigência deve ser igual ou posterior ao início."
MSG_MASCARA = "A máscara da natureza aceita só dígitos e _."
MSG_NAO_ENCONTRADA = "Regra de classificação não encontrada."
MSG_INATIVA = "Regra de classificação inativa não pode ser alterada."
MSG_JA_INATIVA = "A regra de classificação já está inativa."
MSG_CONTROLE = "O texto não pode ter caracteres de controle."


@dataclass(frozen=True)
class ResultadoClassificacao:
    seq_regra: int | None
    tipo: str
    classe: str


SEM_REGRA = ResultadoClassificacao(None, 'O', NAO_CLASSIFICADA)


def casa_mascara(mascara: str | None, natureza: str) -> bool:
    """Máscara vazia casa tudo; senão cada posição: dígito igual ou `_`."""
    if not mascara:
        return True
    if len(natureza) < len(mascara):
        return False
    return all(m == '_' or m == n for m, n in zip(mascara, natureza))


def vigente(regra, data: date) -> bool:
    return (regra.ind_status == 'A' and regra.dat_inicio_vigencia <= data
            and (regra.dat_fim_vigencia is None or data <= regra.dat_fim_vigencia))


def regras_em_ordem() -> list:
    from ..models import RegraClasseObrigacao

    return (RegraClasseObrigacao.query.filter_by(ind_status='A')
            .order_by(RegraClasseObrigacao.num_ordem_avaliacao, RegraClasseObrigacao.seq_regra_classificacao).all())


def normalizar_classe(valor) -> str:
    """Classe de prioridade da origem: '10.0' (planilha/driver numérico) vira
    '10'; o resto, aparado (zero à esquerda é significativo — revisão A3)."""
    texto = '' if valor is None else str(valor).strip()
    if texto.endswith('.0') and texto[:-2].isascii() and texto[:-2].isdigit():
        return texto[:-2]
    return texto


def classificar(natureza: str, classe_prioridade: str | None, data: date, regras: list) -> ResultadoClassificacao:
    """A primeira regra vigente na data que casa; `regras` já em ordem."""
    classe = normalizar_classe(classe_prioridade)
    for regra in regras:
        if not vigente(regra, data):
            continue
        if regra.cod_classe_prioridade and regra.cod_classe_prioridade.strip() != classe:
            continue
        if not casa_mascara(regra.txt_mascara_natureza, natureza or ''):
            continue
        return ResultadoClassificacao(regra.seq_regra_classificacao, regra.cod_tipo_obrigacao, regra.dsc_classe_obrigacao)
    return SEM_REGRA


# ------------------------------------------------------------------ manutenção

def _texto(valor) -> str:
    return '' if valor is None else str(valor).strip()


def _inteiro(valor, mensagem: str) -> int:
    texto = _texto(valor)
    # len antes do int(): acima de 4300 dígitos o próprio int() levanta (revisão A1)
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 4:
        raise RegraNegocioError(mensagem)
    return int(texto)


def _data(valor):
    if valor in (None, ''):
        return None
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(_texto(valor))
    except ValueError:
        raise RegraNegocioError(f"Data inválida: {_texto(valor)}.")


def validar(dados: dict) -> dict:
    for campo in ('dsc_regra', 'dsc_classe_obrigacao', 'cod_classe_prioridade', 'txt_mascara_natureza'):
        if any(ord(c) < 32 or ord(c) == 127 for c in _texto(dados.get(campo))):
            raise RegraNegocioError(MSG_CONTROLE)   # \x00 quebra no PostgreSQL (revisão A6)
    descricao = _texto(dados.get('dsc_regra'))
    if not descricao:
        raise RegraNegocioError(MSG_DESCRICAO)
    if len(descricao) > 300:
        raise RegraNegocioError(msg_tamanho("A descrição da regra", 300))
    tipo = _texto(dados.get('cod_tipo_obrigacao')).upper()
    if tipo not in TIPOS:
        raise RegraNegocioError(MSG_TIPO)
    classe = _texto(dados.get('dsc_classe_obrigacao')).upper()
    if not classe:
        raise RegraNegocioError(MSG_CLASSE)
    if len(classe) > 30:
        raise RegraNegocioError(msg_tamanho("A classe da obrigação", 30))
    classe_prioridade = _texto(dados.get('cod_classe_prioridade'))
    if len(classe_prioridade) > 20:
        raise RegraNegocioError(msg_tamanho("A classe de prioridade", 20))
    mascara = _texto(dados.get('txt_mascara_natureza')).replace('.', '')
    if mascara and not all(c == '_' or (c.isascii() and c.isdigit()) for c in mascara):
        raise RegraNegocioError(MSG_MASCARA)
    if len(mascara) > 20:
        raise RegraNegocioError(msg_tamanho("A máscara da natureza", 20))
    prioridade = _inteiro(dados.get('num_prioridade'), MSG_PRIORIDADE)
    ordem = _inteiro(dados.get('num_ordem_avaliacao'), MSG_ORDEM)
    inicio, fim = _data(dados.get('dat_inicio_vigencia')), _data(dados.get('dat_fim_vigencia'))
    if inicio is None:
        raise RegraNegocioError(MSG_INICIO)
    if fim is not None and fim < inicio:
        raise RegraNegocioError(MSG_FIM)
    return {'dsc_regra': descricao, 'cod_tipo_obrigacao': tipo, 'dsc_classe_obrigacao': classe,
            'cod_classe_prioridade': classe_prioridade or None, 'txt_mascara_natureza': mascara or None,
            'num_prioridade': prioridade, 'num_ordem_avaliacao': ordem, 'dat_inicio_vigencia': inicio,
            'dat_fim_vigencia': fim}


def obter(seq: int):
    from ..models import RegraClasseObrigacao

    regra = db.session.get(RegraClasseObrigacao, seq) if seq and 0 < seq <= 2 ** 31 - 1 else None
    if regra is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADA)
    return regra


def criar(dados: dict):
    from ..models import RegraClasseObrigacao

    regra = RegraClasseObrigacao(**validar(dados), ind_status='A', dat_inclusao=relogio.hoje(),
                                 cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(regra)
    db.session.commit()
    return regra


def alterar(seq: int, dados: dict):
    regra = obter(seq)
    if regra.ind_status != 'A':
        raise RegraNegocioError(MSG_INATIVA)
    for campo, valor in validar(dados).items():
        setattr(regra, campo, valor)
    regra.dat_alteracao, regra.cod_pessoa_alteracao = relogio.hoje(), cod_pessoa_atual()
    db.session.commit()
    return regra


def inativar(seq: int):
    """Inativar não reescreve posições gravadas (desembolso R31)."""
    regra = obter(seq)
    if regra.ind_status != 'A':
        raise RegraNegocioError(MSG_JA_INATIVA)
    regra.ind_status = 'I'
    regra.dat_alteracao, regra.cod_pessoa_alteracao = relogio.hoje(), cod_pessoa_atual()
    db.session.commit()
    return regra


def listar(situacao: str = 'ativo') -> list:
    from ..models import RegraClasseObrigacao

    consulta = RegraClasseObrigacao.query
    if situacao == 'ativo':
        consulta = consulta.filter_by(ind_status='A')
    elif situacao == 'inativo':
        consulta = consulta.filter_by(ind_status='I')
    return consulta.order_by(RegraClasseObrigacao.num_ordem_avaliacao,
                             RegraClasseObrigacao.seq_regra_classificacao).all()
