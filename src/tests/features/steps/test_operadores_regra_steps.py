"""Steps BDD — operadores é nulo, contém e termina com (automacao-lancamentos R7/R10/R5).

Change ampliar-operadores-da-regra. Exercício-ilha 2213, sistema SIS16C.
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import criar_fonte_fake, fonte_por_nome, garantir_conector_fake
from .conftest_regra import criar_termo, garantir_termos_padrao, sistema_por_sigla, termo_por_nome

scenarios("../automacao-lancamentos/operadores_regra.feature")

ANO, SIGLA = 2213, "SIS16C"
LINHAS = [
    {"natureza": "11120001", "emenda": "E1", "valor": "10.00"},
    {"natureza": "11120100", "emenda": "", "valor": "20.00"},
    {"natureza": "2222%9", "emenda": None, "valor": "30.00"},
    {"natureza": "33330001", "valor": "40.00"},
]


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import EtlStaging, FonteExtracao, SistemaExterno, TermoRegra

    sessao = _db().session
    sessao.rollback()
    sistema = SistemaExterno.query.filter_by(txt_sigla=SIGLA).first()
    if sistema is not None:
        fontes = [f.seq_fonte_extracao for f in FonteExtracao.query.filter_by(
            seq_sistema_origem=sistema.seq_sistema_origem).all()]
        if fontes:
            EtlStaging.query.filter(EtlStaging.seq_fonte_extracao.in_(fontes)).delete(
                synchronize_session=False)
    TermoRegra.query.filter(TermoRegra.nom_termo.like("% Algo")).delete(synchronize_session=False)
    TermoRegra.query.filter(TermoRegra.nom_termo == "Em Aberto").delete()
    sessao.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


@given('os termos de regra padrão e o termo "Código da Emenda" cadastrados')
def termos():
    garantir_termos_padrao()
    if termo_por_nome("Código da Emenda") is None:
        criar_termo("Código da Emenda", "ATRIBUTO", "emenda", "TEXTO")


@given(parsers.parse('linhas na staging de "SIS16C" em {ano:d} com emendas preenchida, vazia, nula e ausente'))
def staging(ano):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao

    garantir_conector_fake()
    sistema_por_sigla(SIGLA)
    fonte = fonte_por_nome("Fonte SIS16C") or criar_fonte_fake("Fonte SIS16C", sigla_sistema=SIGLA)
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ano, 7, 10),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ano, 7, 10), dat_janela_fim=date(ano, 7, 10))
    _db().session.add(execucao)
    _db().session.flush()
    for linha in LINHAS:
        _db().session.add(EtlStaging(
            seq_fonte_extracao=fonte.seq_fonte_extracao,
            seq_execucao_extracao=execucao.seq_execucao_extracao,
            num_ano_exercicio=ano, dat_referencia=date(ano, 7, 10),
            val_referencia=Decimal(linha["valor"]), json_atributos=dict(linha),
            ind_status_processamento='0'))
    _db().session.commit()


@when(parsers.parse('confiro em {ano:d} a regra "{regra}"'))
def confere(contexto, ano, regra):
    from fluxocaixa.services.regra.conferencia import conferir_regra

    contexto["resultado"] = conferir_regra(
        [{"txt_regra": regra}], 0, sistema_por_sigla(SIGLA).seq_sistema_origem, ano, f"{ano}-07")


@then(parsers.parse("a regra seleciona {n:d} registros"))
def seleciona(contexto, n):
    r = contexto["resultado"]
    assert r["situacao"] == "VALIDA", r
    assert r["quantidade"] == n, r


@then(parsers.parse('a regra é inválida com "{trecho}"'))
def invalida(contexto, trecho):
    r = contexto["resultado"]
    assert r["situacao"] == "INVALIDA" and trecho in r["motivo"], r


@when(parsers.parse('monto no builder "{t1}" "{op1}" sem valor negado e "{t2}" "{op2}" "{v2}"'))
def monta(contexto, t1, op1, t2, op2, v2):
    from fluxocaixa.services.regra.builder import montar_regra

    contexto["regra"] = montar_regra([
        {"nom_termo": t1, "operador": op1, "valor": "", "negar": True},
        {"nom_termo": t2, "operador": op2, "valor": v2}], "e")


@then(parsers.parse('a regra montada é "{texto}"'))
def montada(contexto, texto):
    assert contexto["regra"] == texto


@then("reaberta no builder ela volta com 2 linhas, a primeira negada e sem valor")
def reaberta(contexto):
    from fluxocaixa.services.regra.builder import regra_para_builder

    estado = regra_para_builder(contexto["regra"])
    assert estado["modo"] == "builder", estado
    assert [(ln["operador"], ln["valor"], ln["negar"]) for ln in estado["linhas"]] == [
        ("NULO", "", True), ("TERMINA_COM", "00", False)]


@when(parsers.parse('cadastro o termo "{nome}"'))
def cadastra(contexto, nome):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        criar_termo(nome, "ATRIBUTO", "algo", "TEXTO")
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@then(parsers.parse('recebo a recusa do termo "{trecho}"'))
def recusa(contexto, trecho):
    assert contexto["recusa"] and trecho in contexto["recusa"], contexto["recusa"]


@given(parsers.parse('um termo legado "{nome}" gravado antes da regra'))
def legado(contexto, nome):
    from fluxocaixa.models import TermoRegra

    termo = TermoRegra(nom_termo=nome, cod_origem_campo="ATRIBUTO", nom_campo="aberto",
                       cod_tipo="TEXTO", ind_status="A")
    _db().session.add(termo)
    _db().session.commit()
    contexto["termo"] = termo.seq_termo_regra


@when(parsers.parse('altero o tipo do termo "{nome}" sem mudar o nome'))
def altera_legado(contexto, nome):
    from fluxocaixa.services.termo_regra_service import alterar_termo
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        alterar_termo(contexto["termo"], nome, "ATRIBUTO", "aberto", "NUMERO")
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@then("a alteração do termo é aceita")
def aceita(contexto):
    assert contexto["recusa"] is None, contexto["recusa"]


@when(parsers.parse('peço ao builder da tela "{termo}" "{operador}" sem valor com negação'))
def builder_rota(contexto, client, termo, operador):
    contexto["resp"] = client.post("/mapeamentos/validar-regra-builder", data={
        "nom_termo": termo, "operador": operador, "negar": "true"})


@then(parsers.parse('o builder devolve a regra "{texto}"'))
def builder_devolve(contexto, texto):
    dados = contexto["resp"].json()
    assert dados["ok"] is True and dados["txt_regra"] == texto, dados
