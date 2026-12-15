"""Steps BDD — posição contábil por conta (saldo-por-fundo R28).

Change registrar-posicao-contabil-por-conta. Banco fictício 968/969, datas de
2168 (serviço) e 1997 (tela: a planilha recusa data futura).
"""
import html as html_mod
import re
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import garantir_sistema_origem

scenarios("../saldo-por-fundo/posicao_contabil.feature")


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import PosicaoContabilConta

    _db().session.rollback()
    PosicaoContabilConta.query.filter(PosicaoContabilConta.cod_banco.in_(("968", "969"))).delete(
        synchronize_session=False)
    _db().session.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


def _dia(texto: str) -> date:
    d, m, a = texto.split("/")
    return date(int(a), int(m), int(d))


def _valor(texto):
    texto = (texto or "").strip()
    return Decimal(texto.replace(".", "").replace(",", ".")) if texto else None


def _linhas(datatable):
    from fluxocaixa.services.posicao_contabil_service import LinhaPosicao

    cab = datatable[0]
    saida = []
    for n, row in enumerate(datatable[1:], start=1):
        c = dict(zip(cab, row))
        saida.append(LinhaPosicao(
            cod_banco=c["banco"], num_agencia=c["agencia"], num_conta=c["conta"],
            cod_fonte=c["fonte"], cod_unidade_gestora=c["ug"],
            val_conta_corrente=_valor(c["cc"]), val_aplicacao=_valor(c["aplicacao"]),
            val_total=_valor(c["total"]), numero=n))
    return saida


def _fonte_extracao(nome):
    from fluxocaixa.models import FonteExtracao, SistemaExterno

    garantir_sistema_origem("SIS_POS")
    sistema = SistemaExterno.query.filter_by(txt_sigla="SIS_POS").one()
    fonte = FonteExtracao.query.filter_by(nom_fonte=nome).first()
    if fonte is None:
        fonte = FonteExtracao(nom_fonte=nome, cod_tipo_conector="FAKE", json_config={},
                              seq_sistema_origem=sistema.seq_sistema_origem, ind_status="I")
        _db().session.add(fonte)
        _db().session.commit()
    return fonte.seq_fonte_extracao


def _carregar(contexto, dia, datatable, origem=None):
    from fluxocaixa.services.posicao_contabil_service import importar_dia

    d = _dia(dia)
    contexto["resultado"] = importar_dia(d, d.year, _linhas(datatable), seq_fonte_extracao=origem)


@given(parsers.parse("carreguei em {dia} as posições"))
@when(parsers.parse("carrego em {dia} as posições"))
def carrega(contexto, dia, datatable):
    _carregar(contexto, dia, datatable)


@given(parsers.parse('carreguei em {dia} pela fonte de extração "{nome}" as posições'))
def carrega_pela_fonte(contexto, dia, nome, datatable):
    _carregar(contexto, dia, datatable, origem=_fonte_extracao(nome))


@when(parsers.parse("carrego em {dia} um lote vazio"))
def lote_vazio(contexto, dia):
    from fluxocaixa.services.posicao_contabil_service import importar_dia

    d = _dia(dia)
    contexto["resultado"] = importar_dia(d, d.year, [])


def _recusa(dat, ano):
    from fluxocaixa.services.posicao_contabil_service import importar_dia
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        importar_dia(dat, ano, [])
    except RegraNegocioError as exc:
        return str(exc)
    return None


@then(parsers.parse('carregar sem data é recusado com "{msg}"'))
def sem_data(msg):
    assert _recusa(None, 2168) == msg


@then(parsers.parse('carregar sem ano é recusado com "{msg}"'))
def sem_ano(msg):
    assert _recusa(date(2168, 3, 3), None) == msg


@then(parsers.parse('carregar com o ano {ano:d} em {dia} é recusado com "{msg}"'))
def ano_diferente(ano, dia, msg):
    assert _recusa(_dia(dia), ano) == msg


@then(parsers.parse("o resultado é incluídos {i:d}, atualizados {a:d}, reativados {r:d}, "
                    "inativados {n:d}, com erro {e:d}"))
def resultado(contexto, i, a, r, n, e):
    res = contexto["resultado"]
    assert (res.incluidos, res.atualizados, res.reativados, res.inativados, res.com_erro) == \
        (i, a, r, n, e), res.detalhe_erros


@then("os erros são")
def erros(contexto, datatable):
    assert [e["mensagem"] for e in contexto["resultado"].detalhe_erros] == \
        [row[0] for row in datatable[1:]]


def _posicao(chave, dia):
    from fluxocaixa.models import PosicaoContabilConta

    banco, agencia, conta, fonte, ug = chave.split("/")
    _db().session.expire_all()
    return PosicaoContabilConta.query.filter_by(
        dat_posicao=_dia(dia), cod_banco=banco, num_agencia=agencia, num_conta=conta,
        cod_fonte=fonte, cod_unidade_gestora=ug).one()


@then(parsers.parse('a posição "{chave}" de {dia} está ativa com total "{total}"'))
def ativa(chave, dia, total):
    p = _posicao(chave, dia)
    assert (p.ind_status, p.val_total) == ("A", Decimal(total))


