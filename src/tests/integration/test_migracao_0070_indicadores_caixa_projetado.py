"""Migração 0070: indicadores de caixa projetado no catálogo (alertas
R25–R26, CH-42). Só dados; o downgrade tira só os que nenhuma regra usa."""
import sqlite3

from alembic import command

from .test_migracoes import _cfg

CAIXA_PROJETADO = {'CAIXA_MIN_PROJ', 'FOLGA_COLCHAO_PROJ'}


def _codigos(con):
    return {r[0]: r[1:] for r in con.execute(
        "SELECT cod_indicador, cod_categoria, cod_unidade, cod_origem_valor, ind_sistema, ind_status "
        "FROM flc_indicador_alerta")}


def test_upgrade_inclui_os_dois_e_downgrade_preserva_os_usados(tmp_path):
    db_file = tmp_path / "execucao.db"
    url = f"sqlite:///{db_file}"
    command.upgrade(_cfg(url), "0069")
    con = sqlite3.connect(db_file)
    antes = _codigos(con)
    assert not CAIXA_PROJETADO & set(antes)
    con.close()

    command.upgrade(_cfg(url), "0070")
    con = sqlite3.connect(db_file)
    depois = _codigos(con)
    assert set(depois) == set(antes) | CAIXA_PROJETADO
    assert depois['CAIXA_MIN_PROJ'] == ('CAIXA', 'REAIS', 'C', 'S', 'A')
    assert depois['FOLGA_COLCHAO_PROJ'] == ('CAIXA', 'REAIS', 'C', 'S', 'A')
    seq = con.execute("SELECT seq_indicador_alerta FROM flc_indicador_alerta "
                      "WHERE cod_indicador = 'FOLGA_COLCHAO_PROJ'").fetchone()[0]
    con.execute(
        "INSERT INTO flc_regra_alerta (nom_regra, seq_indicador_alerta, cod_operador, "
        "cod_forma_comparacao, val_referencia, cod_periodicidade, num_severidade, cod_repeticao_aviso, "
        "ind_avisa_normalizacao, ind_status, dat_inclusao, cod_pessoa_inclusao) "
        "VALUES ('Folga', ?, 'MAIOR', 'V', 10, 'D', 2, '7', 'S', 'A', date('now'), 1)", (seq,))
    con.commit()
    con.close()

    command.downgrade(_cfg(url), "0069")
    con = sqlite3.connect(db_file)
    assert set(_codigos(con)) == set(antes) | {'FOLGA_COLCHAO_PROJ'}   # usado por regra: fica
    con.close()
    command.upgrade(_cfg(url), "0070")                          # idempotente: não duplica
    con = sqlite3.connect(db_file)
    assert set(_codigos(con)) == set(antes) | CAIXA_PROJETADO
    con.close()
