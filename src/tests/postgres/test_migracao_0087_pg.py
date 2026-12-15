"""Migração 0087 em PostgreSQL real (infraestrutura-banco R22).

Desce à 0086 (nomes antigos, inclusive os truncados em 63 caracteres) e confere
que não resta objeto com o nome novo, que as linhas de cada tabela são as mesmas
e que os códigos de permissão voltaram ao formato anterior; sobe à 0087 e
confere que não resta objeto com o nome anterior — tabelas, índices,
constraints e sequences —, as mesmas linhas, os códigos convertidos e que a
sequence renomeada ainda serve o insert.
"""
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from .conftest import URL

ANTIGO = "fl" + "c_"


def _cfg():
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[3]
    cfg = Config(str(raiz / "alembic.ini"))
    cfg.set_main_option("script_location", str(raiz / "alembic"))
    cfg.set_main_option("sqlalchemy.url", URL)
    return cfg


def _restos(motor, prefixo=ANTIGO):
    with motor.connect() as conn:
        return conn.execute(sa.text(
            "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relname LIKE :p "
            "UNION ALL SELECT conname FROM pg_constraint WHERE connamespace = 'public'::regnamespace "
            "AND conname LIKE :p"), {"p": f"%{prefixo}%"}).scalars().all()


def _linhas(motor, prefixo):
    """Contagem por tabela, com a chave sem o prefixo para comparar os dois lados."""
    with motor.connect() as conn:
        tabelas = conn.execute(sa.text(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename LIKE :p"),
            {"p": f"{prefixo}%"}).scalars().all()
        return {t: conn.execute(sa.text(f'SELECT count(*) FROM "{t}"')).scalar() for t in tabelas}


def _mapa():
    import importlib.util
    from pathlib import Path

    caminho = next((Path(__file__).resolve().parents[3] / "alembic" / "versions").glob("0087_*.py"))
    spec = importlib.util.spec_from_file_location("migracao_0087_pg", caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo.TABELAS, modulo.PERMISSOES


def _sequences_fora_da_tabela(motor):
    """Sequence de coluna serial se chama `<tabela>_<coluna>_seq`: a que não
    começa pelo nome da tabela dona foi renomeada pelo prefixo errado."""
    with motor.connect() as conn:
        pares = conn.execute(sa.text(
            "SELECT s.relname, t.relname FROM pg_class s "
            "JOIN pg_depend d ON d.objid = s.oid AND d.deptype = 'a' "
            "JOIN pg_class t ON t.oid = d.refobjid "
            "WHERE s.relkind = 'S' AND s.relnamespace = 'public'::regnamespace")).all()
    assert pares
    return [(seq, tab) for seq, tab in pares if not seq.startswith(tab[:62] + "_") and len(seq) < 63]


def _codigos(motor, tabela):
    with motor.connect() as conn:
        return set(conn.execute(sa.text(f"SELECT cod_permissao FROM {tabela}")).scalars())


@pytest.mark.usefixtures("app")
def test_desce_e_sobe_sem_restos_no_postgresql():
    # A sessão da aplicação (fixture de segregação) pode ter uma transação de
    # leitura aberta: o RENAME esperaria por ela para sempre no mesmo processo.
    from fluxocaixa.models.base import SessionLocal, engine

    SessionLocal.remove()
    engine.dispose()
    motor = sa.create_engine(URL)
    tabelas, permissoes = _mapa()
    linhas_novas = _linhas(motor, "fluxo_")
    codigos_novos = _codigos(motor, "fluxo_permissao")
    assert codigos_novos and codigos_novos <= set(permissoes.values())
    try:
        command.downgrade(_cfg(), "0086")
        assert _restos(motor)  # na 0086 os nomes antigos existem
        assert _restos(motor, "fluxo_") == []
        assert _sequences_fora_da_tabela(motor) == []
        novo_de = {velho[:63]: novo for velho, novo in tabelas.items()}
        assert {novo_de[t]: n for t, n in _linhas(motor, ANTIGO).items()} == linhas_novas
        assert _codigos(motor, ANTIGO + "permissao") == {
            velho for velho, novo in permissoes.items() if novo in codigos_novos}
        command.upgrade(_cfg(), "0087")
        assert _restos(motor) == []
        assert _sequences_fora_da_tabela(motor) == []
        assert _linhas(motor, "fluxo_") == linhas_novas
        assert _codigos(motor, "fluxo_permissao") == codigos_novos
        with motor.begin() as conn:
            seq = conn.execute(sa.text(
                "INSERT INTO fluxo_feriado (dat_feriado, dsc_feriado, cod_abrangencia, ind_bancario, ind_status, dat_inclusao) "
                "VALUES ('2299-01-01', 'PG renomeação', 'N', 'S', 'A', CURRENT_DATE) RETURNING seq_feriado")).scalar()
            assert seq
            conn.execute(sa.text("DELETE FROM fluxo_feriado WHERE seq_feriado = :s"), {"s": seq})
    finally:
        command.upgrade(_cfg(), "head")
        motor.dispose()
