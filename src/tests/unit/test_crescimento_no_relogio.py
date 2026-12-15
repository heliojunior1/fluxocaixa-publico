"""Crescimento ancorado no relógio e validação da configuração (previsao R41,
CH-55b) — regras puras."""
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

from fluxocaixa.services import formula_engine
from fluxocaixa.services import modelos_economicos_service as modelos
from fluxocaixa.services.validacao import RegraNegocioError
from fluxocaixa.utils import relogio

AGORA = datetime(2030, 5, 10, 12, tzinfo=timezone.utc)  # último encerrado: 2030-04


def test_meses_encerrados_do_ano():
    with relogio.fixar(AGORA):
        assert formula_engine.meses_encerrados(2031) == 0
        assert formula_engine.meses_encerrados(2030) == 4
        assert formula_engine.meses_encerrados(2029) == 12
    assert formula_engine.meses_encerrados(2030, date(2030, 1, 20)) == 0


def test_resolver_mes_de_referencia():
    with relogio.fixar(AGORA):
        assert formula_engine.resolver_mes_referencia("R", 2030, None) == (4, None)
        assert formula_engine.resolver_mes_referencia("R", 2030, 3) == (3, None)
        assert formula_engine.resolver_mes_referencia("R", 2030, 4) == (4, None)
        assert formula_engine.resolver_mes_referencia("R", 2030, 9) == (
            4, "R: o mês de referência 9 ainda não está encerrado em 2030; usado o mês 4.")
        assert formula_engine.resolver_mes_referencia("R", 2029, 9) == (9, None)
        with pytest.raises(formula_engine.SemMesEncerradoError) as erro:
            formula_engine.resolver_mes_referencia("R", 2031, 6)
    assert str(erro.value) == ("R: o ano projetado 2031 ainda não tem mês encerrado com "
                               "realizado (último mês encerrado: 2030-04).")


def test_normalizar_crescimento():
    norm = formula_engine.normalizar_crescimento
    assert norm('CRESCIMENTO_ANO', {}, 2030) == {'anos_referencia': []}
    assert norm('CRESCIMENTO_ANO', {'mes_referencia': '7'}, 2030) == {
        'mes_referencia': 7, 'anos_referencia': []}
    assert norm('MEDIA_CRESCIMENTO', {'anos_referencia': ['2029', 2020, 2029]}, 2030) == {
        'anos_referencia': [2020, 2029]}
    for mes in (0, 13, 'x', 6.7, True, '6.5'):
        with pytest.raises(RegraNegocioError, match="^O mês de referência deve estar entre 1 e 12.$"):
            norm('CRESCIMENTO_ANO', {'mes_referencia': mes}, 2030)
    for anos in ([2019], [2030], ['x'], [2029.9], [True]):
        with pytest.raises(RegraNegocioError) as erro:
            norm('CRESCIMENTO_ANO', {'anos_referencia': anos}, 2030)
        assert str(erro.value) == ("Os anos de referência do crescimento devem estar entre "
                                   "2020 e 2029.")
    with pytest.raises(RegraNegocioError, match="Escolha pelo menos um ano"):
        norm('MEDIA_CRESCIMENTO', {}, 2030)


