"""Migração 0069: fila de notificação das ocorrências (alertas R20–R24, CH-41c)."""
import sqlite3

import pytest
from sqlalchemy import create_engine, inspect

from alembic import command

from .test_migracoes import _cfg


def test_upgrade_cria_a_fila_com_os_dominios_e_downgrade_tira(tmp_path):
    db_file = tmp_path / "notificacao.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0069")
    assert 'flc_notificacao_alerta' in set(inspect(create_engine(url)).get_table_names())
    con = sqlite3.connect(db_file)
    con.execute("INSERT INTO flc_indicador_alerta (cod_indicador, nom_indicador, cod_categoria, cod_unidade, "
                "cod_origem_valor, ind_sistema, ind_status, dat_inclusao) "
                "VALUES ('X', 'X', 'CAIXA', 'REAIS', 'I', 'N', 'A', date('now'))")
    con.execute("INSERT INTO flc_regra_alerta (nom_regra, seq_indicador_alerta, cod_operador, cod_forma_comparacao, "
                "val_referencia, cod_periodicidade, num_severidade, cod_repeticao_aviso, ind_avisa_normalizacao, "
                "ind_status, dat_inclusao) VALUES ('R', 1, 'MAIOR', 'V', 1, 'D', 2, '7', 'S', 'A', date('now'))")
    con.execute("INSERT INTO flc_ocorrencia_alerta (seq_regra_alerta, cod_situacao, num_severidade, txt_mensagem, "
                "dat_abertura, dat_ultima_conferencia) VALUES (1, 'A', 2, 'm', datetime('now'), datetime('now'))")
    sql = ("INSERT INTO flc_notificacao_alerta (seq_ocorrencia_alerta, cod_motivo, txt_email, txt_assunto, "
           "cod_situacao, num_tentativas, dat_inclusao) VALUES (1, ?, 'a@x.test', 's', ?, 0, datetime('now'))")
    for motivo, situacao in (('N', 'PENDENTE'), ('C', 'FALHOU'), ('Z', 'NAO_ENVIADA')):
        con.execute(sql, (motivo, situacao))
    for motivo, situacao in (('X', 'PENDENTE'), ('N', 'OUTRA')):
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(sql, (motivo, situacao))
    con.commit()
    con.close()
    command.downgrade(_cfg(url), "0068")
    assert 'flc_notificacao_alerta' not in set(inspect(create_engine(url)).get_table_names())
