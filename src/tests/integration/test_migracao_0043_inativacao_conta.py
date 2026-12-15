"""Migração 0043: data de inativação da conta (cadastros-nucleo R22/R34).

Change: inativar-conta-com-data-preservando-historico. Conta já inativa antes
da change ganha a data da última alteração (pela regra antiga, a inativação),
ou a de inclusão; ativa fica sem data; o CHECK de coerência passa a valer.
"""
import sqlite3

import pytest

from alembic import command

from .test_migracoes import _cfg


def _preparar_0042(tmp_path):
    db_file = tmp_path / "contas.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0042")
    con = sqlite3.connect(db_file)
    con.executescript(
        """
        INSERT INTO flc_conta_bancaria (seq_conta, cod_banco, num_agencia, num_conta,
                                        dsc_conta, ind_status, dat_cadastro, dat_inclusao,
                                        dat_alteracao)
        VALUES (1, '111', '0001', 'A-1', 'Ativa', 'A', '2025-01-01', '2025-01-01', NULL),
               (2, '222', '0002', 'B-2', 'Inativa com alteração', 'I', '2025-01-01',
                '2025-01-01', '2025-06-30'),
               (3, '333', '0003', 'C-3', 'Inativa sem alteração', 'I', '2025-01-01',
                '2025-02-15', NULL);
        """
    )
    con.commit()
    con.close()
    return db_file, url


def test_preenche_data_das_inativas_e_cria_coerencia(tmp_path):
    db_file, url = _preparar_0042(tmp_path)
    command.upgrade(_cfg(url), "0043")

    con = sqlite3.connect(db_file)
    datas = dict(con.execute("SELECT seq_conta, dat_inativacao FROM flc_conta_bancaria"))
    assert datas == {1: None, 2: "2025-06-30", 3: "2025-02-15"}
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE flc_conta_bancaria SET ind_status = 'I' WHERE seq_conta = 1")
    con.close()


def test_downgrade_remove_as_colunas(tmp_path):
    db_file, url = _preparar_0042(tmp_path)
    command.upgrade(_cfg(url), "0043")
    command.downgrade(_cfg(url), "0042")

    con = sqlite3.connect(db_file)
    colunas = {r[1] for r in con.execute("PRAGMA table_info(flc_conta_bancaria)")}
    assert "dat_inativacao" not in colunas and "num_conta_anterior" not in colunas
    con.close()