@pytest.mark.parametrize("modelo, campo, valor, mensagem", [
    ('ARIMA', 'p', 4, "O campo p (ordem autorregressiva) deve estar entre 0 e 3."),
    ('ARIMA', 'p', -1, "O campo p (ordem autorregressiva) deve estar entre 0 e 3."),
    ('ARIMA', 'd', 0, "O campo d (diferenciações) deve estar entre 1 e 2."),
    ('ARIMA', 'd', 3, "O campo d (diferenciações) deve estar entre 1 e 2."),
    ('SARIMA', 'q', 4, "O campo q (ordem de médias móveis) deve estar entre 0 e 3."),
    ('SARIMA', 'P', 2, "O campo P (autorregressiva sazonal) deve estar entre 0 e 1."),
    ('SARIMA', 'D', 2, "O campo D (diferenciação sazonal) deve estar entre 0 e 1."),
    ('SARIMA', 'Q', 2, "O campo Q (médias móveis sazonal) deve estar entre 0 e 1."),
    ('ARIMA', 'q', 1.5, "O campo q (ordem de médias móveis) deve estar entre 0 e 3."),
    ('ARIMA', 'p', 'x', "O campo p (ordem autorregressiva) deve estar entre 0 e 3."),
    ('MEDIA_HISTORICA', 'fator_ajuste', -0.1,
     "O fator de ajuste da média histórica não pode ser negativo."),
    ('MEDIA_HISTORICA', 'fator_ajuste', 'x',
     "O fator de ajuste da média histórica não pode ser negativo."),
    ('MEDIA_HISTORICA', 'periodo_meses', 0,
     "O período-base da média histórica deve ter pelo menos 1 mês."),
    ('MEDIA_HISTORICA', 'periodo_meses', 'x',
     "O período-base da média histórica deve ter pelo menos 1 mês."),
    ('ARIMA', 'p', 'nan', "O campo p (ordem autorregressiva) deve estar entre 0 e 3."),
    ('ARIMA', 'p', 'inf', "O campo p (ordem autorregressiva) deve estar entre 0 e 3."),
    ('ARIMA', 'p', True, "O campo p (ordem autorregressiva) deve estar entre 0 e 3."),
    ('MEDIA_HISTORICA', 'fator_ajuste', 'nan',
     "O fator de ajuste da média histórica não pode ser negativo."),
    ('MEDIA_HISTORICA', 'periodo_meses', 'inf',
     "O período-base da média histórica deve ter pelo menos 1 mês."),
    ('MEDIA_HISTORICA', 'periodo_meses', 1.9,
     "O período-base da média histórica deve ter pelo menos 1 mês."),
])
def test_parametros_fora_da_faixa(modelo, campo, valor, mensagem):
    with pytest.raises(RegraNegocioError) as erro:
        modelos.validar_parametros_do_modelo(modelo, {campo: valor})
    assert str(erro.value) == mensagem


def test_parametros_validos_e_limites_inclusivos():
    modelos.validar_parametros_do_modelo('ARIMA', {'p': 0, 'd': 1, 'q': 3, 'P': 5})
    modelos.validar_parametros_do_modelo('ARIMA', {'d': 2, 'p': '3'})
    modelos.validar_parametros_do_modelo('SARIMA', {'P': 0, 'D': 1, 'Q': 1, 'p': ''})
    modelos.validar_parametros_do_modelo('MEDIA_HISTORICA', {'fator_ajuste': 0, 'periodo_meses': 1})
    modelos.validar_parametros_do_modelo('HOLT_WINTERS', {'p': 99})
    modelos.validar_parametros_do_modelo('ARIMA', None)


def _serie(monkeypatch, valores):
    monkeypatch.setattr(formula_engine, '_soma_acumulada',
                        lambda seqs, ano, ini, fim: sum(valores.get((ano, m), 0.0)
                                                        for m in range(ini, fim + 1)))
    monkeypatch.setattr(formula_engine, '_perfil_sazonal', lambda seqs, ano: {m: 1 / 12 for m in range(1, 13)})


def test_crescimento_limitado_soma_avisos(monkeypatch):
    valores = {(2029, m): 100.0 for m in range(1, 13)}
    valores.update({(2030, m): 500.0 for m in range(1, 5)})
    _serie(monkeypatch, valores)
    with relogio.fixar(AGORA):
        df = formula_engine.projetar_crescimento_ultimo_ano([1], 2030, 2029, 6, 12)
    # taxa sobre abril (2000/400 = 5) → total 6000; realizado 2000; saldo 4000/8
    assert df['valor_projetado'].tolist() == [500.0] * 12
    assert df.attrs['degradacao'] == (
        "Crescimento do ano: o mês de referência 6 ainda não está encerrado em 2030; "
        "usado o mês 4.")


