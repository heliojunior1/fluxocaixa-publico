"""Montador puro do bloco de liquidez do DFC (relatorios R28)."""
from datetime import date
from decimal import Decimal as D

from fluxocaixa.services.relatorio.dfc_liquidez import (
    AVISO_SEM_COLCHAO,
    AVISO_SEM_POSICAO,
    BASE_CORRENTE,
    Base,
    base_ancora,
    base_zero,
    montar_liquidez,
)

ONTEM = date(2034, 3, 19)


def _montar(finais, projetadas, colchao=None, base=Base(BASE_CORRENTE), **kw):
    return montar_liquidez(ano=2034, finais=[None if f is None else D(f) for f in finais],
                           colunas_projetadas=projetadas, base=base,
                           posicao_real_valor=kw.get("pos", D("100")), posicao_real_data=ONTEM,
                           posicao_real_tipo="POSICAO_PROPRIA",
                           colchao=None if colchao is None else D(colchao),
                           colchao_data=date(2034, 1, 10) if colchao is not None else None)


SERIE = ["300", "900", "800", "700", "600", "650", "640", "630", "620", "610", "520", "430"]


def test_menor_saldo_so_nas_colunas_projetadas():
    bloco, _ = _montar(SERIE, list(range(2, 12)), colchao="500")
    # janeiro (300) é fechado e não entra
    assert (bloco["menor_saldo_projetado"], bloco["coluna_menor_saldo"], bloco["mes_menor_saldo"]) == \
        (D("430"), 11, "DEZ/2034")
    assert bloco["saldo_final_ano"] == D("430")


def test_folga_e_colunas_abaixo_do_colchao():
    bloco, avisos = _montar(SERIE, list(range(2, 12)), colchao="500")
    assert bloco["folga_sobre_colchao"] == D("-70")
    assert bloco["colunas_abaixo_colchao"] == [11]
    assert avisos == [
        "Saldo projetado abaixo do colchão mínimo de liquidez (R$ 500,00) em DEZ/2034: menor saldo de "
        "R$ 430,00 em DEZ/2034, déficit de R$ 70,00. " + BASE_CORRENTE
        + " Revise o cenário ou a programação de desembolsos."]


def test_coluna_negativa_gera_aviso_e_tambem_fica_abaixo_do_colchao():
    serie = SERIE[:10] + ["-1234.56", "-10"]
    bloco, avisos = _montar(serie, list(range(2, 12)), colchao="0")
    assert bloco["colunas_negativas"] == [10, 11]
    assert bloco["colunas_abaixo_colchao"] == [10, 11]
    assert avisos[0] == ("Saldo projetado negativo em NOV/2034, DEZ/2034 (menor saldo: R$ -1.234,56 em "
                         "NOV/2034). " + BASE_CORRENTE + " Revise a programação financeira.")
    assert avisos[1].startswith("Saldo projetado abaixo do colchão mínimo de liquidez (R$ 0,00)")
    assert "déficit de R$ 1.234,56" in avisos[1]
    assert "(R$ 0,00) em NOV/2034, DEZ/2034: menor saldo" in avisos[1]
    assert bloco["saldo_final_ano"] == D("-10")


def test_sem_colchao():
    bloco, avisos = _montar(SERIE, list(range(2, 12)))
    assert (bloco["colchao_minimo"], bloco["folga_sobre_colchao"], bloco["colunas_abaixo_colchao"],
            bloco["colchao_data_referencia"]) == (None, None, [], None)
    assert avisos == [AVISO_SEM_COLCHAO]


def test_zero_nao_e_negativo_e_igual_ao_colchao_nao_esta_abaixo():
    serie = ["0"] * 6 + ["500"] * 6
    bloco, avisos = _montar(serie, list(range(12)), colchao="500")
    assert bloco["colunas_negativas"] == []
    assert bloco["colunas_abaixo_colchao"] == list(range(6))
    bloco, _ = _montar(["500"] * 12, list(range(12)), colchao="500")
    assert bloco["colunas_abaixo_colchao"] == [] and bloco["folga_sobre_colchao"] == D("0")


def test_empate_vence_o_mes_mais_cedo():
    serie = ["900", "400", "900", "400"] + ["900"] * 8
    bloco, _ = _montar(serie, list(range(12)), colchao="0")
    assert bloco["coluna_menor_saldo"] == 1


def test_base_incompleta_e_sem_posicao():
    _, avisos = _montar(SERIE, list(range(2, 12)), colchao="0",
                        base=Base(base_zero(date(2034, 2, 28)), incompleta_em=date(2034, 2, 28),
                                  sem_posicao=True))
    assert avisos == [
        "Revisão de saldo: a posição bancária usada como base da projeção (28/02/2034) tem conta sem "
        "extrato. Confira o saldo inicial antes de tomar decisão.",
        AVISO_SEM_POSICAO]


def test_coluna_projetada_sem_saldo_fica_fora():
    serie = ["300", "200", None] + ["600"] * 9
    bloco, _ = _montar(serie, list(range(2, 12)), colchao="1000")
    assert bloco["coluna_menor_saldo"] == 3
    assert bloco["colunas_abaixo_colchao"] == list(range(3, 12))


def test_nenhuma_coluna_projetada_com_saldo():
    bloco, avisos = _montar([None] * 12, [11], colchao="10")
    assert (bloco["menor_saldo_projetado"], bloco["coluna_menor_saldo"], bloco["folga_sobre_colchao"],
            bloco["saldo_final_ano"]) == (None, None, None, None)
    assert avisos == []


def test_frases_de_base():
    assert base_ancora(date(2033, 12, 18)) == "A projeção parte da posição bancária de 18/12/2033."
    assert base_zero(date(2033, 12, 18)) == ("A projeção parte de zero: nenhuma conta do filtro de saldo "
                                             "tem posição bancária até 18/12/2033.")
