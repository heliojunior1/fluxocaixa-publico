"""Steps BDD — conferência da regra num mês (automacao-lancamentos R29–R32).

Change validar-regra-com-previa-completa. Exercício-ilha 2207 (2208/2209 nas
bordas), sistemas SIS16/SIS16B, filtros "BDD16 …". Massa fictícia.
"""
import json
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import criar_fonte_fake, fonte_por_nome, garantir_conector_fake
from ..conftest_permissoes import criar_usuario_com_perfil
from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

scenarios("../automacao-lancamentos/conferencia_regra.feature")

ANO = 2207
SISTEMAS = ("SIS16", "SIS16B")
JULHO = [
    {"natureza": "11120000", "ug": "999001", "valor": "100.00"},
    {"natureza": "11120001", "ug": "999002", "valor": "200.00"},
    {"natureza": "22220000", "ug": "999001", "valor": "300.00"},
    {"natureza": "11129999", "ug": "999001", "valor": "10.00"},
]
AGOSTO = [{"natureza": "11120005", "ug": "999003", "valor": "50.00"}]
QUE_CASA = {"natureza": "11128888", "ug": "999009", "valor": "7.00"}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        EtlStaging,
        ClassificacaoRodada,
        FiltroRegra,
        FonteExtracao,
        RegraClassificacao,
        Classificacao,
        Qualificador,
        SistemaExterno,
    )
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico

    sessao = _db().session
    sessao.rollback()
    for m in Classificacao.query.filter(Classificacao.dsc_mapeamento.like("BDD16%")).all():
        ClassificacaoRodada.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        sessao.delete(m)
    sessao.flush()
    Qualificador.query.filter(Qualificador.num_qualificador == "7.16.1").delete(
        synchronize_session=False)
    ExercicioHistorico.query.filter(ExercicioHistorico.num_ano_exercicio == ANO).delete(
        synchronize_session=False)
    Exercicio.query.filter(Exercicio.num_ano_exercicio == ANO).delete(
        synchronize_session=False)
    sistemas = [s.seq_sistema_origem for s in SistemaExterno.query.filter(
        SistemaExterno.txt_sigla.in_(SISTEMAS)).all()]
    if sistemas:
        fontes = [f.seq_fonte_extracao for f in FonteExtracao.query.filter(
            FonteExtracao.seq_sistema_origem.in_(sistemas)).all()]
        if fontes:
            EtlStaging.query.filter(EtlStaging.seq_fonte_extracao.in_(fontes)).delete(
                synchronize_session=False)
    FiltroRegra.query.filter(FiltroRegra.dsc_filtro.like("BDD16%")).delete(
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


def _semear(sigla, linhas, ano=ANO, mes=7, ano_data=None, nome=None, inclusao=None):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao

    from ..conftest_extracao import garantir_sistema_origem

    garantir_conector_fake()
    garantir_sistema_origem(sigla)
    nome = nome or f"Fonte {sigla} BDD16"
    ano_data = ano_data or ano
    fonte = fonte_por_nome(nome) or criar_fonte_fake(nome, sigla_sistema=sigla)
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
            num_ano_exercicio=ano, dat_referencia=date(ano_data, mes, 10),
            val_referencia=Decimal(linha["valor"]), json_atributos=dict(linha),
            ind_status_processamento='0', **({"dat_inclusao": inclusao} if inclusao else {})))
    _db().session.commit()


def _item(regra, inversao=False):
    return {"seq_qualificador": None, "txt_regra": regra,
            "ind_inversao_sinal": "1" if inversao else "0"}


def _conferir(contexto, itens, posicao=0, mes=None, ano=ANO, **kw):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.regra.conferencia import (
        ConferenciaIndisponivelError,
        conferir_regra,
    )
    from fluxocaixa.services.validacao import RegraNegocioError

    contexto["lancamentos_antes"] = Movimento.query.count()
    contexto["recusa"] = contexto["indisponivel"] = contexto["resultado"] = None
    try:
        contexto["resultado"] = conferir_regra(
            itens, posicao, sistema_por_sigla("SIS16").seq_sistema_origem, ano, mes, **kw)
    except ConferenciaIndisponivelError as exc:
        contexto["indisponivel"] = exc.mensagem
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


# --- Dado -----------------------------------------------------------------------

