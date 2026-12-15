"""Exercício e sistema de origem fixos na alteração do mapeamento.

Spec automacao-lancamentos R22 (change
corrigir-permissao-e-exercicio-na-edicao-de-mapeamento). Ilha 2153, sistemas
SIS53U/SIS53V, folha 1.953.1. Usa a fixture `app` (ordem de import do banco).
"""
import pytest

ANO = 2153


def _preparar():
    from fluxocaixa.models import RegraClassificacao, Classificacao, Qualificador, SistemaExterno
    from fluxocaixa.models.base import db
    from fluxocaixa.services.mapeamento_service import criar_mapeamento
    from tests.features.conftest_extracao import garantir_sistema_origem
    from tests.features.steps.conftest_regra import garantir_termos_padrao

    sessao = db.session
    sessao.rollback()
    for sigla in ("SIS53U", "SIS53V"):
        garantir_sistema_origem(sigla)
    sistemas = {s.txt_sigla: s.seq_sistema_origem for s in SistemaExterno.query.filter(
        SistemaExterno.txt_sigla.in_(("SIS53U", "SIS53V"))).all()}
    for m in Classificacao.query.filter(Classificacao.seq_sistema_origem.in_(sistemas.values())).all():
        RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        sessao.delete(m)
    sessao.commit()
    folha = Qualificador.query.filter_by(num_qualificador="1.953.1", num_ano_exercicio=ANO,
                                         ind_status="A").first()
    if folha is None:
        pai = Qualificador(num_qualificador="1.953", dsc_qualificador="BDD53 pai",
                           num_ano_exercicio=ANO, ind_status="A")
        sessao.add(pai)
        sessao.flush()
        folha = Qualificador(num_qualificador="1.953.1", dsc_qualificador="BDD53 folha",
                             num_ano_exercicio=ANO, ind_status="A",
                             cod_qualificador_pai=pai.seq_qualificador)
        sessao.add(folha)
        sessao.commit()
    garantir_termos_padrao()
    itens = [{"seq_qualificador": folha.seq_qualificador,
              "txt_regra": "Unidade Gestora = '999053'"}]
    m = criar_mapeamento(num_ano_exercicio=ANO, seq_sistema_origem=sistemas["SIS53U"],
                         dsc_mapeamento="BDD53", itens=itens)
    return m, sistemas, [dict(i, seq_item_mapeamento=m.itens[0].seq_item_mapeamento)
                         for i in itens]


def test_alteracao_com_mesmo_exercicio_e_sistema_continua_valida(app):
    from fluxocaixa.services.mapeamento_service import alterar_mapeamento

    m, sistemas, itens = _preparar()
    alterado = alterar_mapeamento(m.seq_mapeamento, ANO, sistemas["SIS53U"], "BDD53 revisto", itens)
    assert alterado.dsc_mapeamento == "BDD53 revisto"


def test_trocar_exercicio_e_recusado_citando_o_campo(app):
    from fluxocaixa.services.mapeamento_service import alterar_mapeamento
    from fluxocaixa.services.validacao import RegraNegocioError

    m, sistemas, itens = _preparar()
    with pytest.raises(RegraNegocioError) as erro:
        alterar_mapeamento(m.seq_mapeamento, ANO + 1, sistemas["SIS53U"], "BDD53", itens)
    assert "exercício" in erro.value.mensagem


def test_trocar_sistema_de_origem_e_recusado_citando_o_campo(app):
    from fluxocaixa.services.mapeamento_service import alterar_mapeamento
    from fluxocaixa.services.validacao import RegraNegocioError

    m, sistemas, itens = _preparar()
    with pytest.raises(RegraNegocioError) as erro:
        alterar_mapeamento(m.seq_mapeamento, ANO, sistemas["SIS53V"], "BDD53", itens)
    assert "sistema de origem" in erro.value.mensagem
