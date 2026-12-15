"""Conector BANCO_SQL contra PostgreSQL real (extracao-configuravel R50).

Change: endurecer-extracao. O próprio banco de teste faz o papel de banco
externo (o host é declarado permitido): a transação somente leitura e o
tempo máximo são do SERVIDOR, e só se provam num servidor de verdade.
"""
import pytest
import sqlalchemy as sa

from .conftest import URL


@pytest.fixture()
def motor():
    engine = sa.create_engine(URL)
    yield engine
    engine.dispose()


@pytest.fixture()
def origem(app, motor, monkeypatch):
    from fluxocaixa.extracao import confinamento

    url = sa.engine.make_url(URL)
    monkeypatch.setenv(confinamento.VAR_HOSTS_PERMITIDOS, url.host)
    with motor.begin() as conn:
        conn.execute(sa.text("DROP TABLE IF EXISTS origem_ro"))
        conn.execute(sa.text("CREATE TABLE origem_ro (n integer)"))
        conn.execute(sa.text("INSERT INTO origem_ro VALUES (1)"))
        conn.execute(sa.text(
            "CREATE OR REPLACE FUNCTION grava_origem_ro() RETURNS integer "
            "LANGUAGE sql AS 'INSERT INTO origem_ro VALUES (99) RETURNING n'"))
    yield URL
    with motor.begin() as conn:
        conn.execute(sa.text("DROP FUNCTION IF EXISTS grava_origem_ro()"))
        conn.execute(sa.text("DROP TABLE IF EXISTS origem_ro"))


def _contagem(motor):
    with motor.connect() as conn:
        return conn.execute(sa.text("SELECT count(*) FROM origem_ro")).scalar()


def test_leitura_normal_funciona(origem):
    from fluxocaixa.extracao.conectores.banco_sql import conexao_leitura

    with conexao_leitura({"url_conexao": origem, "timeout_segundos": 30}) as conn:
        assert conn.execute(sa.text("SELECT n FROM origem_ro")).scalar() == 1


def test_funcao_que_grava_e_barrada_pela_transacao(origem, motor):
    from fluxocaixa.extracao.conectores.banco_sql import conexao_leitura

    with conexao_leitura({"url_conexao": origem, "timeout_segundos": 30}) as conn:
        with pytest.raises(sa.exc.DBAPIError, match="read-only transaction"):
            conn.execute(sa.text("SELECT grava_origem_ro()"))
    assert _contagem(motor) == 1


def test_consulta_acima_do_tempo_e_cancelada(origem):
    from fluxocaixa.extracao.conectores.banco_sql import conexao_leitura

    with conexao_leitura({"url_conexao": origem, "timeout_segundos": 1}) as conn:
        with pytest.raises(sa.exc.OperationalError, match="statement timeout"):
            conn.execute(sa.text("SELECT pg_sleep(3)"))


def test_extracao_pelo_conector_le_em_somente_leitura(origem, motor):
    from datetime import date

    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores.banco_sql import ConectorBancoSql

    config = {"url_conexao": origem, "cod_banco": "001", "timeout_segundos": 30,
              "query": "SELECT n AS val FROM origem_ro WHERE :data_inicio <= :data_fim"}
    layout = {"campos": [{"caminho": "val", "destino": "val_saldo"}]}
    linhas = list(ConectorBancoSql().extrair(config, layout, Janela(date(2026, 1, 1), date(2026, 1, 2))))
    assert len(linhas) == 1
    assert _contagem(motor) == 1


def test_commit_no_meio_nao_abre_transacao_de_escrita(origem, motor):
    """A sessão também fica somente leitura (SET SESSION CHARACTERISTICS):
    mesmo que um COMMIT passasse, a transação seguinte continua sem escrita."""
    from fluxocaixa.extracao.conectores.banco_sql import conexao_leitura

    with conexao_leitura({"url_conexao": origem, "timeout_segundos": 30}) as conn:
        conn.exec_driver_sql("COMMIT")
        with pytest.raises(sa.exc.DBAPIError, match="read-only transaction"):
            conn.exec_driver_sql("DELETE FROM origem_ro")
    assert _contagem(motor) == 1


@pytest.mark.parametrize("query", [
    "SELECT $x$ ' $x$ ; COMMIT; DELETE FROM origem_ro; SELECT $x$ ' $x$",
    "SELECT E'\\'' ; COMMIT; DELETE FROM origem_ro; SELECT E'\\''",
    "SELECT 1 -- x\r; COMMIT; BEGIN READ WRITE; DELETE FROM origem_ro; COMMIT",
])
def test_carga_que_esconde_commit_e_recusada_no_cadastro(query):
    from pydantic import ValidationError

    from fluxocaixa.extracao.conectores.banco_sql import ConfigBancoSql

    with pytest.raises(ValidationError):
        ConfigBancoSql.model_validate({"url_conexao": "postgresql://u:p@banco.exemplo.test/db",
                                       "query": query, "cod_banco": "001"})
