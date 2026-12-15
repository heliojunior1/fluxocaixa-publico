"""Steps BDD — relatório de saldos diários por fundo (spec relatorios R14–R16).

Ataque na camada de serviço (`get_saldos_diarios_data`); a página é coberta
pelo Playwright. Ilha de datas 2037 e contas fictícias próprias (o restante
da suíte usa 2022–2036).
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../relatorios/saldos_diarios_fundo.feature")

FUNDO_PADRAO = "9900"


@pytest.fixture()
def contexto():
    return {}


def _db():
    from fluxocaixa.models.base import db

    return db


def _dec(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"))


def _conta(ident: str):
    from fluxocaixa.models import DomicilioBancario

    db = _db()
    db.session.rollback()
    banco, agencia, num = ident.split("/")
    conta = DomicilioBancario.query.filter_by(
        cod_banco=banco, num_agencia=agencia, num_conta=num
    ).first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=banco, num_agencia=agencia,
                              num_conta=num, dsc_conta=f"Conta diária {ident}")
        db.session.add(conta)
        db.session.commit()
    return conta


def _fundo(cod: str):
    from fluxocaixa.models import FundoInvestimento, CanalSaldo

    db = _db()
    fundo = FundoInvestimento.query.filter_by(cod_fundo=cod).first()
    if fundo is None:
        tipo = CanalSaldo.query.filter_by(txt_sigla="MANUAL").first()
        fundo = FundoInvestimento(cod_fundo=cod, dsc_fundo=f"Fundo diário {cod}",
                      seq_tipo_origem=tipo.seq_tipo_origem_saldo)
        db.session.add(fundo)
        db.session.commit()
    return fundo


def _gravar(ident: str, cod_fundo: str, dat: str, valor: str, origem="MANUAL",
            aplicacoes="0", resgates="0", sistema=None):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    gravar_saldo(
        seq_conta=_conta(ident).seq_conta,
        seq_fundo=_fundo(cod_fundo).seq_fundo,
        dat_saldo=date.fromisoformat(dat),
        val_saldo=Decimal(valor),
        val_aplicacoes=Decimal(aplicacoes),
        val_resgates=Decimal(resgates),
        sigla_tipo_origem=origem,
        sigla_sistema_origem=sistema,
    )


def _linhas(contexto) -> list[dict]:
    return contexto["dados"]["linhas"]


def _ident(conta) -> str:
    return f"{conta.cod_banco}/{conta.num_agencia}/{conta.num_conta}"


def _linha_conta(contexto, ident: str, dia: str) -> dict:
    linhas = [x for x in _linhas(contexto)
              if _ident(x["conta"]) == ident and x["data"] == date.fromisoformat(dia)]
    assert linhas, f"conta {ident} em {dia} ausente"
    return linhas[0]


def _linhas_fundo(contexto, ident: str, cod_fundo: str) -> list[dict]:
    return [x for x in _linhas(contexto)
            if _ident(x["conta"]) == ident and x["fundo"].cod_fundo == cod_fundo]


# --------------------------------------------------------------------------
# Dado
# --------------------------------------------------------------------------

@given(parsers.parse('uma conta diária "{ident}" com saldo por fundo de "{valor}" em "{dat}"'))
@given(parsers.parse('a conta diária "{ident}" com saldo por fundo de "{valor}" em "{dat}"'))
def conta_com_saldo(app, ident, valor, dat):
    _gravar(ident, FUNDO_PADRAO, dat, valor)


@given(parsers.re(r'(?:uma|a) conta diária "(?P<ident>[^"]+)" com saldo do fundo "(?P<fundo>\d+)" '
                  r'de "(?P<valor>[^"]+)" em "(?P<dat>[^"]+)"$'))
def conta_com_saldo_fundo(app, ident, fundo, valor, dat):
    _gravar(ident, fundo, dat, valor)


@given(parsers.parse('{art} conta diária "{ident}" com saldo do fundo "{fundo}" de "{valor}" importado em "{dat}"'))
def conta_com_saldo_importado(app, art, ident, fundo, valor, dat):
    _gravar(ident, fundo, dat, valor, origem="IMPORTADO")


@given(parsers.parse('a conta diária "{ident}" com saldo "{valor}", aplicações "{apl}" e resgates "{res}" em "{dat}"'))
def conta_com_movimentacao(app, ident, valor, apl, res, dat):
    _gravar(ident, FUNDO_PADRAO, dat, valor, aplicacoes=apl, resgates=res)


@given(parsers.parse('a conta "{ident}" inativa desde "{dat}"'))
def conta_inativa(app, ident, dat):
    conta = _conta(ident)
    conta.ind_status = "I"
    conta.dat_inativacao = date.fromisoformat(dat)
    _db().session.commit()


@given(parsers.parse('{n:d} contas do banco "{banco}" com saldos crescentes em "{d1}" e "{d2}"'))
def contas_crescentes(app, n, banco, d1, d2):
    for i in range(1, n + 1):
        ident = f"{banco}/0001/SDG-{i:02d}"
        _gravar(ident, FUNDO_PADRAO, d1, f"{i * 100}.00")
        _gravar(ident, FUNDO_PADRAO, d2, f"{i * 100 + 10}.00")


@given(parsers.parse('um lançamento inativo de entrada de "{valor}" para a conta "{ident}" em "{dat}"'))
def lancamento_inativo(app, valor, ident, dat):
    lancamento_entrada(app, valor, ident, dat, status="I")


@given(parsers.parse('a conta diária "{ident}" com saldo "{valor}", aplicações "{apl}" e resgates "{res}" no fundo "{fundo}" em "{dat}"'))
def conta_mov_fundo(app, ident, valor, apl, res, fundo, dat):
    _gravar(ident, fundo, dat, valor, aplicacoes=apl, resgates=res)


@given(parsers.parse('a conta diária "{ident}" com saldo do fundo "{fundo}" de "{valor}" automatizado pelo sistema "{sigla}" em "{dat}"'))
def conta_automatizada(app, ident, fundo, valor, sigla, dat):
    from ..conftest_extracao import garantir_sistema_origem

    garantir_sistema_origem(sigla)
    _gravar(ident, fundo, dat, valor, origem="AUTOMATIZADO", sistema=sigla)


@given(parsers.parse('o fundo "{fundo}" é do tipo de instrumento "{sigla}"'))
def fundo_do_tipo(app, fundo, sigla):
    from fluxocaixa.services.fundo_service import resolver_tipo_instrumento

    f = _fundo(fundo)
    f.seq_tipo_instrumento = resolver_tipo_instrumento(sigla).seq_tipo_instrumento
    _db().session.commit()


@given(parsers.parse('um lançamento de saída de "{valor}" para a conta "{ident}" em "{dat}"'))
def lancamento_saida(app, valor, ident, dat):
    lancamento_entrada(app, valor, ident, dat, tipo="saida")


@given(parsers.parse('um lançamento de entrada de "{valor}" para a conta "{ident}" em "{dat}"'))
def lancamento_entrada(app, valor, ident, dat, tipo="entrada", status="A"):
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.services.dominio_lancamento import (
        TIPO_ENTRADA,
        TIPO_SAIDA,
        resolver_origem,
        resolver_tipo,
    )

    db = _db()
    qual = Qualificador.query.filter_by(num_qualificador="1.98.1").first()
    if qual is None:
        raiz = Qualificador.query.filter_by(num_qualificador="1").first()
        pai = Qualificador(num_qualificador="1.98", dsc_qualificador="Grupo diário",
                           cod_qualificador_pai=raiz.seq_qualificador if raiz else None)
        db.session.add(pai)
        db.session.commit()
        qual = Qualificador(num_qualificador="1.98.1", dsc_qualificador="Rubrica diária",
                            cod_qualificador_pai=pai.seq_qualificador)
        db.session.add(qual)
        db.session.commit()
    db.session.add(Movimento(
        dat_lancamento=date.fromisoformat(dat),
        seq_qualificador=qual.seq_qualificador,
        val_lancamento=Decimal(valor),
        cod_tipo_lancamento=resolver_tipo(TIPO_ENTRADA if tipo == "entrada" else TIPO_SAIDA).cod_tipo_lancamento,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        seq_conta=_conta(ident).seq_conta,
        cod_pessoa_inclusao=1,
        ind_status=status,
    ))
    db.session.commit()


# --------------------------------------------------------------------------
# Quando
# --------------------------------------------------------------------------

def _consultar(contexto, inicio, fim, visao, **kw):
    from fluxocaixa.services.relatorio.saldos_service import (
        FiltroSaldosDiarios,
        get_saldos_diarios_data,
    )

    contexto["dados"] = get_saldos_diarios_data(FiltroSaldosDiarios(
        data_inicio=date.fromisoformat(inicio), data_fim=date.fromisoformat(fim),
        visao=visao, **kw))


@when(parsers.re(r'consulto os saldos diários de "(?P<inicio>[^"]+)" a "(?P<fim>[^"]+)" '
                 r'no modo "(?P<visao>[^"]+)"$'))
def consulta(app, contexto, inicio, fim, visao):
    _consultar(contexto, inicio, fim, visao)


@when(parsers.re(r'consulto os saldos diários de "(?P<inicio>[^"]+)" a "(?P<fim>[^"]+)" no modo '
                 r'"(?P<visao>[^"]+)" filtrando pela conta "(?P<ident>[^"]+)"$'))
def consulta_conta(app, contexto, inicio, fim, visao, ident):
    _consultar(contexto, inicio, fim, visao, seq_conta=_conta(ident).seq_conta)


@when(parsers.parse('consulto os saldos diários de "{inicio}" a "{fim}" no modo "{visao}" da origem "{origem}" filtrando pela conta "{ident}"'))
def consulta_origem(app, contexto, inicio, fim, visao, origem, ident):
    _consultar(contexto, inicio, fim, visao, origem=origem, seq_conta=_conta(ident).seq_conta)


@when(parsers.re(r'consulto os saldos diários de "(?P<inicio>[^"]+)" a "(?P<fim>[^"]+)" no modo '
                 r'"(?P<visao>[^"]+)" do tipo "(?P<sigla>[^"]+)" filtrando pela conta "(?P<ident>[^"]+)"$'))
def consulta_tipo(app, contexto, inicio, fim, visao, sigla, ident):
    from fluxocaixa.services.fundo_service import resolver_tipo_instrumento

    _consultar(contexto, inicio, fim, visao, seq_conta=_conta(ident).seq_conta,
               seq_tipo_instrumento=resolver_tipo_instrumento(sigla).seq_tipo_instrumento)


@when(parsers.re(r'consulto os saldos diários de "(?P<inicio>[^"]+)" a "(?P<fim>[^"]+)" no modo '
                 r'"(?P<visao>[^"]+)" dos bancos "(?P<bancos>[^"]+)"(?P<resto>.*)$'))
def consulta_bancos(app, contexto, inicio, fim, visao, bancos, resto):
    kw = {"bancos": [b.strip() for b in bancos.split(",")]}
    resto = resto.strip()
    if resto.startswith("e do fundo"):
        kw["seq_fundo"] = _fundo(resto.split('"')[1]).seq_fundo
    elif resto == "sem tipo de conta":
        kw["tipos_conta"] = ["sem"]
    elif resto == "de um tipo de conta sem contas":
        from fluxocaixa.models.classificacao_conta import TipoDomicilioBancario

        tipo = TipoDomicilioBancario.query.filter_by(txt_sigla="SD_VAZIO").first()
        if tipo is None:
            tipo = TipoDomicilioBancario(txt_sigla="SD_VAZIO", dsc_tipo_conta="Tipo sem contas")
            _db().session.add(tipo)
            _db().session.commit()
        kw["tipos_conta"] = [str(tipo.seq_tipo_conta)]
    _consultar(contexto, inicio, fim, visao, **kw)


# --------------------------------------------------------------------------
# Então
# --------------------------------------------------------------------------

def _campo(contexto, ident, dia, campo):
    return _linha_conta(contexto, ident, dia)[campo]


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem saldo inicial "{valor}"'))
def linha_saldo_inicial(contexto, ident, dia, valor):
    assert _campo(contexto, ident, dia, "saldo_inicial") == Decimal(valor)


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem saldo inicial nulo'))
def linha_saldo_inicial_nulo(contexto, ident, dia):
    assert _campo(contexto, ident, dia, "saldo_inicial") is None


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem rendimento "{valor}"'))
def linha_rendimento(contexto, ident, dia, valor):
    assert _campo(contexto, ident, dia, "rendimento") == Decimal(valor)


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem rendimento nulo'))
def linha_rendimento_nulo(contexto, ident, dia):
    assert _campo(contexto, ident, dia, "rendimento") is None


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem saldo "{valor}"'))
def linha_saldo(contexto, ident, dia, valor):
    assert _campo(contexto, ident, dia, "saldo") == Decimal(valor)


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem origem "{origem}"'))
def linha_origem(contexto, ident, dia, origem):
    assert _campo(contexto, ident, dia, "origem") == origem


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem origem em branco'))
def linha_origem_branco(contexto, ident, dia):
    assert _campo(contexto, ident, dia, "origem") is None


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem saldo final calculado "{valor}"'))
def linha_saldo_final(contexto, ident, dia, valor):
    assert _campo(contexto, ident, dia, "saldo_final") == Decimal(valor)


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem divergência "{valor}"'))
def linha_divergencia(contexto, ident, dia, valor):
    assert _campo(contexto, ident, dia, "divergencia") == Decimal(valor)


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem divergência nula'))
def linha_divergencia_nula(contexto, ident, dia):
    assert _campo(contexto, ident, dia, "divergencia") is None


@then(parsers.parse('a linha do fundo "{fundo}" da conta "{ident}" tem saldo inicial "{valor}"'))
def fundo_saldo_inicial(contexto, fundo, ident, valor):
    linhas = _linhas_fundo(contexto, ident, fundo)
    assert linhas, f"linha do fundo {fundo} ausente"
    assert linhas[0]["saldo_inicial"] == Decimal(valor)


@then(parsers.parse('a linha do fundo "{fundo}" da conta "{ident}" tem rendimento "{valor}"'))
def fundo_rendimento(contexto, fundo, ident, valor):
    assert _linhas_fundo(contexto, ident, fundo)[0]["rendimento"] == Decimal(valor)


@then(parsers.parse('a linha do fundo "{fundo}" da conta "{ident}" tem saldo "{valor}"'))
def fundo_saldo(contexto, fundo, ident, valor):
    assert _linhas_fundo(contexto, ident, fundo)[0]["saldo"] == Decimal(valor)


@then(parsers.parse('não há linha do fundo "{fundo}" para a conta "{ident}"'))
def fundo_sem_linha(contexto, fundo, ident):
    assert _linhas_fundo(contexto, ident, fundo) == []


@then(parsers.parse('o total de saldo é "{valor}"'))
def total_saldo(contexto, valor):
    assert contexto["dados"]["totais"]["saldo"] == Decimal(valor)


@then(parsers.parse('os totais são inicial "{ini}", aplicações "{apl}", resgates "{res}", '
                    'rendimento "{ren}" e saldo "{sal}"'))
def totais(contexto, ini, apl, res, ren, sal):
    t = contexto["dados"]["totais"]
    assert (t["saldo_inicial"], t["aplicacoes"], t["resgates"], t["rendimento"], t["saldo"]) == \
        tuple(Decimal(v) for v in (ini, apl, res, ren, sal))


@then(parsers.parse('todas as linhas são da conta "{ident}"'))
def todas_da_conta(contexto, ident):
    assert _linhas(contexto), "sem linhas"
    assert {_ident(x["conta"]) for x in _linhas(contexto)} == {ident}


@then("não há linhas")
def sem_linhas(contexto):
    assert _linhas(contexto) == []


@then(parsers.parse('as datas das linhas são "{datas}"'))
def datas_das_linhas(contexto, datas):
    assert [x["data"].isoformat() for x in _linhas(contexto)] == [d.strip() for d in datas.split(",")]


def _recusa(inicio, fim):
    from fluxocaixa.services.relatorio.saldos_service import (
        FiltroSaldosDiarios,
        get_saldos_diarios_data,
    )
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        get_saldos_diarios_data(FiltroSaldosDiarios(data_inicio=inicio, data_fim=fim))
    except RegraNegocioError as exc:
        return str(exc)
    return None


@then(parsers.parse('consultar sem data de início é recusado com "{msg}"'))
def sem_inicio(app, msg):
    assert _recusa(None, date(2037, 1, 1)) == msg


@then(parsers.parse('consultar sem data de fim é recusado com "{msg}"'))
def sem_fim(app, msg):
    assert _recusa(date(2037, 1, 1), None) == msg


@then(parsers.parse('consultar de "{inicio}" a "{fim}" é recusado com "{msg}"'))
def periodo_recusado(app, inicio, fim, msg):
    assert _recusa(date.fromisoformat(inicio), date.fromisoformat(fim)) == msg


@then(parsers.parse('consultar de "{inicio}" a "{fim}" é aceito'))
def periodo_aceito(app, inicio, fim):
    assert _recusa(date.fromisoformat(inicio), date.fromisoformat(fim)) is None


@then(parsers.parse('o gráfico tem {dias:d} dias, exibe {exibidas:d} de {total:d} séries e a maior '
                    'série tem "{v1}" e "{v2}" com lacuna no meio'))
def grafico(contexto, dias, exibidas, total, v1, v2):
    g = contexto["dados"]["grafico"]
    assert len(g["labels"]) == dias
    assert (g["exibidas"], g["total"], len(g["series"])) == (exibidas, total, exibidas)
    assert g["series"][0]["dados"] == [float(v1), None, float(v2)]
    assert g["series"][0]["nome"].startswith("937/0001/SDG-11")


@then(parsers.parse('a página tem {n:d} linhas de {total:d} em {paginas:d} páginas'))
def pagina(contexto, n, total, paginas):
    d = contexto["dados"]
    assert (len(d["linhas"]), d["total_linhas"], d["paginas"]) == (n, total, paginas)



@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem entradas "{valor}"'))
def linha_entradas(contexto, ident, dia, valor):
    assert _campo(contexto, ident, dia, "entradas") == Decimal(valor)


@then(parsers.parse('a linha da conta "{ident}" em "{dia}" tem aplicações "{valor}"'))
def linha_aplicacoes(contexto, ident, dia, valor):
    assert _campo(contexto, ident, dia, "aplicacoes") == Decimal(valor)


@then(parsers.parse('a visão é "{visao}"'))
def visao(contexto, visao):
    assert contexto["dados"]["visao"] == visao


@then(parsers.parse('a primeira série do gráfico começa por "{nome}"'))
def primeira_serie(contexto, nome):
    assert contexto["dados"]["grafico"]["series"][0]["nome"].startswith(nome)


@then("a página 99 cai na última página")
def pagina_99(contexto):
    from fluxocaixa.services.relatorio.saldos_service import (
        FiltroSaldosDiarios,
        get_saldos_diarios_data,
    )

    dados = get_saldos_diarios_data(FiltroSaldosDiarios(
        data_inicio=date(2037, 12, 10), data_fim=date(2037, 12, 11), bancos=["936"], pagina=99))
    assert dados["pagina"] == dados["paginas"] == 1 and len(dados["linhas"]) == 4


@then(parsers.parse('consultar a conta {seq:d} é recusado com "{msg}"'))
def conta_enorme(app, seq, msg):
    from fluxocaixa.services.relatorio.saldos_service import (
        FiltroSaldosDiarios,
        get_saldos_diarios_data,
    )
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        get_saldos_diarios_data(FiltroSaldosDiarios(
            data_inicio=date(2037, 1, 1), data_fim=date(2037, 1, 1), seq_conta=seq))
    assert str(exc.value) == msg


@then(parsers.parse('consultar de "{inicio}" a "{fim}" no agregado não falha'))
def data_limite(app, inicio, fim):
    assert _recusa(date.fromisoformat(inicio), date.fromisoformat(fim)) is None


@when(parsers.parse('abro a página "{url}"'))
def abre(contexto, client, url):
    import html as html_mod

    contexto["client"] = client
    resp = client.get(url)
    assert resp.status_code == 200, resp.status_code
    contexto["html"] = html_mod.unescape(resp.text)


@then(parsers.parse('a página mostra o erro "{texto}"'))
def mostra_erro(contexto, texto):
    h = contexto["html"]
    assert 'data-testid="erro-filtro"' in h
    trecho = h[h.index('data-testid="erro-filtro"'):][:300]
    assert texto in trecho, trecho


@then(parsers.parse('o link da visão por fundo leva "{trecho}" sem "{param}"'))
def link_fundo(contexto, trecho, param):
    import re

    href = re.search(r'href="([^"]*)"\s+class="[^"]*"\s+data-testid="visao-fundo"', contexto["html"])
    assert href, contexto["html"][:500]
    url = href.group(1)
    assert trecho in url and f"{param}=" not in url and url.count("visao=") == 1, url


@then("o POST na página responde 405")
def post_405(contexto):
    assert contexto["client"].post("/relatorios/saldos-diarios").status_code == 405
