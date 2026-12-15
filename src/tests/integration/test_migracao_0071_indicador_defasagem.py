"""Migração 0071: indicador DEFASAGEM no catálogo (alertas R27, CH-43).
Só dados; o downgrade tira o código se nenhuma regra o usa."""
import sqlite3

from alembic import command

from .test_migracoes import _cfg

CAIXA_PROJETADO = {'DEFASAGEM'}


def _codigos(con):
    return {r[0]: r[1:] for r in con.execute(
        "SELECT cod_indicador, cod_categoria, cod_unidade, cod_origem_valor, ind_sistema, ind_status "
        "FROM flc_indicador_alerta")}


def test_upgrade_inclui_o_indicador_e_downgrade_preserva_os_usados(tmp_path):
    db_file = tmp_path / "execucao.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0070")
    con = sqlite3.connect(db_file)
    antes = _codigos(con)
    assert not CAIXA_PROJETADO & set(antes)
    con.close()

    command.upgrade(_cfg(url), "0071")
    con = sqlite3.connect(db_file)
    depois = _codigos(con)
    assert set(depois) == set(antes) | CAIXA_PROJETADO
    assert depois['DEFASAGEM'] == ('OPERACIONAL', 'DIAS', 'C', 'S', 'A')
    seq = con.execute("SELECT seq_indicador_alerta FROM flc_indicador_alerta "
                      "WHERE cod_indicador = 'DEFASAGEM'").fetchone()[0]
    con.execute(
        "INSERT INTO flc_regra_alerta (nom_regra, seq_indicador_alerta, cod_operador, "
        "cod_forma_comparacao, val_referencia, cod_periodicidade, num_severidade, cod_repeticao_aviso, "
        "ind_avisa_normalizacao, ind_status, dat_inclusao, cod_pessoa_inclusao) "
        "VALUES ('Folga', ?, 'MAIOR', 'V', 10, 'D', 2, '7', 'S', 'A', date('now'), 1)", (seq,))
    con.commit()
    con.close()

    command.downgrade(_cfg(url), "0070")
    con = sqlite3.connect(db_file)
    assert set(_codigos(con)) == set(antes) | {'DEFASAGEM'}   # usado por regra: fica
    con.close()
    command.upgrade(_cfg(url), "0071")                          # idempotente: não duplica
    con = sqlite3.connect(db_file)
    assert set(_codigos(con)) == set(antes) | CAIXA_PROJETADO
    con.close()
