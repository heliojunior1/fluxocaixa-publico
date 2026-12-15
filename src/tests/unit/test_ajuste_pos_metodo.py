"""Ajuste depois de qualquer método (previsao R43, CH-55d) — bordas."""
import datetime as dt
from types import SimpleNamespace

import pandas as pd

from fluxocaixa.services import simulador_cenario_service as sim


def _config(modelo='MEDIA_HISTORICA', quals=(1,)):
    import json

    return SimpleNamespace(cod_tipo_modelo=modelo,
                           json_configuracao=json.dumps({'seq_qualificadores': list(quals)}))


def _ajuste(seq, mes, tipo, valor, ano=2030):
    return SimpleNamespace(seq_qualificador=seq, ano=ano, mes=mes, cod_tipo_ajuste=tipo,
                           val_ajuste=valor)


def _simulador(periodicidade='MENSAL', periodos=12):
    return SimpleNamespace(cod_periodicidade=periodicidade, ano_base=2030, num_periodos=periodos)


def _detalhada(linhas, timestamp=True):
    conv = pd.Timestamp if timestamp else (lambda d: dt.date.fromisoformat(d))
    return pd.DataFrame([{'data': conv(d), 'seq_qualificador': s, 'valor_projetado': v,
                          'cod_metodo': m} for d, s, v, m in linhas])


def _aplicar(detalhada, ajustes, config=None, simulador=None, status=None):
    total = pd.DataFrame({'data': [], 'valor_projetado': []})
    total.attrs = {'avisos': ['anterior']}
    return sim._aplicar_ajustes_pos_metodo('receita', total, detalhada, config or _config(),
                                           ajustes, simulador or _simulador(), pd, status)


def _valores(saida, seq=1):
    linhas = saida[saida['seq_qualificador'] == seq].sort_values('data')
    return [round(float(v), 2) for v in linhas['valor_projetado']]


def test_percentual_arredonda_meio_para_cima_e_reagrega():
    det = _detalhada([('2030-01-01', 1, 100.05, 'MEDIA_HISTORICA'),
                      ('2030-01-01', None, 7.0, 'MEDIA_HISTORICA'),
                      ('2030-02-01', 1, 100.0, 'MEDIA_HISTORICA')])
    total, saida, com_valor = _aplicar(det, [_ajuste(1, 1, 'P', 10)])
    assert saida['valor_projetado'].tolist() == [110.06, 7.0, 100.0]   # 110,055 → 110,06
    assert total['valor_projetado'].tolist() == [117.06, 100.0]
    assert total.attrs['avisos'] == ['anterior',
                                     'Ajustes da receita aplicados sobre o método MEDIA_HISTORICA.']
    assert com_valor == {1}


def test_meio_para_cima_mesmo_onde_o_float_arredonda_para_baixo():
    det = _detalhada([('2030-01-01', 1, 2.675, 'MEDIA_HISTORICA')])
    _total, saida, _ = _aplicar(det, [_ajuste(1, 1, 'P', 0)])
    assert saida['valor_projetado'].tolist() == [2.68]


def test_percentual_em_mes_sem_linha_nao_cria_e_valor_cria():
    det = _detalhada([('2030-01-01', 1, 100.0, 'MEDIA_HISTORICA')])
    total, saida, _ = _aplicar(det, [_ajuste(1, 5, 'P', 50)])
    assert len(saida) == 1
    assert total.attrs['avisos'][-1].startswith("1 ajuste(s) da receita sem efeito")
    _total, saida, _ = _aplicar(det, [_ajuste(1, 5, 'V', 30)])
    linha = saida[saida['data'] == pd.Timestamp('2030-05-01')]
    assert linha['valor_projetado'].tolist() == [30.0]
    assert linha['cod_metodo'].tolist() == ['MEDIA_HISTORICA']


