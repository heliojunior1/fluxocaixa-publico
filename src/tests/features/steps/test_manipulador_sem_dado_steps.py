"""Steps BDD — manipulador inline sem dado (controle-acesso R29, CH-60)."""
import html
import json
import re

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../controle-acesso/manipulador_sem_dado.feature")

_EVENTO = re.compile(r"""\bon[a-z]+\s*=\s*(["'])(.*?)\1""", re.IGNORECASE | re.DOTALL)


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _limpa(app):
    yield
    from fluxocaixa.models import FundoInvestimento, Orgao
    from fluxocaixa.models.base import db

    db.session.rollback()
    Orgao.query.filter(Orgao.cod_orgao == 976601).delete()
    FundoInvestimento.query.filter(FundoInvestimento.cod_fundo == "F976601").delete()
    db.session.commit()


@given(parsers.parse('um órgão {cod:d} cadastrado com o nome "{nome}"'))
def orgao(app, cod, nome):
    from fluxocaixa.services.orgao_service import criar_orgao

    criar_orgao(cod, nome)


@given(parsers.parse('um fundo "{cod}" cadastrado com a descrição "{dsc}"'))
def fundo(app, cod, dsc):
    from fluxocaixa.services.fundo_service import criar_fundo

    criar_fundo(cod, dsc)


@when("abro a lista de órgãos")
def lista_orgaos(client, contexto):
    contexto["html"] = client.get("/orgaos").text


@when("abro a lista de fundos")
def lista_fundos(client, contexto):
    contexto["html"] = client.get("/fundos").text


@then(parsers.parse('nenhum atributo de evento da página contém "{trecho}"'))
def sem_evento(contexto, trecho):
    for m in _EVENTO.finditer(contexto["html"]):
        assert trecho not in html.unescape(m.group(2)), m.group(0)[:120]


@then(parsers.parse("o botão de editar o órgão {cod:d} leva o nome escapado em data-args"))
def data_args(contexto, cod):
    m = re.search(r'data-testid="editar-orgao-%d"[^>]*data-args="([^"]*)"' % cod, contexto["html"], re.DOTALL)
    assert m, "botão sem data-args"
    assert json.loads(html.unescape(m.group(1))) == [cod, "');window.__x=1;//"]
    assert "'" not in m.group(1)  # a aspa simples sai escapada no atributo


@then("a descrição aparece escapada na página")
def escapada(contexto):
    assert "<img src=x onerror=alert(1)>" not in contexto["html"]
    assert "&lt;img src=x onerror=alert(1)&gt;" in contexto["html"]
