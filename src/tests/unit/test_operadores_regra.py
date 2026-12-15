"""Lexer dos operadores novos (change ampliar-operadores-da-regra)."""
import unicodedata


def test_acento_decomposto_nfd_e_reconhecido(app):
    from fluxocaixa.services.regra import validar_regra

    from tests.features.steps.conftest_regra import garantir_termos_padrao

    garantir_termos_padrao()
    for regra in ("Natureza contém '120'", "não Natureza é nulo", "Natureza começa com '1'"):
        ok, erro = validar_regra(unicodedata.normalize('NFD', regra))
        assert ok, (regra, erro)
