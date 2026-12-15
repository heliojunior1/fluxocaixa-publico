"""Migração 0061: metadados de interpretação e publicação da versão (previsao R37).

Change: fixar-metadados-da-versao-e-travar-cenario. O backfill lê SÓ o
`json_inputs` do cálculo (nunca o cenário atual); periodicidade nula no
cálculo valia MENSAL; sem ano-base inteiro, fica sem metadados. Publicada
ganha a data e a pessoa da publicação a partir das do cálculo.
"""
import json
import sqlite3

from alembic import command

from .test_migracoes import _cfg


def _preparar_0060(tmp_path):
    db_file = tmp_path / "versoes.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0060")
    con = sqlite3.connect(db_file)
    # o cenário ATUAL diz 2030/QUINZENAL: o backfill não pode usá-lo
    con.execute("""INSERT INTO flc_simulador_cenario (seq_simulador_cenario, nom_cenario, ano_base,
                   num_periodos, cod_periodicidade, cod_metodo_base, ind_status, dat_criacao, dat_inclusao, cod_pessoa_inclusao)
                   VALUES (1, 'C', 2030, 12, 'QUINZENAL', 'MEDIA_SIMPLES', 'A', '2025-01-01', '2025-01-01', 1)""")
    versoes = [
        (1, json.dumps({"simulador": {"ano_base": 2026, "cod_periodicidade": "ANUAL"}}), "S"),
        (2, json.dumps({"simulador": {"ano_base": 2027, "cod_periodicidade": None}}), "N"),
        (3, json.dumps({"simulador": {"nom_cenario": "sem ano"}}), "S"),
        (4, None, "S"),
        (5, "isto não é JSON", "N"),
        (6, json.dumps({"simulador": {"ano_base": "2026", "cod_periodicidade": "MENSAL"}}), "N"),
    ]
    for seq, inputs, publicado in versoes:
        con.execute("""INSERT INTO flc_projecao_versao (seq_projecao_versao, seq_simulador_cenario,
                       nom_versao, dat_versao, cod_pessoa, ind_publicado, json_inputs)
                       VALUES (?, 1, ?, '2025-03-01 10:00:00', 7, ?, ?)""",
                    (seq, f"v{seq}", publicado, inputs))
    con.commit()
    con.close()
    return db_file, url


def test_backfill_le_so_o_calculo(tmp_path):
    db_file, url = _preparar_0060(tmp_path)
    command.upgrade(_cfg(url), "0061")
    con = sqlite3.connect(db_file)
    linhas = {r[0]: r[1:] for r in con.execute(
        "SELECT seq_projecao_versao, num_ano_base, cod_periodicidade, dat_publicacao, "
        "cod_pessoa_publicacao FROM flc_projecao_versao")}
    con.close()
    assert linhas[1] == (2026, "ANUAL", "2025-03-01 10:00:00.000000", 7)
    assert linhas[2] == (2027, "MENSAL", None, None)        # rascunho: sem publicação
    assert linhas[3][:2] == (None, None)                    # sem ano-base: sem metadados
    assert linhas[3][2:] == ("2025-03-01 10:00:00.000000", 7)
    assert linhas[4][:2] == (None, None)                    # sem json_inputs
    assert linhas[5][:2] == (None, None)                    # json ilegível
    assert linhas[6][:2] == (None, None)                    # ano-base não inteiro


def test_downgrade_remove_as_colunas(tmp_path):
    db_file, url = _preparar_0060(tmp_path)
    command.upgrade(_cfg(url), "0061")
    command.downgrade(_cfg(url), "0060")
    con = sqlite3.connect(db_file)
    colunas = {r[1] for r in con.execute("PRAGMA table_info(flc_projecao_versao)")}
    con.close()
    assert not colunas & {"num_ano_base", "cod_periodicidade", "dat_publicacao", "cod_pessoa_publicacao"}
