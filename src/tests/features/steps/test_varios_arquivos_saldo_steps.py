"""Steps BDD — vários arquivos de saldo pela tela (importacao-arquivos R16).

Change importar-varios-arquivos-de-saldo. Conta 993/0001/VA-1, fundo VAF1,
ano 2161 (massa fictícia).
"""
import html as html_mod
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../importacao-arquivos/varios_arquivos_saldo.feature")


def _db():
    from fluxocaixa.models.base import db

    return db


def _conta():
    from fluxocaixa.models import DomicilioBancario

    return DomicilioBancario.query.filter_by(cod_banco="993", num_agencia="0001", num_conta="VA-1").first()


def _limpar():
    from fluxocaixa.models import PosicaoFundo

    _db().session.rollback()
    conta = _conta()
    if conta is not None:
        PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta).delete()
        _db().session.commit()


@pytest.fixture()
def contexto():
    return {"arquivos": []}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


@given("a conta e o fundo dos vários arquivos de saldo")
def massa():
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento
    from fluxocaixa.services.fundo_service import criar_fundo

    if _conta() is None:
        _db().session.add(DomicilioBancario(cod_banco="993", num_agencia="0001", num_conta="VA-1",
                                        dsc_conta="Conta VA", ind_status="A"))
        _db().session.commit()
    if FundoInvestimento.query.filter_by(cod_fundo="VAF1").first() is None:
        criar_fundo("VAF1", "Fundo VA")


def _enviar(contexto, client, arquivos):
    resp = client.post("/saldos-bancarios/importar",
                       files=[("file", (nome, conteudo, "text/csv")) for nome, conteudo in arquivos],
                       headers={"Accept": "text/html"})
    contexto["resp"] = resp
    contexto["html"] = html_mod.unescape(resp.text)


@when("envio pela tela os arquivos de saldo:")
def envia(contexto, datatable):
    contexto["arquivos"] = [(nome, conteudo.replace("\\n", "\n").encode())
                            for nome, conteudo in datatable[1:]]


@when(parsers.parse('envio também um arquivo em Latin-1 "{nome}"'))
def latin1(contexto, nome):
    contexto["arquivos"].append((nome, "Data;Conta;Valor\n01/03/2161;Conta açaí;1,00\n".encode("latin-1")))


@pytest.fixture(autouse=True)
def _enviar_no_then(request, contexto, client):
    """O envio acontece no primeiro passo Então (depois de montar a lista)."""
    contexto["client"] = client
    yield


def _garantir_envio(contexto):
    if "resp" not in contexto and contexto["arquivos"]:
        _enviar(contexto, contexto["client"], contexto["arquivos"])


def _linha_resumo(contexto, nome):
    _garantir_envio(contexto)
    html = contexto["html"]
    assert 'data-testid="resumo-arquivos"' in html, html[:400]
    trecho = html.split('data-testid="resumo-arquivos"')[1].split("</table>")[0]
    linhas = [t for t in trecho.split("<tr")[2:] if f">{nome}<" in t]
    assert len(linhas) == 1, nome
    return linhas[0]


@then(parsers.parse('o resumo mostra "{nome}" aceito com {n:d} válida e soma "{soma}"'))
def aceito(contexto, nome, n, soma):
    linha = _linha_resumo(contexto, nome)
    assert "Aceito" in linha and f">{n}<" in linha
    from fluxocaixa.web import templates

    assert templates.env.filters["format_currency"](float(soma)) in linha


@then(parsers.parse('o resumo mostra "{nome}" recusado com "{motivo}"'))
def recusado(contexto, nome, motivo):
    linha = _linha_resumo(contexto, nome)
    assert "Recusado" in linha and motivo in linha, linha


@when("confirmo a importação pela tela")
def confirma(contexto):
    import re

    _garantir_envio(contexto)
    token = re.search(r"/importacoes/([\w-]+)/confirmar", contexto["html"]).group(1)
    resp = contexto["client"].post(f"/importacoes/{token}/confirmar", data={"tipo": "saldos"},
                                   headers={"Accept": "text/html"})
    contexto["html"] = html_mod.unescape(resp.text)


@then(parsers.parse('a tela informa "{texto}"'))
def informa(contexto, texto):
    assert texto in contexto["html"], contexto["html"][:300]


@then(parsers.parse('o saldo de {dia} é "{valor}"'))
def saldo(dia, valor):
    from fluxocaixa.models import PosicaoFundo

    d, m, a = (int(x) for x in dia.split("/"))
    _db().session.expire_all()
    (ativo,) = PosicaoFundo.query.filter_by(seq_conta=_conta().seq_conta, dat_saldo=date(a, m, d),
                                               ind_status="A").all()
    assert Decimal(str(ativo.val_saldo)) == Decimal(valor)


@when("analiso o arquivo de saldo:")
def analisa(contexto, docstring):
    from fluxocaixa.services.preprocessamento_adapters import _AdapterSaldos

    ctx = {}
    preview = _AdapterSaldos().parse_validar_varios([("x.csv", docstring.encode(), None)], ctx)
    contexto["por_linha"] = {l.dados.get("_exibe", {}).get("Linha"): l for l in preview.linhas}
    contexto["preview"] = preview


@then(parsers.re(r"a linha (?P<n>\d+) do arquivo tem o erro ['\"](?P<texto>.+)['\"]$"))
def erro_linha(contexto, n, texto):
    linhas = contexto["preview"].linhas
    # a linha com erro não tem `_exibe`: identifica pela ordem de dados (numero
    # global sequencial) — a linha em branco não conta
    alvo = [l for l in linhas if l.mensagem == texto]
    assert alvo, [(l.numero, l.status, l.mensagem) for l in linhas]
    assert _linha_do_arquivo(contexto, alvo[0]) == int(n)


