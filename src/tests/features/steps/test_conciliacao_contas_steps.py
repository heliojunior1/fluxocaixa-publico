"""Steps BDD — conciliação contábil × bancária por conta (relatorios R23).

Change conciliar-posicao-contabil-e-bancaria-por-conta. Bancos fictícios
960/961, datas de 2170.
"""
import html as html_mod
import re
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../relatorios/conciliacao_contas.feature")

BANCOS = ("960", "961")


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import DomicilioBancario, PosicaoContabilConta, PosicaoFundo

    _db().session.rollback()
    PosicaoContabilConta.query.filter(PosicaoContabilConta.cod_banco.in_(BANCOS)).delete(
        synchronize_session=False)
    seqs = [c.seq_conta for c in DomicilioBancario.query.filter(DomicilioBancario.cod_banco.in_(BANCOS))]
    if seqs:
        PosicaoFundo.query.filter(PosicaoFundo.seq_conta.in_(seqs)).delete(
            synchronize_session=False)
        DomicilioBancario.query.filter(DomicilioBancario.seq_conta.in_(seqs)).delete(synchronize_session=False)
    _db().session.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto, monkeypatch):
    monkeypatch.delenv("CONCILIACAO_TOLERANCIA", raising=False)
    _limpar()
    yield
    _limpar()


def _conta(ident):
    from fluxocaixa.models import DomicilioBancario

    banco, agencia, num = ident.split("/")
    return DomicilioBancario.query.filter_by(cod_banco=banco, num_agencia=agencia, num_conta=num).one()


@given(parsers.re(r'a conta cadastrada "(?P<ident>[^"]+)"(?: com número anterior "(?P<anterior>[^"]+)")?'
                  r'(?: do tipo "(?P<tipo>[^"]+)")?$'))
def conta(ident, anterior, tipo):
    from fluxocaixa.models import DomicilioBancario

    banco, agencia, num = ident.split("/")
    _db().session.add(DomicilioBancario(cod_banco=banco, num_agencia=agencia, num_conta=num,
                                    num_conta_anterior=anterior, dsc_conta=f"Conta {num}",
                                    ind_status="A",
                                    seq_tipo_conta=_tipo(tipo).seq_tipo_conta if tipo else None))
    _db().session.commit()


def _tipo(sigla):
    from fluxocaixa.models.classificacao_conta import TipoDomicilioBancario

    tipo = TipoDomicilioBancario.query.filter_by(txt_sigla=sigla).first()
    if tipo is None:
        tipo = TipoDomicilioBancario(txt_sigla=sigla, dsc_tipo_conta=f"Tipo {sigla}")
        _db().session.add(tipo)
        _db().session.commit()
    return tipo


def _fundo(cod):
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.fundo_service import criar_fundo

    return FundoInvestimento.query.filter_by(cod_fundo=cod).first() or criar_fundo(cod, f"Fundo {cod}")


@given(parsers.parse('o saldo bancário da conta "{ident}" de "{valor}" no fundo "{fundo}" em {dia}'))
def saldo(ident, valor, fundo, dia):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    gravar_saldo(seq_conta=_conta(ident).seq_conta, seq_fundo=_fundo(fundo).seq_fundo,
                 dat_saldo=date.fromisoformat(dia), val_saldo=Decimal(valor),
                 val_aplicacoes=Decimal(0), val_resgates=Decimal(0))


@given(parsers.parse('a conta "{ident}" inativa desde {dia}'))
def inativa(ident, dia):
    c = _conta(ident)
    c.ind_status, c.dat_inativacao = "I", date.fromisoformat(dia)
    _db().session.commit()


def _valor(texto):
    texto = (texto or "").strip()
    return Decimal(texto.replace(".", "").replace(",", ".")) if texto else None


@given(parsers.parse("a posição contábil de {dia}"))
def posicao(dia, datatable):
    from fluxocaixa.services.posicao_contabil_service import LinhaPosicao, importar_dia

    d = date.fromisoformat(dia)
    cab = datatable[0]
    linhas = []
    for n, row in enumerate(datatable[1:], start=1):
        c = dict(zip(cab, row))
        linhas.append(LinhaPosicao(cod_banco=c["banco"], num_agencia=c["agencia"], num_conta=c["conta"],
                                   cod_fonte=c["fonte"], cod_unidade_gestora=c["ug"],
                                   val_conta_corrente=_valor(c["cc"]), val_aplicacao=_valor(c["apl"]),
                                   numero=n))
    importar_dia(d, d.year, linhas)


@given(parsers.parse('a tolerância da conciliação é "{valor}"'))
def tolerancia(monkeypatch, valor):
    monkeypatch.setenv("CONCILIACAO_TOLERANCIA", valor)


def _filtro(inicio, fim, resto):
    from fluxocaixa.services.relatorio.conciliacao_conta_service import FiltroConciliacao

    f = FiltroConciliacao(data_inicio=date.fromisoformat(inicio), data_fim=date.fromisoformat(fim))
    if "sem somente contas em comum" in resto:
        f.somente_comum = False
    for chave, campo in (("do banco", "bancos"), ("da fonte", "fonte"), ("da unidade", "unidade_gestora"),
                         ("do tipo", "tipos_conta"), ("com a situação", "situacao"),
                         ("da agência", "agencia"), ("da conta", "conta")):
        m = re.search(chave + r' "([^"]*)"', resto)
        if m:
            setattr(f, campo, [m.group(1)] if campo in ("bancos", "tipos_conta") else m.group(1))
    m = re.search(r'do tipo de conta "([^"]*)"', resto)
    if m:
        f.tipos_conta = [str(_tipo(m.group(1)).seq_tipo_conta)]
    m = re.search(r"na página (\d+)", resto)
    if m:
        f.pagina = int(m.group(1))
    return f


