"""Steps BDD — base × projetado na tela do cenário (R49).

Change: grafico-base-projetado-e-cor-da-grade (CH-40a). Ilha: plano e ano-base
2261 (base no realizado de 2260), ramos 1.961 e 2.961, cenários "Cenário BP40 …".
"""
import json
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/base_projetado.feature")

PLANO = 2261


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, Movimento, Qualificador, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário BP40 %")).all():
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == PLANO).all()
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(
            [q.seq_qualificador for q in quals])).delete(synchronize_session=False)
    sessao.flush()
    sessao.expunge_all()
    for q in sorted(Qualificador.query.filter(Qualificador.num_ano_exercicio == PLANO).all(),
                    key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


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


def _no(codigo):
    from fluxocaixa.models import Qualificador

    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=PLANO).first()
    if q is not None:
        return q
    pai = _no(codigo.rsplit(".", 1)[0]) if codigo.count(".") >= 2 else None
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BP40 {codigo}",
                     num_ano_exercicio=PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('o plano de 2261 com as receitas "{r1}" e "{r2}" e as despesas "{d1}" e "{d2}"'))
def plano(r1, r2, d1, d2):
    for codigo in (r1, r2, d1, d2):
        _no(codigo)
    _db().session.commit()


def _lancar(codigo, valor, ano):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO, TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=date(ano, 1, 10), seq_qualificador=_no(codigo).seq_qualificador,
        val_lancamento=Decimal(valor),
        cod_tipo_lancamento=TIPO_CREDITO if codigo.startswith('1') else TIPO_DEBITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


@given(parsers.parse('realizado de {valor} em janeiro de 2259 em "{codigo}", fora dos anos da base'))
def realizado_fora(valor, codigo):
    _lancar(codigo, valor, PLANO - 2)


@given(parsers.parse('realizado de {valor} em janeiro de 2260 em "{a}", "{b}" e "{c}"'))
def realizado(valor, a, b, c):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO, TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    for codigo in (a, b, c):
        _db().session.add(Movimento(
            dat_lancamento=date(PLANO - 1, 1, 10), seq_qualificador=_no(codigo).seq_qualificador,
            val_lancamento=Decimal(valor),
            cod_tipo_lancamento=TIPO_CREDITO if codigo.startswith('1') else TIPO_DEBITO,
            cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
            cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


@given(parsers.parse('um cenário "{nome}" de 2261 com a base nos anos 2260'))
def cenario(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    contexto["cenario"] = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="bp40", ano_base=PLANO, num_periodos=12,
        tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='', config_despesa={},
        user_id=1, cod_metodo_base='MEDIA_SIMPLES',
        json_config_base=json.dumps({'anos': [PLANO - 1]})).seq_simulador_cenario


@given('o cenário é anual')
def anual(contexto):
    from fluxocaixa.models import SimuladorCenario

    s = _db().session.get(SimuladorCenario, contexto["cenario"])
    s.cod_periodicidade = 'ANUAL'
    s.num_periodos = 1
    _db().session.commit()


@given(parsers.parse('o projetado de janeiro de "{a}" em {va}, de "{b}" em {vb}, de "{c}" em {vc} '
                     'e de "{d}" em {vd}'))
def projetado(contexto, a, va, b, vb, c, vc, d, vd):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    for codigo, valor in ((a, va), (b, vb), (c, vc), (d, vd)):
        definir_marcacao(contexto["cenario"], _no(codigo).seq_qualificador, 'VALOR_FIXO',
                         {'valores_mensais': {'1': float(valor)}}, user_id=1)


@when('abro a tela do cenário')
def abre(contexto):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.previsao_base_projetado_service import comparar
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    simulador = _db().session.get(SimuladorCenario, contexto["cenario"])
    contexto["bp"] = comparar(simulador, executar_simulacao(contexto["cenario"]))


def _celula(contexto, codigo):
    perna = 'C' if codigo.startswith('1') else 'D'
    [linha] = [x for x in contexto["bp"][perna]["linhas"] if x["num_qualificador"] == codigo]
    return linha["celulas"][0]


@then(parsers.parse('janeiro de "{codigo}" é "{tendencia}"'))
def tendencia(contexto, codigo, tendencia):
    assert _celula(contexto, codigo)["tendencia"] == tendencia, _celula(contexto, codigo)


@then(parsers.parse('janeiro de "{codigo}" fica sem cor'))
def sem_cor(contexto, codigo):
    celula = _celula(contexto, codigo)
    assert celula["tendencia"] is None and celula["base"] is None, celula


@then(parsers.parse('o gráfico da despesa tem base {base} e projetado {proj} em janeiro'))
def grafico_despesa(contexto, base, proj):
    g = contexto["bp"]["D"]["grafico"]
    assert (g["base"][0], g["projetado"][0]) == (float(base), float(proj)), g


@then(parsers.parse('o gráfico da receita se chama "{titulo}"'))
def titulo(contexto, titulo):
    assert contexto["bp"]["C"]["grafico"]["titulo"] == titulo


@then('não há gráfico base × projetado')
def sem_grafico(contexto):
    assert contexto["bp"]["C"]["grafico"] is None and contexto["bp"]["D"]["grafico"] is None


@then(parsers.parse('a grade da receita tem a coluna "{rotulo}"'))
def coluna(contexto, rotulo):
    assert contexto["bp"]["C"]["rotulos"] == [rotulo]
