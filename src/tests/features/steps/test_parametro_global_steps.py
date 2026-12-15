"""Steps BDD — cadastro de parâmetro global (previsao R34).

Change: reativar-fundo-e-validar-parametro-global, alinhar-parametro-global-e-fundo-a-referencia. Parâmetros *_bdd12.
"""
import pytest
from fastapi.testclient import TestClient
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/parametro_global.feature")


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models.formula import VariavelMacro

    _db().session.rollback()
    VariavelMacro.query.filter(VariavelMacro.nom_parametro.like("%bdd12%")).delete(
        synchronize_session=False)
    _db().session.commit()
    # SQLite reaproveita a PK: objeto velho no mapa de identidade colidiria
    _db().session.expunge_all()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


def _seq(nome):
    from fluxocaixa.models.formula import VariavelMacro

    return VariavelMacro.query.filter_by(nom_parametro=nome).one().seq_parametro_global


@given(parsers.parse('o parâmetro "{nome}" do tipo "{tipo}"'))
def parametro(nome, tipo):
    from fluxocaixa.services import parametro_global_service as servico

    servico.criar(nome, f"Parâmetro {nome}", tipo)


@given(parsers.parse('o parâmetro "{nome}" do tipo "{tipo}" inativado'))
def parametro_inativado(nome, tipo):
    from fluxocaixa.services import parametro_global_service as servico

    parametro(nome, tipo)
    servico.inativar(_seq(nome))


@when(parsers.re(r'cadastro o parâmetro "(?P<nome>[^"]*)"(?: com o tipo "(?P<tipo>[^"]*)")?$'))
def cadastro(contexto, nome, tipo):
    from fluxocaixa.services import parametro_global_service as servico

    _capturar(contexto, servico.criar, nome, "BDD12", tipo if tipo is not None else "P")


@when(parsers.parse('altero o nome do parâmetro "{nome}" para "{novo}"'))
def altero_nome(contexto, nome, novo):
    from fluxocaixa.services import parametro_global_service as servico

    _capturar(contexto, servico.alterar, _seq(nome), "BDD12", "P", nom_parametro=novo)


@when(parsers.parse('listo os parâmetros com situação "{situacao}"'))
def listo(contexto, situacao):
    from fluxocaixa.services import parametro_global_service as servico

    contexto["lista"] = [p.nom_parametro for p in servico.listar(situacao)]


@when(parsers.parse('reativo o parâmetro "{nome}"'))
def reativo(contexto, nome):
    from fluxocaixa.services import parametro_global_service as servico

    servico.reativar(_seq(nome))


@when(parsers.parse('cadastro pela tela o parâmetro "{nome}"'))
def cadastro_tela(contexto, app, _admin_pronto, nome):
    cliente = TestClient(app)
    cliente.post("/login", data={"usuario": "admin", "senha": _admin_pronto})
    resp = cliente.post("/parametros-globais/criar",
                        data={"nom_parametro": nome, "dsc_parametro": "x", "cod_tipo": "P"},
                        headers={"Referer": "http://testserver/parametros-globais",
                                 "Accept": "text/html"})
    contexto["html"] = resp.text
    contexto["status"] = resp.status_code


@then(parsers.parse('recebo a mensagem "{mensagem}"'))
def mensagem(contexto, mensagem):
    assert contexto["erro"] is not None and mensagem in str(contexto["erro"]), contexto["erro"]


@then(parsers.parse('a lista traz "{nome}"'))
def lista_traz(contexto, nome):
    assert nome in contexto["lista"]


@then(parsers.parse('a lista não traz "{nome}"'))
def lista_nao_traz(contexto, nome):
    assert nome not in contexto["lista"]


@when(parsers.parse('altero o tipo do parâmetro "{nome}" para "{tipo}"'))
def altero_tipo(contexto, nome, tipo):
    from fluxocaixa.services import parametro_global_service as servico

    _capturar(contexto, servico.alterar, _seq(nome), "BDD12", tipo, nom_parametro=nome)


@then(parsers.parse('a tela mostra a mensagem "{trecho}"'))
def tela_mostra(contexto, trecho):
    assert contexto["status"] == 200
    assert 'data-testid="flash-erro"' in contexto["html"] and trecho in contexto["html"]



@then("o cadastro é aceito")
def cadastro_aceito(contexto):
    assert contexto["erro"] is None, contexto["erro"]


@then(parsers.parse('o parâmetro "{nome}" é do tipo "{tipo}"'))
def parametro_do_tipo(contexto, nome, tipo):
    from fluxocaixa.models.formula import VariavelMacro

    assert contexto.get("erro") is None, contexto.get("erro")
    _db().session.expire_all()
    assert VariavelMacro.query.filter_by(nom_parametro=nome).one().cod_tipo == tipo


@when(parsers.parse('altero a situação do parâmetro "{nome}" para "{situacao}"'))
def altero_situacao(contexto, nome, situacao):
    from fluxocaixa.models.formula import VariavelMacro
    from fluxocaixa.services import parametro_global_service as servico

    p = VariavelMacro.query.filter_by(nom_parametro=nome).one()
    _capturar(contexto, servico.alterar, p.seq_parametro_global, p.dsc_parametro, p.cod_tipo,
              ind_status=situacao)
    assert contexto["erro"] is None, contexto["erro"]
