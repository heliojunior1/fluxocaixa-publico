"""Base × projetado na tela do cenário (previsao R49, CH-40a).

Funções puras e tela. Ilha da tela: plano/ano-base 2232, base com VALOR_FIXO
(sem realizado), ramos 1.960 e 2.960, cenários "Cenário BP40U …".
"""
import json
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest

from fluxocaixa.services import previsao_base_projetado_service as bp

ANO = 2232


@pytest.mark.parametrize("perna, projetado, base, esperado", [
    ('C', 120, 100, bp.FAVORAVEL), ('C', 80, 100, bp.DESFAVORAVEL),
    ('D', 120, 100, bp.DESFAVORAVEL), ('D', 80, 100, bp.FAVORAVEL),
    ('C', 100.004, 100, bp.IGUAL), ('D', 99.996, 100, bp.IGUAL),
    ('C', 100.006, 100, bp.FAVORAVEL), ('C', 100, None, None), ('D', 0, 0, bp.IGUAL),
])
def test_tendencia(perna, projetado, base, esperado):
    assert bp.tendencia(perna, projetado, base) == esperado


def test_rotulos_do_servidor():
    assert bp.rotulo('MENSAL', date(2026, 3, 1)) == 'Mar/2026'
    assert bp.rotulo('QUINZENAL', date(2026, 3, 16)) == 'Q6'
    assert bp.rotulo('ANUAL', date(2026, 1, 1)) == '2026'
    assert bp.rotulo('SEMANAL', date(2026, 1, 5)) == 'S2'


def test_base_por_data_rateia_pela_quota_e_soma_no_anual():
    quinzenas = [date(2026, 1, 1), date(2026, 1, 16), date(2026, 2, 1)]
    assert bp._base_por_data({1: 100.0, 2: 40.0}, quinzenas, 'QUINZENAL') == {
        date(2026, 1, 1): 50.0, date(2026, 1, 16): 50.0, date(2026, 2, 1): 40.0}
    assert bp._base_por_data({1: 100.0}, [date(2026, 2, 1)], 'MENSAL') == {date(2026, 2, 1): None}
    assert bp._base_por_data({1: 100.0, 5: 20.0}, [date(2026, 1, 1)], 'ANUAL') == {date(2026, 1, 1): 120.0}


def test_base_valor_fixo_e_anual_rateada_por_12():
    simulador = SimpleNamespace(cod_metodo_base='VALOR_FIXO', json_config_base=json.dumps({'valor': -1200}))
    assert bp.base_mensal_da_folha(simulador, 1, 'C') == {m: 100.0 for m in range(1, 13)}


def test_base_sem_anos_e_json_invalido_ficam_sem_base(app):
    sem_anos = SimpleNamespace(cod_metodo_base='MEDIA_SIMPLES', json_config_base='{}')
    assert bp.base_mensal_da_folha(sem_anos, 1, 'C') is None
    invalido = SimpleNamespace(cod_metodo_base=None, json_config_base='{x')
    assert bp.base_mensal_da_folha(invalido, 1, 'C') is None


def _df(linhas):
    return pd.DataFrame(linhas, columns=['data', 'seq_qualificador', 'valor_projetado'])


def test_comparar_sem_detalhe_e_linha_sem_rubrica(app):
    simulador = SimpleNamespace(cod_periodicidade='MENSAL', cod_metodo_base='VALOR_FIXO',
                                json_config_base=json.dumps({'valor': 1200}))
    resultado = {'projecao_receita_detalhada': None,
                 'projecao_despesa_detalhada': _df([(date(2026, 1, 1), None, 10.0)])}
    assert bp.comparar(simulador, resultado) == {'C': None, 'D': None}


