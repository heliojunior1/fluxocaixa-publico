"""Steps BDD — transação única de cenário e backtest (spec previsao R13).

Ilha 2069. Import tardio de `fluxocaixa`.
"""
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/transacao_cenario.feature")

ANO = 2069
QUAL = "1.70.1"


@pytest.fixture()
def contexto():
    return {}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import SimuladorCenario

    db = _db()
    db.session.rollback()
    for c in SimuladorCenario.query.filter(
            SimuladorCenario.nom_cenario.like("CEN_Q09%")).all():
        db.session.delete(c)
    from fluxocaixa.models import BacktestCandidato, BacktestRodada

    for e in BacktestRodada.query.filter(BacktestRodada.txt_parametro.like('%"ut": "Q09"%')).all():
        BacktestCandidato.query.filter_by(seq_backtest_execucao=e.seq_backtest_execucao).delete()
        db.session.delete(e)
    db.session.commit()


@pytest.fixture(autouse=True)
def _ilha(app):
    _limpar()
    yield
    _limpar()


def _qualificador():
    from fluxocaixa.models import Qualificador

    db = _db()
    q = Qualificador.query.filter_by(num_qualificador=QUAL).first()
    if q is None:
        q = Qualificador(num_qualificador=QUAL,
                         dsc_qualificador="Rubrica Transação Q09",
                         ind_status='A')
        db.session.add(q)
        db.session.commit()
    return q


@when(parsers.parse('tento criar o cenário "{nome}" com modelo LOA na perna '
                    'de receita'))
def cria_com_modelo_errado(app, contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        criar_simulador_cenario(
            nom_cenario=nome, dsc_cenario="órfão?", ano_base=ANO,
            num_periodos=12,
            tipo_cenario_receita="LOA", config_receita={},
            tipo_cenario_despesa="MANUAL", config_despesa={},
            user_id=1)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        contexto["erro"] = exc


@given(parsers.parse('um cenário MANUAL "{nome}" com um ajuste gravado'),
       target_fixture="cenario")
def cenario_com_ajuste(app, nome):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    q = _qualificador()
    ajustes = {f"val_ajuste_1_{q.seq_qualificador}": "100.00",
               f"cod_tipo_ajuste_1_{q.seq_qualificador}": "V"}
    return criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="ajustes", ano_base=ANO, num_periodos=12,
        tipo_cenario_receita="MANUAL", config_receita={},
        tipo_cenario_despesa="MANUAL", config_despesa={},
        ajustes_receita=ajustes, user_id=1)


@when("atualizo o cenário com um ajuste de qualificador inexistente")
def atualiza_com_ajuste_invalido(app, contexto, cenario):
    from fluxocaixa.services.simulador_cenario_service import (
        atualizar_simulador_cenario,
    )
    from fluxocaixa.services.validacao import RegraNegocioError

    ajustes = {"val_ajuste_1_99999999": "50.00",
               "cod_tipo_ajuste_1_99999999": "V"}
    try:
        atualizar_simulador_cenario(
            cenario.seq_simulador_cenario,
            nom_cenario=cenario.nom_cenario, dsc_cenario="upd", ano_base=ANO,
            num_periodos=12,
            tipo_cenario_receita="MANUAL", config_receita={},
            tipo_cenario_despesa="MANUAL", config_despesa={},
            ajustes_receita=ajustes, user_id=1)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        contexto["erro"] = exc


def _parametro():
    import json

    return json.dumps({"ut": "Q09", "perna": "C", "anos_teste": [ANO], "inicio_historico": ANO - 1,
                       "modelos": ["MEDIA_HISTORICA"], "mes_referencia": 6,
                       "qualificadores_ids": None, "data_corte": f"{ANO + 1}-02-01"})


