"""Tolerância da conciliação contábil × bancária por conta (relatorios R23).

`CONCILIACAO_TOLERANCIA` (padrão 1,00), lida por chamada — como `modo_demo()`,
para os testes alternarem. Valor inválido (não numérico, negativo, NaN,
infinito) aborta o boot pelo `config_guarda`. Mudar a variável reclassifica
o histórico na tela (nada é persistido).
"""
import os
import re
from decimal import Decimal

TOLERANCIA_PADRAO = Decimal("1.00")


def tolerancia(env=None) -> Decimal:
    bruto = ((env if env is not None else os.environ).get("CONCILIACAO_TOLERANCIA") or "").strip()
    if not bruto:
        return TOLERANCIA_PADRAO
    # só algarismos ASCII com decimal opcional (sem sinal, expoente nem "_")
    if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?", bruto):
        raise ValueError(f"CONCILIACAO_TOLERANCIA inválida: {bruto!r}")
    return Decimal(bruto.replace(",", "."))
