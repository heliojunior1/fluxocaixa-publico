"""Bloco de liquidez do DFC anual projetado (relatorios R28) — PURO.

Change `projetar-liquidez-e-colchao-no-dfc`. Sem banco e sem relógio: recebe a
série do "Saldo final calculado" (12 meses, janeiro = 0), as colunas
projetadas e a base, e devolve `(bloco, avisos)`.

- Só colunas PROJETADAS entram no menor saldo e nas listas; coluna projetada
  sem saldo (o mês corrente "—") também fica fora.
- Empate no menor saldo: vence o mês mais CEDO.
- Negativo é `< 0` (zero não é negativo); abaixo do colchão é `< colchão`
  (igual não está abaixo); uma coluna negativa também está abaixo.
- Folga = menor saldo − colchão (negativa = ruptura).
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ...utils.constants import MONTH_ABBR_PT
from ...utils.formatters import reais

AVISO_SEM_POSICAO = ("Revisão de saldo: nenhuma conta do filtro de saldo tem posição bancária "
                     "até a base da projeção; a trajetória parte de zero.")
AVISO_SEM_COLCHAO = ("Colchão mínimo de liquidez não informado: informe o valor em "
                     "Desembolso › Simulação para comparar a trajetória do caixa com a reserva mínima.")
BASE_CORRENTE = ("A projeção parte do saldo bancário do fim do mês anterior ao mês corrente, "
                 "com o previsto integral do mês corrente.")


def base_ancora(data: date) -> str:
    return f"A projeção parte da posição bancária de {data:%d/%m/%Y}."


def base_zero(data: date) -> str:
    return ("A projeção parte de zero: nenhuma conta do filtro de saldo tem posição bancária "
            f"até {data:%d/%m/%Y}.")


@dataclass(frozen=True)
class Base:
    """Como a trajetória começa: frase dos avisos 1/2, data da base com conta
    sem extrato (aviso 3) e se parte de zero sem aviso anterior (aviso 4)."""
    frase: str
    incompleta_em: date | None = None
    sem_posicao: bool = False


def _mes(col: int, ano: int) -> str:
    return f"{MONTH_ABBR_PT[col + 1]}/{ano}"


def montar_liquidez(*, ano: int, finais: list, colunas_projetadas: list[int], base: Base,
                    posicao_real_valor: Decimal | None, posicao_real_data: date,
                    posicao_real_tipo: str | None, colchao: Decimal | None,
                    colchao_data: date | None) -> tuple[dict, list[str]]:
    projetadas = [c for c in colunas_projetadas if finais[c] is not None]
    menor_col = min(projetadas, key=lambda c: (finais[c], c)) if projetadas else None
    menor = finais[menor_col] if menor_col is not None else None
    negativas = [c for c in projetadas if finais[c] < 0]
    abaixo = [c for c in projetadas if colchao is not None and finais[c] < colchao]
    folga = menor - colchao if colchao is not None and menor is not None else None

    avisos: list[str] = []
    if negativas:
        avisos.append(f"Saldo projetado negativo em {', '.join(_mes(c, ano) for c in negativas)} "
                      f"(menor saldo: {reais(menor)} em {_mes(menor_col, ano)}). {base.frase} "
                      "Revise a programação financeira.")
    if abaixo:
        avisos.append(f"Saldo projetado abaixo do colchão mínimo de liquidez ({reais(colchao)}) em "
                      f"{', '.join(_mes(c, ano) for c in abaixo)}: menor saldo de {reais(menor)} em "
                      f"{_mes(menor_col, ano)}, déficit de {reais(colchao - menor)}. {base.frase} "
                      "Revise o cenário ou a programação de desembolsos.")
    if base.incompleta_em is not None:
        avisos.append("Revisão de saldo: a posição bancária usada como base da projeção "
                      f"({base.incompleta_em:%d/%m/%Y}) tem conta sem extrato. "
                      "Confira o saldo inicial antes de tomar decisão.")
    if base.sem_posicao:
        avisos.append(AVISO_SEM_POSICAO)
    if colchao is None:
        avisos.append(AVISO_SEM_COLCHAO)

    bloco = {
        "posicao_real_valor": posicao_real_valor,
        "posicao_real_data": posicao_real_data.isoformat(),
        "posicao_real_tipo": posicao_real_tipo,
        "menor_saldo_projetado": menor,
        "coluna_menor_saldo": menor_col,
        "mes_menor_saldo": _mes(menor_col, ano) if menor_col is not None else None,
        "saldo_final_ano": finais[11],
        "colunas_projetadas": list(colunas_projetadas),
        "colunas_negativas": negativas,
        "colchao_minimo": colchao,
        "colchao_data_referencia": colchao_data.isoformat() if colchao_data else None,
        "folga_sobre_colchao": folga,
        "colunas_abaixo_colchao": abaixo,
    }
    return bloco, avisos