@when(parsers.re(r"concilio de (?P<inicio>\S+) a (?P<fim>\S+)(?P<resto>.*)$"))
def concilia(contexto, inicio, fim, resto):
    from fluxocaixa.services.relatorio.conciliacao_conta_service import conciliar

    contexto["dados"] = conciliar(_filtro(inicio, fim, resto))


def _numero(linha):
    if linha["numeros"]:
        return {c for _, _, c in linha["numeros"]}
    return {linha["conta"].num_conta}


def _linhas(contexto, conta, dia):
    d = date.fromisoformat(dia)
    return [x for x in contexto["dados"]["linhas"] if x["data"] == d and conta in _numero(x)]


def _fmt(v):
    return "-" if v is None else str(v)


@then(parsers.parse('a linha da conta "{conta}" em {dia} é "{situacao}" com contábil "{c}", banco "{b}" '
                    'e diferença "{d}"'))
def linha(contexto, conta, dia, situacao, c, b, d):
    linhas = _linhas(contexto, conta, dia)
    assert len(linhas) == 1, contexto["dados"]["linhas"]
    x = linhas[0]
    assert (x["situacao"], _fmt(x["contabil_total"]), _fmt(x["banco"]), _fmt(x["diferenca"])) == \
        (situacao, c, b, d), x


@then(parsers.parse('a linha da conta "{conta}" em {dia} tem as fontes "{fontes}"'))
def fontes(contexto, conta, dia, fontes):
    x = _linhas(contexto, conta, dia)[0]
    assert [e.cod_fonte for e in x["fontes"]] == [f.strip() for f in fontes.split(",")]


@then(parsers.parse('a linha da conta "{conta}" em {dia} tem o aviso de ambiguidade'))
def ambigua(contexto, conta, dia):
    assert _linhas(contexto, conta, dia)[0]["ambigua"] is True


@then(parsers.parse('a linha da conta "{conta}" em {dia} tem a dica "{dica}"'))
def dica(contexto, conta, dia, dica):
    assert _linhas(contexto, conta, dia)[0]["dica"] == dica


@then(parsers.parse('não há linha da conta "{conta}" em {dia}'))
def sem_linha_conta(contexto, conta, dia):
    assert _linhas(contexto, conta, dia) == []


@then(parsers.parse("há {n:d} linha em {dia}"))
def ha_linhas(contexto, n, dia):
    d = date.fromisoformat(dia)
    assert sum(1 for x in contexto["dados"]["linhas"] if x["data"] == d) == n, contexto["dados"]["linhas"]


@then(parsers.parse("não há linha em {dia}"))
def nenhuma(contexto, dia):
    d = date.fromisoformat(dia)
    assert not [x for x in contexto["dados"]["linhas"] if x["data"] == d]


@then(parsers.parse('os totais são de {dia}: contábil "{c}", banco "{b}" e diferença "{d}"'))
def totais(contexto, dia, c, b, d):
    t = contexto["dados"]["totais"]
    assert (t["data"], t["conciliavel_contabil"], t["conciliavel_banco"], t["diferenca"]) == \
        (date.fromisoformat(dia), Decimal(c), Decimal(b), Decimal(d)), t


@then(parsers.parse('o total geral é contábil "{c}" e banco "{b}"'))
def geral(contexto, c, b):
    t = contexto["dados"]["totais"]
    assert (t["geral_contabil"], t["geral_banco"]) == (Decimal(c), Decimal(b))


@then(parsers.parse("a contagem é conciliados {a:d}, divergentes {b:d}, só no contábil {c:d} e só no banco {d:d}"))
def contagem(contexto, a, b, c, d):
    k = contexto["dados"]["totais"]["contagem"]
    assert (k["CONCILIADO"], k["DIVERGENTE"], k["SO_CONTABIL"], k["SO_BANCO"]) == (a, b, c, d), k


@then(parsers.parse('conciliar de {inicio} a {fim} é recusado com "{msg}"'))
def recusado(inicio, fim, msg):
    from fluxocaixa.services.relatorio.conciliacao_conta_service import conciliar
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        conciliar(_filtro(inicio, fim, ""))
    assert str(exc.value) == msg


@when(parsers.parse('abro a conciliação "{url}"'))
def abre(contexto, client, url):
    resp = client.get(url)
    assert resp.status_code == 200, resp.status_code
    contexto["html"] = html_mod.unescape(resp.text)


@then(parsers.parse('a página mostra a linha "{conta}" de {dia} e "{texto}"'))
def pagina(contexto, conta, dia, texto):
    h = contexto["html"]
    assert f'data-testid="linha-conciliacao-{conta}-{dia}"' in h, h[-1500:]
    assert texto in " ".join(h.split())


@then(parsers.parse('a página mostra o erro "{texto}"'))
def erro(contexto, texto):
    h = contexto["html"]
    assert 'data-testid="erro-filtro"' in h and texto in h



@then(parsers.parse('as contas das linhas são "{contas}"'))
def contas_das_linhas(contexto, contas):
    assert [sorted(_numero(x))[0] for x in contexto["dados"]["linhas"]] == \
        [c.strip() for c in contas.split(",")]


@then(parsers.parse('a página não mostra "{testid}"'))
def nao_mostra(contexto, testid):
    assert f'data-testid="{testid}"' not in contexto["html"]


@then(parsers.parse('a página mostra "{testid}"'))
def mostra(contexto, testid):
    assert f'data-testid="{testid}"' in contexto["html"]