@given("uma recomendação de backtest gravada para o qualificador da ilha")
def recomendacao_gravada(app, contexto):
    from fluxocaixa.models import BacktestCandidato, BacktestRodada
    from fluxocaixa.utils import relogio

    db = _db()
    q = _qualificador()
    execucao = BacktestRodada(cod_situacao='C', cod_tipo_lancamento='C',
                                txt_parametro=_parametro(), dat_inclusao=relogio.agora())
    db.session.add(execucao)
    db.session.flush()
    db.session.add(BacktestCandidato(
        seq_backtest_execucao=execucao.seq_backtest_execucao, seq_qualificador=q.seq_qualificador,
        ind_folha='S', cod_modelo='MEDIA_HISTORICA', val_wmape=1.0, val_bias=0.0,
        ind_recomendado='S'))
    db.session.commit()
    contexto["anterior"] = execucao.seq_backtest_execucao


@when("uma nova execução do backtest falha ao gravar os candidatos")
def nova_execucao_falha(app, contexto, monkeypatch):
    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.services import backtest_execucao_service, backtest_service
    from fluxocaixa.utils import relogio

    db = _db()
    q = _qualificador()
    execucao = BacktestRodada(cod_situacao='P', cod_tipo_lancamento='C',
                                txt_parametro=_parametro(), dat_inclusao=relogio.agora())
    db.session.add(execucao)
    db.session.commit()
    # resultado malformado: o candidato estoura na GRAVAÇÃO, no meio dos INSERTs
    monkeypatch.setattr(backtest_service, 'executar_backtest', lambda **k: {
        "resultados_filho": [
            {"seq_qualificador": q.seq_qualificador, "melhor_modelo": "MEDIA_HISTORICA",
             "modelos": {"MEDIA_HISTORICA": {"wmape": "não é número"}}}],
        "resultados_pai": []})
    backtest_execucao_service.executar(execucao.seq_backtest_execucao)
    contexto["nova"] = execucao.seq_backtest_execucao


@then("a nova execução fica em erro sem candidatos")
def nova_em_erro(app, contexto):
    from fluxocaixa.models import BacktestCandidato, BacktestRodada

    _db().session.expire_all()
    nova = _db().session.get(BacktestRodada, contexto["nova"])
    assert nova.cod_situacao == 'X', nova.dsc_mensagem
    assert BacktestCandidato.query.filter_by(seq_backtest_execucao=contexto["nova"]).count() == 0


def _recomendacao_existe(contexto):
    from fluxocaixa.services.backtest_execucao_service import recomendacoes_da_ultima_execucao

    q = _qualificador()
    rec = recomendacoes_da_ultima_execucao('C').get(q.seq_qualificador)
    return rec is not None and rec["seq_backtest_execucao"] == contexto["anterior"]


@then("recebo erro de negócio de cenário")
def erro_de_negocio(contexto):
    assert contexto["erro"] is not None, "a operação deveria ter falhado"


@then(parsers.parse('nenhum cenário "{nome}" foi persistido'))
def nenhum_cenario(app, nome):
    from fluxocaixa.models import SimuladorCenario

    _db().session.expire_all()
    orfao = SimuladorCenario.query.filter_by(nom_cenario=nome).first()
    assert orfao is None, (
        "o cabeçalho do cenário sobreviveu à falha da config — órfão "
        "commitado que nada desfaz")


@then("o ajuste anterior permanece intacto")
def ajuste_intacto(app, cenario):
    from fluxocaixa.repositories import simulador_cenario_repository as repo

    _db().session.expire_all()
    configs = repo.get_configs_by_simulador(cenario.seq_simulador_cenario)
    ajustes = []
    for config in configs:
        ajustes.extend(repo.get_ajustes_by_config(config.seq_cenario_config))
    assert len(ajustes) == 1, (
        f"{len(ajustes)} ajustes — a exclusão dos antigos foi commitada "
        "antes de os novos falharem")
    assert ajustes[0].val_ajuste == Decimal("100.00")


@then("a recomendação anterior permanece após a falha")
def recomendacao_permanece(app, contexto):
    assert _recomendacao_existe(contexto), (
        "a recomendação sumiu — o DELETE global foi efetivado sem os INSERTs")


@then("um commit posterior de outra operação não a apaga")
def commit_posterior_nao_apaga(app, contexto):
    # simula outra operação qualquer commitando na MESMA sessão global
    _db().session.commit()
    assert _recomendacao_existe(contexto), (
        "o commit posterior efetivou o DELETE pendente da sessão suja — "
        "todas as recomendações apagadas sem gravar as novas")
