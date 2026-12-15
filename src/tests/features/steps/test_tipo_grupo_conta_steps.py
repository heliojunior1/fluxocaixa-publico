"""Steps BDD — tipo e grupo de conta bancária (cadastros-nucleo R35).

Change: classificar-contas-por-tipo-e-grupo. Banco fictício 990, siglas
TIPO_BDD69 e GRUPO_BDD69_*. Os tipos genéricos da carga são compartilhados com
a suíte: o estado deles é guardado antes e restaurado depois.
"""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../cadastros-nucleo/tipo_grupo_conta.feature")


@pytest.fixture()
def contexto():
    return {}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, TipoDomicilioBancario,
    )

    sessao = _db().session
    sessao.rollback()
    sessao.expunge_all()
    grupos = AgrupamentoConta.query.filter(AgrupamentoConta.txt_sigla.like("GRUPO_BDD69%")).all()
    contas = DomicilioBancario.query.filter_by(cod_banco="990").all()
    seqs_g = [g.seq_grupo_conta for g in grupos]
    seqs_c = [c.seq_conta for c in contas]
    if seqs_g or seqs_c:
        AgrupamentoContaItem.query.filter(
            AgrupamentoContaItem.seq_grupo_conta.in_(seqs_g)
            | AgrupamentoContaItem.seq_conta.in_(seqs_c)).delete(synchronize_session=False)
    for obj in grupos + contas:
        sessao.delete(obj)
    sessao.flush()
    TipoDomicilioBancario.query.filter_by(txt_sigla="TIPO_BDD69").delete()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import TipoDomicilioBancario
    from fluxocaixa.services.classificacao_conta_service import garantir_tipos_padrao

    definir_usuario_corrente(1)
    garantir_tipos_padrao()
    guardados = {t.txt_sigla: (t.dsc_tipo_conta, t.ind_status)
                 for t in TipoDomicilioBancario.query.all()}
    _limpar()
    yield
    _limpar()
    for tipo in TipoDomicilioBancario.query.all():
        if tipo.txt_sigla in guardados:
            tipo.dsc_tipo_conta, tipo.ind_status = guardados[tipo.txt_sigla]
    _db().session.commit()


def _tipo(sigla):
    from fluxocaixa.models import TipoDomicilioBancario

    _db().session.expire_all()
    return TipoDomicilioBancario.query.filter_by(txt_sigla=sigla).one()


def _grupo(sigla):
    from fluxocaixa.models import AgrupamentoConta

    _db().session.expire_all()
    return AgrupamentoConta.query.filter_by(txt_sigla=sigla).one()


def _conta(ident):
    from fluxocaixa.models import DomicilioBancario

    banco, agencia, numero = ident.split("/")
    _db().session.expire_all()
    return DomicilioBancario.query.filter_by(cod_banco=banco, num_agencia=agencia,
                                         num_conta=numero).one()


def _ident(conta):
    return f"{conta.cod_banco}/{conta.num_agencia}/{conta.num_conta}"


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


def _criar_conta(ident, seq_tipo=None):
    from fluxocaixa.services.conta_bancaria_service import criar_conta

    banco, agencia, numero = ident.split("/")
    return criar_conta(banco, agencia, numero, "Conta BDD69", seq_tipo_conta=seq_tipo)


# --- Dado -------------------------------------------------------------------

@given(parsers.parse('o tipo "{sigla}" com a descrição alterada para "{descricao}"'))
def tipo_alterado(sigla, descricao):
    from fluxocaixa.services.classificacao_conta_service import alterar_tipo

    alterar_tipo(_tipo(sigla).seq_tipo_conta, descricao)


@given(parsers.parse('o tipo "{sigla}" inativado'))
def tipo_inativado(sigla):
    from fluxocaixa.services.classificacao_conta_service import inativar_tipo

    inativar_tipo(_tipo(sigla).seq_tipo_conta)


@given(parsers.parse('o tipo "{sigla}" cadastrado'))
def tipo_cadastrado(sigla):
    from fluxocaixa.services.classificacao_conta_service import criar_tipo

    criar_tipo(sigla, f"Tipo {sigla}")


@given(parsers.parse('a conta "{ident}" do tipo "{sigla}"'))
def conta_com_tipo(ident, sigla):
    _criar_conta(ident, _tipo(sigla).seq_tipo_conta)


@given(parsers.parse('a conta "{ident}" sem tipo'))
def conta_sem_tipo(ident):
    _criar_conta(ident)


@given(parsers.parse('os grupos "{a}" e "{b}"'))
def grupos(a, b):
    from fluxocaixa.services.classificacao_conta_service import criar_grupo

    criar_grupo(a, f"Grupo {a}")
    criar_grupo(b, f"Grupo {b}")


@given(parsers.parse('o grupo "{sigla}" marcado como padrão do DFC'))
def grupo_padrao(sigla):
    from fluxocaixa.services.classificacao_conta_service import definir_padrao_dfc

    definir_padrao_dfc(_grupo(sigla).seq_grupo_conta)


# --- Quando -----------------------------------------------------------------

@when("a carga de domínio roda de novo")
def carga_de_novo():
    from fluxocaixa.services.seed_dominio import seed_dominio

    seed_dominio()


@when(parsers.parse('filtro as contas do banco 990 pelo tipo "{sigla}"'))
def filtra_tipo(contexto, sigla):
    from fluxocaixa.services.conta_bancaria_service import listar_contas

    contexto["lista"] = listar_contas(cod_banco="990", status="todas",
                                      tipo=str(_tipo(sigla).seq_tipo_conta))


