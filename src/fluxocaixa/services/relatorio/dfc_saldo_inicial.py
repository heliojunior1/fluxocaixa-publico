"""Saldo inicial bancário do DFC por conta (change
`calcular-saldo-inicial-do-dfc-por-conta`, relatorios R24). PURO: sem banco,
sem relógio — o serviço lê os dados em lote e passa o limite ("hoje").

Para cada data de referência (a véspera da coluna) e cada conta do universo:

- posição na própria data → entra com ela (posição própria);
- senão, se TODOS os dias entre a última posição (exclusive) e a data
  (inclusive) forem não úteis → entra com a última posição + os lançamentos
  da conta nesse intervalo (calculada em dia não útil);
- senão → fica fora da soma (sem arquivo).

Universo: contas com alguma posição até a data, ativas na data (a conta vale
até a véspera da inativação). Data depois do limite = sem posição.
Precedência do tipo da coluna: posição incompleta (alguma conta fora),
calculada em dia não útil, posição própria; universo vazio = sem posição.
O valor é `None` quando nenhuma conta foi somada (ausência ≠ zero).
"""
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ..calendario_bancario_service import so_dias_nao_uteis_entre

POSICAO_PROPRIA = "POSICAO_PROPRIA"
CALCULADO_DIA_NAO_UTIL = "CALCULADO_DIA_NAO_UTIL"
POSICAO_INCOMPLETA = "POSICAO_INCOMPLETA"
SEM_POSICAO = "SEM_POSICAO"
PROJETADO_ENCADEADO = "PROJETADO_ENCADEADO"

SEM_ARQUIVO = "SEM_ARQUIVO"
DIA_NAO_UTIL = "DIA_NAO_UTIL"


@dataclass(frozen=True)
class ContaDfc:
    seq_conta: int
    cod_banco: str
    nome_banco: str
    num_agencia: str
    num_conta: str
    dsc_conta: str | None = None
    dat_inativacao: date | None = None


@dataclass
class SaldoColuna:
    valor: Decimal | None
    tipo: str
    referencia: date | None = None
    contas_sem_posicao: list = field(default_factory=list)


class _Indice:
    """Datas de cada conta, montadas UMA vez (bisect por coluna)."""

    def __init__(self, posicoes: dict):
        self.posicoes = posicoes
        self.datas = {seq: [d for d, _ in lista] for seq, lista in posicoes.items()}

    def ultima_ate(self, seq: int, dia: date):
        """(data, valor) da última posição com data <= dia."""
        datas = self.datas.get(seq)
        if not datas:
            return None
        i = bisect_right(datas, dia)
        return self.posicoes[seq][i - 1] if i else None


def _ativa_em(conta: ContaDfc, dia: date) -> bool:
    return conta.dat_inativacao is None or dia < conta.dat_inativacao


def _soma_lancamentos(lancamentos: dict, seq_conta: int, desde: date, ate: date) -> Decimal:
    """Σ dos lançamentos da conta em (desde, ate]."""
    total = Decimal("0")
    dia = desde + timedelta(days=1)
    while dia <= ate:
        total += lancamentos.get((seq_conta, dia), Decimal("0"))
        dia += timedelta(days=1)
    return total


def _ordem_da_lista(item: dict):
    return (0 if item["situacao"] == SEM_ARQUIVO else 1, item["cod_banco"].zfill(3),
            item["num_conta"])


def calcular_saldos_por_data(datas, posicoes: dict, lancamentos: dict, contas: dict,
                             feriados: set, limite: date, filtro_contas=None) -> list:
    """`posicoes`: {seq_conta: [(data, valor)] ORDENADA}; `lancamentos`:
    {(seq_conta, data): soma com sinal}; `contas`: {seq_conta: ContaDfc};
    `feriados`: conjunto de feriados bancários cobrindo as datas e as últimas
    posições; `limite`: última data com posição possível (hoje)."""
    saida, indice = [], _Indice(posicoes)
    for dia in datas:
        if dia > limite:
            saida.append(SaldoColuna(None, SEM_POSICAO))
            continue
        soma, somou, referencia, lista = Decimal("0"), False, None, []
        universo = encadeou = fora = False
        for seq, conta in contas.items():
            if filtro_contas is not None and seq not in filtro_contas:
                continue
            if not _ativa_em(conta, dia):
                continue
            ultima = indice.ultima_ate(seq, dia)
            if ultima is None:
                continue
            universo = True
            data_ultima, valor = ultima
            if data_ultima == dia:
                soma += valor
            elif so_dias_nao_uteis_entre(data_ultima, dia, feriados):
                soma += valor + _soma_lancamentos(lancamentos, seq, data_ultima, dia)
                encadeou = True
                lista.append(_item(conta, data_ultima, DIA_NAO_UTIL))
            else:
                fora = True
                lista.append(_item(conta, data_ultima, SEM_ARQUIVO))
                continue
            somou = True
            referencia = data_ultima if referencia is None else min(referencia, data_ultima)
        if not universo:
            saida.append(SaldoColuna(None, SEM_POSICAO))
            continue
        tipo = (POSICAO_INCOMPLETA if fora else CALCULADO_DIA_NAO_UTIL if encadeou
                else POSICAO_PROPRIA)
        saida.append(SaldoColuna(soma if somou else None, tipo, referencia,
                                 sorted(lista, key=_ordem_da_lista)))
    return saida


def _item(conta: ContaDfc, data_ultima: date, situacao: str) -> dict:
    return {"cod_banco": conta.cod_banco, "nome_banco": conta.nome_banco,
            "num_agencia": conta.num_agencia, "num_conta": conta.num_conta,
            "dsc_conta": conta.dsc_conta, "data_ultima_posicao": data_ultima,
            "situacao": situacao}


def inicio_dos_lancamentos(datas, posicoes: dict, contas: dict, feriados: set, limite: date,
                           filtro_contas=None) -> date | None:
    """Primeiro dia cujos lançamentos o cálculo precisa: o dia seguinte à
    menor última posição ENCADEÁVEL (todos os dias até a data são não úteis).
    None = nenhuma conta encadeia (a consulta é dispensada)."""
    menor, indice = None, _Indice(posicoes)
    for dia in datas:
        if dia > limite:
            continue
        for seq, conta in contas.items():
            if filtro_contas is not None and seq not in filtro_contas:
                continue
            if not _ativa_em(conta, dia):
                continue
            ultima = indice.ultima_ate(seq, dia)
            if ultima is None or ultima[0] == dia:
                continue
            if so_dias_nao_uteis_entre(ultima[0], dia, feriados):
                menor = ultima[0] if menor is None else min(menor, ultima[0])
    return menor + timedelta(days=1) if menor is not None else None
