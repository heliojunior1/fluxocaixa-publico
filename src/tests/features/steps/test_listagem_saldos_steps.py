"""Steps BDD — listagem de saldos (saldo-por-fundo R27).

Change filtrar-e-paginar-listagem-de-saldos. Ilha 2160, contas e bancos
fictícios (990/991), sistema SISL22. Chama `saldo_listagem_service` e a rota.
"""
import html as html_mod
from datetime import date, timedelta
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import garantir_sistema_origem

scenarios("../saldo-por-fundo/listagem_saldos.feature")

CONTAS = {"22-1": "990", "22-2": "990", "22-3": "991"}
INICIO, FIM = date(2160, 1, 1), date(2160, 12, 31)


def _db():
    from fluxocaixa.models.base import db

    return db


def _conta(num):
    from fluxocaixa.models import DomicilioBancario

    return DomicilioBancario.query.filter_by(cod_banco=CONTAS[num], num_agencia="0001",
                                         num_conta=num).first()


def _fundo(cod):
    from fluxocaixa.models import FundoInvestimento

    return FundoInvestimento.query.filter_by(cod_fundo=cod).first()


def _limpar():
    from fluxocaixa.models import PosicaoFundo

    _db().session.rollback()
    seqs = [c.seq_conta for c in (_conta(n) for n in CONTAS) if c]
    if seqs:
        PosicaoFundo.query.filter(PosicaoFundo.seq_conta.in_(seqs)).delete(
            synchronize_session=False)
    _db().session.commit()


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


@given("a massa da listagem de saldos de 2160")
def massa():
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.services.fundo_service import criar_fundo
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    garantir_sistema_origem("SISL22")
    for num, banco in CONTAS.items():
        if _conta(num) is None:
            inativa = num == "22-2"
            _db().session.add(DomicilioBancario(
                cod_banco=banco, num_agencia="0001", num_conta=num, dsc_conta=f"Conta {num}",
                ind_status="I" if inativa else "A",
                dat_inativacao=date(2160, 3, 10) if inativa else None))
    _db().session.commit()
    conta_b = _conta("22-3")
    from fluxocaixa.models.classificacao_conta import TipoDomicilioBancario

    # MOVIMENTO, nunca CONTA_UNICA: uma segunda Conta Única quebraria o
    # processamento automático das outras features (lançamento sem destino)
    tipo = TipoDomicilioBancario.query.filter_by(txt_sigla="MOVIMENTO").one()
    if conta_b.seq_tipo_conta != tipo.seq_tipo_conta:
        conta_b.seq_tipo_conta = tipo.seq_tipo_conta
        _db().session.commit()
    for cod in ("L22A", "L22B"):
        if _fundo(cod) is None:
            criar_fundo(cod, f"Fundo {cod}")
    dia = date(2160, 3, 10)
    a, b, c = _conta("22-1"), _conta("22-3"), _conta("22-2")
    gravar_saldo(a.seq_conta, _fundo("L22A").seq_fundo, dia, Decimal("100.00"))
    gravar_saldo(a.seq_conta, _fundo("L22B").seq_fundo, dia, Decimal("50.00"),
                 sigla_tipo_origem="AUTOMATIZADO", sigla_sistema_origem="SISL22")
    gravar_saldo(b.seq_conta, _fundo("L22A").seq_fundo, dia, Decimal("70.00"))
    # conta 22-2 inativa desde 10/03: o saldo de 09/03 vale; o de 10/03 é gravado
    # direto (a gravação recusaria) para provar que a listagem o esconde
    gravar_saldo(c.seq_conta, _fundo("L22A").seq_fundo, dia - timedelta(days=1), Decimal("5.00"))
    from fluxocaixa.models import PosicaoFundo, CanalSaldo

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    _db().session.add(PosicaoFundo(seq_conta=c.seq_conta, seq_fundo=_fundo("L22A").seq_fundo,
                                      dat_saldo=dia, val_saldo=Decimal("6.00"),
                                      val_aplicacoes=0, val_resgates=0,
                                      seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status="A"))
    _db().session.commit()


