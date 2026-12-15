"""Funções puras da sobreposição antes de salvar (automacao-lancamentos R34/R35)."""
from datetime import date
from types import SimpleNamespace


def test_inicio_da_amostra_tres_meses_sem_recuar_antes_de_janeiro(app):
    from fluxocaixa.services.regra.sobreposicao import inicio_da_amostra

    assert inicio_da_amostra(date(2026, 10, 9), 2026) == date(2026, 8, 1)
    assert inicio_da_amostra(date(2026, 2, 15), 2026) == date(2026, 1, 1)
    assert inicio_da_amostra(date(2026, 1, 31), 2026) == date(2026, 1, 1)
    assert inicio_da_amostra(date(2026, 3, 1), 2026) == date(2026, 1, 1)


def test_itens_alterados_casa_pelo_identificador_e_depois_pelo_qualificador(app):
    from fluxocaixa.services.regra.sobreposicao import itens_alterados

    gravados = [SimpleNamespace(seq_item_mapeamento=1, seq_qualificador=10,
                                txt_regra="Natureza = '1'", ind_inversao_sinal='0'),
                SimpleNamespace(seq_item_mapeamento=2, seq_qualificador=20,
                                txt_regra="Natureza = '2'", ind_inversao_sinal='0')]
    itens = [
        {"seq_item_mapeamento": 1, "seq_qualificador": 10, "txt_regra": "Natureza = '1'"},  # igual
        {"seq_item_mapeamento": 2, "seq_qualificador": 20, "txt_regra": "Natureza = '2'",
         "ind_inversao_sinal": "1"},                                                       # inversão
        {"seq_qualificador": 10, "txt_regra": "Natureza = '1'"},                          # casa por qualificador
        {"seq_qualificador": 30, "txt_regra": "Natureza = '3'"},                          # novo
    ]
    assert itens_alterados(itens, gravados) == [1, 3]
    assert itens_alterados(itens, []) == [0, 1, 2, 3]
