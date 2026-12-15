"""Migração 0072: fila de documentos a pagar (desembolso R27–R29, CH-44a)."""
import sqlite3

import pytest
from sqlalchemy import create_engine, inspect

from alembic import command

from .test_migracoes import _cfg


def test_tabelas_chave_unica_checks_e_volta(tmp_path):
    db_file = tmp_path / "documentos.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0072")
    tabelas = set(inspect(create_engine(url)).get_table_names())
    assert {'flc_posicao_documento', 'flc_documento_pagar'} <= tabelas
    con = sqlite3.connect(db_file)
    con.execute("INSERT INTO flc_orgao (cod_orgao, nom_orgao, ind_status) VALUES (1, 'O', 'A')")
    sql = ("INSERT INTO flc_documento_pagar (dat_posicao, num_ano_exercicio, cod_orgao, cod_documento, "
           "dat_emissao, dat_programacao, val_documento, ind_status, dat_inclusao, cod_situacao, "
           "num_ano_competencia, num_mes_competencia) "
           "VALUES ('2101-03-10', 2101, 1, ?, '2101-03-01', '2101-03-12', 1, 'A', '2101-03-10', ?, ?, ?)")
    con.execute(sql, ('A', 'D', None, None))
    row = con.execute("SELECT cod_fonte, cod_natureza, cod_credor, cod_complemento, ind_outra_conta, "
                      "cod_tipo_obrigacao, dsc_classe_obrigacao, val_retencao FROM flc_documento_pagar").fetchone()
    assert row == ('', '', '', '', 'N', 'O', 'NAO_CLASSIFICADA', 0)
    for valores in (('A', 'D', None, None),            # chave repetida
                    ('B', 'X', None, None),            # situação fora do domínio
                    ('C', 'D', 2101, 13),              # mês inválido
                    ('E', 'D', 2101, None)):           # competência pela metade
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(sql, valores)
    con.execute("INSERT INTO flc_posicao_documento (dat_posicao, num_ano_exercicio, ind_status, dat_inclusao) "
                "VALUES ('2101-03-10', 2101, 'A', '2101-03-10')")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO flc_posicao_documento (dat_posicao, num_ano_exercicio, ind_status, dat_inclusao) "
                    "VALUES ('2101-03-10', 2101, 'A', '2101-03-10')")
    con.rollback()
    con.close()
    command.downgrade(_cfg(url), "0071")
    assert not {'flc_posicao_documento', 'flc_documento_pagar'} & set(inspect(create_engine(url)).get_table_names())
