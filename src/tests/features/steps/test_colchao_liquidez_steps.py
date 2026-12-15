"""Steps BDD — colchão mínimo de liquidez (relatorios R28).

Change projetar-liquidez-e-colchao-no-dfc. O banco de teste é compartilhado:
as linhas do parâmetro são apagadas antes e depois de cada cenário.
"""
import html as html_lib
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/colchao_liquidez.feature")


def _dia(texto):
    d, m, a = texto.split("/")
    return date(int(a), int(m), int(d))


def _limpar():
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.models.base import db
    from fluxocaixa.models.simulacao_desembolso import PARAM_COLCHAO_LIQUIDEZ

    db.session.rollback()
    ParametroDesembolso.query.filter_by(cod_parametro=PARAM_COLCHAO_LIQUIDEZ).delete()
    db.session.commit()


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


@pytest.fixture()
def contexto():
    return {}


@given(parsers.parse("hoje é {dia} no colchão"))
def hoje(relogio_fixo, dia):
    d = _dia(dia)
    relogio_fixo(datetime(d.year, d.month, d.day, 15, 0, tzinfo=timezone.utc))


@given("nenhum colchão de liquidez informado")
def nenhum():
    _limpar()


@when(parsers.parse('informo o colchão de liquidez "{valor}" com referência {dia}'))
def informar(valor, dia):
    from fluxocaixa.services.colchao_liquidez_service import informar_colchao_liquidez

    informar_colchao_liquidez(valor, _dia(dia))


@when(parsers.re(r'informo pela tela o colchão de liquidez "(?P<valor>[^"]*)" com referência "(?P<data>[^"]*)"'))
def informar_tela(contexto, client, valor, data):
    contexto["resp"] = client.post("/simulacao-desembolso/colchao-liquidez",
                                   data={"valor": valor, "dat_referencia": data},
                                   headers={"referer": "http://testserver/simulacao-desembolso"},
                                   follow_redirects=True)


@then(parsers.parse("o colchão de liquidez vigente em {dia} não existe"))
def nao_existe(dia):
    from fluxocaixa.services.colchao_liquidez_service import colchao_liquidez_vigente

    assert colchao_liquidez_vigente(_dia(dia)) is None


@then(parsers.parse('o colchão de liquidez vigente em {dia} é "{valor}" de {ref}'))
def vigente(dia, valor, ref):
    from fluxocaixa.services.colchao_liquidez_service import colchao_liquidez_vigente

    c = colchao_liquidez_vigente(_dia(dia))
    assert (Decimal(c.val_parametro), c.dat_referencia) == (Decimal(valor), _dia(ref))


@then(parsers.parse("há {n:d} colchão de liquidez ativo"))
def ativos(n):
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.models.simulacao_desembolso import PARAM_COLCHAO_LIQUIDEZ

    assert ParametroDesembolso.query.filter_by(cod_parametro=PARAM_COLCHAO_LIQUIDEZ,
                                               ind_status='A').count() == n


@then(parsers.parse('a página da simulação mostra "{texto}" no colchão de liquidez'))
def pagina(client, texto):
    html = client.get("/simulacao-desembolso").text
    i = html.index('data-testid="colchao-liquidez-vigente"')
    assert texto in " ".join(html_lib.unescape(html[i:i + 400]).split())


@then(parsers.parse('o colchão do grupo "{grupo}" da simulação não é "{valor}"'))
def grupo(grupo, valor):
    from fluxocaixa.services.simulacao_desembolso_service import colchao_do_grupo

    assert colchao_do_grupo(grupo) != Decimal(valor)


@then(parsers.parse('o colchão de liquidez é recusado com "{mensagem}"'))
def recusado(contexto, mensagem):
    assert mensagem in html_lib.unescape(contexto["resp"].text)


@then(parsers.parse("o colchão substituído ficou inativo com a data de alteração {dia}"))
def rastro(dia):
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.models.simulacao_desembolso import PARAM_COLCHAO_LIQUIDEZ

    inativos = ParametroDesembolso.query.filter_by(cod_parametro=PARAM_COLCHAO_LIQUIDEZ, ind_status="I").all()
    assert [(i.dat_alteracao, i.val_parametro) for i in inativos] == [(_dia(dia), Decimal("800.00"))]


@then(parsers.parse('a tela confirma "{texto}"'))
def confirma(contexto, texto):
    html = html_lib.unescape(contexto["resp"].text)
    i = html.index('data-testid="flash-sucesso"')
    assert texto in html[i:i + 400]


@then(parsers.parse('o histórico do colchão de liquidez mostra "{texto}"'))
def historico(client, texto):
    from fluxocaixa.services.colchao_liquidez_service import historico_colchao_liquidez

    obtido = ", ".join(f"{h.dat_referencia:%d/%m/%Y}: R$ {h.val_parametro:.2f}".replace(".", ",")
                       for h in historico_colchao_liquidez())
    assert obtido == texto
    html = client.get("/simulacao-desembolso").text
    assert "Posição de 06/06/2195: R$ 7,00" in html and "Posição de 01/06/2195" not in html
