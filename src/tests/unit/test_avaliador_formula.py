"""Unitários — avaliador de fórmula (previsao R35), porte da referência.

Change: alinhar-avaliador-e-cadastro-de-formula-a-referencia. O primeiro teste
pede `app` (import tardio de `fluxocaixa`).
"""
from decimal import Decimal

import pytest


def _avaliar(expressao, **valores):
    from fluxocaixa.services.avaliador_formula import avaliar_em_centavos

    return avaliar_em_centavos(expressao, valores)


@pytest.mark.parametrize("expressao, esperado", [
    ("1 + 2 * 3", "7.00"),
    ("(1 + 2) * 3", "9.00"),
    ("-2 ^ 2", "-4.00"),
    ("2 ^ 3 ^ 2", "512.00"),        # associativa à direita
    ("(2 ^ 3) ^ 2", "64.00"),
    ("2 ^ -1", "0.50"),
    ("2 ^ --1", "2.00"),            # unário encadeado no expoente
    ("0 ^ 0", "1.00"),
    ("4 ^ 0.5", "2.00"),            # fracionário pelo float
    ("1 / 3", "0.33"),
    ("2 / 3", "0.67"),
    ("0.125 * 1", "0.13"),          # centavos meio-para-cima na SAÍDA
    ("-0.125 * 1", "-0.13"),
    (".5 * 2", "1.00"),
])
def test_precedencia_potencia_e_centavos(app, expressao, esperado):
    assert _avaliar(expressao) == Decimal(esperado)


def test_avaliar_nao_arredonda_e_em_centavos_sim(app):
    from fluxocaixa.services.avaliador_formula import avaliar, em_centavos

    bruto = avaliar("1 / 3", {})
    assert bruto != Decimal("0.33") and str(bruto).startswith("0.3333333333")
    assert em_centavos(bruto) == Decimal("0.33")


def test_decimal_sem_erro_binario(app):
    assert _avaliar("base * 3", base=0.1) == Decimal("0.30")


@pytest.mark.parametrize("expressao, trecho", [
    ("", "A expressão da fórmula é obrigatória."),
    ("1 +", "a expressão terminou antes do esperado"),
    ("(1 + 2", "posição 1: parêntese aberto sem fechamento"),
    ("1 + 2)", "posição 6: parêntese fechado sem abertura"),
    ("1..2", "número inválido '1.'"),
    ("5.", "número inválido '5.'"),
    ("abs(1)", "chamada de função ou acesso a membro não é permitido: 'abs(1)'"),
    ("base ** 2", "posição 7: símbolo '*' não permitido"),
    ("1,5", "posição 2: símbolo ',' não permitido (use ponto como separador decimal)"),
    ("2x", "posição 2: símbolo 'x' não permitido"),
])
def test_erros_de_sintaxe_com_a_mensagem_da_referencia(app, expressao, trecho):
    from fluxocaixa.services.avaliador_formula import ErroFormula, analisar

    with pytest.raises(ErroFormula) as erro:
        analisar(expressao)
    assert trecho in str(erro.value)
    if expressao:
        assert str(erro.value).startswith("Expressão inválida na posição") or "obrigatória" in str(erro.value)


def test_variavel_sem_valor(app):
    from fluxocaixa.services.avaliador_formula import ErroFormula

    with pytest.raises(ErroFormula, match="Sem base para a variável base."):
        _avaliar("base * ipca")
    with pytest.raises(ErroFormula, match="parâmetro ipca sem valor no cenário"):
        _avaliar("base * ipca", base=1)


def test_identificador_unicode_e_variavel(app):
    from fluxocaixa.services.avaliador_formula import analisar, variaveis

    assert variaveis(analisar("base * ação + base")) == ["base", "ação"]