def test_comparar_um_periodo_sem_grafico(app):
    simulador = SimpleNamespace(cod_periodicidade='MENSAL', cod_metodo_base='VALOR_FIXO',
                                json_config_base=json.dumps({'valor': 1200}))
    resultado = {'projecao_receita_detalhada': _df([(date(2026, 1, 1), 999999901, 120.0)]),
                 'projecao_despesa_detalhada': None}
    saida = bp.comparar(simulador, resultado)['C']
    assert saida['grafico'] is None
    assert saida['linhas'][0]['celulas'][0] == {'projetado': 120.0, 'base': 100.0,
                                               'tendencia': bp.FAVORAVEL}


def test_comparar_soma_periodos_repetidos_e_monta_series(app):
    simulador = SimpleNamespace(cod_periodicidade='MENSAL', cod_metodo_base='VALOR_FIXO',
                                json_config_base=json.dumps({'valor': 1200}))
    resultado = {'projecao_despesa_detalhada': _df([
        (pd.Timestamp(2026, 1, 1), 999999901, 60.0), (pd.Timestamp(2026, 1, 1), 999999901, 60.0),
        (pd.Timestamp(2026, 2, 1), 999999901, 90.0)]), 'projecao_receita_detalhada': None}
    saida = bp.comparar(simulador, resultado)['D']
    assert [c['projetado'] for c in saida['linhas'][0]['celulas']] == [120.0, 90.0]
    assert [c['tendencia'] for c in saida['linhas'][0]['celulas']] == [bp.DESFAVORAVEL, bp.FAVORAVEL]
    assert saida['grafico']['base'] == [100.0, 100.0]
    assert saida['grafico']['projetado'] == [120.0, 90.0]
    assert saida['grafico']['rotulos'] == ['Jan/2026', 'Fev/2026']
    assert saida['grafico']['titulo'] == 'Base × Projetado de Despesa por período'


# ---------------------------------------------------------------------------
# tela
# ---------------------------------------------------------------------------

def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, ProjecaoValor, ProjecaoVersao, Qualificador,
        SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário BP40U %")).all():
        for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).all():
            ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
            sessao.delete(v)
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    sessao.expunge_all()
    for q in sorted(Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all(),
                    key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


@pytest.fixture()
def ilha(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    definir_usuario_corrente(1)
    _limpar()
    seqs = {}
    for codigo, pai in (("1.960", None), ("1.960.1", "1.960"), ("2.960", None), ("2.960.1", "2.960")):
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BP40U {codigo}",
                         num_ano_exercicio=ANO, ind_status='A', cod_qualificador_pai=seqs.get(pai))
        _db().session.add(q)
        _db().session.flush()
        seqs[codigo] = q.seq_qualificador
    _db().session.commit()

    def cenario(nome, periodicidade='MENSAL', periodos=12):
        seq = criar_simulador_cenario(
            nom_cenario=f"Cenário BP40U {nome}", dsc_cenario="bp40u", ano_base=ANO,
            num_periodos=periodos, tipo_cenario_receita='', config_receita={},
            tipo_cenario_despesa='', config_despesa={}, user_id=1, cod_periodicidade=periodicidade,
            cod_metodo_base='VALOR_FIXO', json_config_base=json.dumps({'valor': 1200})
        ).seq_simulador_cenario
        # SEM_PROJECAO projeta zero declarado: a folha aparece sem depender de realizado
        definir_marcacao(seq, seqs['1.960.1'], 'SEM_PROJECAO', {'motivo': 'teste'}, user_id=1)
        definir_marcacao(seq, seqs['2.960.1'], 'SEM_PROJECAO', {'motivo': 'teste'}, user_id=1)
        return seq

    seqs['cenario'] = cenario
    yield seqs
    _limpar()


def test_tela_ao_vivo_mostra_grade_e_grafico(ilha, client):
    seq = ilha['cenario']("vivo")
    html = client.get(f"/simulador/{seq}").text
    assert 'data-testid="base-projetado"' in html
    assert 'data-testid="grafico-base-C"' in html and 'data-testid="grafico-base-D"' in html
    assert 'data-testid="linha-base-1.960.1"' in html
    assert 'data-tendencia="DESFAVORAVEL"' in html   # receita 0 < base 100
    assert 'data-tendencia="FAVORAVEL"' in html      # despesa 0 < base 100
    assert 'Base: R$' in html


def test_tela_anual_sem_grafico(ilha, client):
    seq = ilha['cenario']("anual", periodicidade='ANUAL', periodos=1)
    html = client.get(f"/simulador/{seq}").text
    assert 'data-testid="grade-base-C"' in html
    assert 'grafico-base-C' not in html


def test_tela_da_versao_publicada_usa_o_detalhe_gravado(ilha, client):
    from fluxocaixa.services.projecao_versao_service import (
        resultado_da_versao, salvar_projecao_como_versao,
    )

    seq = ilha['cenario']("publicada")
    salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True, justificativa="teste da tela")
    resultado, _ = resultado_da_versao(seq)
    detalhe = resultado['detalhe_por_rubrica']['C']
    assert set(detalhe['seq_qualificador']) == {ilha['1.960.1']}
    html = client.get(f"/simulador/{seq}").text
    assert 'versão publicada' in html
    assert 'data-testid="linha-base-1.960.1"' in html


