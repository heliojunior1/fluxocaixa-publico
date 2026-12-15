"""Unitários — validação de parâmetro global e guarda de fundo (previsao R34,
saldo-por-fundo R24). Change: reativar-fundo-e-validar-parametro-global, alinhar-parametro-global-e-fundo-a-referencia."""
import pytest


@pytest.mark.parametrize("nome, trecho", [
    ("", "O nome do parâmetro é obrigatório."),
    ("1ipca", "deve começar com letra ou sublinhado"),
    ("ipca-x", "deve começar com letra ou sublinhado"),
    ("ipção", "deve começar com letra ou sublinhado"),     # sem acento (ASCII)
    ("a" * 51, "O nome do parâmetro deve ter no máximo 50 caracteres."),
    ("Base", "O nome base é reservado para a base do cenário."),
])
def test_nome_invalido(app, nome, trecho):
    from fluxocaixa.services.parametro_global_service import criar
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match=trecho):
        criar(nome, None, "P")


def test_descricao_longa_e_recusada(app):
    from fluxocaixa.services.parametro_global_service import criar
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError,
                       match="A descrição do parâmetro deve ter no máximo 255 caracteres."):
        criar("descricao_bdd12", "x" * 256, "P")


def test_nome_de_inativo_nao_recria_e_atalhos_sao_idempotentes(app):
    from fluxocaixa.models.base import db
    from fluxocaixa.models.formula import VariavelMacro
    from fluxocaixa.services import parametro_global_service as servico
    from fluxocaixa.services.validacao import RegraNegocioError

    def limpar():
        db.session.rollback()
        VariavelMacro.query.filter(VariavelMacro.nom_parametro == "dup_bdd12").delete()
        db.session.commit()
        db.session.expunge_all()

    limpar()
    try:
        antigo = servico.criar("dup_bdd12", None, "P")
        servico.inativar(antigo.seq_parametro_global)
        assert servico.inativar(antigo.seq_parametro_global).ind_status == 'I'
        with pytest.raises(RegraNegocioError, match="Já existe um parâmetro global com o nome dup_bdd12."):
            servico.criar("dup_bdd12", None, "V")
        assert servico.reativar(antigo.seq_parametro_global).ind_status == 'A'
        assert servico.reativar(antigo.seq_parametro_global).ind_status == 'A'
    finally:
        limpar()


def test_classificar_fundo_inativo_e_recusado(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.models.base import db
    from fluxocaixa.services.fundo_service import (
        classificar_fundo, inativar_fundo, upsert_fundo_pendente,
    )
    from fluxocaixa.services.validacao import RegraNegocioError

    definir_usuario_corrente(1)
    FundoInvestimento.query.filter_by(cod_fundo="9923").delete()
    db.session.commit()
    try:
        fundo = upsert_fundo_pendente("9923", "Fundo U23")
        inativar_fundo(fundo.seq_fundo)
        with pytest.raises(RegraNegocioError, match="reative para alterar"):
            classificar_fundo(fundo.seq_fundo, None)
    finally:
        db.session.rollback()
        FundoInvestimento.query.filter_by(cod_fundo="9923").delete()
        db.session.commit()


@pytest.mark.parametrize("nome", ["max", "log", "and", "_x", "IPCA", "pib_real"])
def test_nomes_que_a_regra_antiga_recusava_sao_aceitos(app, nome):
    from fluxocaixa.services.parametro_global_service import _nome

    assert _nome(nome) == nome


def test_ordem_das_recusas_e_brancos_como_o_java(app):
    from fluxocaixa.services.parametro_global_service import _nome
    from fluxocaixa.services.validacao import RegraNegocioError

    # 51 caracteres E formato inválido: o tamanho vem primeiro (referência)
    with pytest.raises(RegraNegocioError, match="no máximo 50 caracteres"):
        _nome("1" + "a" * 50)
    assert _nome("  ipca\t") == "ipca"
    with pytest.raises(RegraNegocioError, match="deve começar com letra ou sublinhado"):
        _nome(" ipca")                      # NBSP não é aparado


def test_tipo_e_situacao_normalizados(app):
    from fluxocaixa.services.parametro_global_service import _situacao, _tipo
    from fluxocaixa.services.validacao import RegraNegocioError

    assert _tipo("p") == "P" and _tipo(" v ") == "V" and _tipo("") == "P"
    assert _situacao(" a ") == "A" and _situacao("Inativo") == "I" and _situacao("") is None
    with pytest.raises(RegraNegocioError, match="Situação inválida: informe Ativo ou Inativo."):
        _situacao("X")


def test_unicidade_exata_e_edicao_inativa(app):
    from fluxocaixa.models.base import db
    from fluxocaixa.models.formula import VariavelMacro
    from fluxocaixa.services import parametro_global_service as servico

    def limpar():
        db.session.rollback()
        VariavelMacro.query.filter(VariavelMacro.nom_parametro.in_(["CASO_bdd12", "caso_bdd12"])).delete(
            synchronize_session=False)
        db.session.commit()
        db.session.expunge_all()

    limpar()
    try:
        servico.criar("CASO_bdd12", None, "P")
        menor = servico.criar("caso_bdd12", None, "P")     # convivem (busca exata)
        assert servico.alterar(menor.seq_parametro_global, None, "P", ind_status="I").ind_status == 'I'
        assert [p.nom_parametro for p in servico.listar("inativo")
                if p.nom_parametro.endswith("_bdd12")] == ["caso_bdd12"]
    finally:
        limpar()


def test_aprovar_fundo_inativo_recusa_antes_de_olhar_a_pendencia(app):
    """Referência: aprovar recusa o inativo antes de olhar a pendência (o
    fundo aqui já não está pendente)."""
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.models.base import db
    from fluxocaixa.services.fundo_service import (
        aprovar_fundo, inativar_fundo, upsert_fundo_pendente,
    )
    from fluxocaixa.services.validacao import RegraNegocioError

    definir_usuario_corrente(1)
    FundoInvestimento.query.filter_by(cod_fundo="9924").delete()
    db.session.commit()
    try:
        fundo = upsert_fundo_pendente("9924", "Fundo U24")
        aprovar_fundo(fundo.seq_fundo)                       # não pendente
        inativar_fundo(fundo.seq_fundo)
        with pytest.raises(RegraNegocioError, match="Fundo inativo: reative para aprovar."):
            aprovar_fundo(fundo.seq_fundo)
    finally:
        db.session.rollback()
        FundoInvestimento.query.filter_by(cod_fundo="9924").delete()
        db.session.commit()
