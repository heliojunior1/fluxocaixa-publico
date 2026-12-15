"""Migração 0066: motor de alertas — catálogo e conversão dos alertas antigos
(alertas R1–R9, CH-41a). Só `meta_lrf` e `saldo` (com grupo padrão do DFC)
viram regras; o resto é aposentado; nome repetido entre as ativas ganha
sufixo; a próxima conferência segue o calendário."""
import sqlite3

from sqlalchemy import create_engine, inspect

from alembic import command

from .test_migracoes import _cfg


def _preparar_0065(tmp_path):
    db_file = tmp_path / "motor_alertas.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0065")
    con = sqlite3.connect(db_file)
    con.execute("INSERT INTO flc_grupo_conta (seq_grupo_conta, txt_sigla, dsc_grupo_conta, ind_padrao_dfc, "
                "ind_status, dat_inclusao) VALUES (77, 'CU', 'Caixa', 'S', 'A', date('now'))")
    con.executemany(
        "INSERT INTO flc_alerta (seq_alerta, nom_alerta, metric, logic, valor, period, ind_status, "
        "dat_inclusao, cod_pessoa_inclusao) VALUES (?, ?, ?, ?, ?, ?, ?, date('now'), 1)",
        [
            (1, 'Pessoal alto', 'meta_lrf', 'maior', 46.55, 'mes', 'A'),
            (2, 'Saldo baixo', 'saldo', 'menor', 1000, 'dia', 'A'),
            (3, 'saldo BAIXO', 'saldo', 'menor', 500, 'ano', 'A'),
            (4, 'Comparativo', 'comparativo', 'maior', 15, None, 'A'),
            (5, 'Sem operador', 'saldo', 'xyz', 10, 'dia', 'A'),
            (6, 'Antigo inativo', 'meta_lrf', 'maior', 50, 'mes', 'I'),
            (7, 'Saldo baixo ', 'saldo', 'menor', 1, 'dia', 'A'),
            (8, '   ', 'saldo', 'menor', 2, 'dia', 'A'),
        ],
    )
    con.commit()
    con.close()
    return db_file, url


def test_converte_so_o_que_tem_equivalente(tmp_path):
    db_file, url = _preparar_0065(tmp_path)
    command.upgrade(_cfg(url), "0066")
    con = sqlite3.connect(db_file)
    regras = {r[0]: r[1:] for r in con.execute(
        "SELECT nom_regra, cod_operador, val_referencia, cod_periodicidade, num_dia_periodicidade, "
        "seq_grupo_conta, ind_status, cod_repeticao_aviso, ind_avisa_normalizacao FROM flc_regra_alerta")}
    assert set(regras) == {'Pessoal alto', 'Saldo baixo', 'saldo BAIXO (2)', 'Antigo inativo',
                           'Saldo baixo (3)', 'Alerta 8'}   # nome sem espaço nas pontas
    assert regras['Pessoal alto'][:5] == ('MAIOR', 46.55, 'M', 1, None)
    assert regras['Saldo baixo'][4] == 77 and regras['saldo BAIXO (2)'][2] == 'Q'
    assert regras['Antigo inativo'][5] == 'I'
    assert regras['Saldo baixo'][6:] == ('7', 'S')
    proximas = {r[0]: r[1] for r in con.execute(
        "SELECT cod_periodicidade, dat_proxima_conferencia FROM flc_regra_alerta")}
    assert proximas['M'].endswith('-01') and proximas['Q'][5:] in ('01-01', '05-01', '09-01')
    codigos = {r[0] for r in con.execute("SELECT cod_indicador FROM flc_indicador_alerta")}
    assert {'SALDO_CONTA', 'PESSOAL_RCL', 'IPCA_12M', 'FUNDO_PEND'} <= codigos
    con.close()


def test_downgrade_remove_o_motor_e_preserva_os_antigos(tmp_path):
    db_file, url = _preparar_0065(tmp_path)
    command.upgrade(_cfg(url), "0066")
    command.downgrade(_cfg(url), "0065")
    tabelas = set(inspect(create_engine(url)).get_table_names())
    assert 'flc_regra_alerta' not in tabelas and 'flc_indicador_alerta' not in tabelas
    con = sqlite3.connect(db_file)
    assert con.execute("SELECT COUNT(*) FROM flc_alerta").fetchone()[0] == 8
    con.close()