def test_mes_limitado_e_saldo_negativo_juntam_os_avisos(monkeypatch):
    valores = {(2029, 1): 100.0, (2029, 2): -50.0, (2030, 1): 5000.0}
    _serie(monkeypatch, valores)
    monkeypatch.setattr(formula_engine, '_perfil_sazonal_medio',
                        lambda seqs, anos: {m: 1 / 12 for m in range(1, 13)})
    with relogio.fixar(datetime(2030, 2, 10, tzinfo=timezone.utc)):
        df = formula_engine.projetar_media_crescimento_anos([1], 2030, [2029], 3, 12)
    assert df.attrs['degradacao'] == (
        "Média de crescimento: o mês de referência 3 ainda não está encerrado em 2030; "
        "usado o mês 1.; Média de crescimento: o realizado até o mês 1 (5000.00) já supera "
        "o total projetado (2500.00): meses seguintes projetados em zero.")


def test_saldo_negativo_literal(monkeypatch):
    monkeypatch.setattr(formula_engine, '_soma_acumulada',
                        lambda seqs, ano, ini, fim: 300.0 if (ini, fim) == (1, 1) else 100.0)
    df = formula_engine._projecao_que_conserva_o_total([1], 2030, 1, 99.999, {}, 'Média de crescimento')
    assert df.attrs['degradacao'] == (
        "Média de crescimento: o realizado até o mês 1 (300.00) já supera o total projetado "
        "(100.00): meses seguintes projetados em zero.")


def test_media_sem_anos_e_erro_e_limitar_falso_ignora_o_relogio(monkeypatch):
    with pytest.raises(RegraNegocioError, match="Escolha pelo menos um ano"):
        formula_engine.projetar_media_crescimento_anos([1], 2030, [], None, 12)
    _serie(monkeypatch, {(2049, m): 100.0 for m in range(1, 13)})
    with relogio.fixar(AGORA):
        df = formula_engine.projetar_crescimento_ultimo_ano([1], 2050, 2049, 6, 12, limitar=False)
    assert len(df) == 12 and 'degradacao' not in df.attrs


def test_rota_avulsa_sem_mes_encerrado_e_erro_de_negocio():
    with relogio.fixar(AGORA):
        with pytest.raises(formula_engine.SemMesEncerradoError):
            modelos.calcular_projecao('CRESCIMENTO_ANO', [1], 12, 2031, {})
        with pytest.raises(RegraNegocioError, match="Escolha pelo menos um ano"):
            modelos.calcular_projecao('MEDIA_CRESCIMENTO', [1], 12, 2031, {})
        with pytest.raises(RegraNegocioError, match="p \\(ordem autorregressiva\\)"):
            modelos.calcular_projecao('ARIMA', [1], 12, 2031, {'p': 9})


def test_perna_reanexa_o_aviso_depois_da_conversao(monkeypatch):
    from fluxocaixa.services import metodo_qualificador_service as mq
    from fluxocaixa.services import simulador_cenario_service as sim

    def crescimento(**kwargs):
        df = pd.DataFrame({'data': [date(2030, m, 1) for m in range(1, 13)],
                           'valor_projetado': [1.0] * 12})
        df.attrs['degradacao'] = "aviso do mês"
        return df

    monkeypatch.setattr(formula_engine, 'projetar_crescimento_ultimo_ano', crescimento)
    monkeypatch.setattr(mq, 'distribuir_projecao_agregada', lambda *a: None)
    simulador = SimpleNamespace(cod_periodicidade='ANUAL', ano_base=2030, num_periodos=1,
                                seq_simulador_cenario=1, json_config_base=None)
    config = SimpleNamespace(cod_tipo_modelo='CRESCIMENTO_ANO',
                             json_configuracao='{"seq_qualificadores": [1]}')
    projecao, _ = sim._projetar_perna('C', config, [], simulador, modelos, pd)
    assert projecao.attrs['degradacao'] == "aviso do mês"


