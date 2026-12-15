"""Queda dos modelos até a média de 12 meses (previsao R42, CH-55c) —
falhas provocadas por monkeypatch, sem depender de série patológica."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from fluxocaixa.services import modelos_economicos_service as modelos
from fluxocaixa.services.validacao import RegraNegocioError

MEDIA = "usada a média dos últimos 12 meses."


def _serie(n=36, base=100.0):
    valores = [base + (i % 12) * 10 for i in range(n)]
    return pd.DataFrame({'data': pd.date_range('2027-01-01', periods=n, freq='MS'),
                         'valor': valores})


def _media_esperada(serie):
    return round(float(serie['valor'].tail(12).mean()), 6)


class _Quebra:
    """Classe de modelo que falha na construção quando `falhar(**kw)`."""

    def __init__(self, original, falhar):
        self.original, self.falhar = original, falhar

    def __call__(self, *args, **kwargs):
        if self.falhar(*args, **kwargs):
            raise RuntimeError("explodiu em inglês")
        return self.original(*args, **kwargs)


def test_holt_winters_amortecido_recua_para_o_aditivo_simples(monkeypatch):
    monkeypatch.setattr(modelos, 'ExponentialSmoothing',
                        _Quebra(modelos.ExponentialSmoothing,
                                lambda *a, **k: k.get('damped_trend')))
    df = modelos.projetar_holt_winters(_serie(), 12, {'damped_trend': True}, 2030)
    assert df.attrs['avisos'] == [
        "Holt-Winters com tendência amortecida não convergiu (o Holt-Winters não encontrou "
        "parâmetros válidos); usado Holt-Winters aditivo simples."]
    assert df.attrs['degradado'] is True and df.attrs['metodo_efetivo'] == 'HOLT_WINTERS'
    assert len(df) == 12 and (df['valor_projetado'] > 0).all()


def test_holt_winters_que_falha_duas_vezes_usa_a_media(monkeypatch):
    monkeypatch.setattr(modelos, 'ExponentialSmoothing',
                        _Quebra(modelos.ExponentialSmoothing, lambda *a, **k: True))
    serie = _serie()
    df = modelos.projetar_holt_winters(serie, 12, {'use_boxcox': True}, 2030)
    assert df.attrs['avisos'] == [
        "Holt-Winters não convergiu (o Holt-Winters não encontrou parâmetros válidos); "
        "Holt-Winters aditivo simples também não (o Holt-Winters não encontrou parâmetros "
        f"válidos); {MEDIA}"]
    assert df.attrs['metodo_efetivo'] == 'MEDIA_HISTORICA'
    assert set(df['valor_projetado'].round(6)) == {_media_esperada(serie)}


def test_holt_winters_simples_que_falha_vai_direto_para_a_media(monkeypatch):
    monkeypatch.setattr(modelos, 'ExponentialSmoothing',
                        _Quebra(modelos.ExponentialSmoothing, lambda *a, **k: True))
    df = modelos.projetar_holt_winters(_serie(), 12, {}, 2030)
    assert df.attrs['avisos'] == [
        f"Holt-Winters não convergiu (o Holt-Winters não encontrou parâmetros válidos); {MEDIA}"]


def test_previsao_nao_finita_do_holt_winters_e_falha(monkeypatch):
    original = modelos.ExponentialSmoothing

    class _Nan:
        def __init__(self, *a, **k):
            self.modelo = original(*a, **k)

        def fit(self, *a, **k):
            self.modelo.fit(*a, **k)
            return SimpleNamespace(forecast=lambda steps: np.full(steps, np.nan))

    monkeypatch.setattr(modelos, 'ExponentialSmoothing', _Nan)
    df = modelos.projetar_holt_winters(_serie(), 12, {}, 2030)
    assert df.attrs['avisos'] == [
        f"Holt-Winters não convergiu (a previsão do Holt-Winters não é finita); {MEDIA}"]
    assert np.isfinite(df['valor_projetado']).all()


def test_media_usa_a_serie_original_no_multiplicativo(monkeypatch):
    monkeypatch.setattr(modelos, 'ExponentialSmoothing',
                        _Quebra(modelos.ExponentialSmoothing, lambda *a, **k: True))
    serie = _serie()
    serie.loc[0, 'valor'] = -50.0  # força o deslocamento do multiplicativo
    df = modelos.projetar_holt_winters(serie, 12, {'seasonal': 'mul'}, 2030)
    assert set(df['valor_projetado'].round(6)) == {_media_esperada(serie)}


def test_sazonalidade_curta_avisa_com_ponto():
    df = modelos.projetar_holt_winters(_serie(18), 12, {}, 2030)
    assert df.attrs['avisos'][0] == ("Holt-Winters sem sazonalidade: a sazonalidade exige 24 "
                                     "meses de histórico (encontrados 18).")
    assert 'degradado' not in df.attrs


def test_arima_recua_para_111_e_depois_para_a_media(monkeypatch):
    monkeypatch.setattr(modelos, 'ARIMA',
                        _Quebra(modelos.ARIMA, lambda *a, **k: k.get('order') == (2, 1, 2)))
    df = modelos.projetar_arima(_serie(), 12, {'p': 2, 'q': 2}, 2030)
    assert df.attrs['avisos'] == [
        "ARIMA(2,1,2) não convergiu (o otimizador não encontrou parâmetros válidos); "
        "usado ARIMA(1,1,1)."]
    assert df.attrs['ordem'] == (1, 1, 1) and df.attrs['metodo_efetivo'] == 'ARIMA'
    monkeypatch.setattr(modelos, 'ARIMA', _Quebra(modelos.ARIMA.original, lambda *a, **k: True))
    serie = _serie()
    df = modelos.projetar_arima(serie, 12, {'p': 2, 'q': 2}, 2030)
    assert df.attrs['avisos'] == [
        "ARIMA(2,1,2) não convergiu (o otimizador não encontrou parâmetros válidos); "
        "ARIMA(1,1,1) também não (o otimizador não encontrou parâmetros válidos); " + MEDIA]
    assert set(df['valor_projetado'].round(6)) == {_media_esperada(serie)}
    df = modelos.projetar_arima(serie, 12, {}, 2030)
    assert df.attrs['avisos'] == [  # como a referência: tenta o (1,1,1) de novo
        "ARIMA(1,1,1) não convergiu (o otimizador não encontrou parâmetros válidos); "
        f"ARIMA(1,1,1) também não (o otimizador não encontrou parâmetros válidos); {MEDIA}"]
    assert df.attrs['metodo_efetivo'] == 'MEDIA_HISTORICA' and df.attrs['degradado'] is True
    df = modelos.projetar_arima(serie, 12, {'auto_order': True}, 2030)
    assert df.attrs['avisos'][0].startswith(
        "ARIMA(1,1,1) não convergiu (nenhuma ordem de 0 a 3 convergiu); ")


def test_arima_com_previsao_nao_finita(monkeypatch):
    original = modelos.ARIMA

    class _Nan:
        def __init__(self, *a, **k):
            self.modelo = original(*a, **k)

        def fit(self, *a, **k):
            return SimpleNamespace(forecast=lambda steps: np.full(steps, np.inf), aic=1.0)

    monkeypatch.setattr(modelos, 'ARIMA', _Nan)
    df = modelos.projetar_arima(_serie(), 12, {'p': 2}, 2030)
    assert df.attrs['avisos'][0] == (
        "ARIMA(2,1,1) não convergiu (a previsão não é finita); ARIMA(1,1,1) também não "
        f"(a previsão não é finita); {MEDIA}")


def test_sarima_recua_para_arima_111(monkeypatch):
    monkeypatch.setattr(modelos, 'SARIMAX', _Quebra(modelos.SARIMAX, lambda *a, **k: True))
    df = modelos.projetar_sarima(_serie(), 12, {}, 2030)
    assert df.attrs['avisos'] == [
        "SARIMA não convergiu (o otimizador não encontrou parâmetros válidos); "
        "usado ARIMA(1,1,1)."]
    assert df.attrs['metodo_efetivo'] == 'ARIMA' and df.attrs['degradado'] is True


def test_biblioteca_ausente_e_previsao_nao_finita_no_ml(monkeypatch):
    serie = _serie()
    monkeypatch.setattr(modelos, 'HAS_XGBOOST', False)
    df = modelos.projetar_xgboost(serie, 12, {}, 2030)
    assert df.attrs['avisos'] == [
        "XGBoost não pôde ser calculado (biblioteca do XGBoost indisponível ou com erro "
        f"(ImportError: XGBoost não instalado)); {MEDIA}"]
    assert df.attrs['metodo_efetivo'] == 'MEDIA_HISTORICA'
    assert set(df['valor_projetado'].round(6)) == {_media_esperada(serie)}

    class _NanModelo:
        def fit(self, X, y):
            return self

        def predict(self, X):
            return np.array([np.nan])

    monkeypatch.setattr(modelos, 'HAS_XGBOOST', True)
    monkeypatch.setattr(modelos, 'XGBRegressor', lambda **k: _NanModelo(), raising=False)
    df = modelos.projetar_xgboost(serie, 12, {}, 2030)
    assert df.attrs['avisos'] == [
        f"XGBoost não pôde ser calculado (a previsão do XGBoost não é finita); {MEDIA}"]
    monkeypatch.setattr(modelos, 'HAS_LIGHTGBM', True)

    class _Erro(_NanModelo):
        def fit(self, X, y):
            raise ValueError("boom")

    monkeypatch.setattr(modelos, 'LGBMRegressor', lambda **k: _Erro(), raising=False)
    df = modelos.projetar_lightgbm(serie, 12, {}, 2030)
    assert df.attrs['avisos'] == [
        "LightGBM não pôde ser calculado (biblioteca do LightGBM indisponível ou com erro "
        f"(ValueError: boom)); {MEDIA}"]


def test_ml_com_serie_curta_continua_erro_de_negocio(monkeypatch):
    monkeypatch.setattr(modelos, 'HAS_XGBOOST', False)
    with pytest.raises(RegraNegocioError):
        modelos.projetar_xgboost(_serie(13), 12, {}, 2030)


def test_statsmodels_ausente_cai_na_media(monkeypatch):
    monkeypatch.setattr(modelos, 'HAS_STATSMODELS', False)
    for motor, inicio in ((modelos.projetar_holt_winters, "Holt-Winters não convergiu"),
                          (modelos.projetar_arima, "ARIMA(1,1,1) não convergiu"),
                          (modelos.projetar_sarima, "SARIMA não convergiu")):
        df = motor(_serie(), 12, {}, 2030)
        assert df.attrs['avisos'][-1].startswith(inicio) and df.attrs['avisos'][-1].endswith(MEDIA)
        assert df.attrs['metodo_efetivo'] == 'MEDIA_HISTORICA'


def test_memoria_da_execucao_calcula_uma_vez_e_isola_as_copias():
    from fluxocaixa.services.serie_historica import versao_fixada

    chamadas = []

    def motor(dados, n, cfg, ano):
        chamadas.append(1)
        df = pd.DataFrame({'data': [pd.Timestamp(2030, 1, 1)], 'valor_projetado': [1.0]})
        df.attrs['avisos'] = ['a']
        return df

    serie = _serie(12)
    modelos.projetar_com_memoria('X', motor, serie, 12, {'b': 1, 'a': 2}, 2030)
    modelos.projetar_com_memoria('X', motor, serie, 12, {'b': 1, 'a': 2}, 2030)
    assert len(chamadas) == 2  # fora da execução, sem memória
    with versao_fixada(0):
        primeira = modelos.projetar_com_memoria('X', motor, serie, 12, {'b': 1, 'a': 2}, 2030)
        primeira.attrs['avisos'].append('sujo')
        primeira.loc[0, 'valor_projetado'] = 99.0
        segunda = modelos.projetar_com_memoria('X', motor, serie, 12, {'a': 2, 'b': 1}, 2030)
        assert segunda.attrs['avisos'] == ['a'] and segunda['valor_projetado'].tolist() == [1.0]
        with versao_fixada(0):  # aninhado reaproveita
            modelos.projetar_com_memoria('X', motor, serie, 12, {'a': 2, 'b': 1}, 2030)
        modelos.projetar_com_memoria('Y', motor, serie, 12, {'a': 2, 'b': 1}, 2030)
        outra = serie.copy()
        outra.loc[0, 'valor'] = 0.0
        modelos.projetar_com_memoria('X', motor, outra, 12, {'a': 2, 'b': 1}, 2030)
    assert len(chamadas) == 5


def test_memoria_da_serie_na_execucao(monkeypatch):
    from datetime import date

    from fluxocaixa.services import serie_historica as sh

    somas = []
    monkeypatch.setattr(sh, 'raiz_de', lambda seq: seq)
    monkeypatch.setattr(sh, '_somar', lambda comps, i, f, valores, estimados=None:
                        somas.append(1) or valores.update({(2030, 1): 5.0}))
    with sh.versao_fixada(0):
        a = sh.serie_mensal([7], date(2030, 1, 1), date(2030, 12, 31))
        a.valores[(2030, 2)] = 9.0
        b = sh.serie_mensal([7], date(2030, 1, 1), date(2030, 12, 31))
        sh.serie_mensal([7], date(2029, 1, 1), date(2030, 12, 31))
    assert b.valores == {(2030, 1): 5.0}
    assert len(somas) == 2
    # fora da execução não há memória (versão explícita: sem consultar o banco
    # antes da fixture da aplicação recriar o test.db)
    sh.serie_mensal([7], date(2030, 1, 1), date(2030, 12, 31), versao=0)
    assert len(somas) == 3


def test_backtest_mede_o_metodo_efetivo(monkeypatch):
    from fluxocaixa.services import backtest_service

    monkeypatch.setattr(modelos, 'HAS_XGBOOST', False)
    projecao, degradacao, efetivo = backtest_service._executar_modelo('XGBOOST', _serie(), 2030)
    assert efetivo == 'MEDIA_HISTORICA' and degradacao.startswith("XGBoost não pôde ser calculado")
    _projecao, degradacao, efetivo = backtest_service._executar_modelo('MEDIA_HISTORICA', _serie(), 2030)
    assert efetivo == 'MEDIA_HISTORICA' and degradacao is None


def test_media_e_dos_ultimos_12_meses_da_serie_com_tendencia(monkeypatch):
    monkeypatch.setattr(modelos, 'ExponentialSmoothing',
                        _Quebra(modelos.ExponentialSmoothing, lambda *a, **k: True))
    serie = pd.DataFrame({'data': pd.date_range('2027-01-01', periods=36, freq='MS'),
                          'valor': [float(i) for i in range(1, 37)]})
    df = modelos.projetar_holt_winters(serie, 12, {}, 2030)
    assert set(df['valor_projetado'].round(6)) == {30.5}


def test_sarima_com_previsao_nao_finita(monkeypatch):
    original = modelos.SARIMAX

    class _Nan:
        def __init__(self, *a, **k):
            self.modelo = original(*a, **k)

        def fit(self, *a, **k):
            return SimpleNamespace(forecast=lambda steps: np.full(steps, np.nan))

    monkeypatch.setattr(modelos, 'SARIMAX', _Nan)
    df = modelos.projetar_sarima(_serie(), 12, {}, 2030)
    assert df.attrs['avisos'] == [
        "SARIMA não convergiu (a previsão não é finita); usado ARIMA(1,1,1)."]


def test_so_folha_projetada_e_marcada_como_recuo():
    from fluxocaixa.services import metodo_qualificador_service as mq

    ex = SimpleNamespace(status={1: {'status': 'PROJETADA'}, 2: {'status': 'LACUNA'}},
                         degradados={1: 'MEDIA_HISTORICA', 2: 'MEDIA_HISTORICA', 3: 'ARIMA'})
    mq._anotar_degradados(ex)
    assert ex.status == {1: {'status': 'PROJETADA', 'degradado': True,
                             'metodo_efetivo': 'MEDIA_HISTORICA'},
                         2: {'status': 'LACUNA'}}


def test_perna_declara_um_aviso_por_linha():
    from fluxocaixa.services.simulador_cenario_service import _degradacoes_das_pernas

    com_lista = pd.DataFrame()
    com_lista.attrs = {'avisos': ['a; b', 'c'], 'degradacao': 'a; b; c'}
    so_texto = pd.DataFrame()
    so_texto.attrs = {'degradacao': 'x'}
    assert _degradacoes_das_pernas({'receita': (com_lista, None), 'despesa': (so_texto, None),
                                    'outra': (pd.DataFrame(), None)}) == [
        {'perna': 'receita', 'mensagem': 'a; b'}, {'perna': 'receita', 'mensagem': 'c'},
        {'perna': 'despesa', 'mensagem': 'x'}]


def test_box_cox_que_falha_recua_para_o_aditivo_simples(monkeypatch):
    monkeypatch.setattr(modelos, 'ExponentialSmoothing',
                        _Quebra(modelos.ExponentialSmoothing, lambda *a, **k: k.get('use_boxcox')))
    df = modelos.projetar_holt_winters(_serie(), 12, {'use_boxcox': True}, 2030)
    assert df.attrs['avisos'] == [
        "Holt-Winters não convergiu (o Holt-Winters não encontrou parâmetros válidos); "
        "usado Holt-Winters aditivo simples."]
    assert df.attrs['metodo_efetivo'] == 'HOLT_WINTERS'


def test_versao_fixada_aninhada_herda_a_versao():
    from fluxocaixa.services import serie_historica as sh

    with sh.versao_fixada(7) as externa:
        with sh.versao_fixada() as interna:
            assert (externa, interna) == (7, 7)
        with sh.versao_fixada(8) as outra:
            assert outra == 8 and sh._versao_vigente() == 8
        assert sh._versao_vigente() == 7


def test_no_com_varias_folhas_avisa_pelo_codigo_do_no_e_marca_todas(monkeypatch):
    from fluxocaixa.services import metodo_qualificador_service as mq

    def degradada(*a, **k):
        df = pd.DataFrame({'data': pd.date_range('2030-01-01', periods=12, freq='MS'),
                           'valor_projetado': [1.0] * 12})
        df.attrs.update({'avisos': ['X recuou.'], 'degradado': True,
                         'metodo_efetivo': 'MEDIA_HISTORICA'})
        return df

    monkeypatch.setattr(modelos, 'obter_serie_do_ano_base', lambda *a, **k: _serie())
    monkeypatch.setattr(modelos, 'projetar_holt_winters', degradada)
    monkeypatch.setattr(mq, '_codigo_do_no', lambda seq_no, folhas: '1.9')
    ex = mq._Execucao.__new__(mq._Execucao)
    ex.ano, ex.avisos, ex.status, ex.degradados = 2030, [], {}, {}
    folhas = [SimpleNamespace(seq_qualificador=11), SimpleNamespace(seq_qualificador=12)]
    assert mq._treinar(ex, 'C', {'modelo': 'HOLT_WINTERS'}, folhas, 10)
    assert ex.avisos == ['1.9: X recuou.']
    assert ex.degradados == {11: 'MEDIA_HISTORICA', 12: 'MEDIA_HISTORICA'}


def test_codigo_do_no_de_uma_folha_e_o_dela():
    from fluxocaixa.services import metodo_qualificador_service as mq

    assert mq._codigo_do_no(5, [SimpleNamespace(num_qualificador='1.2.3')]) == '1.2.3'


def test_ranking_deixa_de_fora_o_ano_que_recuou():
    from fluxocaixa.services.backtest_service import _rankear_modelos

    def detalhe(ano, efetivo, proj):
        return {'ano_teste': ano, 'metodo_efetivo': efetivo, 'projecao': {'1': proj},
                'real': {'1': 100.0}}

    filhos = [
        {'modelos': {'XGBOOST': {'detalhes_por_ano': [detalhe(2030, 'MEDIA_HISTORICA', 100.0)]},
                     'ARIMA': {'detalhes_por_ano': [detalhe(2030, 'ARIMA', 90.0)]}},
         'melhor_modelo': 'ARIMA'},
        {'modelos': {'XGBOOST': {'detalhes_por_ano': [detalhe(2030, 'XGBOOST', 50.0),
                                                       detalhe(2031, 'MEDIA_HISTORICA', 100.0)]}},
         'melhor_modelo': 'XGBOOST'},
    ]
    ranking = {r['modelo']: r for r in _rankear_modelos(filhos, ['XGBOOST', 'ARIMA'])['ranking']}
    assert ranking['XGBOOST']['wmape_medio'] == 50.0      # só o ano medido como XGBoost
    assert ranking['XGBOOST']['anos_com_recuo'] == 2
    assert ranking['XGBOOST']['total_testados'] == 1
    assert ranking['ARIMA']['wmape_medio'] == 10.0


def test_versao_reconstruida_traz_o_recuo_gravado(monkeypatch):
    import json

    from fluxocaixa.services import projecao_versao_service as pv

    versao = SimpleNamespace(json_resumo=json.dumps({
        'degradacoes': [{'perna': 'receita', 'mensagem': 'ARIMA recuou.'}],
        'avisos_marcacoes': ['1.2: HW recuou.']}), cod_periodicidade='MENSAL')
    monkeypatch.setattr(pv.repo, 'get_ultima_publicada', lambda seq: versao)
    monkeypatch.setattr(pv.repo, 'get_valores_by_versao', lambda seq: [])
    monkeypatch.setattr(pv, '_periodicidade_da_versao', lambda v: 'MENSAL')
    monkeypatch.setattr(pv, 'SimuladorCenario', SimpleNamespace(query=SimpleNamespace(get=lambda s: None)))
    versao.seq_projecao_versao = 1
    resultado, _ = pv.resultado_da_versao(9)
    assert resultado['degradacoes'] == [{'perna': 'receita', 'mensagem': 'ARIMA recuou.'}]
    assert resultado['avisos_marcacoes'] == ['1.2: HW recuou.']

    from fluxocaixa.web.simulador_cenarios import avisos_dos_modelos

    assert avisos_dos_modelos(resultado) == ['Receita: ARIMA recuou.', '1.2: HW recuou.']