def _linha_do_arquivo(contexto, linha):
    return linha.dados.get("_exibe", {}).get("Linha")


@when(parsers.parse("envio pela tela {n:d} arquivos de saldo"))
def envia_muitos(contexto, n, client):
    contexto["arquivos"] = [(f"f{i}.csv", b"Data;Conta;Valor\n01/03/2161;993/0001/VA-1;1,00\n")
                            for i in range(n)]
    resp = client.post("/saldos-bancarios/importar",
                       files=[("file", (nome, c, "text/csv")) for nome, c in contexto["arquivos"]],
                       headers={"Accept": "text/html"}, follow_redirects=True)
    contexto["resp"] = resp
    contexto["html"] = html_mod.unescape(resp.text)


@then(parsers.parse('a importação é recusada com "{texto}"'))
def recusada_envio(contexto, texto):
    assert texto in contexto["html"] and 'data-testid="flash-erro"' in contexto["html"]


@when("baixo o modelo de saldos")
def modelo(contexto, client):
    contexto["modelo"] = client.get("/saldos-bancarios/modelo-csv").text


@then(parsers.parse('o modelo traz "{linha}"'))
def modelo_traz(contexto, linha):
    assert linha in contexto["modelo"]


# --- revisão ------------------------------------------------------------------------

@when("analiso os arquivos de saldo pelo serviço:")
def analisa_varios(contexto, datatable):
    from fluxocaixa.services.preprocessamento import criar_preview_varios

    arquivos = [(nome, conteudo.replace("\\n", "\n").encode(), None) for nome, conteudo in datatable[1:]]
    contexto["sessao"] = {}
    contexto["token"], contexto["preview"] = criar_preview_varios("saldos", arquivos, contexto["sessao"])


@then(parsers.parse('o arquivo "{nome}" está aceito com {v:d} válidas e {e:d} com erro, formato "{fmt}"'))
def arquivo_resumo(contexto, nome, v, e, fmt):
    (item,) = [a for a in contexto["preview"].contexto["arquivos"] if a["nome"] == nome]
    assert (item["situacao"], item["validas"], item["com_erro"], item["formato"]) == ("ACEITO", v, e, fmt)


@then(parsers.parse('há uma linha com o erro "{texto}"'))
def ha_erro(contexto, texto):
    assert [l for l in contexto["preview"].linhas if l.mensagem == texto]
    # a coluna Arquivo identifica a origem de cada linha
    assert all(l.dados["_exibe"].get("Arquivo") for l in contexto["preview"].linhas)


@given(parsers.parse('o fundo "{cod}" inativo'))
def fundo_inativo(cod):
    from fluxocaixa.models import FundoInvestimento

    fundo = FundoInvestimento.query.filter_by(cod_fundo=cod).first()
    fundo.ind_status = "I"
    _db().session.commit()


@pytest.fixture(autouse=True)
def _reativar_fundo(app):
    yield
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento

    _db().session.rollback()
    fundo = FundoInvestimento.query.filter_by(cod_fundo="VAF1").first()
    if fundo is not None and fundo.ind_status != "A":
        fundo.ind_status = "A"
    conta = DomicilioBancario.query.filter_by(cod_banco="993", num_conta="VA-1").first()
    if conta is not None and conta.dat_inativacao is not None:
        conta.ind_status, conta.dat_inativacao = "A", None
    _db().session.commit()


@given(parsers.parse("o fundo \"{cod}\" é inativado antes da confirmação só para {dia}"))
@when(parsers.parse("o fundo \"{cod}\" é inativado antes da confirmação só para {dia}"))
def conta_inativada(dia, cod):
    # a conta passa a valer só até a véspera de 02/03: a linha desse dia é
    # recusada NA GRAVAÇÃO (a prévia já tinha passado)
    d, m, a = (int(x) for x in dia.split("/"))
    conta = _conta()
    conta.ind_status, conta.dat_inativacao = "I", date(a, m, d)
    _db().session.commit()


@given("confirmo pelo serviço")
@when("confirmo pelo serviço")
def confirma_servico(contexto):
    from fluxocaixa.services.preprocessamento import confirmar

    contexto["resultado"] = confirmar(contexto["token"], contexto["sessao"])


@then(parsers.parse('a gravação tem o erro "{texto}"'))
def erro_gravacao(contexto, texto):
    assert [e for e in contexto["resultado"].detalhe_erros if e["mensagem"] == texto], \
        contexto["resultado"].detalhe_erros


@then(parsers.parse("o resultado soma {g:d} gravada(s) e {e:d} com erro"))
def soma_resultado(contexto, g, e):
    r = contexto["resultado"]
    assert (r.linhas_inseridas, r.linhas_com_erro) == (g, e)


@then(parsers.parse('a tela mostra o erro "{texto}"'))
def mostra_erro(contexto, texto):
    html = contexto["html"]
    assert 'data-testid="flash-erro"' in html and texto in html, html[:400]


@when("analiso pelo serviço arquivos acima do limite total de linhas")
def acima_do_limite(contexto, monkeypatch):
    from fluxocaixa.services import preprocessamento
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.setattr(preprocessamento, "MAX_LINHAS", 1)
    linhas = "Data;Conta;Valor\n01/03/2161;993/0001/VA-1;1,00\n".encode()
    try:
        preprocessamento.criar_preview_varios("saldos", [("a.csv", linhas, None), ("b.csv", linhas, None)], {})
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@then(parsers.parse('a análise é recusada com "{texto}"'))
def analise_recusada(contexto, texto):
    assert contexto["recusa"] and contexto["recusa"].startswith(texto), contexto["recusa"]
