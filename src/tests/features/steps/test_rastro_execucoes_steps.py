"""Steps BDD — rastro e filtros das execuções (automacao-lancamentos R50–R51).

Change enriquecer-rastro-e-filtrar-execucoes. Ilhas 2261/2262, sistemas
SIS22/SIS22B, ramo 1.82x. Massa fictícia.
"""
import html as html_mod
import re
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake, garantir_sistema_origem
from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

scenarios("../automacao-lancamentos/rastro_execucoes.feature")

ANOS = (2261, 2262)
SISTEMAS = ("SIS22", "SIS22B")
LAYOUT = {"campos": [{"caminho": "d", "destino": "dat_saldo"},
                     {"caminho": "v", "destino": "val_saldo"}], "capturar_atributos": True}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        EtlStaging,
        ClassificacaoRodada,
        FonteExtracao,
        RegraClassificacao,
        Movimento,
        Classificacao,
        Qualificador,
        SistemaExterno,
    )
    from fluxocaixa.models.exercicio import RecuperacaoExercicio

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like("1.82%"),
                                      Qualificador.num_ano_exercicio.in_(ANOS)).all()
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(
            [q.seq_qualificador for q in quals])).delete(synchronize_session=False)
    for sistema in SistemaExterno.query.filter(SistemaExterno.txt_sigla.in_(SISTEMAS)).all():
        for m in Classificacao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            ClassificacaoRodada.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            sessao.delete(m)
        for fonte in FonteExtracao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    RecuperacaoExercicio.query.filter(RecuperacaoExercicio.num_ano_exercicio.in_(ANOS)).delete(
        synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def contexto():
    return {"mapeamentos": {}}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


def _mapeamento_processado(contexto, ano, sigla):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.mapeamento_service import criar_mapeamento
    from fluxocaixa.services.processamento_service import processar_mapeamento

    from ..conftest_extracao import fonte_por_nome
    from . import apoio_exercicio as apoio

    garantir_termos_padrao()
    garantir_conector_fake()
    garantir_sistema_origem(sigla)
    nome = f"Fonte {sigla} BDD22"
    fonte = fonte_por_nome(nome) or criar_fonte(
        nom_fonte=nome, cod_tipo_conector="FAKE", sigla_sistema=sigla,
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout=LAYOUT, cod_destino="LANCAMENTO")
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ano, 6, 1),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ano, 6, 1), dat_janela_fim=date(ano, 6, 1))
    _db().session.add(execucao)
    _db().session.flush()
    _db().session.add(EtlStaging(
        seq_fonte_extracao=fonte.seq_fonte_extracao,
        seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=ano,
        dat_referencia=date(ano, 6, 1), val_referencia=Decimal("10.00"),
        json_atributos={"natureza": "11"}, ind_status_processamento='0'))
    _db().session.commit()
    m = criar_mapeamento(num_ano_exercicio=ano,
                         seq_sistema_origem=sistema_por_sigla(sigla).seq_sistema_origem,
                         dsc_mapeamento=f"BDD22 {sigla} {ano}",
                         itens=[{"seq_qualificador": apoio.rubrica("1.82.1", ano).seq_qualificador,
                                 "txt_regra": "Natureza começa com '1'"}])
    contexto["mapeamentos"][ano] = m.seq_mapeamento
    processar_mapeamento(m.seq_mapeamento)


def _execucoes(ano):
    from fluxocaixa.models import ClassificacaoRodada

    _db().session.expire_all()
    return (ClassificacaoRodada.query.filter_by(num_ano_exercicio=ano)
            .order_by(ClassificacaoRodada.seq_execucao_mapeamento).all())


