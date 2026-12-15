"""Steps BDD — conferência de totais da extração (extracao-configuravel R30).

Change conferir-totais-da-extracao. Ilha 2281, sistema SIS24, banco externo
SQLite em `tmp_path` (dentro da raiz de extração da suíte). Massa fictícia.
"""
import html as html_mod
from datetime import date

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import garantir_sistema_origem

scenarios("../extracao-configuravel/conferencia_totais.feature")

ANO, SIGLA = 2281, "SIS24"
QUERY = "SELECT data, valor, natureza FROM lanc_ext WHERE data BETWEEN :data_inicio AND :data_fim"
QUERY_TOTAIS = ("SELECT CAST(strftime('%m', data) AS INTEGER) AS mes, SUM(valor) AS total "
                "FROM lanc_ext WHERE strftime('%Y', data) = '2281' GROUP BY 1")
LAYOUT = {"campos": [{"caminho": "data", "destino": "dat_saldo"},
                     {"caminho": "valor", "destino": "val_saldo"}], "capturar_atributos": True}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao, ClassificacaoRodada, FonteExtracao

    sessao = _db().session
    sessao.rollback()
    for fonte in FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("Fonte SIS24%")).all():
        ClassificacaoRodada.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
        EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
        ExecucaoExtracao.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
        fonte.ind_status = 'I'
        fonte.nom_fonte = f"{fonte.nom_fonte} (removida {fonte.seq_fonte_extracao})"
    sessao.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


@given(parsers.parse("um banco externo com lançamentos de junho de {ano:d} somando 30,00"))
def banco(contexto, tmp_path, ano):
    import sqlalchemy as sa

    url = f"sqlite:///{tmp_path / 'origem24.db'}"
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE lanc_ext (data TEXT, valor NUMERIC, natureza TEXT)"))
        conn.execute(sa.text("INSERT INTO lanc_ext VALUES (:d, :v, '11')"),
                     [{"d": f"{ano}-06-10", "v": 10}, {"d": f"{ano}-06-15", "v": 20}])
    eng.dispose()
    contexto["url"] = url


@given(parsers.parse("um lançamento de 5,00 na origem fora da janela da extração, em junho de {ano:d}"))
def fora_da_janela(contexto, ano):
    import sqlalchemy as sa

    eng = sa.create_engine(contexto["url"])
    with eng.begin() as conn:
        conn.execute(sa.text("INSERT INTO lanc_ext VALUES (:d, 5, '11')"), {"d": f"{ano}-06-25"})
    eng.dispose()


def _fonte(contexto, query_totais):
    from fluxocaixa.services.extracao_service import criar_fonte

    garantir_sistema_origem(SIGLA)
    config = {"url_conexao": contexto["url"], "query": QUERY, "cod_banco": "001"}
    if query_totais:
        config["query_totais"] = query_totais
    contexto["fonte"] = criar_fonte(
        nom_fonte="Fonte SIS24 SQL", cod_tipo_conector="BANCO_SQL", sigla_sistema=SIGLA,
        json_config=config, json_layout=LAYOUT, cod_destino="LANCAMENTO").seq_fonte_extracao


@given(parsers.parse('uma fonte SQL de lançamentos do "{sigla}" com a consulta de totais'))
def fonte_com_totais(contexto, sigla):
    _fonte(contexto, QUERY_TOTAIS)


@given(parsers.parse('uma fonte SQL de lançamentos do "{sigla}" sem a consulta de totais'))
def fonte_sem_totais(contexto, sigla):
    _fonte(contexto, None)


@given(parsers.parse('uma fonte SQL de lançamentos do "{sigla}" com uma consulta de totais inválida'))
def fonte_totais_invalida(contexto, sigla):
    _fonte(contexto, "SELECT mes, total FROM tabela_que_nao_existe")


def _extrair(contexto, inicio, fim):
    from fluxocaixa.services.extracao_service import executar_fonte, montar_janela

    contexto["extracao"] = executar_fonte(contexto["fonte"], montar_janela(inicio, fim))


@when(parsers.parse("extraio junho de {ano:d}"))
def extrai_junho(contexto, ano):
    _extrair(contexto, date(ano, 6, 1), date(ano, 6, 30))


@when(parsers.parse("extraio de {d1:d}/{m1:d}/{a1:d} a {d2:d}/{m2:d}/{a2:d}"))
def extrai_periodo(contexto, d1, m1, a1, d2, m2, a2):
    _extrair(contexto, date(a1, m1, d1), date(a2, m2, d2))


@then(parsers.parse('a extração termina em "{status}"'))
def extracao(contexto, status):
    assert contexto["extracao"].cod_status == status, contexto["extracao"].txt_detalhe_erros


def _conferencias(contexto, ano):
    from fluxocaixa.models import ClassificacaoRodada

    _db().session.expire_all()
    return ClassificacaoRodada.query.filter_by(seq_fonte_extracao=contexto["fonte"],
                                              cod_tipo_execucao="CONFERENCIA",
                                              num_ano_exercicio=ano).all()


@then(parsers.parse('há uma conferência de {mes:d}/{ano:d} em "{status}" com "{texto}"'))
def conferencia(contexto, mes, ano, status, texto):
    linhas = _conferencias(contexto, ano)
    assert [(e.num_mes, e.cod_status, e.txt_detalhe_erros) for e in linhas] == [(mes, status, texto)]


@then(parsers.parse("não há conferência de {ano:d}"))
def sem_conferencia(contexto, ano):
    assert _conferencias(contexto, ano) == []


