"""Steps BDD — calculadora do duodécimo (desembolso R97–R98; CH-49c). Puro."""
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/duodecimo.feature")


@pytest.fixture()
def contexto():
    return {}


@given(parsers.parse('a referência anual de {referencia}, o mês {mes:d} e o acumulado de {acumulado}'))
def entradas(contexto, referencia, mes, acumulado):
    contexto['entradas'] = (Decimal(referencia), mes, Decimal(acumulado))


@when('calculo o duodécimo')
def calcular(contexto):
    from fluxocaixa.services.duodecimo import calcular as calc

    referencia, mes, acumulado = contexto['entradas']
    contexto['d'] = calc(referencia, mes, Decimal(0), acumulado)


@then(parsers.parse('um doze avos é {doze}, o esperado {esperado}, o desvio acumulado {desvio}, o percentual '
                    '{percentual} e a situação "{rotulo}"'))
def conferir(contexto, doze, esperado, desvio, percentual, rotulo):
    d = contexto['d']
    assert (d.doze_avos, d.esperado, d.desvio_acumulado, d.percentual, d.rotulo) == (
        Decimal(doze), Decimal(esperado), Decimal(desvio), Decimal(percentual), rotulo)


@then(parsers.parse('o desvio acumulado é {desvio} e a situação "{rotulo}"'))
def conferir_desvio(contexto, desvio, rotulo):
    assert (contexto['d'].desvio_acumulado, contexto['d'].rotulo) == (Decimal(desvio), rotulo)


@then(parsers.parse('um doze avos é {doze}'))
def conferir_doze(contexto, doze):
    assert contexto['d'].doze_avos == Decimal(doze)