@given("que estou autenticado como administrador na tela de execuções")
def admin(app, client, contexto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    client.headers.update({"Accept": "text/html"})
    client.follow_redirects = False
    contexto["cliente"] = client


@given(parsers.parse('execuções de mapeamento em {a1:d} do "{s1}" e em {a2:d} do "{s2}"'))
def execucoes(contexto, a1, s1, a2, s2):
    _mapeamento_processado(contexto, a1, s1)
    _mapeamento_processado(contexto, a2, s2)


@then(parsers.parse('a execução de {ano:d} tem o tipo "{tipo}" e o exercício {ano2:d}'))
def tipo_exercicio(ano, tipo, ano2):
    e = _execucoes(ano)[-1]
    assert (e.cod_tipo_execucao, e.num_ano_exercicio) == (tipo, ano2)


@given(parsers.parse("uma recuperação em execução para {ano:d}"))
def recuperacao(ano):
    from fluxocaixa.models.exercicio import RECUPERACAO_EM_EXECUCAO, RecuperacaoExercicio

    _db().session.add(RecuperacaoExercicio(num_ano_exercicio=ano, dat_inicio=date(ano, 1, 1),
                                           cod_situacao=RECUPERACAO_EM_EXECUCAO))
    _db().session.commit()


@when(parsers.parse("processo de novo o mapeamento de {ano:d}"))
def reprocessa(contexto, ano):
    from fluxocaixa.services.processamento_service import processar_mapeamento

    processar_mapeamento(contexto["mapeamentos"][ano])


@then(parsers.parse('a última execução de {ano:d} tem o tipo "{tipo}"'))
def ultima(ano, tipo):
    assert _execucoes(ano)[-1].cod_tipo_execucao == tipo


def _tela(contexto, **params):
    resp = contexto["cliente"].get("/mapeamentos/execucoes", params=params)
    contexto["resp"] = resp
    if resp.status_code == 200:
        contexto["anos"] = [int(a) for a in re.findall(
            r'data-testid="execucao-exercicio">(\d+)<', resp.text)]


@when(parsers.parse("filtro a tela pelo exercício {ano:d}"))
def por_exercicio(contexto, ano):
    _tela(contexto, exercicio=ano)


@when(parsers.parse('filtro a tela pelo sistema "{sigla}"'))
def por_sistema(contexto, sigla):
    _tela(contexto, sistema=sistema_por_sigla(sigla).seq_sistema_origem)


@when(parsers.parse('filtro a tela pelo tipo "{tipo}"'))
def por_tipo(contexto, tipo):
    _tela(contexto, tipo=tipo)


@when(parsers.parse('filtro a tela pela situação "{situacao}" e o exercício {ano:d}'))
def por_situacao(contexto, situacao, ano):
    _tela(contexto, situacao=situacao, exercicio=ano)


@then(parsers.parse("a tela mostra só execuções de {ano:d}"))
def so_ano(contexto, ano):
    assert contexto["anos"] and set(contexto["anos"]) == {ano}, contexto["anos"]


@then("a tela não mostra execuções das ilhas")
def sem_ilhas(contexto):
    assert not set(contexto["anos"]) & set(ANOS), contexto["anos"]


@then(parsers.parse('a tela recusa com "{texto}"'))
def recusa(contexto, texto):
    resp = contexto["resp"]
    assert resp.status_code in (302, 303), resp.status_code
    seguinte = contexto["cliente"].get(resp.headers["location"])
    assert texto in html_mod.unescape(seguinte.text)


@given(parsers.parse("o limite da tela de execuções em {n:d}"))
def limite(monkeypatch, n):
    from fluxocaixa.web import processamento

    monkeypatch.setattr(processamento, "_LIMITE", n)


@then("a tela avisa que exibe só as execuções mais recentes")
def avisa_limite(contexto):
    assert 'data-testid="aviso-limite-execucoes"' in contexto["resp"].text


# --- cenários da revisão ----------------------------------------------------------

@given(parsers.parse('uma recuperação na situação "{situacao}" para {ano:d}'))
def recuperacao_situacao(situacao, ano):
    from fluxocaixa.models.exercicio import RecuperacaoExercicio
    from fluxocaixa.utils import relogio

    _db().session.add(RecuperacaoExercicio(num_ano_exercicio=ano, dat_inicio=date(ano, 1, 1),
                                           cod_situacao=situacao,
                                           dat_inicio_execucao=relogio.agora()))
    _db().session.commit()


@when(parsers.parse("retiro o item do mapeamento de {ano:d} e processo de novo"))
def retira_item(contexto, ano):
    from fluxocaixa.models import Classificacao
    from fluxocaixa.services.mapeamento_service import alterar_mapeamento
    from fluxocaixa.services.processamento_service import processar_mapeamento

    m = Classificacao.query.get(contexto["mapeamentos"][ano])
    alterar_mapeamento(m.seq_mapeamento, m.num_ano_exercicio, m.seq_sistema_origem,
                       m.dsc_mapeamento, [], confirmado_itens=True)
    processar_mapeamento(m.seq_mapeamento)


@then(parsers.parse("a execução de limpeza de {ano:d} tem o exercício {ano2:d}"))
def limpeza_exercicio(contexto, ano, ano2):
    from fluxocaixa.models import ClassificacaoRodada

    _db().session.expire_all()
    linhas = ClassificacaoRodada.query.filter_by(seq_mapeamento=contexto["mapeamentos"][ano],
                                                cod_tipo_execucao="LIMPEZA").all()
    assert [e.num_ano_exercicio for e in linhas] == [ano2]


@when(parsers.parse('filtro a tela pela situação "{situacao}"'))
def so_situacao(contexto, situacao):
    _tela(contexto, situacao=situacao)


@then(parsers.parse("a tela mostra execuções de {a1:d} e {a2:d}"))
def mostra_ambos(contexto, a1, a2):
    assert {a1, a2} <= set(contexto["anos"]), contexto["anos"]


@then(parsers.parse("a tela mostra {n:d} execução, a mais recente de {ano:d}"))
def mostra_uma(contexto, n, ano):
    seqs = [int(s) for s in re.findall(r'data-testid="execucao-mapeamento-linha-(\d+)"',
                                       contexto["resp"].text)]
    ultima = _execucoes(ano)[-1].seq_execucao_mapeamento
    assert contexto["anos"] == [ano] * n, contexto["anos"]
    assert not seqs or seqs == [ultima], (seqs, ultima)


@then(parsers.parse('a tela mostra o rótulo "{rotulo}"'))
def rotulo(contexto, rotulo):
    assert re.search(r'data-testid="execucao-tipo">\s*' + re.escape(rotulo), contexto["resp"].text)


@then(parsers.parse('a tela avisa "{texto}"'))
def avisa(contexto, texto):
    assert texto in html_mod.unescape(contexto["resp"].text)


@when(parsers.parse('abro a tela com o exercício "{valor}"'))
def tela_exercicio_bruto(contexto, valor):
    contexto["resp"] = contexto["cliente"].get(f"/mapeamentos/execucoes?exercicio={valor}")


@then("a tela volta para as execuções com uma mensagem")
def volta(contexto):
    resp = contexto["resp"]
    assert resp.status_code in (302, 303) and resp.headers["location"].endswith("/mapeamentos/execucoes")
