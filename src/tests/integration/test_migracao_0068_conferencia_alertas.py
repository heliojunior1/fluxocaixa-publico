"""Migração 0068: conferência e ocorrências do motor de alertas; fim do
cadastro antigo (alertas R11–R19, CH-41b)."""
import sqlite3

import pytest
from sqlalchemy import create_engine, inspect

from alembic import command

from .test_migracoes import _cfg


def test_upgrade_cria_as_tabelas_e_tira_o_legado_downgrade_devolve(tmp_path):
    db_file = tmp_path / "conferencia.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0067")
    command.upgrade(_cfg(url), "0068")
    tabelas = set(inspect(create_engine(url)).get_table_names())
    assert {'flc_execucao_alerta', 'flc_resultado_alerta', 'flc_ocorrencia_alerta'} <= tabelas
    assert not {'flc_alerta', 'flc_alerta_gerado'} & tabelas
    indices = {i['name']: i for i in inspect(create_engine(url)).get_indexes('flc_ocorrencia_alerta')}
    assert indices['ux_flc_ocorrencia_alerta_aberta']['unique']

    con = sqlite3.connect(db_file)
    con.execute("INSERT INTO flc_indicador_alerta (cod_indicador, nom_indicador, cod_categoria, cod_unidade, "
                "cod_origem_valor, ind_sistema, ind_status, dat_inclusao) "
                "VALUES ('X', 'X', 'CAIXA', 'REAIS', 'I', 'N', 'A', date('now'))")
    con.execute("INSERT INTO flc_regra_alerta (nom_regra, seq_indicador_alerta, cod_operador, cod_forma_comparacao, "
                "val_referencia, cod_periodicidade, num_severidade, cod_repeticao_aviso, ind_avisa_normalizacao, "
                "ind_status, dat_inclusao) VALUES ('R', 1, 'MAIOR', 'V', 1, 'D', 2, '7', 'S', 'A', date('now'))")
    sql = ("INSERT INTO flc_ocorrencia_alerta (seq_regra_alerta, cod_situacao, num_severidade, txt_mensagem, "
           "dat_abertura, dat_ultima_conferencia) VALUES (1, ?, 2, 'm', datetime('now'), datetime('now'))")
    con.execute(sql, ('A',))
    con.execute(sql, ('N',))
    con.execute(sql, ('N',))                                     # normalizadas não contam
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(sql, ('R',))                                 # segunda não normalizada da regra
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(sql.replace("?", "'X'").replace(", ?", ""))  # situação fora do domínio
    con.rollback()
    con.close()

    command.downgrade(_cfg(url), "0067")
    tabelas = set(inspect(create_engine(url)).get_table_names())
    assert {'flc_alerta', 'flc_alerta_gerado'} <= tabelas
    assert not {'flc_execucao_alerta', 'flc_resultado_alerta', 'flc_ocorrencia_alerta'} & tabelas
    command.upgrade(_cfg(url), "0068")                           # ida e volta
