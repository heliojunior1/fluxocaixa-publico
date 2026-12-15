"""Steps BDD — sobreposição de regras antes de salvar (automacao-lancamentos R34–R37).

Change avisar-sobreposicao-antes-de-salvar. Exercícios-ilha 2211/2212,
sistema SIS17, qualificadores 7.17.x. Massa fictícia.
"""
import json
import re
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import criar_fonte_fake, fonte_por_nome, garantir_conector_fake
from .conftest_regra import garantir_qualificador, garantir_termos_padrao, sistema_por_sigla

scenarios("../automacao-lancamentos/sobreposicao_ao_salvar.feature")

SIGLA = "SIS17"
OUTUBRO = [
    {"natureza": "11120000", "ug": "999001", "valor": "100.00"},
    {"natureza": "11120001", "ug": "999002", "valor": "200.00"},
    {"natureza": "22220000", "ug": "999003", "valor": "300.00"},
]
JULHO = [{"natureza": "55550000", "ug": "999005", "valor": "50.00"}]


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        EtlStaging,
        ClassificacaoRodada,
        FonteExtracao,
        RegraClassificacao,
        Classificacao,
        Qualificador,
        SistemaExterno,
    )

    sessao = _db().session
    sessao.rollback()
    sistema = SistemaExterno.query.filter_by(txt_sigla=SIGLA).first()
    if sistema is not None:
        for m in Classificacao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            ClassificacaoRodada.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            sessao.delete(m)
        fontes = [f.seq_fonte_extracao for f in FonteExtracao.query.filter_by(
            seq_sistema_origem=sistema.seq_sistema_origem).all()]
        if fontes:
            EtlStaging.query.filter(EtlStaging.seq_fonte_extracao.in_(fontes)).delete(
                synchronize_session=False)
    sessao.flush()
    Qualificador.query.filter(Qualificador.num_qualificador.like("7.17.%")).delete(
        synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


def _semear(linhas, ano, mes):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao

    garantir_conector_fake()
    sistema_por_sigla(SIGLA)
    nome = "Fonte SIS17 BDD"
    fonte = fonte_por_nome(nome) or criar_fonte_fake(nome, sigla_sistema=SIGLA)
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ano, mes, 10),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ano, mes, 10), dat_janela_fim=date(ano, mes, 10))
    _db().session.add(execucao)
    _db().session.flush()
    for linha in linhas:
        _db().session.add(EtlStaging(
            seq_fonte_extracao=fonte.seq_fonte_extracao,
            seq_execucao_extracao=execucao.seq_execucao_extracao,
            num_ano_exercicio=ano, dat_referencia=date(ano, mes, 10),
            val_referencia=Decimal(linha["valor"]), json_atributos=dict(linha),
            ind_status_processamento='0'))
    _db().session.commit()


def _itens(contexto, r1, r2, segundo_invertido=False, seqs=(None, None)):
    itens = []
    for n, (regra, inv) in enumerate(((r1, False), (r2, segundo_invertido))):
        item = {"seq_qualificador": contexto["quals"][n], "txt_regra": regra,
                "ind_inversao_sinal": "1" if inv else "0"}
        if seqs[n]:
            item["seq_item_mapeamento"] = seqs[n]
        itens.append(item)
    return itens


def _incluir(contexto, ano, itens, confirmado=False):
    dados = {
        "num_ano_exercicio": str(ano),
        "seq_sistema_origem": str(sistema_por_sigla(SIGLA).seq_sistema_origem),
        "dsc_mapeamento": f"BDD17 {ano}",
        "itens_raw": json.dumps(itens),
    }
    if confirmado:
        dados["confirmado"] = "true"
    contexto["ultimo_pedido"] = ("/mapeamentos/salvar", dados)
    contexto["resp"] = contexto["cliente"].post("/mapeamentos/salvar", data=dados)


def _mapeamento(ano):
    from fluxocaixa.models import Classificacao

    _db().session.expire_all()
    return Classificacao.query.filter_by(
        num_ano_exercicio=ano, ind_status='A',
        seq_sistema_origem=sistema_por_sigla(SIGLA).seq_sistema_origem).first()


# --- Dado -----------------------------------------------------------------------