def test_formulario_rapido_nao_oferece_media_de_crescimento():
    from fluxocaixa.services import metodo_qualificador_service as mq

    valores = [v for v, _r in mq.opcoes_do_formulario('C')]
    assert 'MODELO:CRESCIMENTO_ANO' in valores
    assert 'MODELO:MEDIA_CRESCIMENTO' not in valores
    assert mq.ROTULO_MODELO['CRESCIMENTO_ANO'] == 'Crescimento do ano'
    marcacao = SimpleNamespace(cod_metodo='MODELO',
                               json_configuracao='{"modelo": "CRESCIMENTO_ANO"}')
    assert mq.valor_do_formulario(marcacao)[0] == 'MODELO:CRESCIMENTO_ANO'
    marcacao.json_configuracao = '{"modelo": "CRESCIMENTO_ANO", "mes_referencia": 6}'
    assert mq.valor_do_formulario(marcacao)[0] == mq.MANTER


def test_backtest_intra_ano_mensuravel():
    from fluxocaixa.services.backtest_service import _intra_ano_mensuravel

    assert _intra_ano_mensuravel(2083, 2, date(2083, 4, 15))
    assert not _intra_ano_mensuravel(2083, 3, date(2083, 4, 15))   # sem mês posterior a medir
    assert not _intra_ano_mensuravel(2083, 4, date(2083, 4, 15))
    assert _intra_ano_mensuravel(2082, 11, date(2083, 4, 15))


def test_rota_avulsa_sem_mes_usa_o_ultimo_encerrado(monkeypatch):
    pedidos = []
    monkeypatch.setattr(formula_engine, 'projetar_crescimento_ultimo_ano',
                        lambda **k: pedidos.append(k['mes_referencia']) or pd.DataFrame())
    modelos.calcular_projecao('CRESCIMENTO_ANO', [1], 12, 2030, {})
    modelos.calcular_projecao('CRESCIMENTO_ANO', [1], 12, 2030, {'mes_referencia': 2})
    assert pedidos == [None, 2]


def test_perna_sem_mes_usa_o_ultimo_encerrado(monkeypatch):
    from fluxocaixa.services import metodo_qualificador_service as mq
    from fluxocaixa.services import simulador_cenario_service as sim

    pedidos = []

    def crescimento(**k):
        pedidos.append(k['mes_referencia'])
        return pd.DataFrame({'data': [date(2030, m, 1) for m in range(1, 13)],
                             'valor_projetado': [1.0] * 12})

    monkeypatch.setattr(formula_engine, 'projetar_crescimento_ultimo_ano', crescimento)
    monkeypatch.setattr(mq, 'distribuir_projecao_agregada', lambda *a: None)
    simulador = SimpleNamespace(cod_periodicidade='MENSAL', ano_base=2030, num_periodos=12,
                                seq_simulador_cenario=1, json_config_base=None)
    config = SimpleNamespace(cod_tipo_modelo='CRESCIMENTO_ANO',
                             json_configuracao='{"seq_qualificadores": [1]}')
    sim._projetar_perna('C', config, [], simulador, modelos, pd)
    assert pedidos == [None]


def test_atualizar_cenario_valida_a_configuracao_da_perna(app):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.models.base import db
    from fluxocaixa.services import simulador_cenario_service as sim

    from fluxocaixa.models import CenarioDefinicao, SimuladorCenarioHistorico

    def limpar():
        db.session.rollback()
        for c in SimuladorCenario.query.filter_by(nom_cenario="Cenário CR55 U").all():
            for modelo in (CenarioDefinicao, SimuladorCenarioHistorico):
                modelo.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
            db.session.delete(c)
        db.session.commit()

    limpar()
    try:
        c = sim.criar_simulador_cenario(
            nom_cenario="Cenário CR55 U", dsc_cenario="u", ano_base=2235, num_periodos=12,
            tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='',
            config_despesa={}, user_id=1)
        with pytest.raises(RegraNegocioError, match=r"p \(ordem autorregressiva\)"):
            sim.atualizar_simulador_cenario(
                c.seq_simulador_cenario, nom_cenario="Cenário CR55 U", dsc_cenario="u",
                ano_base=2235, num_periodos=12, tipo_cenario_receita='ARIMA',
                config_receita={'p': 7}, tipo_cenario_despesa='', config_despesa={},
                user_id=1)
    finally:
        limpar()



