"""Steps BDD — permissão e limites do backtest (previsao R52, controle-acesso R28).

Change: exigir-permissao-para-executar-backtest (CH-58).
"""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_permissoes import criar_usuario_com_perfil

scenarios("../previsao/backtest_permissao.feature")

PEDIDO = {"perna": "C", "anos_teste": [2020]}


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture()
def _limpa_execucoes(app):
    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.models.base import db

    antes = {e.seq_backtest_execucao for e in BacktestRodada.query.all()}
    yield
    db.session.rollback()
    BacktestRodada.query.filter(~BacktestRodada.seq_backtest_execucao.in_(antes or {0})).delete(
        synchronize_session=False)
    db.session.commit()


@given("a fila do backtest parada")
def fila_parada(app, monkeypatch, _limpa_execucoes):
    from fluxocaixa.services import backtest_execucao_service as be

    class _Parado:
        sincrono = True

        def submit(self, *a):
            return None

    monkeypatch.setattr(be, "_executor", _Parado())


@given(parsers.parse('que estou autenticado no backtest com o perfil "{perfil}"'))
def autenticado(app, contexto, perfil):
    from fastapi.testclient import TestClient

    login, senha, seq = criar_usuario_com_perfil(perfil)
    contexto["seq_usuario"] = seq
    cliente = TestClient(app, follow_redirects=False)
    assert cliente.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["cliente"] = cliente


@given(parsers.parse("a pessoa {pessoa:d} com {n:d} backtests pendentes"))
def pendentes(app, pessoa, n):
    from fluxocaixa.services import backtest_execucao_service as be

    for _ in range(n):
        be.agendar(dict(PEDIDO), pessoa)


def _post(contexto, pedido):
    cliente = contexto["cliente"]
    token = cliente.get("/relatorios/backtest").text.split('name="csrf-token" content="')[1].split('"')[0]
    contexto["resposta"] = cliente.post("/relatorios/backtest/executar", json=pedido,
                                        headers={"X-CSRF-Token": token})


@when("peço um backtest pela rota")
def pede_pela_rota(contexto):
    _post(contexto, PEDIDO)


@when(parsers.parse("peço pela rota um backtest testando {ano:d} com treino desde {treino:d}"))
def pede_com_treino(contexto, ano, treino):
    _post(contexto, {"perna": "C", "anos_teste": [ano], "anos_treino": [treino]})


@given(parsers.parse("esse usuário com {n:d} backtests pendentes"))
def usuario_com_pendentes(app, contexto, n):
    from fluxocaixa.services import backtest_execucao_service as be

    for _ in range(n):  # a pessoa da trilha é o usuário da sessão
        be.agendar(dict(PEDIDO), contexto["seq_usuario"])


@then(parsers.parse('a resposta do pedido é {codigo:d} com "{mensagem}"'))
def resposta_com(contexto, codigo, mensagem):
    assert contexto["resposta"].status_code == codigo, contexto["resposta"].text
    assert contexto["resposta"].json()["error"] == mensagem


@then("a lista de execuções do backtest responde 200")
def lista_200(contexto):
    resposta = contexto["cliente"].get("/relatorios/backtest/execucoes")
    assert resposta.status_code == 200, resposta.status_code


@when(parsers.parse("a pessoa {pessoa:d} pede outro backtest"))
def pede_outro(contexto, pessoa):
    from fluxocaixa.services import backtest_execucao_service as be
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        be.agendar(dict(PEDIDO), pessoa)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        contexto["erro"] = str(exc)


@then(parsers.parse("a resposta do pedido é {codigo:d}"))
def resposta(contexto, codigo):
    assert contexto["resposta"].status_code == codigo, contexto["resposta"].text


@then("a tela do backtest abre sem o botão de executar")
def sem_botao(contexto):
    html = contexto["cliente"].get("/relatorios/backtest")
    assert html.status_code == 200
    assert 'id="btn-executar"' not in html.text
    assert "Seu perfil consulta os resultados; a execução exige permissão." in html.text


@then("a tela do backtest abre com o botão de executar")
def com_botao(contexto):
    html = contexto["cliente"].get("/relatorios/backtest")
    assert 'id="btn-executar"' in html.text


@then(parsers.parse('o pedido do backtest é recusado com "{mensagem}"'))
def recusado(contexto, mensagem):
    assert contexto["erro"] == mensagem


@then(parsers.parse("a pessoa {pessoa:d} consegue pedir um backtest"))
def outra_pessoa(app, pessoa):
    from fluxocaixa.services import backtest_execucao_service as be

    assert be.agendar(dict(PEDIDO), pessoa).seq_backtest_execucao
