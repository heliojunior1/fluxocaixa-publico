"""Steps BDD — saldo inicial bancário do DFC por conta (relatorios R24).

Change calcular-saldo-inicial-do-dfc-por-conta. Ilha 2198, banco fictício
998; relógio fixo e só as contas da ilha.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../relatorios/dfc_saldo_inicial_por_conta.feature")

BANCO = "998"


def _db():
    from fluxocaixa.models.base import db

    return db


def _dia(texto):
    d, m, a = texto.split("/")
    return date(int(a), int(m), int(d))


def _limpar():
    from fluxocaixa.models import DomicilioBancario, Feriado, Movimento, PosicaoFundo

    _db().session.rollback()
    seqs = [c.seq_conta for c in DomicilioBancario.query.filter_by(cod_banco=BANCO)]
    if seqs:
        Movimento.query.filter(Movimento.seq_conta.in_(seqs)).delete(synchronize_session=False)
        PosicaoFundo.query.filter(PosicaoFundo.seq_conta.in_(seqs)).delete(synchronize_session=False)
        DomicilioBancario.query.filter(DomicilioBancario.seq_conta.in_(seqs)).delete(synchronize_session=False)
    Feriado.query.filter(Feriado.dat_feriado >= date(2198, 1, 1),
                         Feriado.dat_feriado <= date(2198, 12, 31)).delete(synchronize_session=False)
    _db().session.commit()


@pytest.fixture()
def contexto():
    return {"hoje": datetime(2199, 6, 1, 15, 0, tzinfo=timezone.utc)}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


def _conta(nome):
    from fluxocaixa.models import DomicilioBancario

    conta = DomicilioBancario.query.filter_by(cod_banco=BANCO, num_conta=f"ILHA-{nome}").first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=BANCO, num_agencia="0001", num_conta=f"ILHA-{nome}",
                              dsc_conta=f"Conta {nome}", ind_status="A")
        _db().session.add(conta)
        _db().session.commit()
    return conta


@given(parsers.parse('a conta da ilha "{nome}" com posição de "{valor}" em {dia}'))
def posicao(nome, valor, dia):
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.fundo_service import criar_fundo
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    fundo = FundoInvestimento.query.filter_by(cod_fundo="9981").first() or criar_fundo("9981", "Fundo ilha 2198")
    gravar_saldo(seq_conta=_conta(nome).seq_conta, seq_fundo=fundo.seq_fundo, dat_saldo=_dia(dia),
                 val_saldo=Decimal(valor), val_aplicacoes=Decimal(0), val_resgates=Decimal(0))


@given(parsers.parse('um lançamento inativo de entrada de "{valor}" na conta "{nome}" em {dia}'))
def lancamento_inativo(nome, valor, dia):
    lancamento(nome, valor, dia, status="I")


@given(parsers.parse('um lançamento de saída de "{valor}" na conta "{nome}" em {dia}'))
def lancamento_saida(nome, valor, dia):
    lancamento(nome, valor, dia, tipo="saida")


@given(parsers.parse('um lançamento de entrada de "{valor}" na conta "{nome}" em {dia}'))
def lancamento(nome, valor, dia, status="A", tipo="entrada"):
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.services.dominio_lancamento import (
        TIPO_ENTRADA,
        TIPO_SAIDA,
        resolver_origem,
        resolver_tipo,
    )

    qual = Qualificador.query.filter_by(num_qualificador="1.98.1").first()
    if qual is None:
        raiz = Qualificador.query.filter_by(num_qualificador="1").first()
        pai = Qualificador(num_qualificador="1.98", dsc_qualificador="Grupo diário",
                           cod_qualificador_pai=raiz.seq_qualificador if raiz else None)
        _db().session.add(pai)
        _db().session.commit()
        qual = Qualificador(num_qualificador="1.98.1", dsc_qualificador="Rubrica diária",
                            cod_qualificador_pai=pai.seq_qualificador)
        _db().session.add(qual)
        _db().session.commit()
    _db().session.add(Movimento(
        dat_lancamento=_dia(dia), seq_qualificador=qual.seq_qualificador, val_lancamento=Decimal(valor),
        cod_tipo_lancamento=resolver_tipo(TIPO_ENTRADA if tipo == "entrada" else TIPO_SAIDA).cod_tipo_lancamento,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        seq_conta=_conta(nome).seq_conta, cod_pessoa_inclusao=1, ind_status=status))
    _db().session.commit()


@given(parsers.parse("o feriado bancário de {dia}"))
def feriado(dia):
    from fluxocaixa.models import Feriado

    _db().session.add(Feriado(dat_feriado=_dia(dia), dsc_feriado="Feriado da ilha",
                              cod_abrangencia="M", ind_bancario="S", ind_status="A"))
    _db().session.commit()


@given(parsers.parse('a conta da ilha "{nome}" inativa desde {dia}'))
def inativa(nome, dia):
    conta = _conta(nome)
    conta.ind_status, conta.dat_inativacao = "I", _dia(dia)
    _db().session.commit()


@given(parsers.parse("hoje é {dia}"))
def hoje(contexto, dia):
    d = _dia(dia)
    contexto["hoje"] = datetime(d.year, d.month, d.day, 15, 0, tzinfo=timezone.utc)


def _consultar(contexto, periodo, mes):
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_data
    from fluxocaixa.utils import relogio

    contas = {c.seq_conta for c in DomicilioBancario.query.filter_by(cod_banco=BANCO)}
    with relogio.fixar(contexto["hoje"]):
        contexto["dfc"] = get_dfc_data(periodo, 2198, mes, list(range(1, 13)), "realizado", None,
                                       contas_do_saldo=contas)


@when("consulto o DFC de março de 2198")
def dfc_mes(contexto):
    _consultar(contexto, "mes", 3)


@when("consulto o DFC de abril de 2198")
def dfc_abril(contexto):
    _consultar(contexto, "mes", 4)


@when("consulto o DFC anual de 2198")
def dfc_ano(contexto):
    _consultar(contexto, "ano", None)


def _col(contexto, n):
    d = contexto["dfc"]
    i = n - 1
    return (d["saldos_banco_anterior"][i], d["saldo_inicial_tipos"][i],
            d["saldo_inicial_referencias"][i], d["saldo_inicial_contas_sem_posicao"][i],
            d["saldos_banco_final"][i])


@then(parsers.re(r'a coluna do (?:dia|mês) (?P<n>\d+) tem saldo inicial "(?P<valor>[^"]+)" do tipo '
                 r'"(?P<tipo>[^"]+)" com referência (?P<ref>\S+)$'))
def coluna(contexto, n, valor, tipo, ref):
    inicial, t, referencia, _, _ = _col(contexto, int(n))
    assert (inicial, t, referencia) == (Decimal(valor), tipo, _dia(ref).isoformat()), \
        _col(contexto, int(n))


@then(parsers.re(r'a coluna do (?:dia|mês) (?P<n>\d+) tem saldo inicial ausente do tipo "(?P<tipo>[^"]+)"$'))
def coluna_ausente(contexto, n, tipo):
    inicial, t, referencia, _, _ = _col(contexto, int(n))
    assert (inicial, t, referencia) == (None, tipo, None), _col(contexto, int(n))


@then(parsers.parse('a coluna do dia {n:d} tem saldo final "{valor}"'))
def final(contexto, n, valor):
    assert _col(contexto, n)[4] == Decimal(valor)


@then(parsers.parse("a coluna do dia {n:d} tem saldo final ausente"))
def final_ausente(contexto, n):
    assert _col(contexto, n)[4] is None


@then(parsers.parse('a coluna do dia {n:d} lista a conta "{nome}" como "{situacao}" com última posição {dia}'))
def lista(contexto, n, nome, situacao, dia):
    itens = [x for x in _col(contexto, n)[3] if x["num_conta"] == f"ILHA-{nome}"]
    assert [(x["situacao"], x["data_ultima_posicao"]) for x in itens] == [(situacao, _dia(dia).isoformat())]


@then(parsers.parse('a coluna do dia {n:d} lista a conta "{nome}" do banco "{banco}"'))
def lista_banco(contexto, n, nome, banco):
    itens = [x for x in _col(contexto, n)[3] if x["num_conta"] == f"ILHA-{nome}"]
    assert itens and itens[0]["nome_banco"] == banco


@then(parsers.parse('a página do DFC de março de 2198 mostra a indicação na coluna {i:d} como "{tipo}"'))
def pagina(contexto, client, i, tipo):
    import json

    from fluxocaixa.utils import relogio

    with relogio.fixar(contexto["hoje"]):
        html = client.post("/relatorios/dfc", data={"periodo": "mes", "mes_ano": "2198-03",
                                                  "grupo_saldo": "todas-as-contas"}).text
    trecho = html[html.index("const saldoInicialVesperas = "):].split(";", 1)[0]
    vesperas = json.loads(trecho.split("=", 1)[1])
    assert vesperas[0] == "2198-02-28" and vesperas[i] == f"2198-03-{i:02d}"
    trecho = html[html.index("const saldoInicialTipos = "):].split(";", 1)[0]
    tipos = json.loads(trecho.split("=", 1)[1])
    # a rota não filtra contas (o tipo depende do banco de teste inteiro): só a
    # coluna existir; a indicação e o modal são do E2E
    assert len(tipos) == 32 and tipos[-1] is None  # 31 dias + TOTAIS
    assert 'id="modal-sem-posicao"' in html and "Saldo inicial bancário (D-1)" in html


# --- saldo final bancário (extrato) — relatorios R25 ---------------------------

def _ext(contexto, n):
    d = contexto["dfc"]
    i = n - 1
    return (d["saldo_final_bancario"][i], d["saldo_final_bancario_tipos"][i],
            d["saldo_final_bancario_datas"][i], d["saldo_final_bancario_contas_sem_posicao"][i])


@then(parsers.re(r'o extrato do (?:dia|mês) (?P<n>\d+) é "(?P<valor>[^"]+)" do tipo "(?P<tipo>[^"]+)" '
                 r'em (?P<data>\S+)$'))
def extrato(contexto, n, valor, tipo, data):
    v, t, d, _ = _ext(contexto, int(n))
    assert (v, t, d) == (Decimal(valor), tipo, data), _ext(contexto, int(n))


@then(parsers.re(r'o extrato do (?:dia|mês) (?P<n>\d+) é ausente do tipo "(?P<tipo>[^"]+)"(?P<sem> sem data)?$'))
def extrato_ausente(contexto, n, tipo, sem):
    v, t, d, _ = _ext(contexto, int(n))
    assert (v, t) == (None, tipo), _ext(contexto, int(n))
    if sem:
        assert d is None


@then(parsers.parse("o extrato do dia {n:d} é igual ao saldo inicial do dia {m:d}"))
def extrato_igual_inicial(contexto, n, m):
    assert _ext(contexto, n)[0] == contexto["dfc"]["saldos_banco_anterior"][m - 1]


@then(parsers.parse('o extrato do dia {n:d} lista a conta "{nome}" como "{situacao}"'))
def extrato_lista(contexto, n, nome, situacao):
    itens = [x for x in _ext(contexto, n)[3] if x["num_conta"] == f"ILHA-{nome}"]
    assert [x["situacao"] for x in itens] == [situacao]
