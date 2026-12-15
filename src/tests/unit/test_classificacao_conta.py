"""Unitários — tipo e grupo de conta (cadastros-nucleo R35).

Change: classificar-contas-por-tipo-e-grupo. Banco fictício 989, siglas U69_*.
Import tardio de `fluxocaixa` (isolamento de banco da suíte).
"""
import pytest


@pytest.fixture()
def limpo(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import (
        DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, TipoDomicilioBancario,
    )
    from fluxocaixa.models.base import db

    def limpar():
        db.session.rollback()
        grupos = [g.seq_grupo_conta for g in
                  AgrupamentoConta.query.filter(AgrupamentoConta.txt_sigla.like("U69%")).all()]
        contas = [c.seq_conta for c in DomicilioBancario.query.filter_by(cod_banco="989").all()]
        AgrupamentoContaItem.query.filter(
            AgrupamentoContaItem.seq_grupo_conta.in_(grupos)
            | AgrupamentoContaItem.seq_conta.in_(contas)).delete(synchronize_session=False)
        AgrupamentoConta.query.filter(AgrupamentoConta.txt_sigla.like("U69%")).delete(
            synchronize_session=False)
        DomicilioBancario.query.filter_by(cod_banco="989").delete()
        TipoDomicilioBancario.query.filter(TipoDomicilioBancario.txt_sigla.like("U69%")).delete(
            synchronize_session=False)
        db.session.commit()
        db.session.expunge_all()

    definir_usuario_corrente(1)
    limpar()
    yield
    limpar()


@pytest.mark.parametrize("sigla", ["", "com espaço", "AÇÃO", "X" * 31, "a-b"])
def test_sigla_invalida_e_recusada(limpo, sigla):
    from fluxocaixa.services.classificacao_conta_service import criar_tipo
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="Sigla"):
        criar_tipo(sigla, "Descrição")


def test_sigla_vai_para_maiusculas(limpo):
    from fluxocaixa.services.classificacao_conta_service import criar_tipo

    assert criar_tipo(" u69_tipo ", "Tipo").txt_sigla == "U69_TIPO"


def test_descricao_obrigatoria(limpo):
    from fluxocaixa.services.classificacao_conta_service import criar_grupo
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="Descrição"):
        criar_grupo("U69_G", "  ")


def test_padrao_dfc_e_unico_e_pode_ser_retirado(limpo):
    from fluxocaixa.models import AgrupamentoConta
    from fluxocaixa.services import classificacao_conta_service as svc

    a = svc.criar_grupo("U69_A", "A")
    b = svc.criar_grupo("U69_B", "B")
    svc.definir_padrao_dfc(a.seq_grupo_conta)
    svc.definir_padrao_dfc(b.seq_grupo_conta)
    assert AgrupamentoConta.query.filter_by(ind_padrao_dfc='S').count() == 1
    assert svc.grupo_padrao_dfc().txt_sigla == "U69_B"
    svc.definir_padrao_dfc(None)
    assert svc.grupo_padrao_dfc() is None


def test_grupo_inativo_nao_pode_ser_padrao_nem_receber_conta(limpo):
    from fluxocaixa.services import classificacao_conta_service as svc
    from fluxocaixa.services.conta_bancaria_service import criar_conta
    from fluxocaixa.services.validacao import RegraNegocioError

    grupo = svc.criar_grupo("U69_I", "Inativo")
    conta = criar_conta("989", "0001", "12345-6", "Conta U69")
    svc.inativar_grupo(grupo.seq_grupo_conta)
    with pytest.raises(RegraNegocioError, match="inativo"):
        svc.definir_padrao_dfc(grupo.seq_grupo_conta)
    with pytest.raises(RegraNegocioError, match="inativo"):
        svc.associar_conta(grupo.seq_grupo_conta, conta.seq_conta)


def test_associar_duas_vezes_e_desassociar(limpo):
    from fluxocaixa.services import classificacao_conta_service as svc
    from fluxocaixa.services.conta_bancaria_service import criar_conta
    from fluxocaixa.services.validacao import RegraNegocioError

    grupo = svc.criar_grupo("U69_D", "D")
    conta = criar_conta("989", "0001", "12345-6", "Conta U69")
    svc.associar_conta(grupo.seq_grupo_conta, conta.seq_conta)
    with pytest.raises(RegraNegocioError, match="já está"):
        svc.associar_conta(grupo.seq_grupo_conta, conta.seq_conta)
    assert [g.txt_sigla for g in svc.grupos_da_conta(conta.seq_conta)] == ["U69_D"]
    svc.desassociar_conta(grupo.seq_grupo_conta, conta.seq_conta)
    assert svc.contas_do_grupo(grupo.seq_grupo_conta) == []


def test_contas_ativas_do_tipo_ignoram_conta_inativa_e_tipo_inativo(limpo):
    from fluxocaixa.services import classificacao_conta_service as svc
    from fluxocaixa.services.conta_bancaria_service import criar_conta, inativar_conta

    tipo = svc.criar_tipo("U69_T", "Tipo")
    ativa = criar_conta("989", "0001", "11111-1", "Ativa", seq_tipo_conta=tipo.seq_tipo_conta)
    inativa = criar_conta("989", "0001", "22222-2", "Inativa",
                          seq_tipo_conta=tipo.seq_tipo_conta)
    inativar_conta(inativa.seq_conta)
    assert [c.seq_conta for c in svc.contas_ativas_do_tipo("u69_t")] == [ativa.seq_conta]
    svc.inativar_tipo(tipo.seq_tipo_conta)
    assert svc.contas_ativas_do_tipo("U69_T") == []