@given("que estou autenticado como administrador na tela")
def admin(app, client, contexto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    client.headers.update({"Accept": "text/html"})
    client.follow_redirects = False
    contexto["cliente"] = client


@given("os termos de regra padrão cadastrados")
def termos(app):
    garantir_termos_padrao()


@given("dois qualificadores folha do exercício 2211")
def qualificadores(contexto):
    contexto["quals"] = [garantir_qualificador("7.17.1", "Receita BDD17 A").seq_qualificador,
                         garantir_qualificador("7.17.2", "Receita BDD17 B").seq_qualificador]


@given(parsers.parse('o sistema "SIS17" com linhas na staging de {ano:d} em julho e outubro'))
def staging(ano):
    _semear(JULHO, ano, 7)
    _semear(OUTUBRO, ano, 10)


@given(parsers.parse('o mapeamento de {ano:d} gravado com os itens "{r1}" e "{r2}"'))
def gravado(contexto, ano, r1, r2):
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    m = criar_mapeamento(num_ano_exercicio=ano,
                         seq_sistema_origem=sistema_por_sigla(SIGLA).seq_sistema_origem,
                         dsc_mapeamento=f"BDD17 {ano}", itens=_itens(contexto, r1, r2))
    contexto["seq_mapeamento"] = m.seq_mapeamento
    contexto["regras"] = (r1, r2)
    contexto["seq_itens"] = [i.seq_item_mapeamento for i in sorted(
        m.itens, key=lambda i: i.seq_item_mapeamento)]


@given("que a verificação de sobreposição estoura o tempo")
def estoura(monkeypatch):
    from fluxocaixa.services.regra import sobreposicao

    monkeypatch.setattr(sobreposicao, "TETO_SEGUNDOS", -1)


# --- Quando ---------------------------------------------------------------------

@when(parsers.parse('incluo pela tela o mapeamento de {ano:d} com os itens "{r1}" e "{r2}" com o segundo invertido'))
def inclui_invertido(contexto, ano, r1, r2):
    _incluir(contexto, ano, _itens(contexto, r1, r2, segundo_invertido=True))


@when(parsers.parse('incluo pela tela o mapeamento de {ano:d} com os itens "{r1}" e "{r2}"'))
def inclui(contexto, ano, r1, r2):
    _incluir(contexto, ano, _itens(contexto, r1, r2))


@when("confirmo a inclusão")
def confirma(contexto):
    url, dados = contexto["ultimo_pedido"]
    contexto["resp"] = contexto["cliente"].post(url, data=dict(dados, confirmado="true"))


def _alterar(contexto, dsc, regras):
    seq = contexto["seq_mapeamento"]
    dados = {
        "seq_sistema_origem": str(sistema_por_sigla(SIGLA).seq_sistema_origem),
        "num_ano_exercicio": "2211", "dsc_mapeamento": dsc,
        "itens_raw": json.dumps(_itens(contexto, *regras, seqs=contexto["seq_itens"])),
    }
    contexto["resp"] = contexto["cliente"].post(f"/mapeamentos/salvar/{seq}", data=dados)


@when("altero pela tela só a descrição do mapeamento de 2211")
def altera_descricao(contexto):
    _alterar(contexto, "BDD17 2211 nova descrição", contexto["regras"])


@when(parsers.parse('altero pela tela a regra do segundo item para "{regra}"'))
def altera_regra(contexto, regra):
    _alterar(contexto, "BDD17 2211 nova descrição", (contexto["regras"][0], regra))


# --- Então ----------------------------------------------------------------------

def _html(contexto):
    resp = contexto["resp"]
    assert resp.status_code == 200, (resp.status_code, resp.headers.get("location"))
    return resp.text


@then(parsers.parse("a tela pede confirmação com {n:d} par de sobreposição"))
def pede_confirmacao(contexto, n):
    html = _html(contexto)
    assert 'data-testid="faixa-sobreposicao"' in html, html[:500]
    assert html.count('data-testid="par-sobreposicao"') == n


@then(parsers.parse('o aviso diz "{trecho}"'))
def aviso_diz(contexto, trecho):
    import html as html_mod

    texto = html_mod.unescape(_html(contexto))
    assert trecho in texto, texto[texto.find('faixa-sobreposicao'):][:1500]


@then("o aviso explica que no processamento essas linhas ficam em erro")
def aviso_erro(contexto):
    assert "ficam em erro" in _html(contexto)


@then(parsers.parse("o formulário reaparece com os {n:d} itens preenchidos"))
def formulario(contexto, n):
    casado = re.search(r'<script type="application/json" id="regras-estado">(.*?)</script>',
                       _html(contexto), re.S)
    assert casado, "estado do formulário ausente"
    assert len(json.loads(casado.group(1))) == n


@then(parsers.parse("o mapeamento de {ano:d} não existe"))
def nao_existe(ano):
    assert _mapeamento(ano) is None


@then(parsers.parse("o mapeamento de {ano:d} existe com {n:d} itens"))
def existe(contexto, ano, n):
    resp = contexto["resp"]
    assert resp.status_code in (302, 303), (resp.status_code, resp.text[:800])
    m = _mapeamento(ano)
    assert m is not None
    assert len([i for i in m.itens if i.ind_status == 'A']) == n


@then("a alteração é gravada sem pedir confirmação")
def gravada(contexto):
    resp = contexto["resp"]
    assert resp.status_code in (302, 303), (resp.status_code, resp.text[:800])
    assert _mapeamento(2211).dsc_mapeamento == "BDD17 2211 nova descrição"


@then(parsers.parse('a tela avisa "{texto}"'))
def avisa(contexto, texto):
    html = _html(contexto)
    assert texto in html
    assert 'data-testid="faixa-sobreposicao"' in html


@then("o formulário reaparece com os identificadores dos itens gravados")
def ids_preservados(contexto):
    casado = re.search(r'<script type="application/json" id="regras-estado">(.*?)</script>',
                       _html(contexto), re.S)
    estado = json.loads(casado.group(1))
    assert [i["seq_item_mapeamento"] for i in estado] == contexto["seq_itens"]


class _ConsultaQueFalhaNoCount:
    """Envolve a consulta da staging: a contagem da regra do item alterado
    levanta o erro (simula literal que não converte no PostgreSQL)."""

    def __init__(self, consulta, erro):
        self.consulta, self.erro = consulta, erro

    def filter(self, *a, **k):
        return _ConsultaQueFalhaNoCount(self.consulta.filter(*a, **k), self.erro)

    def with_entities(self, *a, **k):
        if a and str(a[0]).startswith("count"):
            raise self.erro("SELECT", {}, Exception("simulado"))
        return self.consulta.with_entities(*a, **k)


def _falhar(monkeypatch, erro, alvo):
    from fluxocaixa.services.regra import sobreposicao

    if alvo == "count":
        base = sobreposicao._base
        monkeypatch.setattr(sobreposicao, "_base",
                            lambda *a, **k: _ConsultaQueFalhaNoCount(base(*a, **k), erro))
    else:
        def interseccoes(*_a, **_k):
            raise erro("SELECT", {}, Exception("simulado"))
        monkeypatch.setattr(sobreposicao, "_interseccoes", interseccoes)


@given("que a regra do item falha nos dados da staging")
def regra_falha(monkeypatch):
    from sqlalchemy.exc import DataError

    _falhar(monkeypatch, DataError, "count")


@given("que o banco fica indisponível na verificação")
def banco_fora(monkeypatch):
    from sqlalchemy.exc import OperationalError

    monkeypatch.undo()
    _falhar(monkeypatch, OperationalError, "interseccoes")


@when(parsers.parse("altero pela tela o mapeamento inexistente {seq:d}"))
def altera_inexistente(contexto, seq):
    contexto["resp"] = contexto["cliente"].post(f"/mapeamentos/salvar/{seq}", data={
        "seq_sistema_origem": str(sistema_por_sigla(SIGLA).seq_sistema_origem),
        "num_ano_exercicio": "2211", "dsc_mapeamento": "x",
        "itens_raw": json.dumps(_itens(contexto, "Natureza começa com '1112'",
                                       "Unidade Gestora = '999001'"))})


@then(parsers.parse('a tela recusa com "{trecho}"'))
def recusa(contexto, trecho):
    resp = contexto["resp"]
    assert resp.status_code in (302, 303), (resp.status_code, resp.text[:500])
    seguinte = contexto["cliente"].get(resp.headers["location"])
    import html as html_mod

    assert trecho in html_mod.unescape(seguinte.text)


@then("a resposta não é erro interno")
def sem_500(contexto):
    assert contexto["resp"].status_code != 500