def test_casa_pelo_mes_em_todo_o_horizonte_e_prefere_o_ano_base():
    det = _detalhada([('2030-01-01', 1, 100.0, 'MEDIA_HISTORICA'),
                      ('2031-01-01', 1, 100.0, 'MEDIA_HISTORICA')])
    _t, saida, _ = _aplicar(det, [_ajuste(1, 1, 'P', 10, ano=2029), _ajuste(1, 1, 'P', 20, ano=2030),
                                  _ajuste(1, 1, 'P', 50, ano=2028)], simulador=_simulador('MENSAL', 24))
    assert _valores(saida) == [120.0, 120.0]
    _t, saida, _ = _aplicar(det, [_ajuste(1, 1, 'P', 10, ano=2027), _ajuste(1, 1, 'P', 30, ano=2029)],
                            simulador=_simulador('MENSAL', 24))
    assert _valores(saida) == [130.0, 130.0]  # sem o do ano-base: o mais recente
    _t, saida, _ = _aplicar(det, [_ajuste(1, 1, 'P', 20, ano=2030), _ajuste(1, 1, 'P', 10, ano=2031)],
                            simulador=_simulador('MENSAL', 24))
    assert _valores(saida) == [120.0, 120.0]  # o do ano-base vence o mais recente


def test_folha_sem_metodo_avisa_sem_efeito():
    det = _detalhada([('2030-01-01', 1, 100.0, 'MEDIA_HISTORICA')])
    total, saida, _ = _aplicar(det, [_ajuste(9, 1, 'V', 30)])
    assert _valores(saida) == [100.0]
    assert total.attrs['avisos'] == ['anterior', "1 ajuste(s) da receita sem efeito: rubrica sem "
                                     "método no cenário ou mês fora do horizonte."]


def test_folha_padrao_sem_linha_recebe_valor_e_manual_ou_sem_projecao_nao():
    det = _detalhada([('2030-01-01', 2, 50.0, 'MANUAL'), ('2030-01-01', 3, 0.0, 'SEM_PROJECAO')])
    _total, saida, _ = _aplicar(det, [_ajuste(1, 1, 'V', 10), _ajuste(2, 1, 'V', 10),
                                      _ajuste(3, 1, 'V', 10)], config=_config(quals=(1,)))
    por_seq = {int(s): v for s, v in zip(saida['seq_qualificador'], saida['valor_projetado'])}
    assert por_seq == {1: 10.0, 2: 50.0, 3: 0.0}


def test_folha_nova_sem_detalhada_e_marcacao_em_lacuna_recebem_a_linha():
    total, saida, com_valor = _aplicar(None, [_ajuste(1, 1, 'V', 300)])
    assert _valores(saida) == [300.0] and com_valor == {1}
    status = {7: {'status': 'LACUNA', 'cod_metodo': 'PERCENTUAL'},
              8: {'status': 'DECLARADA', 'cod_metodo': 'SEM_PROJECAO'}}
    _t, saida, com_valor = _aplicar(None, [_ajuste(7, 1, 'V', 40), _ajuste(8, 1, 'V', 40)],
                                    config=_config(quals=()), status=status)
    assert _valores(saida, 7) == [40.0] and saida['cod_metodo'].tolist() == ['PERCENTUAL']
    assert com_valor == {7}


def test_anual_soma_os_valores_e_usa_a_media_dos_percentuais():
    det = _detalhada([('2030-01-01', 1, 12000.0, 'MEDIA_HISTORICA')])
    _t, saida, _ = _aplicar(det, [_ajuste(1, 1, 'P', 12), _ajuste(1, 6, 'P', 12)],
                            simulador=_simulador('ANUAL', 1))
    assert _valores(saida) == [12240.0]   # média dos 12 meses: 2%
    _t, saida, _ = _aplicar(det, [_ajuste(1, 1, 'V', 30), _ajuste(1, 6, 'V', 70)],
                            simulador=_simulador('ANUAL', 1))
    assert _valores(saida) == [12100.0]


def test_negativo_fica_em_zero_com_aviso():
    det = _detalhada([('2030-01-01', 1, 1000.0, 'MEDIA_HISTORICA')])
    total, saida, com_valor = _aplicar(det, [_ajuste(1, 1, 'V', -1500)])
    assert _valores(saida) == [0.0] and com_valor == set()
    assert total.attrs['avisos'][-1] == ("Ajustes da receita levariam 1 valor(es) abaixo de zero: "
                                         "ficaram em zero.")


