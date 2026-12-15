"""Steps BDD — base da fórmula em magnitude (previsao R36).

Change: base-da-formula-em-magnitude. Ilhas 2179/2180, ramo 2.979.
"""
import json
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/base_em_magnitude.feature")

ANO_PLANO, ANO_HIST = 2180, 2179


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, Movimento, Qualificador, RubricaCalculo, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter_by(nom_cenario="Cenário BDD79").all():
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO_PLANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        RubricaCalculo.query.filter(RubricaCalculo.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _q(codigo):
    from fluxocaixa.models import Qualificador

    return Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ANO_PLANO).one()


@given(parsers.parse('a folha de despesa "{codigo}" de 2180 com 1000.00 de despesa em janeiro de 2179'))
def folha_despesa(codigo):
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.models.lancamento import TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    pai = Qualificador(num_qualificador="2.979", dsc_qualificador="BDD79 despesa",
                       num_ano_exercicio=ANO_PLANO, ind_status='A')
    _db().session.add(pai)
    _db().session.flush()
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BDD79 {codigo}",
                     num_ano_exercicio=ANO_PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador)
    _db().session.add(q)
    _db().session.flush()
    _db().session.add(Movimento(
        dat_lancamento=date(ANO_HIST, 1, 10), seq_qualificador=q.seq_qualificador,
        val_lancamento=Decimal("1000.00"), cod_tipo_lancamento=TIPO_DEBITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


@given(parsers.parse('a fórmula de biblioteca "{expressao}" na folha "{codigo}"'))
def formula(expressao, codigo):
    from fluxocaixa.services import formula_service

    formula_service.criar(_q(codigo).seq_qualificador, "Fórmula BDD79", expressao)


@given(parsers.parse('um cenário "{nome}" com a folha "{codigo}" marcada com fórmula e base de 2179'))
def cenario(contexto, nome, codigo):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="bdd79", ano_base=ANO_PLANO, num_periodos=12,
        tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='',
        config_despesa={}, user_id=1, json_config_base=json.dumps({"anos": [ANO_HIST]}))
    definir_marcacao(c.seq_simulador_cenario, _q(codigo).seq_qualificador, 'FORMULA', {},
                     user_id=1)
    contexto["cenario"] = c.seq_simulador_cenario


@when(parsers.parse('executo o cenário "{nome}"'))
def executo(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    contexto["resultado"] = executar_simulacao(contexto["cenario"])


@then(parsers.parse('a folha "{codigo}" é projetada em {valor} em janeiro'))
def projetada(contexto, codigo, valor):
    seq = _q(codigo).seq_qualificador
    linhas = []
    for chave in ("projecao_receita_detalhada", "projecao_despesa_detalhada"):
        df = contexto["resultado"].get(chave)
        if df is not None and len(df):
            linhas.extend(df[df["seq_qualificador"] == seq].to_dict("records"))
    janeiro = [r for r in linhas if r["data"].month == 1]
    assert janeiro, contexto["resultado"].get("execucao_marcacoes")
    assert round(float(janeiro[0]["valor_projetado"]), 2) == float(valor)
