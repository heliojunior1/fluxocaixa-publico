"""Funções puras da conferência da regra (automacao-lancamentos R30)."""
from datetime import date

import pytest


def test_mes_padrao_ultimo_anterior_ao_corrente(app):
    from fluxocaixa.services.regra.conferencia import mes_padrao

    hoje = date(2026, 6, 15)
    assert mes_padrao([2, 5, 6, 9], 2026, hoje) == 5          # anterior ao corrente
    assert mes_padrao([6, 9], 2026, hoje) == 6                # só o corrente tem dados
    assert mes_padrao([3, 11], 2025, hoje) == 11              # exercício passado: o último
    assert mes_padrao([3, 11], 2030, hoje) == 11              # todo no futuro (desvio do público)
    assert mes_padrao([], 2026, hoje) is None


def test_ler_mes_valida_formato_e_exercicio(app):
    from fluxocaixa.services.regra.conferencia import MES_MALFORMADO, ler_mes
    from fluxocaixa.services.validacao import RegraNegocioError

    assert ler_mes("2026-07", 2026) == (2026, 7)
    assert ler_mes(None, 2026) is None and ler_mes("  ", 2026) is None
    for ruim in ("2026-13", "07/2026", "2026-7"):
        with pytest.raises(RegraNegocioError) as erro:
            ler_mes(ruim, 2026)
        assert erro.value.mensagem == MES_MALFORMADO
    with pytest.raises(RegraNegocioError, match="exercício 2026"):
        ler_mes("2025-07", 2026)