@given("que estou autenticado como administrador")
def admin(app, client, contexto, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    contexto["cliente"] = client


@given("os termos de regra padrão cadastrados")
def termos(app):
    garantir_termos_padrao()


@given(parsers.parse('o sistema de origem "{sigla}" com linhas na staging de {ano:d}'))
def staging(sigla, ano):
    _semear(sigla, JULHO, ano, 7)
    _semear(sigla, AGOSTO, ano, 8)


@given(parsers.parse('uma linha que casa do sistema "{sigla}" em 2207-07'))
def outro_sistema(sigla):
    _semear(sigla, [QUE_CASA])


@given(parsers.parse('uma linha que casa de "SIS16" no exercício {ano:d} com data em 2207-07'))
def outro_exercicio(ano):
    _semear("SIS16", [QUE_CASA], ano=ano, ano_data=ANO)


@given('uma linha que casa de "SIS16" com valor zero em 2207-07')
def valor_zero():
    _semear("SIS16", [dict(QUE_CASA, valor="0.00")])


@given(parsers.parse('o filtro "{dsc}" com a regra "{txt}"'))
def filtro(contexto, dsc, txt):
    from fluxocaixa.services import filtro_regra_service

    contexto["filtro"] = filtro_regra_service.criar(dsc, txt).seq_filtro_regra


@given("que estou autenticado como usuário só de consulta na tela")
def consulta(app, contexto):
    from fastapi.testclient import TestClient

    login, senha, _ = criar_usuario_com_perfil("CONSULTA")
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["cliente"] = tc


# --- Quando ---------------------------------------------------------------------

@when(parsers.parse('confiro a regra "{regra}" com inversão no mês "{mes}"'))
def confere_invertido(contexto, regra, mes):
    _conferir(contexto, [_item(regra, inversao=True)], mes=mes)


@when(parsers.parse('confiro a regra "{regra}" no mês "{mes}"'))
def confere(contexto, regra, mes):
    _conferir(contexto, [_item(regra)], mes=mes)


@when(parsers.parse('confiro a regra "{regra}" sem mês'))
def confere_sem_mes(contexto, regra):
    _conferir(contexto, [_item(regra)])


@when(parsers.parse('confiro a regra "{regra}" no exercício {ano:d} sem mês'))
def confere_outro_ano(contexto, regra, ano):
    _conferir(contexto, [_item(regra)], ano=ano)


@when(parsers.parse('confiro o primeiro de dois itens com "{r1}" e "{r2}" com inversão no mês "{mes}"'))
def confere_par_invertido(contexto, r1, r2, mes):
    _conferir(contexto, [_item(r1), _item(r2, inversao=True)], mes=mes)


@when(parsers.parse('confiro o primeiro de dois itens com "{r1}" e "{r2}" no mês "{mes}"'))
def confere_par(contexto, r1, r2, mes):
    _conferir(contexto, [_item(r1), _item(r2)], mes=mes)


@when(parsers.parse('confiro a regra que cita o filtro "{dsc}" no mês "{mes}"'))
def confere_filtro(contexto, dsc, mes):
    _conferir(contexto, [_item(f"<F>{contexto['filtro']}</F>")], mes=mes)


@when('confiro a regra "" no mês "2207-07"')
def confere_vazia(contexto):
    _conferir(contexto, [_item("")], mes="2207-07")


@when(parsers.parse("confiro o item da posição {pos:d}"))
def confere_posicao(contexto, pos):
    _conferir(contexto, [_item("Natureza começa com '1112'")], posicao=pos)


@when(parsers.parse('confiro a regra "{regra}" com o teto de tempo já estourado'))
def confere_estourado(contexto, regra):
    _conferir(contexto, [_item(regra)], mes="2207-07", teto_segundos=-1)


@when(parsers.parse('confiro pela tela a regra "{regra}" no mês "{mes}"'))
def confere_tela(contexto, regra, mes):
    contexto["resp"] = contexto["cliente"].post("/mapeamentos/conferir-regra", data={
        "itens_raw": json.dumps([_item(regra)]), "posicao": "0",
        "seq_sistema_origem": str(sistema_por_sigla("SIS16").seq_sistema_origem),
        "num_ano_exercicio": str(ANO), "mes": mes}, headers={"Accept": "application/json"})


# --- Então ----------------------------------------------------------------------

@then(parsers.parse('a conferência é válida com {n:d} registros e valor total "{valor}"'))
def valida(contexto, n, valor):
    r = contexto["resultado"]
    assert r and r["situacao"] == "VALIDA" and not r["sem_dados"], r
    assert (r["quantidade"], r["valor_total"]) == (n, valor), r


@then(parsers.parse('a amostra vem ordenada pelos valores "{valores}"'))
def amostra(contexto, valores):
    assert [a["val_referencia"] for a in contexto["resultado"]["amostra"]] == valores.split(", ")


@then("a última carga da staging é informada")
def ultima_carga(contexto):
    assert contexto["resultado"]["ultima_carga"]


@then("a última carga da staging não é informada")
def sem_ultima_carga(contexto):
    assert contexto["resultado"]["ultima_carga"] is None


@then("nenhuma linha da staging teve o status alterado")
def staging_intacta():
    from fluxocaixa.models import EtlStaging

    _db().session.expire_all()
    assert all(ln.ind_status_processamento == '0' for ln in EtlStaging.query.filter(
        EtlStaging.num_ano_exercicio == ANO).all())


@then("nenhum lançamento foi criado")
def sem_lancamento(contexto):
    from fluxocaixa.models import Movimento

    assert Movimento.query.count() == contexto["lancamentos_antes"]


@then(parsers.parse('o mês conferido é "{mes}"'))
def mes_conferido(contexto, mes):
    assert contexto["resultado"]["mes"] == mes, contexto["resultado"]


@then(parsers.parse('os meses com dados são "{meses}"'))
def meses(contexto, meses):
    assert contexto["resultado"]["meses_com_dados"] == [int(m) for m in meses.split(", ")]


@then(parsers.parse('a conferência diz sem dados no mês "{mes}"'))
def sem_dados_mes(contexto, mes):
    r = contexto["resultado"]
    assert r["sem_dados"] and r["mes"] == mes and r["quantidade"] is None, r


@then("a conferência diz sem dados sem mês")
def sem_dados(contexto):
    r = contexto["resultado"]
    assert r["sem_dados"] and r["mes"] is None and r["meses_com_dados"] == [], r


@then(parsers.parse('há sobreposição de {n:d} registros com valor "{valor}" com o segundo item'))
def sobreposicao(contexto, n, valor):
    pares = contexto["resultado"]["sobreposicoes"]
    assert [(p["linhas"], p["valor"]) for p in pares] == [(n, valor)], pares


@then("não há sobreposição")
def sem_sobreposicao(contexto):
    r = contexto["resultado"]
    assert r["situacao"] == "VALIDA" and r["quantidade"] == 3 and r["sobreposicoes"] == [], r


@then(parsers.parse('a conferência é inválida com motivo contendo "{trecho}"'))
def invalida(contexto, trecho):
    r = contexto["resultado"]
    assert r["situacao"] == "INVALIDA" and trecho in r["motivo"], r


@then(parsers.parse('recebo a recusa "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto["recusa"] == mensagem, contexto


@then(parsers.parse('a conferência fica indisponível com "{mensagem}"'))
def indisponivel(contexto, mensagem):
    assert contexto["indisponivel"] == mensagem


@then(parsers.parse("a resposta da tela traz {n:d} registros"))
def tela(contexto, n):
    resp = contexto["resp"]
    assert resp.status_code == 200, resp.text
    assert resp.json()["quantidade"] == n


@then("a tela recusa por permissão")
def tela_recusa(contexto):
    assert contexto["resp"].status_code in (302, 303, 403), contexto["resp"].status_code


# --- cenários da revisão ----------------------------------------------------------

@given(parsers.parse('uma segunda fonte de "SIS16" com uma linha que casa em 2207-07'))
def segunda_fonte():
    _semear("SIS16", [QUE_CASA], nome="Fonte SIS16 BDD16 segunda")


@given(parsers.parse('uma linha que casa de "SIS16" com valor "{valor}" em 2207-07'))
def linha_valor(valor):
    _semear("SIS16", [dict(QUE_CASA, valor=valor)])


@given(parsers.parse("a amostra limitada a {n:d} registros"))
def amostra_limitada(monkeypatch, n):
    from fluxocaixa.services.regra import conferencia

    monkeypatch.setattr(conferencia, "TAMANHO_AMOSTRA", n)


@given(parsers.parse('uma linha do sistema "{sigla}" incluída em 01/01/2300'))
def linha_inclusao(sigla):
    _semear(sigla, [QUE_CASA], inclusao=date(2300, 1, 1))


@then(parsers.parse('a última carga é a maior inclusão das linhas de "{sigla}" em {ano:d}'))
def ultima_do_sistema(contexto, sigla, ano):
    from sqlalchemy import func

    from fluxocaixa.models import EtlStaging, FonteExtracao

    esperado = (_db().session.query(func.max(EtlStaging.dat_inclusao))
                .join(FonteExtracao, FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
                .filter(FonteExtracao.seq_sistema_origem == sistema_por_sigla(sigla).seq_sistema_origem,
                        EtlStaging.num_ano_exercicio == ano).scalar())
    assert contexto["resultado"]["ultima_carga"] == esperado.isoformat()


@when("confiro sem a lista de itens")
def sem_itens(contexto):
    _conferir(contexto, None)


@when("confiro com um item vazio na lista")
def item_vazio(contexto):
    _conferir(contexto, [_item("Natureza = '1'"), {}])


@when("confiro sem o exercício")
def sem_exercicio(contexto):
    _conferir(contexto, [_item("Natureza = '1'")], ano=None)


@when("confiro sem o sistema de origem")
def sem_sistema(contexto):
    from fluxocaixa.services.regra.conferencia import conferir_regra
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        conferir_regra([_item("Natureza = '1'")], 0, None, ANO)
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


def _falhar_leitura(monkeypatch, erro):
    from fluxocaixa.services.regra import conferencia

    def base(*_a, **_k):
        raise erro("SELECT", {}, Exception("simulado"))

    monkeypatch.setattr(conferencia, "_base", base)


@given("que a leitura da staging falha por tipo de dado")
def falha_tipo(monkeypatch):
    from sqlalchemy.exc import DataError

    _falhar_leitura(monkeypatch, DataError)


@given("que a leitura da staging falha por banco indisponível")
def falha_banco(monkeypatch):
    from sqlalchemy.exc import OperationalError

    _falhar_leitura(monkeypatch, OperationalError)


@given("que a conferência está indisponível")
def indisponivel_rota(monkeypatch):
    from fluxocaixa.services.regra.conferencia import ConferenciaIndisponivelError
    from fluxocaixa.web import mapeamentos

    def falha(*_a, **_k):
        raise ConferenciaIndisponivelError()

    monkeypatch.setattr(mapeamentos, "conferir_regra", falha)


@then(parsers.parse('a tela responde 503 com "{mensagem}"'))
def tela_503(contexto, mensagem):
    assert contexto["resp"].status_code == 503
    assert contexto["resp"].json()["detail"] == mensagem


@given(parsers.parse('um mapeamento de "SIS16" em {ano:d} com o exercício fechado'))
def mapeamento_fechado(contexto, ano):
    from fluxocaixa.services.exercicio_service import fechar_exercicio
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from .conftest_regra import garantir_qualificador

    q = garantir_qualificador("7.16.1", "Receita BDD16")
    m = criar_mapeamento(num_ano_exercicio=ano,
                         seq_sistema_origem=sistema_por_sigla("SIS16").seq_sistema_origem,
                         dsc_mapeamento=f"BDD16 {ano}",
                         itens=[{"seq_qualificador": q.seq_qualificador,
                                 "txt_regra": "Natureza começa com '1112'"}])
    contexto["seq_mapeamento"] = m.seq_mapeamento
    fechar_exercicio(ano, "Encerramento BDD16", confirmado=True, user_id=1)


@when("abro o formulário de edição desse mapeamento")
def abre_form(contexto):
    contexto["resp"] = contexto["cliente"].get(f"/mapeamentos/form/{contexto['seq_mapeamento']}")


@then("o formulário não oferece Validar nem Validar todos")
def sem_validar(contexto):
    html = contexto["resp"].text
    assert contexto["resp"].status_code == 200, html[:300]
    assert "const PODE_VALIDAR = false;" in html
    assert '<button type="button" data-testid="validar-todos"' not in html