def test_quinzenal_rateia_em_centavos_e_cria_o_periodo_que_falta():
    det = _detalhada([('2030-03-01', 1, 10.0, 'MEDIA_HISTORICA')])
    _t, saida, _ = _aplicar(det, [_ajuste(1, 3, 'V', 100)], simulador=_simulador('QUINZENAL', 24))
    assert _valores(saida) == [60.0, 50.0]
    _t, saida, _ = _aplicar(_detalhada([('2030-01-01', 1, 0.0, 'MEDIA_HISTORICA')]),
                            [_ajuste(1, 2, 'V', 100)], simulador=_simulador('SEMANAL', 52))
    fevereiro = saida[pd.to_datetime(saida['data']).dt.month == 2]
    assert round(float(fevereiro['valor_projetado'].sum()), 2) == 100.0


def test_preserva_o_tipo_de_data_e_o_rastro_de_calculo():
    det = _detalhada([('2030-01-01', 1, 100.0, 'MEDIA_HISTORICA')], timestamp=False)
    det['seq_qualificador_calculo'] = 99
    total, saida, _ = _aplicar(det, [_ajuste(1, 2, 'V', 10)])
    assert all(isinstance(d, dt.date) and not isinstance(d, pd.Timestamp) for d in saida['data'])
    assert all(isinstance(d, dt.date) for d in total['data'])
    assert saida['seq_qualificador_calculo'].tolist() == [99, 99]


def test_perna_agregada_sem_rubrica_avisa_e_manual_nao():
    total = pd.DataFrame({'data': [pd.Timestamp('2030-01-01')], 'valor_projetado': [5.0]})
    saida, det, _ = sim._aplicar_ajustes_pos_metodo('receita', total, None, _config('REGRESSAO'),
                                                    [_ajuste(1, 1, 'V', 3)], _simulador(), pd)
    assert det is None and saida.attrs['avisos'] == [
        "Ajustes da receita não aplicados: o método REGRESSAO não projeta por rubrica."]
    total = pd.DataFrame({'data': [], 'valor_projetado': []})
    saida, _d, _ = sim._aplicar_ajustes_pos_metodo('receita', total, None, _config('MANUAL', ()),
                                                   [_ajuste(1, 1, 'V', 3)], _simulador(), pd)
    assert saida.attrs['avisos'][-1].startswith("1 ajuste(s) da receita sem efeito")


def test_sem_ajuste_ou_sem_config_nada_muda():
    det = _detalhada([('2030-01-01', 1, 100.0, 'MEDIA_HISTORICA')])
    total = pd.DataFrame({'data': [], 'valor_projetado': []})
    r = sim._aplicar_ajustes_pos_metodo('receita', total, det, None, [_ajuste(1, 1, 'V', 1)],
                                        _simulador(), pd)
    assert r[0] is total and r[1] is det and r[2] == set()
    r = sim._aplicar_ajustes_pos_metodo('receita', total, det, _config(), [], _simulador(), pd)
    assert r[0] is total and r[1] is det


def test_total_do_cenario_casa_pernas_com_tipos_de_data_diferentes():
    receita = pd.DataFrame({'data': [dt.date(2030, 1, 1)], 'valor_projetado': [10.0]})
    despesa = pd.DataFrame({'data': [pd.Timestamp('2030-01-01')], 'valor_projetado': [4.0]})
    total = sim._calcular_cenario_total(receita, despesa)
    assert total[['receita', 'despesa', 'saldo']].values.tolist() == [[10.0, 4.0, 6.0]]



def test_aviso_de_sem_efeito_junto_do_aplicado():
    det = _detalhada([('2030-01-01', 1, 100.0, 'MEDIA_HISTORICA')])
    total, _saida, _ = _aplicar(det, [_ajuste(1, 1, 'V', 10), _ajuste(9, 1, 'V', 30)])
    assert total.attrs['avisos'][1:] == [
        'Ajustes da receita aplicados sobre o método MEDIA_HISTORICA.',
        '1 ajuste(s) da receita sem efeito: rubrica sem método no cenário ou mês fora do horizonte.']
