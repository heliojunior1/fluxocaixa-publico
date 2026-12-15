"""Migração 0073: regras de classificação e FK do snapshot (desembolso R30–R31, CH-44b)."""
import sqlite3

import pytest
from sqlalchemy import create_engine, inspect

from alembic import command

from .test_migracoes import _cfg


def test_regra_check_fk_e_volta(tmp_path):
    db_file = tmp_path / "regras.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0073")
    insp = inspect(create_engine(url))
    assert 'flc_regra_classe_obrigacao' in insp.get_table_names()
    fks = {fk['name']: fk['referred_table'] for fk in insp.get_foreign_keys('flc_documento_pagar')}
    assert fks['fk_flc_documento_pagar_regra'] == 'flc_regra_classe_obrigacao'
    con = sqlite3.connect(db_file)
    sql = ("INSERT INTO flc_regra_classe_obrigacao (dsc_regra, cod_tipo_obrigacao, dsc_classe_obrigacao, "
           "num_prioridade, num_ordem_avaliacao, dat_inicio_vigencia, ind_status, dat_inclusao) "
           "VALUES ('R', ?, 'C', 1, 1, '2103-01-01', 'A', '2103-01-01')")
    con.execute(sql, ('O',))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(sql, ('X',))
    con.rollback()
    con.close()
    command.downgrade(_cfg(url), "0072")
    insp = inspect(create_engine(url))
    assert 'flc_regra_classe_obrigacao' not in insp.get_table_names()
    assert not insp.get_foreign_keys('flc_documento_pagar') or all(
        fk['referred_table'] != 'flc_regra_classe_obrigacao' for fk in insp.get_foreign_keys('flc_documento_pagar'))
