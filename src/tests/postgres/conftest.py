"""Suíte de concorrência contra PostgreSQL real (cadastros-nucleo R36).

Change: serializar-gravacoes-por-exercicio. Só é COLETADA quando
`FLUXO_TEST_POSTGRES_URL` está definida — sem ela os testes não existem para
a suíte padrão (não são "pulados"). Roda SOZINHA, porque o engine da
aplicação nasce uma vez por processo:

    FLUXO_TEST_POSTGRES_URL=postgresql+psycopg2://usuario:senha@localhost:5432/fluxo_teste \\
        .venv/bin/python -m pytest src/tests/postgres -q

⚠️ O banco apontado é ZERADO (schema `public` recriado) no início.
"""
import os

import pytest

URL = os.environ.get("FLUXO_TEST_POSTGRES_URL")

if not URL:
    collect_ignore_glob = ["test_*.py"]


@pytest.fixture(scope="session")
def app(_raiz_extracao):
    from sqlalchemy import create_engine, text

    motor = create_engine(URL)
    with motor.begin() as conexao:
        conexao.execute(text("DROP SCHEMA public CASCADE"))
        conexao.execute(text("CREATE SCHEMA public"))
    motor.dispose()

    os.environ["DATABASE_URL"] = URL
    os.environ["ADMIN_INITIAL_PASSWORD"] = "admin"
    os.environ.setdefault("APP_ENV", "dev")
    os.environ["SEED_DEMO_DATA"] = "false"
    os.environ["EXTRACAO_SCHEDULER"] = "false"
    from fluxocaixa import create_app
    from fluxocaixa.models.base import db

    aplicacao = create_app()
    if db.session.get_bind().dialect.name != "postgresql":
        pytest.fail("o engine nasceu em outro banco: rode src/tests/postgres SOZINHA")
    return aplicacao


@pytest.fixture(autouse=True)
def _segregacao_desligada(request):
    """CH-59: os testes aprovam com o mesmo usuário (sem parâmetro, vale)."""
    if "app" not in request.fixturenames:
        yield
        return
    request.getfixturevalue("app")
    from fluxocaixa.services import lote_documento_service as lotes

    if lotes.exige_segregacao():
        lotes.definir_segregacao(False)
    yield
