"""Steps BDD — exportação do DFC em planilha (relatorios R29).

Change exportar-dfc-em-planilha. Ilha 2195, banco fictício 995; relógio fixo.
"""
import html as html_lib
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../relatorios/dfc_exportar_planilha.feature")

BANCO = "995"
SIGLA = "PLAN_G"
HOJE = datetime(2196, 6, 15, 15, 0, tzinfo=timezone.utc)
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _db():
    from fluxocaixa.models.base import db

    return db


def _dia(texto):
    d, m, a = texto.split("/")
    return date(int(a), int(m), int(d))


def _limpar():
    from fluxocaixa.models import (
        DomicilioBancario,
        FundoInvestimento,
        AgrupamentoConta,
        AgrupamentoContaItem,
        PosicaoFundo,
        SimuladorCenario,
    )

    _db().session.rollback()
    SimuladorCenario.query.filter_by(nom_cenario="CEN_PLAN").delete()
    for g in AgrupamentoConta.query.filter_by(txt_sigla=SIGLA).all():
        AgrupamentoContaItem.query.filter_by(seq_grupo_conta=g.seq_grupo_conta).delete()
        _db().session.delete(g)
    seqs = [c.seq_conta for c in DomicilioBancario.query.filter_by(cod_banco=BANCO)]
    if seqs:
        AgrupamentoContaItem.query.filter(AgrupamentoContaItem.seq_conta.in_(seqs)).delete(synchronize_session=False)
        PosicaoFundo.query.filter(PosicaoFundo.seq_conta.in_(seqs)).delete(synchronize_session=False)
        DomicilioBancario.query.filter(DomicilioBancario.seq_conta.in_(seqs)).delete(synchronize_session=False)
    FundoInvestimento.query.filter_by(cod_fundo="9951").delete()
    _db().session.commit()


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


@pytest.fixture()
def contexto():
    return {}


def _conta(nome):
    from fluxocaixa.models import DomicilioBancario

    conta = DomicilioBancario.query.filter_by(cod_banco=BANCO, num_conta=f"PLAN-{nome}").first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=BANCO, num_agencia="0001", num_conta=f"PLAN-{nome}",
                              dsc_conta=f"Conta {nome}", ind_status="A")
        _db().session.add(conta)
        _db().session.commit()
    return conta


@given(parsers.parse('a conta da planilha "{nome}" com posição de "{valor}" em {dia}'))
def posicao(nome, valor, dia):
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.fundo_service import criar_fundo
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    fundo = FundoInvestimento.query.filter_by(cod_fundo="9951").first() or criar_fundo("9951", "Fundo planilha")
    gravar_saldo(seq_conta=_conta(nome).seq_conta, seq_fundo=fundo.seq_fundo, dat_saldo=_dia(dia),
                 val_saldo=Decimal(valor), val_aplicacoes=Decimal(0), val_resgates=Decimal(0))


@given(parsers.parse('o grupo da planilha "{sigla}" com a conta "{nome}"'))
def grupo(sigla, nome):
    from fluxocaixa.services import classificacao_conta_service as svc

    g = svc.criar_grupo(sigla, "Grupo da planilha")
    svc.associar_conta(g.seq_grupo_conta, _conta(nome).seq_conta)


def _params(grupo, contas=""):
    return [("periodo", "mes"), ("mes_ano", "2195-03"), ("estrategia", "realizado"),
            ("grupo_saldo", grupo)] + [("contas_saldo", str(_conta(n).seq_conta))
                                       for n in contas.split(",") if n]


def _baixar(contexto, cliente, params, headers=None):
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        contexto["resp"] = cliente.get("/relatorios/dfc/xlsx", params=params, headers=headers or {})


@when(parsers.re(r'exporto o DFC de março de 2195 com o grupo "(?P<grupo>[^"]+)"'
                 r'(?: e as contas "(?P<contas>[^"]+)")?$'))
def exportar(contexto, client, grupo, contas):
    _baixar(contexto, client, _params(grupo, contas or ""), {"accept": "application/json"})


@when(parsers.parse('exporto pelo navegador o DFC de março de 2195 com o grupo "{grupo}"'))
def exportar_navegador(contexto, client, grupo):
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        contexto["resp"] = client.get("/relatorios/dfc/xlsx", params=_params(grupo),
                                      headers={"accept": "text/html"}, follow_redirects=False)


@when(parsers.parse('exporto o DFC com o período "{mes_ano}"'))
def exportar_periodo(contexto, client, mes_ano):
    _baixar(contexto, client, [("periodo", "mes"), ("mes_ano", mes_ano)], {"accept": "application/json"})


@when("um usuário sem acesso ao DFC exporta o DFC de março de 2195")
def exportar_sem_permissao(contexto, app):
    from fastapi.testclient import TestClient

    from ..conftest_permissoes import criar_usuario_com_perfil

    login, senha, _ = criar_usuario_com_perfil("EXTRACAO")
    cliente = TestClient(app, follow_redirects=False)
    assert cliente.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    _baixar(contexto, cliente, _params("todas-as-contas"), {"accept": "application/json"})


