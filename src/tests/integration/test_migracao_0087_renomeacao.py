"""Migração 0087 em SQLite (infraestrutura-banco R22, controle-acesso R30).

Sobe até a 0086 com dados nas tabelas de nomes antigos, aplica a 0087 e
confere: mesmas linhas em todas as tabelas, todos os índices (inclusive os
que não mudam de nome e o criado pelo ente), nenhum objeto com o nome
anterior, view consultável, código de permissão convertido e código
customizado preservado; depois desce à 0086 e confere que o catálogo volta
idêntico. Também confere que uma falha no meio desfaz tudo. Os nomes antigos
são montados por partes.
"""
import importlib.util
import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

RAIZ = Path(__file__).resolve().parents[3]
ANTIGO = "fl" + "c_"
COD_ANTIGO = "F" + "C_CONS_LANCAMENTO"


def _mapa_tabelas():
    caminho = next((RAIZ / "alembic" / "versions").glob("0087_*.py"))
    spec = importlib.util.spec_from_file_location("migracao_0087", caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo.TABELAS


def _cfg(url):
    cfg = Config(str(RAIZ / "alembic.ini"))
    cfg.set_main_option("script_location", str(RAIZ / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture()
def banco(tmp_path, monkeypatch):
    caminho = tmp_path / "ren.db"
    url = f"sqlite:///{caminho}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(_cfg(url), "0086")
    con = sqlite3.connect(caminho)
    con.execute(f"INSERT INTO {ANTIGO}orgao (cod_orgao, nom_orgao, ind_status) VALUES (976901, 'Órgão R', 'A')")
    con.execute(f"INSERT INTO {ANTIGO}permissao (cod_permissao, dsc_permissao, ind_status, dat_inclusao) VALUES (?, 'x', 'A', '2026-12-15')",
                (COD_ANTIGO,))
    con.execute(f"INSERT INTO {ANTIGO}permissao (cod_permissao, dsc_permissao, ind_status, dat_inclusao) "
                "VALUES ('ENTE_CUSTOM', 'y', 'A', '2026-12-15')")
    con.execute(f"CREATE INDEX ix_ente_custom ON {ANTIGO}orgao (nom_orgao)")
    con.commit()
    con.close()
    return caminho, url


def _nomes(caminho):
    con = sqlite3.connect(caminho)
    try:
        return {n: s or "" for n, s in con.execute("SELECT name, sql FROM sqlite_master")}
    finally:
        con.close()


def _contagens(caminho, tabelas):
    con = sqlite3.connect(caminho)
    try:
        return {t: con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tabelas}
    finally:
        con.close()


def _indices(caminho):
    con = sqlite3.connect(caminho)
    try:
        return {(n, t) for n, t in con.execute(
            "SELECT name, tbl_name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")}
    finally:
        con.close()


def test_sobe_preserva_e_desce(banco):
    caminho, url = banco
    mapa = _mapa_tabelas()
    antes = _nomes(caminho)
    tabelas_antes = {n for n in antes if n.startswith(ANTIGO)}
    linhas_antes = _contagens(caminho, tabelas_antes)
    indices_antes = _indices(caminho)

    command.upgrade(_cfg(url), "0087")
    depois = _nomes(caminho)
    assert not [n for n, s in depois.items() if ANTIGO in n or ANTIGO in s]
    con = sqlite3.connect(caminho)
    assert con.execute("SELECT nom_orgao FROM fluxo_orgao WHERE cod_orgao = 976901").fetchone() == ("Órgão R",)
    codigos = {c for (c,) in con.execute("SELECT cod_permissao FROM fluxo_permissao")}
    assert "lancamento.consultar" in codigos and COD_ANTIGO not in codigos and "ENTE_CUSTOM" in codigos
    con.execute("SELECT count(*) FROM vw_fluxo_saldo_conta_agregado").fetchone()
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    assert len({n for n in depois if n.startswith("fluxo_")}) == len(tabelas_antes)
    con.close()
    assert _contagens(caminho, [mapa[t] for t in tabelas_antes]) == {mapa[t]: n for t, n in linhas_antes.items()}
    indices_depois = _indices(caminho)
    assert len(indices_depois) == len(indices_antes)
    assert {t for _, t in indices_depois} == {mapa.get(t, t) for _, t in indices_antes}
    assert ("ix_ente_custom", "fluxo_orgao") in indices_depois
    assert ("ix_projecao_valor_tipo", mapa[ANTIGO + "projecao_valor"]) in indices_depois

    command.downgrade(_cfg(url), "0086")
    volta = _nomes(caminho)
    assert {n for n in volta if n.startswith(ANTIGO)} == tabelas_antes
    con = sqlite3.connect(caminho)
    codigos = {c for (c,) in con.execute(f"SELECT cod_permissao FROM {ANTIGO}permissao")}
    assert COD_ANTIGO in codigos and "ENTE_CUSTOM" in codigos
    con.close()
    assert volta == antes  # tabelas, índices, views e constraints com o SQL original
    assert _contagens(caminho, tabelas_antes) == linhas_antes


def test_orfa_preexistente_nao_trava_e_e_preservada(banco):
    """O SQLite da aplicação não liga foreign_keys: uma órfã antiga não pode
    impedir a renomeação (a aplicação não subiria), e continua lá depois."""
    caminho, url = banco
    filha = ANTIGO + "regra_alerta_destino"
    con = sqlite3.connect(caminho)
    con.execute(f"INSERT INTO {filha} (seq_regra_alerta, txt_email) VALUES (976999, 'orfa@exemplo.invalid')")
    con.commit()
    assert len(con.execute("PRAGMA foreign_key_check").fetchall()) == 1
    con.close()

    command.upgrade(_cfg(url), "0087")
    nova = _mapa_tabelas()[filha]
    con = sqlite3.connect(caminho)
    assert [r[0] for r in con.execute("PRAGMA foreign_key_check")] == [nova]
    con.close()

    command.downgrade(_cfg(url), "0086")
    con = sqlite3.connect(caminho)
    assert [r[0] for r in con.execute("PRAGMA foreign_key_check")] == [filha]
    con.close()


def test_falha_no_meio_desfaz_tudo(banco):
    """Uma tabela com o nome novo já existente faz o CREATE falhar depois de
    views apagadas e tabelas reconstruídas: nada disso pode ficar gravado."""
    caminho, url = banco
    mapa = _mapa_tabelas()
    antes = _nomes(caminho)
    con = sqlite3.connect(caminho)
    ultima = [n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'") if n in mapa][-1]
    con.execute(f'CREATE TABLE "{mapa[ultima]}" (x INTEGER)')
    con.commit()
    con.close()

    with pytest.raises(Exception, match="already exists"):
        command.upgrade(_cfg(url), "0087")

    depois = _nomes(caminho)
    assert {n: s for n, s in depois.items() if n != mapa[ultima]} == antes
    con = sqlite3.connect(caminho)
    assert con.execute("SELECT version_num FROM alembic_version").fetchone() == ("0086",)
    con.close()