def _filtro(**kw):
    from fluxocaixa.services.saldo_listagem_service import FiltroSaldos

    base = {"data_inicio": INICIO, "data_fim": FIM}
    base.update(kw)
    return FiltroSaldos(**base)


def _listar(contexto, **kw):
    from fluxocaixa.services.saldo_listagem_service import listar
    from fluxocaixa.services.validacao import RegraNegocioError

    contexto["recusa"] = None
    try:
        contexto["pagina"] = listar(_filtro(**kw))
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


def _dia(texto):
    d, m, a = (int(x) for x in texto.split("/"))
    return date(a, m, d)


@when(parsers.parse("listo o agregado de {dia}"))
def lista(contexto, dia):
    _listar(contexto, data_inicio=_dia(dia), data_fim=_dia(dia))


@when(parsers.parse('listo o agregado de {dia} com origem "{origem}"'))
def lista_origem(contexto, dia, origem):
    _listar(contexto, data_inicio=_dia(dia), data_fim=_dia(dia), origem=origem)


@when(parsers.parse('listo o agregado de {dia} na situação "{situacao}"'))
def lista_situacao(contexto, dia, situacao):
    _listar(contexto, data_inicio=_dia(dia), data_fim=_dia(dia), situacao=situacao)


@when(parsers.parse('listo o agregado de {dia} dos bancos "{bancos}"'))
def lista_bancos(contexto, dia, bancos):
    _listar(contexto, data_inicio=_dia(dia), data_fim=_dia(dia), bancos=bancos.split(","))


@when(parsers.parse('listo o agregado de {dia} dos tipos de conta "{tipos}"'))
def lista_tipos(contexto, dia, tipos):
    _listar(contexto, data_inicio=_dia(dia), data_fim=_dia(dia), tipos_conta=tipos.split(","))


@when(parsers.parse("listo o agregado de {dia} com {n:d} bancos"))
def lista_muitos(contexto, dia, n):
    _listar(contexto, data_inicio=_dia(dia), data_fim=_dia(dia),
            bancos=[str(900 + i) for i in range(n)])


@when(parsers.parse('listo o agregado de {ini} a {fim} da conta "{num}"'))
def lista_conta(contexto, ini, fim, num):
    _listar(contexto, data_inicio=_dia(ini), data_fim=_dia(fim), seq_conta=_conta(num).seq_conta)


def _linha(contexto, num):
    conta = _conta(num)
    linhas = [x for x in contexto["pagina"].linhas if x["seq_conta"] == conta.seq_conta]
    assert linhas, f"conta {num} fora da listagem"
    return linhas


@then(parsers.re(r'a conta "(?P<num>[^"]+)" tem saldo "(?P<valor>[^"]+)" e origem "(?P<origem>[^"]*)"'))
def tem_saldo(contexto, num, valor, origem):
    (linha,) = _linha(contexto, num)
    assert (linha["val_saldo"], linha["origem"] or "") == (Decimal(valor), origem), linha


@then("a listagem está vazia")
def vazia(contexto):
    assert contexto["pagina"].total == 0


@given(parsers.parse('o saldo manual da conta "{num}" em {dia} regravado para "{valor}"'))
def regravado(num, dia, valor):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    gravar_saldo(_conta(num).seq_conta, _fundo("L22A").seq_fundo, _dia(dia), Decimal(valor))


@then(parsers.parse('a conta "{num}" aparece com "{ativo}" ativo e depois "{inativo}" inativo'))
def ativo_inativo(contexto, num, ativo, inativo):
    linhas = _linha(contexto, num)
    assert [(x["val_saldo"], x["situacao"]) for x in linhas] == \
        [(Decimal(ativo), "A"), (Decimal(inativo), "I")]


@then(parsers.parse('a listagem tem as contas "{nums}"'))
def contas(contexto, nums):
    seqs = {x["seq_conta"] for x in contexto["pagina"].linhas}
    assert seqs == {_conta(n).seq_conta for n in nums.split(",")}


@then(parsers.parse('a listagem é recusada com "{texto}"'))
def recusada(contexto, texto):
    assert contexto["recusa"] == texto


