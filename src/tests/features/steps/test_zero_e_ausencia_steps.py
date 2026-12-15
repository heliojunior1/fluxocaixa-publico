"""Steps BDD — zero × ausência na série de previsão (previsao R40).

Change: tratar-zero-e-ausencia-na-serie (CH-55a). Ilhas 2225–2228, ramos
1.985/2.985, cenários "Cenário ZA55 …". O relógio é fixado só nos cenários
que precisam de ausência (ano depois do último mês encerrado).
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/zero_e_ausencia.feature")

ANO_PLANO = 2228
ANOS_HIST = (2225, 2226, 2227)
MESES = {"janeiro": 1, "fevereiro": 2, "março": 3, "abril": 4, "maio": 5, "junho": 6,
         "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11,
         "dezembro": 12}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioExpressao, CenarioTecnica, Movimento, Loa, Qualificador,
        SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(
            SimuladorCenario.nom_cenario.like("Cenário ZA55 %")).all():
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioExpressao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO_PLANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
        Loa.query.filter(Loa.seq_qualificador.in_(seqs)).delete(synchronize_session=False)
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

    return Qualificador.query.filter_by(num_qualificador=codigo,
                                        num_ano_exercicio=ANO_PLANO).one()


def _folha(codigo):
    from fluxocaixa.models import Qualificador

    existente = Qualificador.query.filter_by(num_qualificador=codigo,
                                             num_ano_exercicio=ANO_PLANO).first()
    if existente is not None:
        return existente
    ramo = codigo.rsplit(".", 1)[0]
    pai = Qualificador.query.filter_by(num_qualificador=ramo,
                                       num_ano_exercicio=ANO_PLANO).first()
    if pai is None:
        pai = Qualificador(num_qualificador=ramo, dsc_qualificador=f"ZA55 {ramo}",
                           num_ano_exercicio=ANO_PLANO, ind_status='A')
        _db().session.add(pai)
        _db().session.flush()
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"ZA55 {codigo}",
                     num_ano_exercicio=ANO_PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador)
    _db().session.add(q)
    _db().session.flush()
    return q


def _lancar(codigo, valor, ano, mes):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO, TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    q = _folha(codigo)
    _db().session.add(Movimento(
        dat_lancamento=date(ano, mes, 10), seq_qualificador=q.seq_qualificador,
        val_lancamento=Decimal(valor),
        cod_tipo_lancamento=TIPO_DEBITO if codigo.startswith("2") else TIPO_CREDITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


@given("as duas pernas têm carga desde janeiro de 2224")
def carga_desde_2224():
    """O período carregado começa no PRIMEIRO lançamento da perna: sem isto o
    início dependeria do que o resto da suíte deixou no banco."""
    _lancar("1.985.9", "1.00", 2224, 1)
    _lancar("2.985.9", "1.00", 2224, 1)


@given(parsers.parse('a folha de despesa "{codigo}" com {valor} em {mes} de {ano:d}'))
def folha_despesa(codigo, valor, mes, ano):
    _lancar(codigo, valor, ano, MESES[mes])


@given(parsers.parse('a folha de receita "{codigo}" com {valor} por mês de {de} a {ate} de {ano:d}'))
def folha_receita_meses(codigo, valor, de, ate, ano):
    for mes in range(MESES[de], MESES[ate] + 1):
        _lancar(codigo, valor, ano, mes)


@given(parsers.parse("o último mês encerrado é {mes} de {ano:d}"))
def ultimo_mes(contexto, mes, ano):
    numero = MESES[mes] + 1
    ano_hoje, mes_hoje = (ano + 1, 1) if numero == 13 else (ano, numero)
    contexto["agora"] = datetime(ano_hoje, mes_hoje, 15, 12, tzinfo=timezone.utc)


def _cenario(contexto, nome, base, periodicidade='MENSAL'):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="za55", ano_base=ANO_PLANO,
        num_periodos=1 if periodicidade == 'ANUAL' else 12,
        tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='',
        config_despesa={}, user_id=1, cod_periodicidade=periodicidade,
        json_config_base=json.dumps({"anos": list(base)}) if base else None)
    contexto["cenario"] = c.seq_simulador_cenario
    return c


def _marcar(contexto, codigo, metodo, config):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(contexto["cenario"], _folha(codigo).seq_qualificador, metodo, config,
                     user_id=1)
    _db().session.commit()


@given(parsers.parse('um cenário "{nome}" com base {a1:d} e {a2:d} e a folha "{codigo}" '
                     'marcada com a fórmula "{expressao}"'))
def cenario_formula(contexto, nome, a1, a2, codigo, expressao):
    from fluxocaixa.services.formula_cenario_service import definir_formula_propria

    _cenario(contexto, nome, (a1, a2))
    definir_formula_propria(contexto["cenario"], _folha(codigo).seq_qualificador,
                            expressao, user_id=1)
    _marcar(contexto, codigo, 'FORMULA', {})


@given(parsers.parse('um cenário "{nome}" com base {a1:d} e {a2:d} e o bloco "{bloco}" marcado com a '
                     'fórmula "{expressao}" nas folhas "{f1}" e "{f2}"'))
def cenario_formula_bloco(contexto, nome, a1, a2, bloco, expressao, f1, f2):
    from fluxocaixa.services.formula_cenario_service import definir_formula_propria

    _cenario(contexto, nome, (a1, a2))
    for codigo in (f1, f2):
        definir_formula_propria(contexto["cenario"], _folha(codigo).seq_qualificador,
                                expressao, user_id=1)
    _marcar(contexto, bloco, 'FORMULA', {})


@given(parsers.parse('a LOA de {ano:d} de {valor} para "{codigo}"'))
def loa(ano, valor, codigo):
    from fluxocaixa.models import Loa

    _db().session.add(Loa(num_ano=ano, seq_qualificador=_folha(codigo).seq_qualificador,
                          val_loa=Decimal(valor), ind_status='A', cod_pessoa_inclusao=1))
    _db().session.commit()


@given(parsers.parse('um cenário "{nome}" com a folha "{codigo}" marcada com LOA'))
def cenario_loa(contexto, nome, codigo):
    _cenario(contexto, nome, None)
    _marcar(contexto, codigo, 'LOA', {})


@given(parsers.parse("a despesa só tem carga a partir de {mes} de {ano:d}"))
def despesa_desde(monkeypatch, mes, ano):
    """Pernas com início diferente: a despesa "começa" depois da receita —
    prova que cada método usa o período da PRÓPRIA perna."""
    from fluxocaixa.services import serie_historica

    original = serie_historica._limites_da_perna

    def limites(perna):
        primeiro, ultimo = original(perna)
        return ((ano, MESES[mes]), ultimo) if perna == 'D' else (primeiro, ultimo)

    monkeypatch.setattr(serie_historica, '_limites_da_perna', limites)


@given(parsers.parse('um cenário "{nome}" sem base e a folha "{codigo}" marcada com a fórmula "{expressao}"'))
def cenario_formula_sem_base(contexto, nome, codigo, expressao):
    from fluxocaixa.services.formula_cenario_service import definir_formula_propria

    _cenario(contexto, nome, None)
    definir_formula_propria(contexto["cenario"], _folha(codigo).seq_qualificador,
                            expressao, user_id=1)
    _marcar(contexto, codigo, 'FORMULA', {})


@given(parsers.parse('um cenário ANUAL "{nome}" com base {a1:d} e {a2:d} e a folha "{codigo}" '
                     'marcada com a fórmula "{expressao}"'))
def cenario_formula_anual(contexto, nome, a1, a2, codigo, expressao):
    from fluxocaixa.services.formula_cenario_service import definir_formula_propria

    _cenario(contexto, nome, (a1, a2), 'ANUAL')
    definir_formula_propria(contexto["cenario"], _folha(codigo).seq_qualificador,
                            expressao, user_id=1)
    _marcar(contexto, codigo, 'FORMULA', {})


@given(parsers.parse('um cenário "{nome}" com a folha "{codigo}" marcada com percentual '
                     'de {pct:d} sobre {anos:d} anos'))
def cenario_percentual(contexto, nome, codigo, pct, anos):
    _cenario(contexto, nome, None)
    _marcar(contexto, codigo, 'PERCENTUAL', {'percentual': pct, 'anos_base': anos})


@given(parsers.parse('um cenário "{nome}" com base {a1:d} e {a2:d} e a folha "{codigo}" '
                     'marcada com percentual de {pct:d} sobre a base do cenário'))
def cenario_percentual_base(contexto, nome, a1, a2, codigo, pct):
    _cenario(contexto, nome, (a1, a2))
    _marcar(contexto, codigo, 'PERCENTUAL', {'percentual': pct})


@given(parsers.parse('um cenário "{nome}" com a folha "{codigo}" marcada com valor fixo '
                     'anual de {valor:d}'))
def cenario_valor_fixo(contexto, nome, codigo, valor):
    _cenario(contexto, nome, None)
    _marcar(contexto, codigo, 'VALOR_FIXO', {'valor_anual': valor})


@given(parsers.parse('um cenário "{nome}" com a folha "{codigo}" marcada com o modelo "{modelo}"'))
def cenario_modelo(contexto, nome, codigo, modelo):
    _cenario(contexto, nome, None)
    _marcar(contexto, codigo, 'MODELO', {'modelo': modelo})


@when(parsers.parse('executo o cenário "{nome}"'))
def executo(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao
    from fluxocaixa.utils import relogio

    if contexto.get("agora"):
        with relogio.fixar(contexto["agora"]):
            contexto["resultado"] = executar_simulacao(contexto["cenario"])
    else:
        contexto["resultado"] = executar_simulacao(contexto["cenario"])


def _linhas(contexto, codigo):
    seq = _q(codigo).seq_qualificador
    linhas = []
    for chave in ("projecao_receita_detalhada", "projecao_despesa_detalhada"):
        df = contexto["resultado"].get(chave)
        if df is not None and len(df):
            linhas.extend(df[df["seq_qualificador"] == seq].to_dict("records"))
    return linhas


def _execucao(contexto):
    return contexto["resultado"].get("execucao_marcacoes") or {}


@then(parsers.parse('a folha "{codigo}" é projetada em {valor} em {mes}'))
def projetada(contexto, codigo, valor, mes):
    do_mes = [r for r in _linhas(contexto, codigo) if r["data"].month == MESES[mes]]
    assert do_mes, _execucao(contexto)
    assert round(sum(float(r["valor_projetado"]) for r in do_mes), 2) == float(valor)


@then(parsers.parse('a folha "{codigo}" é projetada em {valor} no ano'))
def projetada_no_ano(contexto, codigo, valor):
    linhas = _linhas(contexto, codigo)
    assert linhas, _execucao(contexto)
    assert round(sum(float(r["valor_projetado"]) for r in linhas), 2) == float(valor)


@then(parsers.parse('a folha "{codigo}" não tem projeção em {mes}'))
def sem_projecao(contexto, codigo, mes):
    do_mes = [r for r in _linhas(contexto, codigo) if r["data"].month == MESES[mes]]
    assert sum(float(r["valor_projetado"]) for r in do_mes) == 0


@then(parsers.parse('a execução avisa "{aviso}"'))
def avisa(contexto, aviso):
    assert aviso in _execucao(contexto).get("avisos", []), _execucao(contexto).get("avisos")


@then(parsers.parse('a folha "{codigo}" fica em lacuna "{nota}"'))
def lacuna(contexto, codigo, nota):
    info = _execucao(contexto)["status"][_q(codigo).seq_qualificador]
    assert (info["status"], info["nota"]) == ("LACUNA", nota)


@then(parsers.parse('a folha "{codigo}" não fica em lacuna'))
def nao_lacuna(contexto, codigo):
    info = _execucao(contexto)["status"][_q(codigo).seq_qualificador]
    assert info["status"] != "LACUNA", info
    assert sum(float(r["valor_projetado"]) for r in _linhas(contexto, codigo)) > 0
