"""Leitor da data da consulta do período aberto (extracao R37)."""
from datetime import date, datetime

import pytest


@pytest.mark.parametrize("valor, esperado", [
    (date(2169, 3, 1), date(2169, 3, 1)),
    (datetime(2169, 3, 1, 23, 59), date(2169, 3, 1)),
    ("2169-03-01", date(2169, 3, 1)),
    (" 2169-03-01 00:00:00 ", date(2169, 3, 1)),
    ("2169-03-01T10:00", date(2169, 3, 1)),
    ("01/03/2169", date(2169, 3, 1)),
    ("01/03/2169 00:00:00", date(2169, 3, 1)),
])
def test_aceita(valor, esperado):
    from fluxocaixa.extracao.conectores.banco_sql import data_do_periodo

    assert data_do_periodo(valor) == esperado


@pytest.mark.parametrize("valor", ["2169-03-011", "2169-03-01xyz", "1/3/2169", "", "31/02/2169",
                                   21690301, 2169.0301, "2169-13-01"])
def test_recusa(valor):
    from fluxocaixa.extracao.conectores.banco_sql import data_do_periodo

    with pytest.raises(ValueError):
        data_do_periodo(valor)
