"""Caixa projetado mês a mês no motor de alertas (alertas R25–R26, CH-42).

Porte da implementação de referência. A trajetória parte do saldo do
grupo padrão do DFC (o conjunto do caixa — "Conta Única" na referência): no
mês da posição entra só o que falta do previsto por perna; nos seguintes, o
previsto inteiro. O colchão é o MESMO do DFC projetado
(`colchao_liquidez_vigente`), para os dois usarem um número só.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .execucao import MESES, SEM_VERSAO, ZERO, periodo, versao
from .formatador import formatar
from .indicadores import Alvo, Apuracao, SemDado, saldo_conta

SEM_SALDO = "sem saldo carregado"
SEM_GRUPO = "nenhum grupo de contas é o padrão do DFC"
SEM_PREVISAO_MENSAL = "o cenário não tem previsão mensal: a versão publicada é de periodicidade anual"
SEM_COLCHAO = "colchão mínimo de liquidez não informado"
NENHUM = "nenhum"
PONTO_DE_PARTIDA = ("saldo da última posição bancária, mais o que falta do previsto no mês dessa "
                    "posição e o previsto inteiro dos meses seguintes")


@dataclass
class Leitura:
    saldo: Decimal
    data_saldo: date
    versao: object
    receita: dict
    despesa: dict


@dataclass
class Trajetoria:
    meses: list          # [(mês, saldo)]

    def fim_do_ano(self) -> tuple:
        return self.meses[-1]

    def menor(self) -> tuple:
        """Menor saldo; no empate, o primeiro mês."""
        return min(self.meses, key=lambda m: m[1])

    def abaixo_de(self, limite: Decimal) -> list:
        return [mes for mes, saldo in self.meses if saldo < limite]


def _grupo_padrao():
    from ..classificacao_conta_service import grupo_padrao_dfc

    return grupo_padrao_dfc()


def previsto_total(v, natureza: str) -> dict:
    """{mês: magnitude} de todas as rubricas da natureza no ano projetado."""
    from ...models import ProjecaoValor
    from ..periodo_resolver import mes_do_periodo

    por_mes: dict = {}
    for valor in ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq, cod_tipo=natureza, ano=v.ano_projetado):
        if valor.val_projetado is None:
            continue
        mes = mes_do_periodo(v.periodicidade, valor.ano, valor.num_periodo)
        if mes:
            por_mes[mes] = por_mes.get(mes, ZERO) + Decimal(valor.val_projetado)
    return {m: abs(x) for m, x in por_mes.items()}


def _anual(v) -> bool:
    from ..periodo_resolver import ANUAL, normalizar

    return bool(v.periodicidade) and normalizar(v.periodicidade) == ANUAL


def ler(alvo, data: date):
    grupo = _grupo_padrao()
    if grupo is None:   # instalação sem padrão: o motivo diz o que falta (não é falta de saldo)
        return SemDado(SEM_GRUPO)
    saldo = saldo_conta(Alvo(seq_grupo_conta=grupo.seq_grupo_conta), data)
    if not isinstance(saldo, Apuracao):
        return SemDado(SEM_SALDO)
    escolhida = versao(alvo.seq_simulador_cenario, alvo.cod_versao_cenario)
    if escolhida is None:
        return SemDado(SEM_VERSAO)
    if escolhida.ano_projetado != data.year:
        return SemDado(f"o cenário projeta {escolhida.ano_projetado}, não o exercício de {data.year}")
    if _anual(escolhida):
        return SemDado(SEM_PREVISAO_MENSAL)
    return Leitura(saldo.valor, saldo.data_referencia, escolhida,
                   previsto_total(escolhida, 'C'), previsto_total(escolhida, 'D'))


def realizado_no_mes(natureza: str, ate: date) -> Decimal:
    """Magnitude do realizado do tipo do dia 1º do mês até a data."""
    from sqlalchemy import func

    from ...models import Movimento
    from ...models.base import db

    total = (db.session.query(func.sum(Movimento.valor_com_sinal))
             .filter(Movimento.cod_tipo_lancamento == natureza, Movimento.ind_status == 'A',
                     Movimento.dat_lancamento >= ate.replace(day=1), Movimento.dat_lancamento <= ate).scalar())
    return abs(Decimal(str(total or 0)))


def _restante(previsto: dict, natureza: str, ate: date) -> Decimal:
    return max(previsto.get(ate.month, ZERO) - realizado_no_mes(natureza, ate), ZERO)


def trajetoria(leitura: Leitura, data: date) -> Trajetoria:
    do_exercicio = leitura.data_saldo.year == data.year
    primeiro = leitura.data_saldo.month if do_exercicio else 1
    saldo, meses = leitura.saldo, []
    for mes in range(primeiro, 13):
        if do_exercicio and mes == primeiro:
            receita = _restante(leitura.receita, 'C', leitura.data_saldo)
            despesa = _restante(leitura.despesa, 'D', leitura.data_saldo)
        else:
            receita, despesa = leitura.receita.get(mes, ZERO), leitura.despesa.get(mes, ZERO)
        saldo = saldo + receita - despesa
        meses.append((mes, saldo))
    return Trajetoria(meses)


def _reais(rotulo, valor) -> tuple:
    return (rotulo, formatar(valor, 'REAIS'))


def caixa_minimo(alvo, data: date):
    leitura = ler(alvo, data)
    if isinstance(leitura, SemDado):
        return leitura
    t = trajetoria(leitura, data)
    mes, menor = t.menor()
    return Apuracao(menor, leitura.data_saldo, [
        _reais("Saldo do grupo padrão do DFC", leitura.saldo),
        ("Posição do saldo", leitura.data_saldo.strftime('%d/%m/%Y')),
        ("Mês do menor saldo", periodo(mes, mes, data.year)),
        _reais("Saldo projetado em 31/12", t.fim_do_ano()[1]),
        ("Projeção a partir do", PONTO_DE_PARTIDA),
        ("Versão do cenário", leitura.versao.descrever())])


def folga_colchao(alvo, data: date):
    from ..colchao_liquidez_service import colchao_liquidez_vigente

    colchao = colchao_liquidez_vigente(data)
    if colchao is None:
        return SemDado(SEM_COLCHAO)
    leitura = ler(alvo, data)
    if isinstance(leitura, SemDado):
        return leitura
    t = trajetoria(leitura, data)
    mes, menor = t.menor()
    valor_colchao = Decimal(colchao.val_parametro)
    abaixo = t.abaixo_de(valor_colchao)
    return Apuracao(menor - valor_colchao, leitura.data_saldo, [
        _reais("Menor saldo projetado", menor),
        ("Mês do menor saldo", periodo(mes, mes, data.year)),
        _reais("Colchão mínimo de liquidez", valor_colchao),
        ("Colchão informado com posição de", colchao.dat_referencia.strftime('%d/%m/%Y')),
        ("Meses abaixo do colchão", ', '.join(MESES[m - 1] for m in abaixo) if abaixo else NENHUM),
        ("Projeção a partir do", f"saldo do grupo padrão do DFC em {leitura.data_saldo.strftime('%d/%m/%Y')}, "
                                 "mais o que falta do previsto no mês dessa posição e o previsto inteiro dos "
                                 "meses seguintes"),
        ("Versão do cenário", leitura.versao.descrever())])


CALCULOS = {'CAIXA_MIN_PROJ': caixa_minimo, 'FOLGA_COLCHAO_PROJ': folga_colchao}
