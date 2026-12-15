"""Steps BDD — filtro do saldo inicial do DFC por grupo de contas (relatorios R26).

Change filtrar-saldo-do-dfc-por-grupo-de-contas. Ilha 2196, banco fictício
996; a consulta passa pela ROTA (o filtro é lido do formulário).
"""
import html as html_lib
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../relatorios/dfc_filtro_saldo_por_grupo.feature")

BANCO = "996"
SIGLAS = ("ILHA_G", "ILHA_VAZIO", "ILHA_INATIVO")
HOJE = datetime(2197, 6, 1, 15, 0, tzinfo=timezone.utc)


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
        Movimento,
        Qualificador,
        PosicaoFundo,
    )

    _db().session.rollback()
    grupos = [g.seq_grupo_conta for g in AgrupamentoConta.query.filter(AgrupamentoConta.txt_sigla.in_(SIGLAS))]
    if grupos:
        AgrupamentoContaItem.query.filter(AgrupamentoContaItem.seq_grupo_conta.in_(grupos)).delete(
            synchronize_session=False)
        AgrupamentoConta.query.filter(AgrupamentoConta.seq_grupo_conta.in_(grupos)).delete(synchronize_session=False)
    seqs = [c.seq_conta for c in DomicilioBancario.query.filter_by(cod_banco=BANCO)]
    if seqs:
        AgrupamentoContaItem.query.filter(AgrupamentoContaItem.seq_conta.in_(seqs)).delete(synchronize_session=False)
        Movimento.query.filter(Movimento.seq_conta.in_(seqs)).delete(synchronize_session=False)
        PosicaoFundo.query.filter(PosicaoFundo.seq_conta.in_(seqs)).delete(synchronize_session=False)
        DomicilioBancario.query.filter(DomicilioBancario.seq_conta.in_(seqs)).delete(synchronize_session=False)
    # sem resíduo no banco de teste: rubrica e fundo da ilha
    Qualificador.query.filter_by(num_qualificador="1.9196.1").delete(synchronize_session=False)
    Qualificador.query.filter_by(num_qualificador="1.9196").delete(synchronize_session=False)
    FundoInvestimento.query.filter_by(cod_fundo="9961").delete(synchronize_session=False)
    _db().session.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.models import AgrupamentoConta

    # o padrão do DFC é um só: guarda o de fora da ilha e o devolve no fim
    anterior = AgrupamentoConta.query.filter_by(ind_padrao_dfc="S").first()
    anterior_seq = anterior.seq_grupo_conta if anterior else None
    _limpar()
    yield
    _limpar()
    if anterior_seq:
        from fluxocaixa.services.classificacao_conta_service import definir_padrao_dfc

        definir_padrao_dfc(anterior_seq)


def _conta(nome):
    from fluxocaixa.models import DomicilioBancario

    conta = DomicilioBancario.query.filter_by(cod_banco=BANCO, num_conta=f"ILHA-{nome}").first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=BANCO, num_agencia="0001", num_conta=f"ILHA-{nome}",
                              ind_status="A")
        _db().session.add(conta)
        _db().session.commit()
    return conta


@given(parsers.parse('as contas da ilha "A" com "{a}", "B" com "{b}" e "C" com "{c}" em {dia}'))
def posicoes(a, b, c, dia):
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.fundo_service import criar_fundo
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    fundo = FundoInvestimento.query.filter_by(cod_fundo="9961").first() or criar_fundo("9961", "Fundo ilha 2196")
    for nome, valor in (("A", a), ("B", b), ("C", c)):
        gravar_saldo(seq_conta=_conta(nome).seq_conta, seq_fundo=fundo.seq_fundo, dat_saldo=_dia(dia),
                     val_saldo=Decimal(valor), val_aplicacoes=Decimal(0), val_resgates=Decimal(0))


def _grupo(sigla, contas, status="A"):
    from fluxocaixa.services import classificacao_conta_service as svc

    grupo = svc.criar_grupo(sigla, f"Grupo {sigla}")
    for nome in contas:
        svc.associar_conta(grupo.seq_grupo_conta, _conta(nome).seq_conta)
    if status == "I":
        svc.inativar_grupo(grupo.seq_grupo_conta)
    return grupo


@given(parsers.parse('o grupo ativo "{sigla}" com as contas "{a}" e "{b}"'))
def grupo_ativo(sigla, a, b):
    _grupo(sigla, [a, b])


@given(parsers.parse('o grupo ativo "{sigla}" sem contas'))
def grupo_vazio(sigla):
    _grupo(sigla, [])


@given(parsers.parse('o grupo inativo "{sigla}" com a conta "{nome}"'))
def grupo_inativo(sigla, nome):
    _grupo(sigla, [nome], status="I")


@given(parsers.parse('o grupo "{sigla}" é o padrão do DFC'))
def padrao(sigla):
    from fluxocaixa.models import AgrupamentoConta
    from fluxocaixa.services.classificacao_conta_service import definir_padrao_dfc

    definir_padrao_dfc(AgrupamentoConta.query.filter_by(txt_sigla=sigla).one().seq_grupo_conta)


@given(parsers.parse('a conta da ilha "{nome}" inativa'))
def inativa(nome):
    conta = _conta(nome)
    conta.ind_status, conta.dat_inativacao = "I", date(2196, 1, 10)
    _db().session.commit()