def test_alterar_conta_sem_informar_tipo_preserva_e_vazio_desclassifica(limpo):
    from fluxocaixa.services import classificacao_conta_service as svc
    from fluxocaixa.services.conta_bancaria_service import alterar_conta, criar_conta

    tipo = svc.criar_tipo("U69_P", "Tipo")
    conta = criar_conta("989", "0001", "12345-6", "Conta", seq_tipo_conta=tipo.seq_tipo_conta)
    alterar_conta(conta.seq_conta, "989", "0001", "12345-6", "Outra descrição")
    assert conta.seq_tipo_conta == tipo.seq_tipo_conta
    alterar_conta(conta.seq_conta, "989", "0001", "12345-6", "Outra", seq_tipo_conta="")
    assert conta.seq_tipo_conta is None


@pytest.mark.parametrize("valor, mensagem", [("abc", "inválido"), ("999999", "não encontrado")])
def test_tipo_da_conta_invalido(limpo, valor, mensagem):
    from fluxocaixa.services.classificacao_conta_service import validar_tipo_da_conta
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match=mensagem):
        validar_tipo_da_conta(valor)


def test_filtro_de_listagem_invalido(limpo):
    from fluxocaixa.services.conta_bancaria_service import listar_contas
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="tipo"):
        listar_contas(tipo="x")
    with pytest.raises(RegraNegocioError, match="grupo"):
        listar_contas(seq_grupo_conta="x")


def test_reativar_tipo_e_grupo(limpo):
    from fluxocaixa.services import classificacao_conta_service as svc
    from fluxocaixa.services.validacao import RegraNegocioError

    tipo = svc.criar_tipo("U69_R", "Tipo")
    grupo = svc.criar_grupo("U69_R", "Grupo")
    svc.inativar_tipo(tipo.seq_tipo_conta)
    svc.inativar_grupo(grupo.seq_grupo_conta)
    assert svc.reativar_tipo(tipo.seq_tipo_conta).ind_status == 'A'
    assert svc.reativar_grupo(grupo.seq_grupo_conta).ind_status == 'A'
    with pytest.raises(RegraNegocioError, match="já está ativo"):
        svc.reativar_tipo(tipo.seq_tipo_conta)


def test_sigla_de_tipo_repetida_inclusive_contra_inativo(limpo):
    from fluxocaixa.services import classificacao_conta_service as svc
    from fluxocaixa.services.validacao import RegraNegocioError

    tipo = svc.criar_tipo("U69_DUP", "Tipo")
    svc.inativar_tipo(tipo.seq_tipo_conta)
    with pytest.raises(RegraNegocioError, match="U69_DUP"):
        svc.criar_tipo("U69_DUP", "Outro")
    grupo = svc.criar_grupo("U69_GDUP", "Grupo")
    svc.inativar_grupo(grupo.seq_grupo_conta)
    with pytest.raises(RegraNegocioError, match="U69_GDUP"):
        svc.criar_grupo("U69_GDUP", "Outro")


def test_conta_inativa_continua_no_grupo(limpo):
    from fluxocaixa.services import classificacao_conta_service as svc
    from fluxocaixa.services.conta_bancaria_service import criar_conta, inativar_conta

    grupo = svc.criar_grupo("U69_H", "Histórico")
    conta = criar_conta("989", "0001", "12345-6", "Conta U69")
    svc.associar_conta(grupo.seq_grupo_conta, conta.seq_conta)
    inativar_conta(conta.seq_conta)
    assert [c.seq_conta for c in svc.contas_do_grupo(grupo.seq_grupo_conta)] == [conta.seq_conta]


def test_retirar_padrao_so_do_grupo_que_e_padrao(limpo):
    from fluxocaixa.services import classificacao_conta_service as svc
    from fluxocaixa.services.validacao import RegraNegocioError

    a = svc.criar_grupo("U69_PA", "A")
    b = svc.criar_grupo("U69_PB", "B")
    svc.definir_padrao_dfc(b.seq_grupo_conta)
    with pytest.raises(RegraNegocioError, match="não é o padrão"):
        svc.retirar_padrao_dfc(a.seq_grupo_conta)
    assert svc.grupo_padrao_dfc().txt_sigla == "U69_PB"
    svc.retirar_padrao_dfc(b.seq_grupo_conta)
    assert svc.grupo_padrao_dfc() is None


def test_banco_recusa_dois_padroes(limpo):
    """O índice único parcial segura o que o serviço não segura sob corrida."""
    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models.base import db
    from fluxocaixa.services import classificacao_conta_service as svc

    a = svc.criar_grupo("U69_XA", "A")
    b = svc.criar_grupo("U69_XB", "B")
    svc.definir_padrao_dfc(a.seq_grupo_conta)
    b.ind_padrao_dfc = 'S'  # escrita direta, como faria uma transação concorrente
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
