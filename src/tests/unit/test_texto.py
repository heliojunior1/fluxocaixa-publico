"""Limpeza de texto livre da origem (relatorios R30)."""
from fluxocaixa.utils.texto import limpar_controle


def test_controle_vira_espaco_e_apara():
    assert limpar_controle("\tNE\n0042\x00\x7f ") == "NE 0042"


def test_formatacao_invisivel_tambem_vira_espaco():
    # U+202E inverte a direção do texto na tela; U+200B é espaço de largura zero
    assert limpar_controle("abc‮def​ghi") == "abc def ghi"


def test_vazio_ou_so_controle_vira_none():
    assert limpar_controle(None) is None
    assert limpar_controle("") is None
    assert limpar_controle("\x00\n\t") is None


def test_texto_normal_e_numero_passam():
    assert limpar_controle("São Paulo — <b>") == "São Paulo — <b>"
    assert limpar_controle(42) == "42"