@then(parsers.parse('a posição "{chave}" de {dia} está inativa'))
def inativa(chave, dia):
    assert _posicao(chave, dia).ind_status == "I"


@then(parsers.parse('a posição "{chave}" de {dia} é da planilha'))
def da_planilha(chave, dia):
    assert _posicao(chave, dia).seq_fonte_extracao is None


@then(parsers.parse('a posição "{chave}" de {dia} não tem data de alteração'))
def sem_alteracao(chave, dia):
    assert _posicao(chave, dia).dat_alteracao is None


@then(parsers.parse('há {n:d} posições de {dia} para a conta "{conta}"'))
def quantas(n, dia, conta):
    from fluxocaixa.models import PosicaoContabilConta

    assert PosicaoContabilConta.query.filter_by(dat_posicao=_dia(dia), num_conta=conta).count() == n


def _uma_linha(**kw):
    from fluxocaixa.services.posicao_contabil_service import LinhaPosicao, validar_linha

    base = dict(cod_banco="968", num_agencia="0001", num_conta="1", cod_fonte="500",
                val_conta_corrente=Decimal("1"), val_aplicacao=Decimal("0"))
    base.update(kw)
    linha = LinhaPosicao(**base)
    for campo in ("cod_banco", "num_agencia", "num_conta", "cod_fonte", "cod_unidade_gestora",
                  "sgl_unidade_gestora", "nom_conta", "nom_fonte"):
        setattr(linha, campo, (getattr(linha, campo) or "").strip())
    return validar_linha(linha)


@then(parsers.parse('a linha com conta corrente "{valor}" é recusada com "{msg}"'))
def cc_recusada(valor, msg):
    assert _uma_linha(val_conta_corrente=Decimal(valor)) == msg


@then(parsers.parse('a linha com aplicação "{valor}" é recusada com "{msg}"'))
def apl_recusada(valor, msg):
    assert _uma_linha(val_aplicacao=Decimal(valor)) == msg


@then(parsers.parse('a linha com conta corrente "{valor}" é aceita'))
def cc_aceita(valor):
    assert _uma_linha(val_conta_corrente=Decimal(valor)) is None


# --------------------------------------------------------------------------
# Tela
# --------------------------------------------------------------------------

def _enviar(client, data, conteudo):
    resp = client.post("/posicao-contabil/importar", data={"data_import": data},
                       files={"arquivo": ("posicao.csv", conteudo.encode("utf-8"), "text/csv")},
                       headers={"Accept": "text/html"})
    return html_mod.unescape(resp.text)


@when(parsers.parse("envio pela tela em {dia} a planilha"))
def envia(contexto, client, dia, docstring):
    contexto["client"] = client
    contexto["html"] = _enviar(client, _dia(dia).isoformat(), docstring)


@then(parsers.parse("a prévia mostra incluir {i:d}, atualizar {a:d}, reativar {r:d}, inativar {n:d} "
                    "e com erro {e:d}"))
def previa(contexto, i, a, r, n, e):
    h = contexto["html"]
    for rotulo, valor in (("Incluir", i), ("Atualizar", a), ("Reativar", r), ("Inativar", n),
                          ("Com erro", e)):
        assert f"{rotulo}: {valor}<" in h, (rotulo, h[:600])


@then(parsers.parse('a prévia avisa que "{chave}" será inativada'))
def avisa(contexto, chave):
    assert 'data-testid="aviso-inativar"' in contexto["html"] and chave in contexto["html"]


@when("confirmo a importação da posição")
def confirma(contexto):
    token = re.search(r"/importacoes/([\w-]+)/confirmar", contexto["html"]).group(1)
    resp = contexto["client"].post(f"/importacoes/{token}/confirmar", data={},
                                   headers={"Accept": "text/html"})
    contexto["html"] = html_mod.unescape(resp.text)


@then(parsers.parse('a tela informa "{texto}"'))
def informa(contexto, texto):
    assert texto in contexto["html"], contexto["html"][:800]


@then(parsers.parse('enviar a planilha sem data informa "{texto}"'))
def sem_data_tela(client, texto):
    assert texto in _enviar(client, "", "banco;agencia;conta;fonte;conta_corrente;aplicacao\n")


@then(parsers.parse('enviar a planilha com data futura informa "{texto}"'))
def data_futura(client, texto):
    assert texto in _enviar(client, "2999-01-01", "banco;agencia;conta;fonte;conta_corrente;aplicacao\n")


@then(parsers.parse('enviar a planilha com a coluna "{coluna}" informa "{texto}"'))
def coluna_desconhecida(client, coluna, texto):
    conteudo = f"banco;agencia;conta;fonte;conta_corrente;aplicacao;{coluna}\n968;1;1;500;1,00;0,00;1\n"
    assert texto in _enviar(client, "1997-03-01", conteudo)


@when(parsers.parse('consulto a posição contábil de {data} do banco "{banco}"'))
def consulta(contexto, client, data, banco):
    contexto["html"] = html_mod.unescape(
        client.get(f"/posicao-contabil?data={data}&banco={banco}").text)


