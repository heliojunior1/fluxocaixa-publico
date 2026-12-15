"""Apuração dos indicadores do motor de alertas (alertas R2, R3; CH-41a).

`apurar(indicador, alvo, data)` devolve `Apuracao` (valor, data de referência
e números do cálculo) ou `SemDado(motivo)` — nunca zero inventado.
"""
from sqlalchemy import func

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal


JANELA_SALDO_DIAS = 15

SEM_SALDO = "sem saldo carregado"
SEM_VALOR_INFORMADO = "sem valor informado"


@dataclass
class Apuracao:
    valor: Decimal
    data_referencia: date
    numeros: list = field(default_factory=list)


@dataclass
class SemDado:
    motivo: str


@dataclass
class Alvo:
    seq_conta: int | None = None
    seq_grupo_conta: int | None = None
    seq_fundo: int | None = None
    cod_rubrica_raiz: int | None = None
    seq_simulador_cenario: int | None = None   # execução orçamentária (R10)
    cod_versao_cenario: str | None = None
    seq_fonte_extracao: int | None = None      # alvo "carga" (R27)


def alvo_da_regra(regra) -> Alvo:
    return Alvo(regra.seq_conta, regra.seq_grupo_conta, regra.seq_fundo, regra.cod_rubrica_raiz,
                regra.seq_simulador_cenario, regra.cod_versao_cenario, regra.seq_fonte_extracao)


def _ultima_posicao(consulta, data: date):
    """(data, soma) da posição mais recente na janela de 15 dias até `data`."""
    from ...models import PosicaoFundo

    inicio = data - timedelta(days=JANELA_SALDO_DIAS)   # janela de 15 dias
    ultima = (consulta.filter(PosicaoFundo.dat_saldo >= inicio, PosicaoFundo.dat_saldo <= data)
              .with_entities(func.max(PosicaoFundo.dat_saldo)).scalar())
    if ultima is None:
        return None
    soma = (consulta.filter(PosicaoFundo.dat_saldo == ultima)
            .with_entities(func.sum(PosicaoFundo.val_saldo)).scalar())
    return ultima, Decimal(soma or 0)


def _contas_do_alvo(alvo: Alvo, data: date) -> list:
    from ...models import DomicilioBancario, AgrupamentoContaItem

    if alvo.seq_conta is not None:
        seqs = [alvo.seq_conta]
    else:
        seqs = [g.seq_conta for g in AgrupamentoContaItem.query.filter_by(seq_grupo_conta=alvo.seq_grupo_conta)]
    # conta inativada fica fora a partir da data de inativação (vale até a
    # véspera — convenção de `aceita_movimento_em`), também no histórico
    return [c.seq_conta for c in DomicilioBancario.query.filter(DomicilioBancario.seq_conta.in_(seqs))
            if c.aceita_movimento_em(data)] if seqs else []


def saldo_conta(alvo: Alvo, data: date):
    """Soma da última posição de cada conta (ou das contas do grupo) na janela
    de 15 dias até a data; a referência é a posição mais recente usada."""
    from ...models import PosicaoFundo

    total, usadas, referencia = Decimal('0'), 0, None
    for seq in _contas_do_alvo(alvo, data):
        posicao = _ultima_posicao(PosicaoFundo.query.filter_by(seq_conta=seq, ind_status='A'), data)
        if posicao is None:
            continue
        dia, soma = posicao
        total += soma
        usadas += 1
        referencia = dia if referencia is None or dia > referencia else referencia
    if not usadas:
        return SemDado(SEM_SALDO)
    return Apuracao(total, referencia, [('Contas com posição', str(usadas)),
                                        ('Posição mais recente', referencia.strftime('%d/%m/%Y'))])


def saldo_fundo(alvo: Alvo, data: date):
    """Saldo do fundo como a referência: a posição da data MAIS RECENTE do
    fundo até a data (somadas as contas nessa data), dentro da janela."""
    from ...models import PosicaoFundo

    posicao = _ultima_posicao(PosicaoFundo.query.filter_by(seq_fundo=alvo.seq_fundo, ind_status='A'), data)
    if posicao is None:
        return SemDado(SEM_SALDO)
    dia, soma = posicao
    return Apuracao(soma, dia, [('Posição de', dia.strftime('%d/%m/%Y'))])


def fundos_pendentes(_alvo: Alvo, data: date):
    """Quantidade de fundos pendentes de aprovação — zero é dado."""
    from ..fundo_service import contar_pendentes

    return Apuracao(Decimal(contar_pendentes()), data, [])


def informado(indicador, data: date):
    """Valor informado vigente: o de data de referência mais recente até a data."""
    from ...models.motor_alerta import MetricaApurada

    valor = (MetricaApurada.query.filter(MetricaApurada.seq_indicador_alerta == indicador.seq_indicador_alerta,
                                         MetricaApurada.dat_referencia <= data)
             .order_by(MetricaApurada.dat_referencia.desc()).first())
    if valor is None:
        return SemDado(SEM_VALOR_INFORMADO)
    return Apuracao(Decimal(valor.val_informado), valor.dat_referencia,
                    [('Informado com data de', valor.dat_referencia.strftime('%d/%m/%Y'))])


CALCULOS = {
    'SALDO_CONTA': saldo_conta,
    'SALDO_FUNDO': saldo_fundo,
    'FUNDO_PEND': fundos_pendentes,
}


def apurar(indicador, alvo: Alvo, data: date):
    if indicador.cod_origem_valor == 'I':
        return informado(indicador, data)
    calculo = CALCULOS.get(indicador.cod_indicador)
    if calculo is None:   # código do catálogo sem cálculo nesta versão
        return SemDado("indicador ainda não apurado nesta versão")
    return calculo(alvo, data)


from .execucao import CALCULOS as _EXECUCAO  # noqa: E402 — depois de Apuracao/SemDado (ciclo)

CALCULOS.update(_EXECUCAO)

from .caixa_projetado import CALCULOS as _CAIXA_PROJETADO  # noqa: E402 — idem (R25–R26)

CALCULOS.update(_CAIXA_PROJETADO)

from .cargas import CALCULOS as _CARGAS  # noqa: E402 — idem (R27)

CALCULOS.update(_CARGAS)
