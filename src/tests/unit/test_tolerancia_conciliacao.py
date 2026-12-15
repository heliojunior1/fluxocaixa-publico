"""Tolerância da conciliação por conta (relatorios R23)."""
from decimal import Decimal

import pytest


@pytest.mark.parametrize("valor, esperado", [(None, Decimal("1.00")), ("", Decimal("1.00")),
                                             ("0", Decimal("0")), ("2,50", Decimal("2.50")),
                                             (" 0.10 ", Decimal("0.10"))])
def test_le_a_tolerancia(valor, esperado):
    from fluxocaixa.utils.tolerancia_conciliacao import tolerancia

    env = {} if valor is None else {"CONCILIACAO_TOLERANCIA": valor}
    assert tolerancia(env) == esperado


@pytest.mark.parametrize("valor", ["-1", "abc", "NaN", "Infinity"])
def test_valor_invalido_aborta_o_boot(valor):
    from fluxocaixa.config_guarda import ConfiguracaoInseguraError, validar_configuracao

    with pytest.raises(ConfiguracaoInseguraError, match="CONCILIACAO_TOLERANCIA"):
        validar_configuracao({"APP_ENV": "dev", "CONCILIACAO_TOLERANCIA": valor})


def test_normalizar_mantem_a_letra_do_digito():
    from fluxocaixa.services.relatorio.conciliacao_conta_service import chave, normalizar

    assert normalizar("0012345-x") == "12345X"
    assert normalizar("12.345-6") != normalizar("12345-X")
    assert chave("001", "0001", "-")[0] == "CRU"  # sem número: nunca casa