@then(parsers.parse('a consulta mostra a linha "{linha}" e o total "{total}"'))
def consulta_mostra(contexto, linha, total):
    h = contexto["html"]
    assert f'data-testid="linha-posicao-{linha}"' in h
    trecho = h[h.index('data-testid="total-posicao"'):][:80]
    assert total.replace(".", ",") in trecho or total in trecho, trecho


@then(parsers.parse('a consulta não mostra a linha "{linha}"'))
def consulta_nao_mostra(contexto, linha):
    assert f'data-testid="linha-posicao-{linha}"' not in contexto["html"]



@then(parsers.parse('a linha sem {campo} é recusada com "{msg}"'))
def sem_campo(campo, msg):
    nome = {"agência": "num_agencia", "conta": "num_conta", "fonte": "cod_fonte"}[campo]
    assert _uma_linha(**{nome: ""}) == msg


@then(parsers.parse('a linha com conta corrente "{cc}" e aplicação "{apl}" sem total é recusada com "{msg}"'))
def soma_grande(cc, apl, msg):
    assert _uma_linha(val_conta_corrente=Decimal(cc), val_aplicacao=Decimal(apl)) == msg


@then(parsers.parse('a posição "{chave}" de {dia} foi carimbada com data de alteração'))
def com_alteracao(chave, dia):
    assert _posicao(chave, dia).dat_alteracao is not None


@when(parsers.parse('carrego em {dia} a posição "{chave}" com sigla "{sigla}", nome da conta "{conta}" '
                    'e nome da fonte "{fonte}"'))
def carrega_descritivos(contexto, dia, chave, sigla, conta, fonte):
    from fluxocaixa.services.posicao_contabil_service import LinhaPosicao, importar_dia

    banco, agencia, num, cod_fonte, ug = chave.split("/")
    d = _dia(dia)
    contexto["resultado"] = importar_dia(d, d.year, [LinhaPosicao(
        cod_banco=banco, num_agencia=agencia, num_conta=num, cod_fonte=cod_fonte,
        cod_unidade_gestora=ug, sgl_unidade_gestora=sigla, nom_conta=conta, nom_fonte=fonte,
        val_conta_corrente=Decimal("1"), val_aplicacao=Decimal("0"), numero=1)])


@then(parsers.parse('a posição "{chave}" de {dia} tem sigla "{sigla}", nome da conta "{conta}" '
                    'e nome da fonte "{fonte}"'))
def tem_descritivos(chave, dia, sigla, conta, fonte):
    p = _posicao(chave, dia)
    assert (p.sgl_unidade_gestora, p.nom_conta, p.nom_fonte) == (sigla, conta, fonte)


@then("enviar a planilha com a data de hoje gera a prévia")
def data_de_hoje(client):
    from tests import tempo

    html = _enviar(client, tempo.hoje().isoformat(),
                   "banco;agencia;conta;fonte;conta_corrente;aplicacao\n968;1;HOJE;500;1,00;0,00\n")
    assert 'data-testid="resumo-posicao"' in html, html[:400]


@then(parsers.parse('enviar a planilha "{nome}" informa "{texto}"'))
def extensao(client, nome, texto):
    resp = client.post("/posicao-contabil/importar", data={"data_import": "1997-03-01"},
                       files={"arquivo": (nome, b"banco;agencia\n", "text/plain")},
                       headers={"Accept": "text/html"})
    assert texto in html_mod.unescape(resp.text)


@then(parsers.parse('enviar a planilha sem a coluna "{coluna}" informa "{texto}"'))
def sem_coluna(client, coluna, texto):
    cab = [c for c in "banco;agencia;conta;fonte;conta_corrente;aplicacao".split(";") if c != coluna]
    assert texto in _enviar(client, "1997-03-01", ";".join(cab) + "\n")


@then("a prévia mostra o valor zero da conta corrente")
def previa_zero(contexto):
    assert ">0.00<" in contexto["html"].replace(" ", "").replace("\n", ""), contexto["html"][-1500:]


@given(parsers.parse('{n:d} posições do banco "{banco}" em {dia} e uma inativa'))
def muitas(n, banco, dia):
    from fluxocaixa.services.posicao_contabil_service import LinhaPosicao, importar_dia

    d = _dia(dia)
    linhas = [LinhaPosicao(cod_banco=banco, num_agencia="1", num_conta=f"M{i:02d}", cod_fonte="500",
                           val_conta_corrente=Decimal("1"), val_aplicacao=Decimal("0"), numero=i)
              for i in range(n + 1)]
    importar_dia(d, d.year, linhas)
    importar_dia(d, d.year, linhas[:-1])  # a última fica inativa


@then(parsers.parse('a consulta tem {paginas:d} páginas, total "{total}" e não mostra a linha inativa'))
def consulta_paginada(contexto, paginas, total):
    h = contexto["html"]
    assert f"Página 1 de {paginas}" in h, h[-800:]
    trecho = h[h.index('data-testid="total-posicao"'):][:80]
    assert total in trecho, trecho
    assert "Inativa<" not in h