def test_anual_de_dois_anos_sem_grafico(app):
    simulador = SimpleNamespace(cod_periodicidade='ANUAL', cod_metodo_base='VALOR_FIXO',
                                json_config_base=json.dumps({'valor': 1200}))
    resultado = {'projecao_receita_detalhada': _df([(date(2026, 1, 1), 999999901, 1.0),
                                                    (date(2027, 1, 1), 999999901, 2.0)]),
                 'projecao_despesa_detalhada': None}
    saida = bp.comparar(simulador, resultado)['C']
    assert saida['grafico'] is None and saida['rotulos'] == ['2026', '2027']


def test_sem_nenhuma_base_sem_grafico(app):
    simulador = SimpleNamespace(cod_periodicidade='MENSAL', cod_metodo_base='MEDIA_SIMPLES',
                                json_config_base='{}')
    resultado = {'projecao_receita_detalhada': _df([(date(2026, 1, 1), 999999901, 1.0),
                                                    (date(2026, 2, 1), 999999901, 2.0)]),
                 'projecao_despesa_detalhada': None}
    saida = bp.comparar(simulador, resultado)['C']
    assert saida['grafico'] is None
    assert [c['tendencia'] for c in saida['linhas'][0]['celulas']] == [None, None]


def test_versao_publicada_e_lida_por_mes(app):
    simulador = SimpleNamespace(cod_periodicidade='QUINZENAL', cod_metodo_base='VALOR_FIXO',
                                json_config_base=json.dumps({'valor': 1200}))
    resultado = {'detalhe_por_rubrica': {'C': _df([(date(2026, 1, 1), 999999901, 100.0),
                                                   (date(2026, 2, 1), 999999901, 100.0)]),
                                         'D': _df([])}}
    saida = bp.comparar(simulador, resultado)
    assert saida['C']['rotulos'] == ['Jan/2026', 'Fev/2026']
    assert saida['C']['grafico']['base'] == [100.0, 100.0]   # base mensal, sem rateio quinzenal
    assert saida['D'] is None


def test_versao_quinzenal_soma_as_quinzenas_no_mes(ilha):
    from fluxocaixa.models import ProjecaoValor
    from fluxocaixa.services.projecao_versao_service import (
        resultado_da_versao, salvar_projecao_como_versao,
    )

    seq = ilha['cenario']("quinzenal", periodicidade='QUINZENAL', periodos=24)
    versao = salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True, justificativa="teste")
    for valor in ProjecaoValor.query.filter_by(seq_projecao_versao=versao.seq_projecao_versao,
                                               seq_qualificador=ilha['1.960.1']).all():
        valor.val_projetado = 10
    _db().session.commit()
    resultado, _ = resultado_da_versao(seq)
    detalhe = resultado['detalhe_por_rubrica']['C']
    janeiro = detalhe[detalhe['data'] == date(ANO, 1, 1)]
    assert float(janeiro['valor_projetado'].sum()) == 20.0 and len(janeiro) == 1