@when("filtro as contas do banco 990 sem tipo")
def filtra_sem_tipo(contexto):
    from fluxocaixa.services.conta_bancaria_service import listar_contas

    contexto["lista"] = listar_contas(cod_banco="990", status="todas", tipo="sem")


@when(parsers.parse('cadastro a conta "{ident}" com o tipo "{sigla}"'))
def cadastra_com_tipo(contexto, ident, sigla):
    _capturar(contexto, _criar_conta, ident, _tipo(sigla).seq_tipo_conta)


@when(parsers.parse('altero a descrição da conta "{ident}" mantendo o tipo'))
def altera_mantendo(contexto, ident):
    from fluxocaixa.services.conta_bancaria_service import alterar_conta

    conta = _conta(ident)
    _capturar(contexto, alterar_conta, conta.seq_conta, conta.cod_banco, conta.num_agencia,
              conta.num_conta, "Descrição nova BDD69",
              seq_tipo_conta=str(conta.seq_tipo_conta))


@when(parsers.parse('associo a conta "{ident}" aos grupos "{a}" e "{b}"'))
def associa(ident, a, b):
    from fluxocaixa.services.classificacao_conta_service import associar_conta

    conta = _conta(ident)
    associar_conta(_grupo(a).seq_grupo_conta, conta.seq_conta)
    associar_conta(_grupo(b).seq_grupo_conta, conta.seq_conta)


@when(parsers.parse('marco o grupo "{sigla}" como padrão do DFC'))
def marca_padrao(sigla):
    grupo_padrao(sigla)


@when(parsers.parse('inativo o grupo "{sigla}"'))
def inativa_grupo(sigla):
    from fluxocaixa.services.classificacao_conta_service import inativar_grupo

    inativar_grupo(_grupo(sigla).seq_grupo_conta)


@when(parsers.parse('cadastro outro grupo com a sigla "{sigla}"'))
def grupo_repetido(contexto, sigla):
    from fluxocaixa.services.classificacao_conta_service import criar_grupo

    _capturar(contexto, criar_grupo, sigla.lower(), "Outro grupo")


# --- Então ------------------------------------------------------------------

@then(parsers.parse('existem os tipos "{a}", "{b}" e "{c}"'))
def existem_tipos(a, b, c):
    for sigla in (a, b, c):
        assert _tipo(sigla) is not None


@then(parsers.parse('a descrição do tipo "{sigla}" é "{descricao}"'))
def descricao_tipo(sigla, descricao):
    assert _tipo(sigla).dsc_tipo_conta == descricao


@then(parsers.parse('o tipo "{sigla}" continua inativo'))
def tipo_inativo(sigla):
    assert _tipo(sigla).ind_status == 'I'


@then(parsers.parse('a listagem traz só a conta "{ident}"'))
def listagem_so(contexto, ident):
    assert [_ident(c) for c in contexto["lista"]] == [ident]


@then(parsers.parse('as contas ativas do tipo "{sigla}" incluem "{ident}"'))
def ativas_do_tipo(sigla, ident):
    from fluxocaixa.services.classificacao_conta_service import contas_ativas_do_tipo

    assert ident in {_ident(c) for c in contas_ativas_do_tipo(sigla)}


@then(parsers.parse('a operação é recusada com mensagem contendo "{trecho}"'))
def recusada(contexto, trecho):
    assert contexto["erro"] is not None, "a operação deveria ter sido recusada"
    assert trecho in str(contexto["erro"])


@then("a operação é aceita")
def aceita(contexto):
    assert contexto["erro"] is None, str(contexto["erro"])


@then(parsers.parse('a conta "{ident}" continua do tipo "{sigla}"'))
def continua_tipo(ident, sigla):
    assert _conta(ident).seq_tipo_conta == _tipo(sigla).seq_tipo_conta


@then(parsers.parse('a conta "{ident}" aparece nas contas dos grupos "{a}" e "{b}"'))
def nas_contas_dos_grupos(ident, a, b):
    from fluxocaixa.services.classificacao_conta_service import contas_do_grupo

    for sigla in (a, b):
        assert ident in {_ident(c) for c in contas_do_grupo(_grupo(sigla).seq_grupo_conta)}


@then(parsers.parse('a listagem filtrada pelo grupo "{sigla}" traz a conta "{ident}"'))
def listagem_grupo(sigla, ident):
    from fluxocaixa.services.conta_bancaria_service import listar_contas

    lista = listar_contas(status="todas", seq_grupo_conta=str(_grupo(sigla).seq_grupo_conta))
    assert [_ident(c) for c in lista] == [ident]


@then(parsers.parse('o grupo padrão do DFC é "{sigla}"'))
def padrao_e(sigla):
    from fluxocaixa.services.classificacao_conta_service import grupo_padrao_dfc

    _db().session.expire_all()
    assert grupo_padrao_dfc().txt_sigla == sigla


@then(parsers.parse('o grupo "{sigla}" não é padrão do DFC'))
def nao_padrao(sigla):
    assert _grupo(sigla).ind_padrao_dfc == 'N'


@then("não há grupo padrão do DFC")
def sem_padrao():
    from fluxocaixa.services.classificacao_conta_service import grupo_padrao_dfc
    from fluxocaixa.models import AgrupamentoConta

    _db().session.expire_all()
    assert grupo_padrao_dfc() is None
    assert AgrupamentoConta.query.filter_by(ind_padrao_dfc='S').count() == 0
