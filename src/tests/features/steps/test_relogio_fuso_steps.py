"""Steps BDD — relógio único no fuso da aplicação (infraestrutura-banco R16/R17).

Change: centralizar-relogio-e-fuso.

O instante dos cenários é dado em UTC porque é assim que o servidor o vê: o
que se afere é a conversão para o fuso da aplicação, nunca o fuso da máquina
que roda a suíte.
"""
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../infraestrutura-banco/relogio_fuso.feature")

RAIZ = Path(__file__).resolve().parents[4]


@pytest.fixture()
def contexto():
    return {"env": {}}


def _data(texto: str):
    return datetime.strptime(texto, "%d/%m/%Y").date()


# ------------------------------------------------------------------ Dado


@given("que estou autenticado como administrador", target_fixture="navegador")
def autenticado(client):
    return client


@given(parsers.parse('o fuso da aplicação "{nome}"'))
def fuso_da_aplicacao(monkeypatch, nome):
    monkeypatch.setenv("APP_TIMEZONE", nome)


@given("que a variável de fuso não está definida")
def fuso_indefinido(monkeypatch):
    monkeypatch.delenv("APP_TIMEZONE", raising=False)


@given(parsers.parse('o instante corrente "{texto}" em UTC'))
def instante_corrente(relogio_fixo, texto):
    instante = datetime.strptime(texto, "%d/%m/%Y %H:%M").replace(tzinfo=timezone.utc)
    relogio_fixo(instante)


@given(parsers.re(r'o ambiente de configuração com "(?P<chave>[A-Z_]+)" igual a "(?P<valor>[^"]*)"'))
def ambiente_com(contexto, chave, valor):
    contexto["env"][chave] = valor


# ---------------------------------------------------------------- Quando


@when("consulto a data corrente da aplicação")
def consulta_data(contexto):
    from fluxocaixa.utils import relogio

    contexto["hoje"] = relogio.hoje()


@when("consulto o fuso da aplicação")
def consulta_fuso(contexto):
    from fluxocaixa.utils import relogio

    contexto["fuso"] = relogio.fuso().key


@when("consulto o último mês encerrado")
def consulta_ultimo_mes(contexto):
    from fluxocaixa.utils import relogio

    contexto["ultimo_mes"] = relogio.ultimo_mes_encerrado()


@when("abro o relatório de previsão de receita sem informar o ano")
def abre_relatorio_sem_ano(navegador, monkeypatch, contexto):
    from fluxocaixa.web import relatorios

    chamados = []

    def _captura(ano, *args, **kwargs):
        chamados.append(ano)
        return {}

    monkeypatch.setattr(relatorios, "get_previsao_receita_data", _captura)
    resp = navegador.get("/relatorios/previsao-receita/data")
    assert resp.status_code == 200, resp.text
    contexto["ano"] = chamados[0]


@when(parsers.parse(
    'cadastro uma conta bancária do banco "{banco}", agência "{agencia}" e número "{numero}"'))
def cadastra_conta(navegador, contexto, banco, agencia, numero):
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.models.base import db
    from fluxocaixa.services.conta_bancaria_service import criar_conta

    db.session.rollback()
    existente = DomicilioBancario.query.filter_by(
        cod_banco=banco, num_agencia=agencia, num_conta=numero).first()
    if existente is not None:  # outro cenário da sessão já criou: recomeça
        db.session.delete(existente)
        db.session.commit()
    conta = criar_conta(banco, agencia, numero, "Conta do cenário de fuso")
    contexto["conta"] = conta.seq_conta


@when("abro o painel inicial")
def abre_painel(navegador, contexto):
    resp = navegador.get("/")
    assert resp.status_code == 200, resp.text
    contexto["html"] = resp.text


@when("valido a configuração do ambiente")
def valida_configuracao(monkeypatch, contexto):
    from fluxocaixa.config_guarda import ConfiguracaoInseguraError, validar_configuracao

    for chave, valor in contexto["env"].items():
        monkeypatch.setenv(chave, valor)
    try:
        validar_configuracao(contexto["env"])
        contexto["erro"] = None
    except ConfiguracaoInseguraError as exc:
        contexto["erro"] = str(exc)


@when("inspeciono o arquivo de exemplo de ambiente")
def inspeciona_exemplo(contexto):
    contexto["exemplo"] = (RAIZ / ".env.example").read_text(encoding="utf-8")


# ------------------------------------------------------------------ Então


@then(parsers.parse('a data corrente é "{texto}"'))
def data_corrente_e(contexto, texto):
    assert contexto["hoje"] == _data(texto)


@then(parsers.parse('o fuso da aplicação é "{nome}"'))
def fuso_e(contexto, nome):
    assert contexto["fuso"] == nome


@then(parsers.parse("o ano assumido é {ano:d}"))
def ano_assumido(contexto, ano):
    assert contexto["ano"] == ano


@then(parsers.parse("o último mês encerrado é {mes:d} de {ano:d}"))
def ultimo_mes_e(contexto, mes, ano):
    assert contexto["ultimo_mes"] == (ano, mes)


@then(parsers.parse('a data de inclusão gravada é "{texto}"'))
def data_inclusao(contexto, texto):
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.models.base import db

    db.session.expire_all()
    conta = db.session.get(DomicilioBancario, contexto["conta"])
    assert conta.dat_inclusao == _data(texto)
    assert conta.dat_cadastro == _data(texto)


@then(parsers.parse('a data exibida no painel é "{texto}"'))
def data_no_painel(contexto, texto):
    achado = re.search(r'data-testid="data-corrente"[^>]*>\s*([^<]+?)\s*<', contexto["html"])
    assert achado, "o painel não exibe a data corrente marcada"
    assert achado.group(1) == texto


@then(parsers.parse('o boot é recusado citando "{primeiro}" e "{segundo}"'))
def boot_recusado(contexto, primeiro, segundo):
    assert contexto["erro"], "a configuração foi aceita"
    assert primeiro in contexto["erro"], contexto["erro"]
    assert segundo in contexto["erro"], contexto["erro"]


@then(parsers.parse('o boot é permitido com o fuso "{nome}"'))
def boot_permitido(contexto, nome):
    from fluxocaixa.utils import relogio

    assert contexto["erro"] is None, contexto["erro"]
    assert relogio.fuso().key == nome


@then(parsers.parse('a variável "{nome}" está declarada com o valor "{valor}"'))
def variavel_declarada(contexto, nome, valor):
    linhas = [linha.strip() for linha in contexto["exemplo"].splitlines()]
    assert f"{nome}={valor}" in linhas