@pytest.mark.parametrize("expressao, valores, trecho", [
    ("1 / (base - 1)", {"base": 1}, "divisão por zero ao avaliar a fórmula"),
    ("0 ^ -1", {}, "divisão por zero ao avaliar a fórmula"),
    ("(0 - 8) ^ 0.5", {}, "potência sem resultado real ao avaliar a fórmula"),
    ("10 ^ 1000", {}, "potência sem resultado real ao avaliar a fórmula"),  # > 999: float estoura
    ("base * 2", {"base": float("nan")}, "Valor inválido"),
])
def test_erros_de_avaliacao(app, expressao, valores, trecho):
    from fluxocaixa.services.avaliador_formula import ErroFormula

    with pytest.raises(ErroFormula, match=trecho.replace("(", r"\(").replace(")", r"\)")):
        _avaliar(expressao, **valores)


def test_divisao_por_zero_tem_erro_proprio(app):
    from fluxocaixa.services.avaliador_formula import DivisaoPorZeroError

    with pytest.raises(DivisaoPorZeroError):
        _avaliar("1 / 0")


def test_expoente_inteiro_ate_999_e_exato(app):
    assert _avaliar("1.001 ^ 999") == Decimal("2.71")


def test_resultado_fora_do_limite_e_erro_de_negocio(app):
    from fluxocaixa.services.avaliador_formula import ErroFormula

    with pytest.raises(ErroFormula, match="valor fora do limite numérico ao avaliar a fórmula"):
        _avaliar("((9 ^ 999) ^ 999) ^ 999")


def test_limites_na_fronteira(app):
    from fluxocaixa.services.avaliador_formula import (
        LIMITE_PROFUNDIDADE, LIMITE_TAMANHO, ErroFormula, analisar,
    )

    assert (LIMITE_TAMANHO, LIMITE_PROFUNDIDADE) == (4000, 50)
    analisar("1" + " " * (LIMITE_TAMANHO - 1))
    with pytest.raises(ErroFormula, match="no máximo 4000 caracteres."):
        analisar("1" + " " * LIMITE_TAMANHO)
    analisar("(" * 50 + "1" + ")" * 50)
    with pytest.raises(ErroFormula, match=r"aninhamento demais \(máximo 50 níveis\)"):
        analisar("(" * 51 + "1" + ")" * 51)


def test_soma_longa_nao_estoura_a_recursao(app):
    """Revisão: 2000 termos (3999 caracteres) davam RecursionError → 500."""
    from fluxocaixa.services.avaliador_formula import analisar, variaveis

    expressao = "+".join(["base"] * 700)
    assert variaveis(analisar(expressao)) == ["base"]
    assert _avaliar("+".join(["1"] * 2000)) == Decimal("2000.00")
    assert _avaliar("*".join(["1"] * 1998) + "/1") == Decimal("1.00")


def test_profundidade_conta_unario_e_potencia(app):
    from fluxocaixa.services.avaliador_formula import ErroFormula, analisar

    analisar("-" * 50 + "1")
    with pytest.raises(ErroFormula, match=r"posição 51: a expressão tem aninhamento demais"):
        analisar("-" * 51 + "1")
    analisar("^".join(["1"] * 51))          # 50 potências encadeadas
    with pytest.raises(ErroFormula, match="aninhamento demais"):
        analisar("^".join(["1"] * 52))


def test_numero_seguido_de_letra_e_branco_nao_ascii(app):
    from fluxocaixa.services.avaliador_formula import ErroFormula, analisar

    with pytest.raises(ErroFormula, match="posição 3: símbolo 'x' não permitido"):
        analisar("(2x)")
    with pytest.raises(ErroFormula, match="símbolo ' ' não permitido"):
        analisar("base * 2")       # NBSP não é branco


def test_zero_negativo_sai_como_zero(app):
    assert str(_avaliar("base * -1", base=0)) == "0.00"
    assert str(_avaliar("0 - 0.001")) == "0.00"


def test_motor_devolve_centavos(app):
    from fluxocaixa.services.formula_engine import avaliar_formula

    assert avaliar_formula("1 / 3", {}) == 0.33
    assert avaliar_formula("0.125 * 1", {}) == 0.13
