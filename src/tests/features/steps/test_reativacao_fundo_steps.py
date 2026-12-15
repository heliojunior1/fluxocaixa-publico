"""Steps BDD — reativação de fundo (saldo-por-fundo R24).

Change: reativar-fundo-e-validar-parametro-global, alinhar-parametro-global-e-fundo-a-referencia. Fundos 9921/9922.
"""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../saldo-por-fundo/reativacao_fundo.feature")

CODIGOS = ("9921", "9922")


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import FundoInvestimento

    _db().session.rollback()
    FundoInvestimento.query.filter(FundoInvestimento.cod_fundo.in_(CODIGOS)).delete(synchronize_session=False)
    _db().session.commit()
    _db().session.expunge_all()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _fundo(cod):
    from fluxocaixa.models import FundoInvestimento

    _db().session.expire_all()
    return FundoInvestimento.query.filter_by(cod_fundo=cod).one()


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


@given(parsers.parse('o fundo auto-cadastrado "{cod}" pendente de revisão'))
def pendente(cod):
    from fluxocaixa.services.fundo_service import upsert_fundo_pendente

    upsert_fundo_pendente(cod, f"Fundo BDD {cod}")


@given(parsers.parse('o fundo auto-cadastrado "{cod}" pendente de revisão e inativado'))
def pendente_inativado(cod):
    from fluxocaixa.services.fundo_service import inativar_fundo

    pendente(cod)
    inativar_fundo(_fundo(cod).seq_fundo)


@when(parsers.parse('reativo o fundo "{cod}"'))
def reativo(contexto, cod):
    from fluxocaixa.services.fundo_service import reativar_fundo

    _capturar(contexto, reativar_fundo, _fundo(cod).seq_fundo)


@when(parsers.parse('altero a descrição do fundo "{cod}"'))
def altero(contexto, cod):
    from fluxocaixa.services.fundo_service import alterar_fundo

    _capturar(contexto, alterar_fundo, _fundo(cod).seq_fundo, "Nova descrição BDD")


@when(parsers.parse('aprovo o fundo "{cod}"'))
def aprovo(contexto, cod):
    from fluxocaixa.services.fundo_service import aprovar_fundo

    _capturar(contexto, aprovar_fundo, _fundo(cod).seq_fundo)


@when(parsers.parse('aprovo o fundo "{cod}" com o tipo de instrumento "{sigla}"'))
def aprovo_com_tipo(contexto, cod, sigla):
    from fluxocaixa.services.fundo_service import aprovar_fundo, resolver_tipo_instrumento

    _capturar(contexto, aprovar_fundo, _fundo(cod).seq_fundo,
              seq_tipo_instrumento=resolver_tipo_instrumento(sigla).seq_tipo_instrumento)


@when(parsers.parse('inativo o fundo "{cod}"'))
def inativo(contexto, cod):
    from fluxocaixa.services.fundo_service import inativar_fundo

    _capturar(contexto, inativar_fundo, _fundo(cod).seq_fundo)


@then(parsers.parse('o fundo "{cod}" está ativo e continua pendente de revisão'))
def ativo_pendente(contexto, cod):
    assert contexto["erro"] is None, contexto["erro"]
    f = _fundo(cod)
    assert f.ind_status == 'A' and f.ind_pendente_revisao == 'S'


@then(parsers.parse('recebo a mensagem "{mensagem}"'))
def mensagem(contexto, mensagem):
    assert contexto["erro"] is not None and mensagem in str(contexto["erro"]), contexto["erro"]


@then(parsers.parse('o fundo "{cod}" não está pendente e é do tipo "{sigla}"'))
def aprovado_tipo(contexto, cod, sigla):
    from fluxocaixa.models import TipoInstrumento

    assert contexto["erro"] is None, contexto["erro"]
    f = _fundo(cod)
    assert f.ind_pendente_revisao == 'N'
    assert _db().session.get(TipoInstrumento, f.seq_tipo_instrumento).txt_sigla == sigla



@then(parsers.parse('a operação é aceita e o fundo "{cod}" continua inativo'))
def aceita_e_inativo(contexto, cod):
    from fluxocaixa.models import FundoInvestimento

    assert contexto.get("erro") is None, contexto.get("erro")
    _db().session.expire_all()
    assert FundoInvestimento.query.filter_by(cod_fundo=cod).one().ind_status == 'I'