def test_configuracao_que_nao_e_objeto_e_recusada():
    with pytest.raises(RegraNegocioError, match="deve ser um objeto"):
        modelos.validar_parametros_do_modelo('ARIMA', [1, 2])


def test_media_historica_aceita_fator_zero():
    df = modelos.projetar_media_historica(
        pd.DataFrame({'data': pd.date_range('2029-01-01', periods=12, freq='MS'),
                      'valor': [100.0] * 12}), 12, {'fator_ajuste': 0}, 2030)
    assert df['valor_projetado'].tolist() == [0.0] * 12


def test_sem_relogio_o_mes_e_obrigatorio():
    with pytest.raises(RegraNegocioError, match="mês de referência"):
        formula_engine.projetar_crescimento_ultimo_ano([1], 2030, 2029, None, 12, limitar=False)
    with pytest.raises(RegraNegocioError, match="mês de referência"):
        formula_engine.projetar_media_crescimento_anos([1], 2030, [2029], None, 12, limitar=False)


def test_perna_legada_com_erro_de_crescimento_vira_aviso(monkeypatch):
    from fluxocaixa.services import simulador_cenario_service as sim

    simulador = SimpleNamespace(cod_periodicidade='MENSAL', ano_base=2030, num_periodos=12,
                                seq_simulador_cenario=1, json_config_base='{}')
    config = SimpleNamespace(cod_tipo_modelo='MEDIA_CRESCIMENTO',
                             json_configuracao='{"seq_qualificadores": [1]}')
    projecao, detalhada = sim._projetar_perna('C', config, [], simulador, modelos, pd)
    assert len(projecao) == 0 and detalhada is None
    assert projecao.attrs['degradacao'] == sim.MSG_PERNA_MEDIA_SEM_ANOS
    simulador.json_config_base = '{"anos": [2030]}'
    config.cod_tipo_modelo = 'CRESCIMENTO_ANO'
    projecao, _ = sim._projetar_perna('C', config, [], simulador, modelos, pd)
    assert projecao.attrs['degradacao'] == sim.MSG_PERNA_ANOS_CRESCIMENTO.format(
        primeiro=2020, ultimo=2029)


def test_validacao_da_perna_com_mensagens_da_base_historica():
    from fluxocaixa.services import simulador_cenario_service as sim

    with pytest.raises(RegraNegocioError) as erro:
        sim._validar_configuracao_da_perna('MEDIA_CRESCIMENTO', {}, 2030, '{"anos": []}')
    assert str(erro.value) == ("Escolha pelo menos um ano na Base Histórica para a média de "
                               "crescimento da perna.")
    with pytest.raises(RegraNegocioError) as erro:
        sim._validar_configuracao_da_perna('CRESCIMENTO_ANO', {}, 2030, '{"anos": [2015]}')
    assert str(erro.value) == ("Os anos da Base Histórica (referência do crescimento na perna) "
                               "devem estar entre 2020 e 2029.")
    with pytest.raises(RegraNegocioError, match="^O mês de referência"):
        sim._validar_configuracao_da_perna('CRESCIMENTO_ANO', {'mes_referencia': 13}, 2030, None)
    sim._validar_configuracao_da_perna('CRESCIMENTO_ANO', {}, 2030, '{"anos": [2029]}')
    sim._validar_configuracao_da_perna('FORMULA', {}, 2030, '{"anos": [2015]}')


def test_marcacao_revalida_o_crescimento_no_calculo():
    from fluxocaixa.services import metodo_qualificador_service as mq

    ex = mq._Execucao.__new__(mq._Execucao)
    ex.ano, ex.avisos, ex.status = 2030, [], {}
    folhas = [SimpleNamespace(seq_qualificador=1)]
    assert mq._treinar(ex, 'C', {'modelo': 'CRESCIMENTO_ANO', 'anos_referencia': [2030]},
                       folhas, 1) is None
    assert ex.status[1]['status'] == 'LACUNA'
    assert ex.status[1]['nota'] == ("Os anos de referência do crescimento devem estar entre "
                                    "2020 e 2029.")
