"""Steps BDD — telas sem recurso de origem externa (controle-acesso R11).

Change: higiene-de-codigo-aberto. Confere o HTML RENDERIZADO pelo servidor; a
varredura dos templates crus é a guarda unitária
`src/tests/unit/test_guarda_recurso_externo.py`, e o navegador (console sem
violação de CSP) é o E2E `recursos_externos.spec.ts`.
"""
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../controle-acesso/recursos_externos.feature")

_SRC_SCRIPT = re.compile(r"<script\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)", re.I)
# `url_for` gera URL ABSOLUTA da própria aplicação (no TestClient, o host é
# `testserver`): externo é host diferente, não "começa com http".
_HOST_DA_APLICACAO = "testserver"
# No template CRU a referência local é `url_for(...)`, então qualquer URL
# absoluta em script/link/@import/url() é externa.
_RECURSO_EXTERNO_CRU = re.compile(
    r"<(?:script|link)\b[^>]*?\b(?:src|href)\s*=\s*[\"']?(?:https?:)?//"
    r"|@import\s+(?:url\()?\s*[\"']?(?:https?:)?//|url\(\s*[\"']?(?:https?:)?//",
    re.I | re.S,
)


def _scripts(html: str) -> list:
    return [urlsplit(src) for src in _SRC_SCRIPT.findall(html)]


@pytest.fixture()
def contexto():
    return {}


@given("que estou autenticado como administrador", target_fixture="navegador")
def autenticado(client):
    return client


@when(parsers.parse('abro o relatório "{caminho}"'))
def abre_relatorio(navegador, contexto, caminho):
    resp = navegador.get(caminho)
    assert resp.status_code == 200, resp.text[:300]
    contexto["html"] = resp.text


@when("inspeciono todos os templates da aplicação")
def inspeciona_templates(contexto):
    raiz = Path(__file__).resolve().parents[4] / "templates"
    contexto["templates"] = {p: p.read_text(encoding="utf-8") for p in raiz.rglob("*.html")}


@then("nenhum script, folha de estilo ou fonte vem de origem externa")
def templates_sem_origem_externa(contexto):
    externos = [
        f"{caminho.name}: {casado.group(0)[:80]}"
        for caminho, texto in contexto["templates"].items()
        for casado in _RECURSO_EXTERNO_CRU.finditer(texto)
    ]
    assert not externos, externos


@then("a página não carrega script de origem externa")
def sem_script_externo(contexto):
    externos = [u.geturl() for u in _scripts(contexto["html"])
                if u.netloc not in ("", _HOST_DA_APLICACAO)]
    assert not externos, externos


@then("a página carrega a biblioteca de gráficos servida pela aplicação")
def chart_local(contexto):
    locais = [u.path for u in _scripts(contexto["html"])
              if u.netloc in ("", _HOST_DA_APLICACAO)]
    assert "/static/vendor/chart.umd.min.js" in locais, locais