@then(parsers.parse('o banco "{codigo}" aparece no filtro como "{rotulo}"'))
def rotulo_banco(codigo, rotulo):
    from fluxocaixa.services.saldo_listagem_service import opcoes_banco

    assert (codigo, rotulo) in opcoes_banco()


@then(parsers.parse("a listagem tem só a data {dia}"))
def so_data(contexto, dia):
    assert [x["dat_saldo"] for x in contexto["pagina"].linhas] == [_dia(dia)]


@given(parsers.parse('{n:d} dias de saldo manual da conta "{num}" a partir de {dia}'))
def dias(n, num, dia):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    for i in range(n):
        gravar_saldo(_conta(num).seq_conta, _fundo("L22A").seq_fundo,
                     _dia(dia) + timedelta(days=i), Decimal(i + 1))


@when(parsers.parse("listo por fundo de maio de 2160 a página {pagina:d}"))
def por_fundo_pagina(contexto, pagina):
    _listar(contexto, visao="fundo", data_inicio=date(2160, 5, 1), data_fim=date(2160, 5, 31),
            pagina=pagina)


@when(parsers.parse('listo por fundo de maio de 2160 ordenado por "{campo}" crescente'))
def por_fundo_ordem(contexto, campo):
    _listar(contexto, visao="fundo", data_inicio=date(2160, 5, 1), data_fim=date(2160, 5, 31),
            ordem=campo, direcao="asc")


@then(parsers.parse("a página tem {n:d} linhas de {total:d} no total, página {p:d} de {ps:d}"))
def pagina(contexto, n, total, p, ps):
    pg = contexto["pagina"]
    assert (len(pg.linhas), pg.total, pg.pagina, pg.paginas) == (n, total, p, ps)


@then(parsers.parse('o primeiro saldo é "{valor}"'))
def primeiro(contexto, valor):
    assert contexto["pagina"].linhas[0]["val_saldo"] == Decimal(valor)


@then(parsers.parse('o filtro de origem oferece "{valor}"'))
def oferece(valor):
    from fluxocaixa.services.saldo_listagem_service import opcoes_origem

    assert valor in [v for v, _ in opcoes_origem()]


@when(parsers.parse('abro a tela por fundo de 10/03/2160 filtrada pelo banco "{banco}"'))
def tela_banco(contexto, client, banco):
    contexto["html"] = html_mod.unescape(client.get(
        f"/saldos-bancarios?visao=fundo&data_inicio=2160-03-10&data_fim=2160-03-10&banco={banco}").text)


@then(parsers.parse('a tela mostra "{sim}" e não mostra "{nao}"'))
def tela_mostra(contexto, sim, nao):
    corpo = contexto["html"].split('data-testid="paginacao-saldos"')[0].split("<tbody")[1]
    assert sim in corpo and nao not in corpo


@when(parsers.parse('abro a tela por fundo filtrada pelo banco "{banco}" com a conta "{num}"'))
def tela_conta_fora(contexto, client, banco, num):
    contexto["html"] = client.get(
        f"/saldos-bancarios?visao=fundo&banco={banco}&seq_conta={_conta(num).seq_conta}").text
    contexto["seq"] = _conta(num).seq_conta


@then("a conta do filtro é descartada")
def descartada(contexto):
    assert f'value="{contexto["seq"]}" data-banco="991" selected' not in contexto["html"]


@when(parsers.parse('edito pela tela o saldo manual de 10/03/2160 voltando à consulta do banco "{banco}"'))
def edita_retorno(contexto, client, banco):
    resp = client.post("/saldos-bancarios/editar", data={
        "seq_conta": _conta("22-1").seq_conta, "seq_fundo": _fundo("L22A").seq_fundo,
        "dat_saldo": "2160-03-10", "val_saldo": "101.00",
        "retorno": f"visao=fundo&banco={banco}&data_inicio=2160-03-10&url=http://fora"},
        follow_redirects=False)
    contexto["location"] = resp.headers.get("location", "")


@then(parsers.parse('volto para a consulta com "{trecho}"'))
def volta(contexto, trecho):
    loc = contexto["location"]
    assert loc.startswith("/saldos-bancarios?") and trecho in loc and "fora" not in loc, loc



