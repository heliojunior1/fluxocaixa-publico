"""Migração 0062: série de entrada congelada na versão (previsao R39).

Change: congelar-serie-na-versao. Só cria a tabela (sem backfill); a chave
única é (versão, perna, raiz, ano, mês) e os CHECKs recusam perna, mês e
marca de estimado fora do domínio. O downgrade remove a tabela.
"""
import sqlite3

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect

from .test_migracoes import _cfg


def _banco(tmp_path):
    db_file = tmp_path / "serie.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0062")
    con = sqlite3.connect(db_file)
    con.execute("""INSERT INTO flc_simulador_cenario (seq_simulador_cenario, nom_cenario, ano_base,
                   num_periodos, cod_periodicidade, cod_metodo_base, ind_status, dat_criacao, dat_inclusao, cod_pessoa_inclusao)
                   VALUES (1, 'C', 2030, 12, 'MENSAL', 'MEDIA_SIMPLES', 'A', '2025-01-01', '2025-01-01', 1)""")
    con.execute("""INSERT INTO flc_projecao_versao (seq_projecao_versao, seq_simulador_cenario, nom_versao,
                   dat_versao, ind_publicado) VALUES (1, 1, 'v1', '2025-03-01 10:00:00', 'N')""")
    con.commit()
    return db_file, url, con


def _inserir(con, tipo='C', raiz=10, ano=2028, mes=1, estimado=None):
    colunas = "seq_projecao_versao, cod_tipo, cod_rubrica_raiz, ano, mes, val_serie"
    valores = [1, tipo, raiz, ano, mes, '12.34']
    if estimado is not None:
        colunas += ", ind_estimado"
        valores.append(estimado)
    con.execute(f"INSERT INTO flc_projecao_serie ({colunas}) VALUES ({', '.join('?' * len(valores))})", valores)


def test_cria_tabela_com_chave_unica_e_checks(tmp_path):
    _db_file, url, con = _banco(tmp_path)
    _inserir(con)
    assert con.execute("SELECT ind_estimado FROM flc_projecao_serie").fetchone() == ('N',)
    _inserir(con, tipo='D')  # mesma raiz na outra perna é outra série
    with pytest.raises(sqlite3.IntegrityError):
        _inserir(con)
    for errado in ({'tipo': 'X'}, {'mes': 0}, {'mes': 13}, {'estimado': 'X', 'mes': 2}):
        with pytest.raises(sqlite3.IntegrityError):
            _inserir(con, **errado)
    con.close()
    unicas = inspect(create_engine(url)).get_unique_constraints('flc_projecao_serie')
    assert [u['column_names'] for u in unicas] == [
        ['seq_projecao_versao', 'cod_tipo', 'cod_rubrica_raiz', 'ano', 'mes']]


def test_downgrade_remove_a_tabela(tmp_path):
    _db_file, url, con = _banco(tmp_path)
    con.close()
    command.downgrade(_cfg(url), "0061")
    assert 'flc_projecao_serie' not in inspect(create_engine(url)).get_table_names()