@then(parsers.parse("a tela de execuções mostra a divergência de {mes:d}/{ano:d}"))
def tela(client, mes, ano):
    html = html_mod.unescape(client.get("/mapeamentos/execucoes").text)
    assert 'data-testid="bloco-divergencias"' in html
    assert f"{mes:02d}/{ano}: origem 35.00 × staging 30.00" in html


# --- cenários da revisão ----------------------------------------------------------

QUERY_TOTAIS_JANELA = ("SELECT CAST(strftime('%m', data) AS INTEGER) AS mes, SUM(valor) AS total "
                       "FROM lanc_ext WHERE data BETWEEN :data_inicio AND :data_fim GROUP BY 1")


@given(parsers.re(r"um lançamento de (?P<valor>[\d,]+) na origem fora da janela da extração, em junho de (?P<ano>\d+)"))
def fora_da_janela_valor(contexto, valor, ano):
    import sqlalchemy as sa

    eng = sa.create_engine(contexto["url"])
    with eng.begin() as conn:
        conn.execute(sa.text("INSERT INTO lanc_ext VALUES (:d, :v, '11')"),
                     {"d": f"{ano}-06-25", "v": float(valor.replace(",", "."))})
    eng.dispose()


@given(parsers.parse('uma fonte SQL de lançamentos do "{sigla}" com a consulta de totais pela janela'))
def fonte_totais_janela(contexto, sigla):
    _fonte(contexto, QUERY_TOTAIS_JANELA)


@then(parsers.parse('a última conferência de {mes:d}/{ano:d} está em "{status}"'))
def ultima(contexto, mes, ano, status):
    linhas = sorted(_conferencias(contexto, ano), key=lambda e: e.seq_execucao_mapeamento)
    assert linhas and (linhas[-1].num_mes, linhas[-1].cod_status) == (mes, status), \
        [(e.num_mes, e.cod_status, e.txt_detalhe_erros) for e in linhas]


@then("a tela de execuções não mostra divergência")
def sem_divergencia(client):
    assert "Fonte SIS24 SQL ·" not in html_mod.unescape(client.get("/mapeamentos/execucoes").text)


@given(parsers.parse('outra fonte do "{sigla}" com 100,00 de staging em junho de {ano:d}'))
def outra_fonte(contexto, sigla, ano):
    from decimal import Decimal

    from fluxocaixa.models import EtlStaging, ExecucaoExtracao

    from ..conftest_extracao import criar_fonte_fake, garantir_conector_fake

    garantir_conector_fake()
    garantir_sistema_origem(sigla)
    fonte = criar_fonte_fake("Fonte SIS24 outra", sigla_sistema=sigla)
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ano, 6, 1),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ano, 6, 1), dat_janela_fim=date(ano, 6, 1))
    _db().session.add(execucao)
    _db().session.flush()
    _db().session.add(EtlStaging(
        seq_fonte_extracao=fonte.seq_fonte_extracao,
        seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=ano,
        dat_referencia=date(ano, 6, 12), val_referencia=Decimal("100.00"),
        json_atributos={"natureza": "11"}, ind_status_processamento='0'))
    _db().session.commit()


@then(parsers.parse('a tela filtrada pelo sistema "{sigla}" e a situação "{situacao}" mostra a conferência da fonte'))
def tela_filtrada(client, sigla, situacao):
    from .conftest_regra import sistema_por_sigla

    html = html_mod.unescape(client.get("/mapeamentos/execucoes", params={
        "sistema": sistema_por_sigla(sigla).seq_sistema_origem, "situacao": situacao}).text)
    assert "Fonte SIS24 SQL" in html and "AVISO" in html


@when(parsers.parse('cadastro uma fonte SQL do "{sigla}" com a consulta de totais "{consulta}"'))
def fonte_dml(contexto, sigla, consulta):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        _fonte(contexto, consulta)
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@then("o cadastro da fonte é recusado")
def recusado(contexto):
    assert contexto["recusa"], "a consulta de totais com DML foi aceita"


@given(parsers.parse('uma fonte SQL de lançamentos do "{sigla}" que informa o exercício {exercicio:d} em janeiro de {ano:d}'))
def fonte_exercicio(contexto, sigla, exercicio, ano):
    import sqlalchemy as sa

    from fluxocaixa.services.extracao_service import criar_fonte

    eng = sa.create_engine(contexto["url"])
    with eng.begin() as conn:
        conn.execute(sa.text("INSERT INTO lanc_ext VALUES (:d, 7, '11')"), {"d": f"{ano}-01-05"})
    eng.dispose()
    garantir_sistema_origem(sigla)
    layout = dict(LAYOUT, campos=LAYOUT["campos"] + [{"caminho": "exercicio",
                                                      "destino": "num_ano_exercicio"}])
    contexto["fonte"] = criar_fonte(
        nom_fonte="Fonte SIS24 SQL", cod_tipo_conector="BANCO_SQL", sigla_sistema=sigla,
        json_config={"url_conexao": contexto["url"], "cod_banco": "001",
                     "query": f"SELECT data, valor, natureza, {exercicio} AS exercicio FROM lanc_ext "
                              "WHERE data BETWEEN :data_inicio AND :data_fim",
                     "query_totais": QUERY_TOTAIS},
        json_layout=layout, cod_destino="LANCAMENTO").seq_fonte_extracao


@when(parsers.parse("extraio janeiro de {ano:d}"))
def extrai_janeiro(contexto, ano):
    _extrair(contexto, date(ano, 1, 1), date(ano, 1, 31))