@pytest.mark.parametrize("periodos, rotulos", [(1, ['2232']), (2, ['2232', '2233'])])
def test_versao_publicada_anual_fica_anual_e_sem_grafico(ilha, periodos, rotulos):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.projecao_versao_service import (
        resultado_da_versao, salvar_projecao_como_versao,
    )

    seq = ilha['cenario'](f"anual {periodos}", periodicidade='ANUAL', periodos=periodos)
    salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True, justificativa="teste")
    resultado, _ = resultado_da_versao(seq)
    assert resultado['periodicidade_detalhe'] == 'ANUAL'
    saida = bp.comparar(_db().session.get(SimuladorCenario, seq), resultado)['C']
    assert saida['rotulos'] == rotulos and saida['grafico'] is None
    assert saida['linhas'][0]['celulas'][0]['base'] == 1200.0   # a base do ANO, não a de janeiro


def test_rotulos_levam_o_ano_quando_o_horizonte_cruza_o_ano(app):
    simulador = SimpleNamespace(cod_periodicidade='SEMANAL', cod_metodo_base='VALOR_FIXO',
                                json_config_base=json.dumps({'valor': 1200}))
    datas = [date(2026, 12, 21), date(2026, 12, 28), date(2027, 1, 4)]
    resultado = {'projecao_receita_detalhada': _df([(d, 999999901, 1.0) for d in datas]),
                 'projecao_despesa_detalhada': None}
    rotulos = bp.comparar(simulador, resultado)['C']['rotulos']
    assert rotulos == ['S52/2026', 'S53/2026', 'S1/2027']
    assert len(set(rotulos)) == len(rotulos)


def test_rubricas_em_ordem_numerica(ilha):
    from fluxocaixa.models import Qualificador

    seqs = []
    for codigo in ("1.960.10", "1.960.2"):
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=codigo, num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=ilha['1.960'])
        _db().session.add(q)
        _db().session.flush()
        seqs.append(q.seq_qualificador)
    _db().session.commit()
    simulador = SimpleNamespace(cod_periodicidade='MENSAL', cod_metodo_base='VALOR_FIXO',
                                json_config_base=json.dumps({'valor': 1200}))
    resultado = {'projecao_receita_detalhada': _df([(date(2026, 1, 1), s, 1.0) for s in seqs]),
                 'projecao_despesa_detalhada': None}
    assert [x['num_qualificador'] for x in bp.comparar(simulador, resultado)['C']['linhas']] == \
        ['1.960.2', '1.960.10']


def test_cor_amarrada_a_rubrica_na_tela(ilha, client):
    import re

    seq = ilha['cenario']("cor")
    html = client.get(f"/simulador/{seq}").text
    receita = re.search(r'data-testid="linha-base-1\.960\.1">.*?</tr>', html, re.S).group(0)
    despesa = re.search(r'data-testid="linha-base-2\.960\.1">.*?</tr>', html, re.S).group(0)
    assert receita.count('bg-red-50 text-red-800') == 12 and 'bg-green-50' not in receita
    assert despesa.count('bg-green-50 text-green-800') == 12 and 'bg-red-50' not in despesa


def test_legenda_da_versao_publicada_avisa_a_base_atual(ilha):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.projecao_versao_service import (
        resultado_da_versao, salvar_projecao_como_versao,
    )

    seq = ilha['cenario']("legenda")
    salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True, justificativa="teste")
    resultado, _ = resultado_da_versao(seq)
    simulador = _db().session.get(SimuladorCenario, seq)
    assert bp.comparar(simulador, resultado)['C']['grafico']['legenda'].endswith(bp.LEGENDA_VERSAO)
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    assert bp.LEGENDA_VERSAO not in bp.comparar(simulador, executar_simulacao(seq))['C']['grafico']['legenda']
