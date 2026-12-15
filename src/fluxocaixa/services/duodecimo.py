"""Calculadora do duodécimo (desembolso R97–R98; CH-49c). PURA.

Para a referência anual A, o mês m, o repasse do mês r e o acumulado R:
um doze avos = A ÷ 12; desvio do mês = r − um doze avos; esperado = A × m
÷ 12 (multiplica antes de dividir); desvio acumulado = R − esperado;
percentual = R × 100 ÷ A — duas casas, meio para cima (o `quantize`
padrão do Decimal arredonda meio para par). Situação pelo acumulado, sem
tolerância: acima (> 0) ou em dia (≤ 0); sem referência (A ausente ou ≤ 0)
e informativa (sem régua) só têm o repasse e o acumulado.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

ACIMA, EM_DIA, SEM_REFERENCIA, INFORMATIVA = 'ACIMA', 'EM_DIA', 'SEM_REFERENCIA', 'INFORMATIVA'
ROTULOS = {ACIMA: "ACIMA DO ESPERADO", EM_DIA: "EM DIA", SEM_REFERENCIA: "SEM REFERÊNCIA",
           INFORMATIVA: "INFORMATIVA"}
_CENTAVO = Decimal("0.01")


def _duas_casas(valor: Decimal) -> Decimal:
    return Decimal(valor).quantize(_CENTAVO, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Duodecimo:
    situacao: str
    repasse_mes: Decimal
    acumulado: Decimal
    referencia: Decimal | None = None
    doze_avos: Decimal | None = None
    desvio_mes: Decimal | None = None
    esperado: Decimal | None = None
    desvio_acumulado: Decimal | None = None
    percentual: Decimal | None = None

    @property
    def rotulo(self) -> str:
        return ROTULOS[self.situacao]


def calcular(referencia: Decimal | None, mes: int, repasse_mes: Decimal, acumulado: Decimal,
             com_referencia: bool = True) -> Duodecimo:
    """R97/R98. `mes` de 1 a 12 (a rota garante)."""
    if not 1 <= mes <= 12:
        raise ValueError("mês do duodécimo fora de 1 a 12")
    repasse_mes, acumulado = _duas_casas(repasse_mes), _duas_casas(acumulado)
    if not com_referencia:
        return Duodecimo(INFORMATIVA, repasse_mes, acumulado)
    if referencia is None or Decimal(referencia) <= 0:
        return Duodecimo(SEM_REFERENCIA, repasse_mes, acumulado)
    a = Decimal(referencia)
    doze_avos = _duas_casas(a / 12)
    esperado = _duas_casas(a * mes / 12)
    desvio_acumulado = acumulado - esperado
    return Duodecimo(
        situacao=ACIMA if desvio_acumulado > 0 else EM_DIA, repasse_mes=repasse_mes, acumulado=acumulado,
        referencia=_duas_casas(a), doze_avos=doze_avos, desvio_mes=repasse_mes - doze_avos, esperado=esperado,
        desvio_acumulado=desvio_acumulado, percentual=_duas_casas(acumulado * 100 / a))
