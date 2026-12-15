"""Trava de linha do cenário de previsão (previsao R37): publicar e mudar o
ano-base/a periodicidade releem o cenário com FOR UPDATE no PostgreSQL."""
import pytest
from sqlalchemy.dialects import postgresql

pytestmark = pytest.mark.usefixtures("app")


def test_consulta_com_trava_usa_for_update():
    from fluxocaixa.services.simulador_cenario_service import _consulta_cenario

    sql = str(_consulta_cenario(1, travar=True).statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in sql


def test_consulta_sem_trava_nao_trava():
    from fluxocaixa.services.simulador_cenario_service import _consulta_cenario

    sql = str(_consulta_cenario(1).statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" not in sql


def test_perfis_de_gestao_recebem_as_permissoes_novas():
    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS

    for perfil in ("ADMINISTRADOR", "GESTOR_FINANCEIRO"):
        assert {"previsao.publicar", "previsao.reativar"} <= MATRIZ_PERFIS[perfil]
    assert "previsao.publicar" not in MATRIZ_PERFIS["CONSULTA"]