@when(parsers.parse('consulto na tela o DFC de março de 2195 com o grupo "{grupo}"'))
def consultar_tela(contexto, client, grupo):
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        html = client.post("/relatorios/dfc", data={"periodo": "mes", "mes_ano": "2195-03",
                                                     "grupo_saldo": grupo}).text
    m = re.search(r'href="([^"]+)" data-testid="dfc-exportar-xlsx"', html)
    assert m, "link de exportação ausente"
    contexto["link"] = html_lib.unescape(m.group(1))


def _planilha(contexto):
    resp = contexto["resp"]
    assert resp.status_code == 200, resp.text[:300]
    return load_workbook(BytesIO(resp.content))["DFC"]


def _linha(ws, rotulo):
    for linha in ws.iter_rows():
        if linha[0].value == rotulo:
            return [c.value for c in linha[1:]]
    raise AssertionError(rotulo)


@then(parsers.parse('recebo a planilha "{nome}"'))
def recebo(contexto, nome):
    resp = contexto["resp"]
    assert resp.status_code == 200
    assert resp.headers["content-type"] == MIME
    assert resp.headers["content-disposition"] == f'attachment; filename="{nome}"'
    _planilha(contexto)


def _consulta(contas):
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_data
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        return get_dfc_data("mes", 2195, 3, list(range(1, 13)), "realizado", None,
                            contas_do_saldo={_conta(n).seq_conta for n in contas.split(",")})


def _iguais(planilha, consulta):
    valores = [None if v is None else Decimal(str(v)) for v in planilha[:len(consulta)]]
    assert valores == [None if v is None else Decimal(v) for v in consulta]


@then(parsers.parse('o saldo inicial da planilha é igual ao da consulta com as contas "{contas}"'))
def saldo_inicial_igual(contexto, contas):
    consulta = _consulta(contas)["saldos_banco_anterior"]
    assert any(v is not None for v in consulta)
    _iguais(_linha(_planilha(contexto), "Saldo inicial bancário (D-1)"), consulta)


@then(parsers.parse('o saldo final calculado da planilha é igual ao da consulta com as contas "{contas}"'))
def saldo_final_igual(contexto, contas):
    _iguais(_linha(_planilha(contexto), "Saldo final calculado"), _consulta(contas)["saldos_banco_final"])


@then(parsers.parse('a planilha traz a linha "{texto}"'))
def traz_linha(contexto, texto):
    textos = [c.value for c in next(_planilha(contexto).iter_cols(1, 1))]
    assert texto in textos, textos[:12]


@then("a planilha traz a linha de geração com a hora do relógio da aplicação")
def linha_geracao(contexto):
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        esperado = f"Gerado em: {relogio.agora():%d/%m/%Y %H:%M} (fuso {relogio.nome_do_fuso()})"
    traz_linha(contexto, esperado)


@then(parsers.parse('a tabela de contas da planilha lista "{conta}" na coluna "{coluna}" como "{situacao}"'))
def tabela_contas(contexto, conta, coluna, situacao):
    linhas = [[c.value for c in linha] for linha in _planilha(contexto).iter_rows()]
    assert any(r[0] == coluna and r[2] == "0001" and r[3] == conta and r[6] == situacao
               for r in linhas), linhas[-5:]


@then(parsers.parse('a exportação é recusada com {status:d} e a mensagem "{mensagem}"'))
def recusada_mensagem(contexto, status, mensagem):
    resp = contexto["resp"]
    assert resp.status_code == status, resp.text[:300]
    assert resp.json()["detail"] == mensagem


@then(parsers.parse("a exportação é recusada com {status:d}"))
def recusada(contexto, status):
    assert contexto["resp"].status_code == status


@then(parsers.parse('sou redirecionado para "{destino}"'))
def redirecionado(contexto, destino):
    resp = contexto["resp"]
    assert resp.status_code in (302, 303) and resp.headers["location"].endswith(destino)


@then(parsers.parse('o link de exportação leva o período "{mes_ano}" e o grupo "{grupo}"'))
def link_params(contexto, mes_ano, grupo):
    link = contexto["link"]
    assert link.startswith("/relatorios/dfc/xlsx?")
    assert f"mes_ano={mes_ano}" in link and f"grupo_saldo={grupo}" in link


@then(parsers.parse('baixar o link devolve a planilha "{nome}"'))
def baixar_link(contexto, client, nome):
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        contexto["resp"] = client.get(contexto["link"])
    recebo(contexto, nome)


@when(parsers.parse('consulto na tela o DFC de março de 2195 com o grupo inválido "{grupo}"'))
def consultar_tela_invalido(contexto, client, grupo):
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        contexto["html"] = client.post("/relatorios/dfc", data={"periodo": "mes", "mes_ano": "2195-03",
                                                                 "grupo_saldo": grupo}).text


