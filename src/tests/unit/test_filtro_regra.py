"""Unitários — funções puras dos filtros de regra (automacao-lancamentos R24).
Change: criar-filtros-reutilizaveis-de-regra. O primeiro teste pede `app`."""
import pytest


def _f():
    from fluxocaixa.services.regra import filtros

    return filtros


def test_citacoes_ignoram_aspas_e_recusam_malformada(app):
    from fluxocaixa.services.validacao import RegraNegocioError

    f = _f()
    assert f.citacoes("<F>1</F> e Natureza = '<F>2</F>' ou <F>012</F>") == [1, 12]
    assert f.citacoes("<F>" + "9" * 19 + "</F>") == ["9" * 19]      # 19 dígitos: inexistente (texto)
    for ruim in ("<F>abc</F>", "<f>1</f>", "<F>1", "1</F>"):
        with pytest.raises(RegraNegocioError, match="marcação de filtro malformada"):
            f.citacoes(ruim)


def test_medir_conta_referencias_internas_e_tamanho_expandido(app):
    from fluxocaixa.services.validacao import RegraNegocioError

    f = _f()
    catalogo = {1: "Natureza = '1'", 2: " ou ".join(["<F>1</F>"] * 100)}
    f.medir("<F>2</F>", catalogo)                       # 1 + 100 = 101 referências: ok
    with pytest.raises(RegraNegocioError, match="passa de 200 referências"):
        f.medir("<F>2</F> ou <F>2</F>", catalogo)       # 2 + 200 = 202
    grande = {1: "Natureza = '" + "x" * 1990 + "'"}
    with pytest.raises(RegraNegocioError, match="passa de 20000 caracteres"):
        f.medir(" ou ".join(["<F>1</F>"] * 11), grande)


def test_alcancados_e_ciclo_nao_trava(app):
    f = _f()
    catalogo = {1: "<F>2</F>", 2: "<F>1</F> e <F>3</F>", 3: "Natureza = '1'"}
    assert f.alcancados("<F>1</F>", catalogo) == {1, 2, 3}
    assert f.alcancados("<F>9</F>", catalogo) == set()


def test_marcacao_dentro_de_aspas_e_literal(app):
    from fluxocaixa.services.regra.ast import Comparacao
    from fluxocaixa.services.regra.parser import parsear

    from tests.features.steps.conftest_regra import garantir_termos_padrao

    garantir_termos_padrao()
    arvore = parsear("Natureza = '<F>1</F>'", {})
    assert isinstance(arvore, Comparacao) and arvore.valor == "<F>1</F>"


def test_regra_com_filtro_abre_no_modo_avancado(app):
    """Revisão de risco: o construtor montaria linhas a partir da árvore
    expandida e, ao salvar, a regra perderia a marcação do filtro."""
    from fluxocaixa.services.regra.builder import regra_para_builder

    from tests.features.steps.conftest_regra import garantir_termos_padrao

    garantir_termos_padrao()
    assert regra_para_builder("Natureza = '1' e <F>1</F>")["modo"] == "avancado"
    assert regra_para_builder("Natureza = '1' e Natureza = '2'")["modo"] == "builder"