@given(parsers.parse('um lançamento de entrada de "{valor}" na conta da ilha "{nome}" em {dia}'))
def lancamento(nome, valor, dia):
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.services.dominio_lancamento import TIPO_ENTRADA, resolver_origem, resolver_tipo

    qual = Qualificador.query.filter_by(num_qualificador="1.9196.1").first()
    if qual is None:
        raiz = Qualificador.query.filter_by(num_qualificador="1").first()
        pai = Qualificador(num_qualificador="1.9196", dsc_qualificador="Grupo ilha 2196",
                           cod_qualificador_pai=raiz.seq_qualificador if raiz else None)
        _db().session.add(pai)
        _db().session.commit()
        qual = Qualificador(num_qualificador="1.9196.1", dsc_qualificador="Rubrica ilha 2196",
                            cod_qualificador_pai=pai.seq_qualificador)
        _db().session.add(qual)
        _db().session.commit()
    _db().session.add(Movimento(
        dat_lancamento=_dia(dia), seq_qualificador=qual.seq_qualificador, val_lancamento=Decimal(valor),
        cod_tipo_lancamento=resolver_tipo(TIPO_ENTRADA).cod_tipo_lancamento,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        seq_conta=_conta(nome).seq_conta, cod_pessoa_inclusao=1, ind_status="A"))
    _db().session.commit()


def _consultar(contexto, client, grupo=None, contas=()):
    from fluxocaixa.utils import relogio

    dados = {"periodo": "mes", "mes_ano": "2196-03"}
    if grupo is not None:
        dados["grupo_saldo"] = grupo
    seqs = ["" if nome == "vazio" else
            (nome if not nome.isalpha() or len(nome) > 1 else str(_conta(nome).seq_conta))
            for nome in contas]
    dados["contas_saldo"] = seqs
    with relogio.fixar(HOJE):
        contexto["resp"] = client.post("/relatorios/dfc", data=dados)


@when(parsers.re(r'consulto o DFC de março de 2196 com o grupo "(?P<grupo>[^"]+)"'
                 r'(?: e as contas "(?P<contas>[^"]+)")?$'))
def consultar(contexto, client, grupo, contas):
    _consultar(contexto, client, grupo, (contas or "").split(",") if contas else ())


@when("abro o DFC sem enviar o formulário")
def abrir_get(contexto, client):
    from fluxocaixa.utils import relogio

    with relogio.fixar(HOJE):
        contexto["resp"] = client.get("/relatorios/dfc")


@given(parsers.parse('a conta da ilha "{nome}" com a descrição "{descricao}"'))
def descricao(nome, descricao):
    _conta(nome).dsc_conta = descricao
    _db().session.commit()


@then("a tela não traz contas marcadas")
def sem_marcadas(contexto):
    assert _js(contexto, "contasSaldoMarcadas") == []


@then(parsers.parse('o seletor não oferece o grupo "{sigla}"'))
def sem_grupo(contexto, sigla):
    assert f'<option value="{sigla}"' not in contexto["resp"].text
    assert sigla not in _js(contexto, "contasPorGrupo")


@then(parsers.parse('a tela oferece em todas as contas "{a}" e "{b}"'))
def em_todas(contexto, a, b):
    rotulos = [c["rotulo"] for c in _js(contexto, "contasPorGrupo")["todas-as-contas"]]
    assert a in rotulos and b in rotulos, rotulos


@when("consulto o DFC de março de 2196 sem informar o grupo")
def consultar_sem_grupo(contexto, client):
    _consultar(contexto, client)


def _js(contexto, nome):
    html = contexto["resp"].text
    trecho = html[html.index(f"const {nome} = "):].split(";\n", 1)[0]
    return json.loads(trecho.split("=", 1)[1])


@then(parsers.parse('o saldo inicial da coluna do dia {n:d} é "{valor}"'))
def saldo(contexto, n, valor):
    assert contexto["resp"].status_code == 200, contexto["resp"].text[:500]
    assert _js(contexto, "saldosBancoAnterior")[n - 1] == pytest.approx(float(valor))


@then(parsers.parse("o saldo inicial da coluna do dia {n:d} é ausente"))
def saldo_ausente(contexto, n):
    assert contexto["resp"].status_code == 200
    assert _js(contexto, "saldosBancoAnterior")[n - 1] is None


@then(parsers.parse('o total da coluna do dia {n:d} é "{valor}"'))
def total(contexto, n, valor):
    assert _js(contexto, "totals")[n - 1] == pytest.approx(float(valor))


@then(parsers.parse('o grupo selecionado na tela é "{sigla}"'))
def selecionado(contexto, sigla):
    assert f'<option value="{sigla}" selected>' in contexto["resp"].text


@then(parsers.parse('a tela oferece nenhuma conta para o grupo "{sigla}"'))
def nenhuma(contexto, sigla):
    assert _js(contexto, "contasPorGrupo")[sigla] == []
    assert "Nenhuma conta no grupo escolhido." in contexto["resp"].text


@then(parsers.parse('a tela oferece para o grupo "{sigla}" as contas "{a}" e "{b}" nessa ordem'))
def ordem(contexto, sigla, a, b):
    rotulos = [c["rotulo"] for c in _js(contexto, "contasPorGrupo")[sigla]]
    assert rotulos == [f"{BANCO}/0001/{a}", f"{BANCO}/0001/{b}"], rotulos


@then(parsers.parse('a resposta é 400 com a mensagem "{mensagem}"'))
def erro(contexto, mensagem):
    resp = contexto["resp"]
    assert resp.status_code == 400
    assert mensagem in html_lib.unescape(resp.text)


@then(parsers.parse('o período da tela continua "{mes_ano}"'))
def periodo(contexto, mes_ano):
    assert f"const dataSelecionada = '{mes_ano}';" in contexto["resp"].text
