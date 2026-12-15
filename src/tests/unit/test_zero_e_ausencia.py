"""Zero × ausência na série de previsão (previsao R40, CH-55a) — regras puras,
com os limites da perna e a série substituídos."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

from fluxocaixa.services import formula_engine, metodo_qualificador_service as mq
from fluxocaixa.services import modelos_economicos_service as modelos
from fluxocaixa.services import serie_historica
from fluxocaixa.utils import relogio

AGORA = datetime(2030, 7, 15, 12, tzinfo=timezone.utc)  # último encerrado: 2030-06


@pytest.fixture()
def limites(monkeypatch):
    valores = {'C': ((2027, 4), (2031, 3)), 'D': (None, None)}
    monkeypatch.setattr(serie_historica, '_limites_da_perna', lambda perna: valores[perna])
    return valores


def _periodo(*args):
    with relogio.fixar(AGORA):
        return serie_historica.periodo_carregado(*args)


def test_periodo_comeca_no_primeiro_lancamento_e_para_no_ultimo_encerrado(limites):
    periodo = _periodo('C', 2026, 2031)
    assert (periodo.inicio, periodo.fim) == ((2027, 4), (2030, 6))
    assert not periodo.contem(2027, 3) and periodo.contem(2027, 4)
    assert periodo.contem(2030, 6) and not periodo.contem(2030, 7)


def test_periodo_recorta_a_janela(limites):
    periodo = _periodo('C', 2028, 2029)
    assert (periodo.inicio, periodo.fim) == ((2028, 1), (2029, 12))
    assert periodo.ano_carregado(2028) and not periodo.ano_carregado(2030)


def test_janela_inteira_no_futuro_vai_ate_o_ultimo_lancamento(limites):
    periodo = _periodo('C', 2031, 2032)
    assert (periodo.inicio, periodo.fim) == ((2031, 1), (2031, 3))


def test_em_janeiro_a_janela_do_ano_corrente_nao_e_futura(limites):
    limites['C'] = ((2027, 4), (2034, 5))
    with relogio.fixar(datetime(2031, 1, 10, tzinfo=timezone.utc)):  # encerrado: 2030-12
        assert serie_historica.periodo_carregado('C', 2031, 2031) is None
        assert serie_historica.periodo_carregado('C', 2030, 2031).fim == (2030, 12)
        assert serie_historica.periodo_carregado('C', 2032, 2032).fim == (2032, 12)


def test_periodo_vazio_sem_lancamento_ou_janela_antes_do_inicio(limites):
    assert _periodo('D', 2027, 2030) is None
    assert _periodo('C', 2020, 2026) is None


def test_meses_do_periodo_atravessam_o_ano():
    periodo = serie_historica.PeriodoCarregado((2029, 11), (2030, 2))
    assert list(periodo.meses()) == [(2029, 11), (2029, 12), (2030, 1), (2030, 2)]


def _serie(monkeypatch, valores):
    monkeypatch.setattr(serie_historica, 'serie_mensal',
                        lambda seqs, inicio, fim: SimpleNamespace(valores=valores))


def test_base_sem_ano_carregado_e_erro_com_os_anos(limites, monkeypatch):
    _serie(monkeypatch, {})
    with relogio.fixar(AGORA), pytest.raises(formula_engine.SemBaseError) as erro:
        formula_engine.base_mensal([1], 'MEDIA_SIMPLES', {'anos': [2025, 2026]}, 'C')
    assert str(erro.value) == ("Nenhum ano da base (2025, 2026) tem série carregada de "
                               "receita: sem base para projetar.")


def test_base_sem_anos_configurados_e_erro(limites):
    with pytest.raises(formula_engine.SemBaseError, match="não tem anos de base"):
        formula_engine.base_mensal([1], 'MEDIA_SIMPLES', {}, 'C')


def test_base_media_mes_a_mes_com_zero_e_ausencia(limites, monkeypatch):
    _serie(monkeypatch, {(2028, 5): 300.0, (2029, 5): -100.0, (2030, 2): 90.0})
    with relogio.fixar(AGORA):
        base = formula_engine.base_mensal([1], 'MEDIA_SIMPLES', {'anos': [2028, 2029, 2030]}, 'C')
    assert base[5] == pytest.approx(400 / 3)      # 2030-05 carregado: zero entra
    assert base[2] == pytest.approx(30.0)         # 0 + 0 + 90
    assert base[8] == 0.0                         # 2030-08 ausente: só 2028 e 2029
    ponderada = None
    with relogio.fixar(AGORA):
        ponderada = formula_engine.base_mensal(
            [1], 'MEDIA_PONDERADA', {'anos': [2028, 2029, 2030],
                                     'pesos': {'2028': 1, '2029': 1, '2030': 2}}, 'C')
    assert ponderada[2] == pytest.approx(180 / 4)
    assert ponderada[8] == 0.0


def test_mes_sem_nenhum_ano_presente_fica_sem_base(limites, monkeypatch):
    _serie(monkeypatch, {(2030, 3): 50.0})
    with relogio.fixar(AGORA):
        base = formula_engine.base_mensal([1], 'MEDIA_SIMPLES', {'anos': [2030, 2031]}, 'C')
    assert base == {1: 0.0, 2: 0.0, 3: 50.0, 4: 0.0, 5: 0.0, 6: 0.0}
    assert formula_engine.calcular_base_anual  # soma só os meses presentes
    monkeypatch.setattr(formula_engine, 'base_mensal', lambda *a, **k: base)
    assert formula_engine.calcular_base_anual(1, 'MEDIA_SIMPLES', {'anos': [2030]}) == 50.0
    assert formula_engine.calcular_base(1, 9, 'MEDIA_SIMPLES', {'anos': [2030]}) is None


def test_rubrica_sem_realizado_no_periodo_e_erro_proprio(limites, monkeypatch):
    _serie(monkeypatch, {(2027, 2): 500.0, (2029, 1): 0.0})  # 2027-02 fora do período
    with relogio.fixar(AGORA), pytest.raises(formula_engine.SemRealizadoNaBaseError) as erro:
        formula_engine.base_mensal([1], 'MEDIA_SIMPLES', {'anos': [2027, 2029]}, 'C')
    assert str(erro.value) == "Sem realizado nos anos da base do cenário."


def test_base_valor_fixo_nao_consulta_serie():
    assert formula_engine.base_mensal([1], 'VALOR_FIXO', {'valor': -70}) == {
        m: 70.0 for m in range(1, 13)}


def test_aviso_de_anos_descartados_singular_e_plural(limites):
    with relogio.fixar(AGORA):
        assert formula_engine.aviso_anos_descartados('C', {'anos': [2029, 2031]}) == (
            "Base do cenário na receita: o ano 2031 não tem série carregada e ficou fora "
            "da média (anos usados: 2029).")
        assert formula_engine.aviso_anos_descartados('C', {'anos': [2025, 2026, 2028]}) == (
            "Base do cenário na receita: os anos 2025, 2026 não têm série carregada e "
            "ficaram fora da média (anos usados: 2028).")
        assert formula_engine.aviso_anos_descartados('C', {'anos': [2028]}) is None
        assert formula_engine.aviso_anos_descartados('C', {'anos': [2020]}) is None


def test_usa_base():
    assert formula_engine.usa_base("base * 1.05 + 100")
    assert not formula_engine.usa_base("100 + inflacao")


def _df(valores):
    return pd.DataFrame({'data': pd.date_range('2027-01-01', periods=len(valores), freq='MS'),
                         'valor': valores})


def test_zeros_a_esquerda_saem_quando_sobra_o_minimo():
    serie = _df([0.0] * 10 + [5.0] * 12)
    serie.attrs['versao_de_para'] = 3
    treino = modelos.serie_de_treino(serie, 12)
    assert len(treino) == 12 and treino['valor'].iloc[0] == 5.0
    assert treino.attrs['versao_de_para'] == 3


def test_zeros_a_esquerda_ficam_quando_cortar_deixaria_abaixo_do_minimo():
    serie = _df([0.0] * 28 + [5.0] * 8)
    assert len(modelos.serie_de_treino(serie, 12)) == 36
    assert len(modelos.serie_de_treino(_df([0.0] * 24 + [5.0] * 12), 12)) == 12
    assert len(modelos.serie_de_treino(_df([0.0] * 25 + [5.0] * 11), 12)) == 36


def test_serie_de_treino_sem_zero_inicial_ou_vazia():
    serie = _df([1.0, 0.0, 2.0])
    assert modelos.serie_de_treino(serie, 2) is serie
    vazia = pd.DataFrame(columns=['data', 'valor'])
    assert modelos.serie_de_treino(vazia, 12) is vazia


def test_serie_no_periodo_preenche_zero_e_recorta(limites):
    with relogio.fixar(AGORA):
        serie = modelos._serie_no_periodo_carregado(
            {(2027, 5): 10.0, (2027, 3): 99.0}, 'C', pd.Timestamp(2027, 1, 1).date(),
            pd.Timestamp(2027, 12, 31).date(), None)
    assert [d.month for d in serie['data']] == list(range(4, 13))
    assert serie['valor'].tolist() == [0.0, 10.0] + [0.0] * 7


def test_serie_no_periodo_so_de_zeros_e_vazia(limites):
    with relogio.fixar(AGORA):
        serie = modelos._serie_no_periodo_carregado(
            {(2028, 5): 0.0}, 'C', pd.Timestamp(2028, 1, 1).date(),
            pd.Timestamp(2028, 12, 31).date(), None)
    assert serie.empty


def test_percentual_sem_anos_fica_sem_anos_base_e_rotulo_avisa():
    assert mq.normalizar_config('PERCENTUAL', {'percentual': '5'}) == {'percentual': 5.0}
    assert mq.normalizar_config('PERCENTUAL', {'percentual': 5, 'anos_base': ''}) == {
        'percentual': 5.0}
    assert mq.normalizar_config('PERCENTUAL', {'percentual': 5, 'anos_base': '3'}) == {
        'percentual': 5.0, 'anos_base': 3}
    with pytest.raises(mq.RegraNegocioError, match="de 1 a 10 anos"):
        mq.normalizar_config('PERCENTUAL', {'percentual': 5, 'anos_base': 11})
    assert mq.rotulo('PERCENTUAL', {'percentual': 5}).endswith("· base do cenário")
    assert "base do cenário" not in mq.rotulo('PERCENTUAL', {'percentual': 5, 'anos_base': 2})


def test_formulario_rapido_grava_um_ano_e_so_ele_e_editavel():
    marcacao = SimpleNamespace(cod_metodo='PERCENTUAL', json_configuracao='{"percentual": 5}')
    assert mq.valor_do_formulario(marcacao)[0] == mq.MANTER
    marcacao.json_configuracao = '{"percentual": 5, "anos_base": 1}'
    assert mq.valor_do_formulario(marcacao) == ('PERCENTUAL', '5')
    marcacao.json_configuracao = '{"percentual": 5, "anos_base": 2}'
    assert mq.valor_do_formulario(marcacao)[0] == mq.MANTER


def test_serie_no_periodo_comeca_no_mes_da_janela(limites):
    with relogio.fixar(AGORA):
        serie = modelos._serie_no_periodo_carregado(
            {(2028, 5): 10.0}, 'C', pd.Timestamp(2028, 3, 1).date(),
            pd.Timestamp(2028, 12, 31).date(), None)
    assert serie['data'].iloc[0] == pd.Timestamp(2028, 3, 1)


def test_formulario_rapido_de_percentual_grava_um_ano():
    form = {'metodo_7': 'PERCENTUAL', 'param_7': '4'}
    assert mq.marcacoes_do_formulario(form) == {7: ('PERCENTUAL', {'percentual': '4',
                                                                 'anos_base': 1})}


def test_perna_formula_mes_sem_base_nao_projeta(monkeypatch):
    monkeypatch.setattr(formula_engine, 'base_mensal', lambda *a, **k: {1: 10.0})
    df = formula_engine.projetar_com_formula(1, 2030, 12, "base * 2", 'MEDIA_SIMPLES',
                                             {'anos': [2029]}, {})
    assert df['valor_projetado'].tolist() == [20.0]
    df = formula_engine.projetar_com_formula(1, 2030, 12, "100", 'MEDIA_SIMPLES',
                                             {'anos': [2029]}, {})
    assert len(df) == 12


def test_perna_formula_rubrica_sem_realizado_sai_com_aviso(monkeypatch):
    folhas = [SimpleNamespace(seq_qualificador=1, num_qualificador='2.1'),
              SimpleNamespace(seq_qualificador=2, num_qualificador='2.2')]
    monkeypatch.setattr(formula_engine, 'expressoes_do_cenario',
                        lambda seq, tipo: [(f, "base") for f in folhas])
    monkeypatch.setattr(formula_engine, 'aviso_anos_descartados', lambda *a, **k: None)
    monkeypatch.setattr('fluxocaixa.repositories.formula_repository.get_valores_cenario',
                        lambda seq: [])

    def projetar(folha, *args):
        if folha.seq_qualificador == 1:
            raise formula_engine.SemRealizadoNaBaseError(formula_engine.MSG_SEM_REALIZADO_NA_BASE)
        return pd.DataFrame([{'data': pd.Timestamp(2030, 1, 1).date(), 'seq_qualificador': 2,
                              'valor_projetado': 5.0}])

    monkeypatch.setattr(formula_engine, '_projetar_folha_formula', projetar)
    df = formula_engine.projetar_cenario_formula(9, 2030, 12, 'despesa', 'MENSAL',
                                                 'MEDIA_SIMPLES', {'anos': [2029]})
    assert df['seq_qualificador'].tolist() == [2]
    assert df.attrs['degradacao'] == "2.1: Fórmula não pôde ser avaliada: sem série nos anos da base para a variável base."

    def sem_base(folha, *args):
        raise formula_engine.SemBaseError("sem base")

    monkeypatch.setattr(formula_engine, '_projetar_folha_formula', sem_base)
    with pytest.raises(formula_engine.SemBaseError):
        formula_engine.projetar_cenario_formula(9, 2030, 12, 'despesa', 'MENSAL',
                                                'MEDIA_SIMPLES', {'anos': [2029]})


def _realizado(monkeypatch, por_ano):
    realizado = mq._Realizado()
    monkeypatch.setattr(realizado, 'mensal_conjunto', lambda seqs, ano: por_ano.get(ano, {}))
    monkeypatch.setattr(realizado, 'mensal', lambda seq, ano: por_ano.get(ano, {}))
    return realizado


def test_percentual_todo_zero_e_lacuna(limites, monkeypatch):
    realizado = _realizado(monkeypatch, {2029: {3: 0.0}})
    with relogio.fixar(AGORA):
        assert realizado.media_percentual([1], 2030, 2, 'C') == (
            {}, "Sem realizado na base do percentual (2028 a 2029).")
        assert realizado.media_percentual([1], 2030, 1, 'C')[1] == (
            "Sem realizado na base do percentual (2029).")


def test_perfil_pula_ano_completo_zerado(limites, monkeypatch):
    realizado = _realizado(monkeypatch, {2029: {}, 2028: {2: 30.0, 4: 10.0}})
    with relogio.fixar(AGORA):
        perfil = realizado.perfil_ultimo_ano_completo([1], 2031, 'C')
    assert perfil[2] == 0.75 and perfil[4] == 0.25


def test_perfil_sem_ano_completo_e_um_doze_avos(limites, monkeypatch):
    realizado = _realizado(monkeypatch, {2030: {1: 5.0}})
    with relogio.fixar(AGORA):  # 2030 vai só até junho
        perfil = realizado.perfil_ultimo_ano_completo([1], 2031, 'D')
    assert set(perfil.values()) == {1 / 12}


def test_aviso_da_base_sai_uma_vez_por_perna(monkeypatch):
    monkeypatch.setattr(formula_engine, 'aviso_anos_descartados',
                        lambda perna, config: f"aviso {perna}")
    ex = mq._Execucao.__new__(mq._Execucao)
    ex.simulador = SimpleNamespace(json_config_base='{"anos": [2029]}', cod_metodo_base=None)
    ex.avisos, ex._base, ex._base_avisada = [], None, set()
    for perna in ('C', 'C', 'D', 'D'):
        ex.avisar_base(perna)
    assert ex.avisos == ["aviso C", "aviso D"]
    ex.simulador.cod_metodo_base = 'VALOR_FIXO'
    ex.avisos, ex._base, ex._base_avisada = [], None, set()
    ex.avisar_base('C')
    assert ex.avisos == []


def test_limites_da_perna_inicio_da_perna_e_fim_geral(app):
    from datetime import date
    from decimal import Decimal

    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.models.lancamento import TIPO_CREDITO, TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    def limpar():
        db.session.rollback()
        for q in Qualificador.query.filter(Qualificador.num_qualificador.in_(
                ["2.986.1", "2.986"])).filter_by(num_ano_exercicio=2229).all():
            Movimento.query.filter_by(seq_qualificador=q.seq_qualificador).delete()
        db.session.commit()
        for codigo in ("2.986.1", "2.986"):
            q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=2229).first()
            if q is not None:
                db.session.delete(q)
                db.session.commit()

    limpar()
    try:
        pai = Qualificador(num_qualificador="2.986", dsc_qualificador="LP55",
                           num_ano_exercicio=2229, ind_status='A')
        db.session.add(pai)
        db.session.flush()
        folha = Qualificador(num_qualificador="2.986.1", dsc_qualificador="LP55 folha",
                             num_ano_exercicio=2229, ind_status='A',
                             cod_qualificador_pai=pai.seq_qualificador)
        db.session.add(folha)
        db.session.flush()
        origem = resolver_origem("Manual").cod_origem_lancamento
        for dia, tipo, status in ((date(1901, 3, 1), TIPO_DEBITO, 'A'),
                                  (date(1900, 6, 1), TIPO_DEBITO, 'I'),
                                  (date(2261, 11, 1), TIPO_CREDITO, 'A'),
                                  (date(9998, 12, 1), TIPO_CREDITO, 'I')):
            db.session.add(Movimento(dat_lancamento=dia, seq_qualificador=folha.seq_qualificador,
                                      val_lancamento=Decimal("1.00"), cod_tipo_lancamento=tipo,
                                      cod_origem_lancamento=origem, cod_pessoa_inclusao=1,
                                      ind_status=status))
        db.session.commit()
        despesa = serie_historica._limites_da_perna('D')
        receita = serie_historica._limites_da_perna('C')
        assert despesa[0] == (1901, 3) and receita[0] != (1901, 3)   # inativo não conta
        assert despesa[1] == receita[1] and (2261, 11) <= despesa[1] < (9998, 12)
        # memo da execução: a segunda leitura não consulta o banco
        with serie_historica.versao_fixada(0):
            assert serie_historica._limites_da_perna('D') == despesa
            original = db.session.query
            db.session.query = None
            try:
                assert serie_historica._limites_da_perna('D') == despesa
                with serie_historica.versao_fixada(0):  # aninhado reaproveita (R42)
                    assert serie_historica._limites_da_perna('D') == despesa
            finally:
                db.session.query = original
    finally:
        limpar()


def test_backtest_recorta_zeros_a_esquerda_como_a_producao(monkeypatch):
    from fluxocaixa.services import backtest_service

    tamanhos = []

    def motor(dados, periodos, config, ano):
        tamanhos.append(len(dados))
        return pd.DataFrame({'data': pd.date_range(f'{ano}-01-01', periods=12, freq='MS'),
                             'valor_projetado': [1.0] * 12})

    monkeypatch.setattr(modelos, 'projetar_holt_winters', motor)
    monkeypatch.setattr(modelos, 'projetar_media_historica', motor)
    serie = _df([0.0] * 10 + [5.0] * 12)
    backtest_service._executar_modelo('HOLT_WINTERS', serie, 2030)
    backtest_service._executar_modelo('MEDIA_HISTORICA', serie, 2030)
    assert tamanhos == [12, 22]


def _ex_treino():
    ex = mq._Execucao.__new__(mq._Execucao)
    ex.ano, ex.avisos, ex.status = 2030, [], {}
    return ex


def test_treino_mensagens_literais_e_perna_explicita(monkeypatch):
    pedidos = []

    def serie(seqs, ano, janela, hoje=None, minimo=None, perna=None):
        pedidos.append((perna, minimo))
        return _df([0.0] * 2 + [5.0] * 6)

    monkeypatch.setattr(modelos, 'obter_serie_do_ano_base', serie)
    folhas = [SimpleNamespace(seq_qualificador=1)]
    ex = _ex_treino()
    assert mq._treinar(ex, 'D', {'modelo': 'HOLT_WINTERS'}, folhas, 1) is None
    assert ex.status[1]['nota'] == (
        "Histórico insuficiente para Holt-Winters: 8 de 12 meses. Sugestão: projete no nó "
        "pai (a marcação no pai treina a série somada das folhas).")
    monkeypatch.setattr(modelos, 'obter_serie_do_ano_base',
                        lambda *a, **k: pedidos.append((k.get('perna'), k.get('minimo')))
                        or pd.DataFrame(columns=['data', 'valor']))
    ex = _ex_treino()
    assert mq._treinar(ex, 'C', {'modelo': 'MEDIA_HISTORICA'}, folhas, 1) is None
    assert ex.status[1]['nota'] == "Histórico insuficiente para a média histórica: 0 meses, mínimo 1."
    assert pedidos == [('D', None), ('C', None)]


def test_rota_avulsa_recorta_zeros_menos_na_media(monkeypatch):
    pedidos = []

    def serie(seqs, ano, janela, hoje=None, minimo=None, perna=None):
        pedidos.append(minimo)
        return _df([1.0] * 30)

    monkeypatch.setattr(modelos, 'obter_serie_do_ano_base', serie)
    monkeypatch.setattr(modelos, 'projetar_holt_winters', lambda *a: _df([1.0] * 12))
    monkeypatch.setattr(modelos, 'projetar_media_historica', lambda *a: _df([1.0] * 12))
    modelos.calcular_projecao('HOLT_WINTERS', [1], 12, 2030, {})
    modelos.calcular_projecao('MEDIA_HISTORICA', [1], 12, 2030, {})
    assert pedidos == [12, None]


def test_perna_passa_minimo_e_perna_para_a_serie(monkeypatch):
    from fluxocaixa.services import simulador_cenario_service as sim

    pedidos = []

    def serie(seqs, ano, janela, hoje=None, minimo=None, perna=None):
        pedidos.append((minimo, perna))
        return pd.DataFrame(columns=['data', 'valor'])

    falso = SimpleNamespace(JANELA_EM_ANOS=modelos.JANELA_EM_ANOS,
                            MINIMO_DE_MESES=modelos.MINIMO_DE_MESES,
                            obter_serie_do_ano_base=serie,
                            projetar_holt_winters=None, projetar_arima=None,
                            projetar_sarima=None, projetar_xgboost=None,
                            projetar_lightgbm=None, projetar_media_historica=None)
    simulador = SimpleNamespace(cod_periodicidade='MENSAL', ano_base=2030, num_periodos=12,
                                seq_simulador_cenario=1, json_config_base=None)
    for modelo in ('HOLT_WINTERS', 'MEDIA_HISTORICA'):
        config = SimpleNamespace(cod_tipo_modelo=modelo,
                                 json_configuracao='{"seq_qualificadores": [1]}')
        sim._projetar_perna('D', config, [], simulador, falso, pd)
    assert pedidos == [(12, 'D'), (None, 'D')]


def test_perna_formula_avisa_anos_descartados(monkeypatch):
    folha = SimpleNamespace(seq_qualificador=2, num_qualificador='2.2')
    monkeypatch.setattr(formula_engine, 'expressoes_do_cenario', lambda seq, tipo: [(folha, "base")])
    monkeypatch.setattr(formula_engine, 'aviso_anos_descartados', lambda perna, config: f"aviso {perna}")
    monkeypatch.setattr('fluxocaixa.repositories.formula_repository.get_valores_cenario',
                        lambda seq: [])
    monkeypatch.setattr(formula_engine, '_projetar_folha_formula', lambda *a: pd.DataFrame(
        [{'data': pd.Timestamp(2030, 1, 1).date(), 'seq_qualificador': 2, 'valor_projetado': 5.0}]))
    df = formula_engine.projetar_cenario_formula(9, 2030, 12, 'despesa', 'MENSAL',
                                                 'MEDIA_SIMPLES', {'anos': [2029]})
    assert df.attrs['degradacao'] == "aviso D"


def test_base_desconhecida_e_erro_e_valor_fixo_anual_e_o_valor():
    with pytest.raises(mq.RegraNegocioError, match="Método de base 'XPTO' não existe."):
        formula_engine.base_mensal([1], 'XPTO', {'anos': [2029]}, 'C')
    assert formula_engine.base_anual({m: 100.0 for m in range(1, 13)}, 'VALOR_FIXO') == 100.0
    assert formula_engine.base_anual({1: 100.0, 3: 30.0}, 'MEDIA_SIMPLES') == 130.0


def test_rubrica_sem_arvore_mantem_a_regra_antiga(monkeypatch):
    _serie(monkeypatch, {(2028, 5): 300.0})
    monkeypatch.setattr(serie_historica, 'perna_das_rubricas', lambda seqs: None)
    assert formula_engine.base_mensal([1], 'MEDIA_SIMPLES', {'anos': [2027, 2028]}) == {5: 300.0}


def test_motivo_da_formula_no_texto_da_referencia():
    assert formula_engine.motivo_da_formula(
        formula_engine.SemRealizadoNaBaseError("x")) == (
        "Fórmula não pôde ser avaliada: sem série nos anos da base para a variável base.")
    assert formula_engine.motivo_da_formula(formula_engine.SemBaseError("Sem base.")) == (
        "Fórmula não pôde ser avaliada: Sem base.")


def test_perna_formula_anual_sem_base_na_expressao_nao_le_base(monkeypatch):
    def sem_base(*a, **k):
        raise formula_engine.SemBaseError("sem base")

    monkeypatch.setattr(formula_engine, 'calcular_base_anual', sem_base)
    df = formula_engine.projetar_com_formula_anual(1, 2030, 1, "100", 'MEDIA_SIMPLES', {}, {})
    assert df['valor_projetado'].tolist() == [100.0]
    with pytest.raises(formula_engine.SemBaseError):
        formula_engine.projetar_com_formula_anual(1, 2030, 1, "base", 'MEDIA_SIMPLES', {}, {})


def test_percentual_de_grupo_pendente_sem_base_e_lacuna_dos_membros(monkeypatch):
    membros = [SimpleNamespace(seq_qualificador=11), SimpleNamespace(seq_qualificador=12)]
    grupo = (SimpleNamespace(seq=7), membros)
    monkeypatch.setattr(mq, '_unidades', lambda ex, folhas, metodo, seq_no: [grupo])
    ex = _ex_treino()
    emitidos = []
    ex.emitir_grupo = lambda *a: emitidos.append(a)
    ex.realizado = SimpleNamespace(
        media_percentual=lambda seqs, ano, anos, perna: ({}, "Sem realizado na base do percentual (2029)."))
    marcacao = SimpleNamespace(cod_metodo='PERCENTUAL', seq_qualificador=10)
    mq._projetar_grupo(ex, 'D', marcacao, {'percentual': 5, 'anos_base': 1}, membros)
    assert emitidos == []
    assert {s: (i['status'], i['nota']) for s, i in ex.status.items()} == {
        11: ('LACUNA', "Sem realizado na base do percentual (2029)."),
        12: ('LACUNA', "Sem realizado na base do percentual (2029).")}


def test_perna_declara_meses_com_valor_da_serie(monkeypatch):
    from fluxocaixa.services import simulador_cenario_service as sim

    serie = _df([0.0] * 20 + [5.0] * 4)
    falso = SimpleNamespace(
        JANELA_EM_ANOS=modelos.JANELA_EM_ANOS, MINIMO_DE_MESES=modelos.MINIMO_DE_MESES,
        obter_serie_do_ano_base=lambda *a, **k: serie,
        projetar_holt_winters=lambda *a: pd.DataFrame(
            {'data': pd.date_range('2030-01-01', periods=12, freq='MS'),
             'valor_projetado': [1.0] * 12}),
        projetar_arima=None, projetar_sarima=None, projetar_xgboost=None, projetar_lightgbm=None,
        projetar_com_memoria=lambda modelo, motor, dados, n, cfg, ano: motor(dados, n, cfg, ano))
    monkeypatch.setattr(mq, 'distribuir_projecao_agregada', lambda *a: None)
    simulador = SimpleNamespace(cod_periodicidade='MENSAL', ano_base=2030, num_periodos=12,
                                seq_simulador_cenario=1, json_config_base=None)
    config = SimpleNamespace(cod_tipo_modelo='HOLT_WINTERS',
                             json_configuracao='{"seq_qualificadores": [1]}')
    projecao, _ = sim._projetar_perna('C', config, [], simulador, falso, pd)
    assert projecao.attrs['serie_info']['pontos'] == 24
    assert projecao.attrs['serie_info']['meses_com_valor'] == 4