@then("a tela não oferece o link de exportação")
def sem_link(contexto):
    assert 'data-testid="erro-filtro"' in contexto["html"]
    assert 'data-testid="dfc-exportar-xlsx"' not in contexto["html"]



@then(parsers.parse('o saldo do dia da planilha é igual ao da consulta com as contas "{contas}"'))
def saldo_dia_igual(contexto, contas):
    _iguais(_linha(_planilha(contexto), "Saldo do dia (Receita -Despesa)"), _consulta(contas)["totals"])


@when(parsers.parse('exporto o DFC de março de 2195 com o parâmetro extra "{extra}"'))
def exportar_extra(contexto, client, extra):
    nome, valor = extra.split("=", 1)
    _baixar(contexto, client, _params("todas-as-contas") + [(nome, valor)], {"accept": "application/json"})


@when(parsers.parse('exporto o DFC de março de 2195 com o grupo "{grupo}" e a conta inexistente'))
def exportar_inexistente(contexto, client, grupo):
    _baixar(contexto, client, _params(grupo) + [("contas_saldo", "2147483000")], {"accept": "application/json"})


@when(parsers.parse('consulto pelo navegador a tela do DFC com o período "{mes_ano}"'))
def tela_periodo_invalido(contexto, client, mes_ano):
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        contexto["resp"] = client.post("/relatorios/dfc", data={"periodo": "mes", "mes_ano": mes_ano},
                                       headers={"accept": "text/html"}, follow_redirects=False)


@when(parsers.parse('consulto na tela o DFC anual de 2195 com os meses "{meses}", o grupo "{grupo}" e a conta "{conta}"'))
def tela_anual(contexto, client, meses, grupo, conta):
    from fluxocaixa.utils import relogio

    dados = {"periodo": "ano", "mes_ano": "2195", "estrategia": "realizado", "grupo_saldo": grupo,
             "contas_saldo": [str(_conta(conta).seq_conta)], "meses": meses.split(",")}
    with relogio.fixar(HOJE):
        html = client.post("/relatorios/dfc", data=dados).text
    m = re.search(r'href="([^"]+)" data-testid="dfc-exportar-xlsx"', html)
    assert m, "link de exportação ausente"
    contexto["link"] = html_lib.unescape(m.group(1))


@then(parsers.re(r'o link de exportação leva (?P<partes>.+) e a conta "(?P<conta>[^"]+)"$'))
def link_completo(contexto, partes, conta):
    from urllib.parse import parse_qsl, urlsplit

    pares = parse_qsl(urlsplit(contexto["link"]).query, keep_blank_values=True)
    for parte in re.findall(r'"([^"]+)"', partes):
        assert tuple(parte.split("=", 1)) in pares, (parte, pares)
    assert ("contas_saldo", str(_conta(conta).seq_conta)) in pares



@then(parsers.parse('a planilha não traz linha começando por "{inicio}"'))
def sem_linha(contexto, inicio):
    textos = [c.value for c in next(_planilha(contexto).iter_cols(1, 1))]
    assert not [t for t in textos if isinstance(t, str) and t.startswith(inicio)], textos[:12]


@given(parsers.parse('o cenário da planilha "{nome}" que projeta {ano:d}'))
def cenario(contexto, nome, ano):
    from fluxocaixa.models import SimuladorCenario

    c = SimuladorCenario(nom_cenario=nome, dsc_cenario="Cenário da planilha", ano_base=ano, num_periodos=12,
                         cod_periodicidade="MENSAL", ind_status="A")
    _db().session.add(c)
    _db().session.commit()
    contexto["cenario"] = c.seq_simulador_cenario


@when(parsers.parse('consulto na tela o DFC projetado de março de 2195 com o cenário "{nome}"'))
def tela_projetada(contexto, client, nome):
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        html = client.post("/relatorios/dfc", data={"periodo": "mes", "mes_ano": "2195-03",
                                                     "estrategia": "projetado",
                                                     "cenario_id": str(contexto["cenario"]),
                                                     "grupo_saldo": "todas-as-contas"}).text
    m = re.search(r'href="([^"]+)" data-testid="dfc-exportar-xlsx"', html)
    assert m, "link de exportação ausente"
    contexto["link_cru"] = m.group(1)
    contexto["link"] = html_lib.unescape(m.group(1))


@then(parsers.parse('o link de exportação leva "{parte}" e o cenário "{nome}"'))
def link_cenario(contexto, parte, nome):
    from urllib.parse import parse_qsl, urlsplit

    pares = parse_qsl(urlsplit(contexto["link"]).query, keep_blank_values=True)
    assert tuple(parte.split("=", 1)) in pares and ("cenario_id", str(contexto["cenario"])) in pares


@then("o link de exportação está escapado no HTML")
def link_escapado(contexto):
    assert "&amp;" in contexto["link_cru"] and "&mes_ano" not in contexto["link_cru"]
