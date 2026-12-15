"""Migração 0067: indicadores de execução orçamentária no catálogo (alertas
R10, CH-41a2). Só dados; o downgrade tira só os que nenhuma regra usa."""
import sqlite3

from alembic import command

from .test_migracoes import _cfg

EXECUCAO = {'REC_PREV_REAL', 'EST_REC_ANO', 'REC_VAR_ANO', 'DESP_VAR_ANO', 'DESP_PREV_REAL', 'EST_DESP_ANO',
            'DESP_MEDIA'}


def _codigos(con):
    return {r[0]: r[1:] for r in con.execute(
        "SELECT cod_indicador, cod_categoria, cod_unidade, cod_origem_valor, ind_sistema, ind_status "
        "FROM flc_indicador_alerta")}


def test_upgrade_inclui_os_sete_e_downgrade_preserva_os_usados(tmp_path):
    db_file = tmp_path / "execucao.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0066")
    con = sqlite3.connect(db_file)
    antes = _codigos(con)
    assert not EXECUCAO & set(antes)
    con.close()

    command.upgrade(_cfg(url), "0067")
    con = sqlite3.connect(db_file)
    depois = _codigos(con)
    assert set(depois) == set(antes) | EXECUCAO
    assert depois['EST_DESP_ANO'] == ('DESPESA', 'REAIS', 'C', 'S', 'A')
    assert depois['REC_VAR_ANO'] == ('RECEITA', 'PERCENTUAL', 'C', 'S', 'A')
    seq = con.execute("SELECT seq_indicador_alerta FROM flc_indicador_alerta "
                      "WHERE cod_indicador = 'DESP_MEDIA'").fetchone()[0]
    con.execute(
        "INSERT INTO flc_regra_alerta (nom_regra, seq_indicador_alerta, cod_rubrica_raiz, cod_operador, "
        "cod_forma_comparacao, val_referencia, cod_periodicidade, num_severidade, cod_repeticao_aviso, "
        "ind_avisa_normalizacao, ind_status, dat_inclusao, cod_pessoa_inclusao) "
        "VALUES ('Desvio', ?, 1, 'MAIOR', 'V', 10, 'D', 2, '7', 'S', 'A', date('now'), 1)", (seq,))
    con.commit()
    con.close()

    command.downgrade(_cfg(url), "0066")
    con = sqlite3.connect(db_file)
    assert set(_codigos(con)) == set(antes) | {'DESP_MEDIA'}   # usado por regra: fica
    con.close()
    command.upgrade(_cfg(url), "0067")                          # idempotente: não duplica
    con = sqlite3.connect(db_file)
    assert set(_codigos(con)) == set(antes) | EXECUCAO
    con.close()