# --- revisão ------------------------------------------------------------------------

@when(parsers.parse('listo por fundo de {ini} a {fim} do fundo "{cod}"'))
def por_fundo_do_fundo(contexto, ini, fim, cod):
    _listar(contexto, visao="fundo", data_inicio=_dia(ini), data_fim=_dia(fim),
            seq_fundo=_fundo(cod).seq_fundo)


@then(parsers.parse('a listagem por fundo tem só o fundo "{cod}"'))
def so_fundo(contexto, cod):
    linhas = contexto["pagina"].linhas
    assert linhas and {x["fundo"].cod_fundo for x in linhas} == {cod}


@when(parsers.parse('listo o agregado da conta "{num}" de {ini} a {fim}'))
def lista_periodo(contexto, num, ini, fim):
    _listar(contexto, data_inicio=_dia(ini), data_fim=_dia(fim), seq_conta=_conta(num).seq_conta)


@given(parsers.parse('saldos manuais da conta "{num}" em maio de 2160 de "{a}", "{b}" e "{c}"'))
def saldos_maio(num, a, b, c):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    for i, valor in enumerate((a, b, c)):
        gravar_saldo(_conta(num).seq_conta, _fundo("L22A").seq_fundo, date(2160, 5, 1 + i),
                     Decimal(valor))


@then(parsers.parse('os saldos saem na ordem "{a}", "{b}", "{c}"'))
def ordem(contexto, a, b, c):
    assert [x["val_saldo"] for x in contexto["pagina"].linhas] == [Decimal(a), Decimal(b), Decimal(c)]


@when(parsers.parse('listo o agregado de {dia} ordenado por "{campo}" crescente'))
def agregado_ordem(contexto, dia, campo):
    _listar(contexto, data_inicio=_dia(dia), data_fim=_dia(dia), ordem=campo, direcao="asc")


@then(parsers.re(r'a última linha tem origem "(?P<origem>[^"]*)"'))
def ultima_origem(contexto, origem):
    linhas = contexto["pagina"].linhas
    assert len(linhas) > 1 and (linhas[-1]["origem"] or "") == origem, linhas


@when(parsers.parse('listo o agregado de {dia} do tipo de conta da conta "{num}"'))
def lista_tipo_seq(contexto, dia, num):
    _listar(contexto, data_inicio=_dia(dia), data_fim=_dia(dia),
            tipos_conta=[str(_conta(num).seq_tipo_conta)])


@then(parsers.parse('o catálogo rotula o banco "{codigo}" como "{rotulo}"'))
def catalogo(codigo, rotulo):
    from fluxocaixa.services.catalogo_bancos import rotulo_do_banco

    assert rotulo_do_banco(codigo) == rotulo


@when(parsers.parse('abro a tela com "{query}"'))
def tela_query(contexto, client, query):
    resp = client.get(f"/saldos-bancarios?{query}", headers={"Accept": "text/html"},
                      follow_redirects=True)
    contexto["resp"] = resp


@then(parsers.parse('a tela recusa com "{texto}"'))
def tela_recusa(contexto, texto):
    resp = contexto["resp"]
    assert resp.status_code < 500 and texto in html_mod.unescape(resp.text), resp.status_code


@then("a tela abre normalmente")
def tela_ok(contexto):
    assert contexto["resp"].status_code == 200 and 'data-testid="flash-erro"' not in contexto["resp"].text


@when("abro a tela por fundo de 10/03/2160 na situação todos")
def tela_todos(contexto, client):
    contexto["html"] = client.get("/saldos-bancarios?visao=fundo&situacao=todos"
                                  "&data_inicio=2160-03-10&data_fim=2160-03-10").text


@then(parsers.parse("a tela tem {linhas:d} linhas e {botoes:d} botões de editar"))
def linhas_botoes(contexto, linhas, botoes):
    corpo = contexto["html"].split("<tbody")[1].split("</tbody>")[0]
    assert corpo.count('data-testid="saldo-situacao"') == linhas
    assert corpo.count('data-testid="editar-saldo-') == botoes
