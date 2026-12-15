"""Formato da consulta de totais do conector SQL (change conferir-totais-da-extracao)."""
from datetime import date
from decimal import Decimal

import pytest


def _conector(tmp_path, linhas):
    import sqlalchemy as sa

    url = f"sqlite:///{tmp_path / 'totais.db'}"
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE t (mes TEXT, total NUMERIC)"))
        if linhas:
            conn.execute(sa.text("INSERT INTO t VALUES (:m, :v)"),
                         [{"m": m, "v": v} for m, v in linhas])
    eng.dispose()
    return url


def test_mes_inteiro_e_aaaa_mm_do_proprio_ano(app, tmp_path):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores.banco_sql import ConectorBancoSql

    url = _conector(tmp_path, [("6", 10), ("2281-06", 5), ("2280-06", 99), (None, 7)])
    totais = ConectorBancoSql().totais_mensais(
        {"url_conexao": url, "query_totais": "SELECT mes AS MES, total FROM t"},
        Janela(date(2281, 1, 1), date(2281, 12, 31), 2281))
    assert totais == {6: Decimal("15")}


@pytest.mark.parametrize("mes", ["2281-06-01", "junho"])
def test_mes_em_formato_desconhecido_falha(app, tmp_path, mes):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores.banco_sql import ConectorBancoSql

    url = _conector(tmp_path, [(mes, 10)])
    with pytest.raises(ValueError, match="mês inválido"):
        ConectorBancoSql().totais_mensais({"url_conexao": url, "query_totais": "SELECT mes, total FROM t"},
                                          Janela(date(2281, 1, 1), date(2281, 12, 31), 2281))


def test_resposta_sem_as_colunas_falha(app, tmp_path):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores.banco_sql import ConectorBancoSql

    url = _conector(tmp_path, [("6", 10)])
    with pytest.raises(ValueError, match="colunas mes e total"):
        ConectorBancoSql().totais_mensais(
            {"url_conexao": url, "query_totais": "SELECT mes AS num_mes, total FROM t"},
            Janela(date(2281, 1, 1), date(2281, 12, 31), 2281))


def test_consulta_so_com_espacos_nao_confere(app):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores.banco_sql import ConectorBancoSql

    assert ConectorBancoSql().totais_mensais({"query_totais": "   "},
                                             Janela(date(2281, 1, 1), date(2281, 1, 31))) is None
