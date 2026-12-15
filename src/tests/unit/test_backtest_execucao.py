"""Backtest agendado por execução (previsao R44, CH-37a) — regras puras."""
import threading
from datetime import date

import pytest

from fluxocaixa.services import backtest_execucao_service as be
from fluxocaixa.services.backtest_service import ORDEM_SIMPLICIDADE, _escolher_melhor
from fluxocaixa.services.validacao import RegraNegocioError

HOJE = date(2030, 5, 10)  # último encerrado: 04/2030

# a validação do pedido consulta o catálogo de métodos: o app (e o banco de
# teste) precisa existir antes, inclusive quando o arquivo roda sozinho
pytestmark = pytest.mark.usefixtures('app')


def _pedido(**extra):
    base = {'perna': 'C', 'anos_teste': [2029]}
    base.update(extra)
    return be.validar_pedido(base, HOJE)


def test_pedido_normalizado():
    p = _pedido(perna='receita', anos_teste=['2029', 2028, 2029], anos_treino=[2025, 2027],
                modelos=['ARIMA', 'ARIMA', 'CRESCIMENTO_ANO'], qualificadores_ids=['7'],
                mes_referencia='4')
    assert p == {'perna': 'C', 'anos_teste': [2028, 2029], 'inicio_historico': 2025,
                 'modelos': ['ARIMA', 'CRESCIMENTO_ANO'], 'mes_referencia': 4,
                 'qualificadores_ids': [7], 'data_corte': '2030-05-10'}
    padrao = _pedido(perna='DESPESA')
    assert padrao['perna'] == 'D' and padrao['inicio_historico'] == 2024
    assert padrao['modelos'] == ['MEDIA_HISTORICA']  # só os que a despesa aceita
    assert _pedido()['modelos'] == ['HOLT_WINTERS', 'ARIMA', 'SARIMA', 'XGBOOST', 'LIGHTGBM',
                                    'MEDIA_HISTORICA']
    assert _pedido(anos_teste=[2030])['anos_teste'] == [2030]  # ano corrente com mês encerrado


@pytest.mark.parametrize("extra, mensagem", [
    ({'perna': ''}, "Informe a perna do backtest: receita (C) ou despesa (D)."),
    ({'perna': 'X'}, "Informe a perna do backtest: receita (C) ou despesa (D)."),
    ({'anos_teste': []}, "Informe ao menos um ano de teste."),
    ({'anos_teste': ['x']}, "Informe ao menos um ano de teste."),
    ({'anos_teste': [2020, 2021, 2022, 2023, 2024, 2025]}, "Informe no máximo 5 anos de teste."),
    ({'anos_teste': [2029, 2031]},
     "O ano de teste 2031 ainda não tem mês encerrado (último mês encerrado: 04/2030)."),
    ({'modelos': ['LOA']}, "O método LOA não entra no backtest: só os métodos que projetam o ano a "
                           "partir da série (MEDIA_HISTORICA, HOLT_WINTERS, ARIMA, SARIMA, XGBOOST e "
                           "LIGHTGBM)."),
    ({'mes_referencia': 12}, "O mês de referência da reprojeção intra-ano deve estar entre 1 e 11"),
    ({'anos_teste': '2029'}, "Informe ao menos um ano de teste."),
    ({'anos_teste': [3]}, "Informe ao menos um ano de teste."),
    ({'perna': 'D', 'modelos': ['ARIMA']}, "O modelo de previsão ARIMA não se aplica à perna de despesa."),
    ({'anos_treino': [2029]}, "Ano de treino (2029) deve ser anterior ao ano de teste (2029)"),
    ({'qualificadores_ids': ['x']}, "Qualificadores inválidos."),
    ({'qualificadores_ids': 'x'}, "Qualificadores inválidos."),
])
def test_pedido_recusado(extra, mensagem):
    with pytest.raises(RegraNegocioError) as erro:
        _pedido(**extra)
    assert str(erro.value) == mensagem


def test_cinco_anos_repetidos_contam_uma_vez():
    assert len(_pedido(anos_teste=[2025, 2026, 2027, 2028, 2029, 2029])['anos_teste']) == 5


def test_empate_arredondado_vence_o_mais_simples():
    candidatos = {
        'XGBOOST': {'wmape': 10.004, 'anos_medidos': 1},
        'ARIMA': {'wmape': 10.001, 'anos_medidos': 1},
        'HOLT_WINTERS': {'wmape': 10.0049, 'anos_medidos': 1},
    }
    assert _escolher_melhor(candidatos) == 'HOLT_WINTERS'
    candidatos['MEDIA_HISTORICA'] = {'wmape': 10.006, 'anos_medidos': 1}  # 10,01: perde
    assert _escolher_melhor(candidatos) == 'HOLT_WINTERS'
    assert _escolher_melhor({'SARIMA': {'wmape': None, 'mae': 3.0, 'anos_medidos': 1},
                             'ARIMA': {'wmape': None, 'mae': 3.004, 'anos_medidos': 1}}) == 'ARIMA'
    assert _escolher_melhor({'LIGHTGBM': {'wmape': 5.0, 'anos_medidos': 1},
                             'ARIMA': {'wmape': None, 'mae': 1.0, 'anos_medidos': 1}}) == 'LIGHTGBM'
    assert ORDEM_SIMPLICIDADE == ('MEDIA_HISTORICA', 'HOLT_WINTERS', 'ARIMA', 'SARIMA', 'LIGHTGBM',
                                  'XGBOOST')


def test_motivo_por_precedencia():
    assert be.motivo({'recomendado': True}, 2) is None
    assert be.motivo({'anos': {'degradados': [2028, 2029], 'medidos': 1}, 'wmape': 1.0}, 2) == \
        "degradado em 2028, 2029"
    assert be.motivo({'anos': {'medidos': 0}, 'wmape': None, 'mae': None}, 2) == \
        "sem medida nos anos de teste"
    assert be.motivo({'anos': {'medidos': 1}, 'wmape': 3.0}, 2) == "avaliado em 1 de 2 anos"
    assert be.motivo({'anos': {'anos': [2028, 2029]}, 'wmape': 3.0}, 2) is None


def test_cobertura_maxima_so_entre_elegiveis():
    def c(medidos, wmape=1.0, degradados=()):
        return {'anos': {'medidos': medidos, 'degradados': list(degradados)}, 'wmape': wmape,
                'mae': None}

    assert be._cobertura_maxima([c(1), c(2, degradados=[2029]), c(3, wmape=None)]) == 1
    assert be._cobertura_maxima([]) == 0


def test_anos_degradados_das_mensagens():
    assert be._anos_degradados(["2029: recuou", "2028: outra", "sem ano"]) == [2028, 2029]
    assert be._anos_degradados(None) == []


def test_executor_da_fila_roda_fora_da_thread_e_um_por_vez():
    executor = be._ExecutorFila()
    threads, liberar = [], threading.Event()

    def tarefa(n):
        threads.append((n, threading.current_thread().name))
        liberar.wait(2)

    f1 = executor.submit(tarefa, 1)
    f2 = executor.submit(tarefa, 2)
    liberar.set()
    f1.result(2)
    f2.result(2)
    assert [n for n, _ in threads] == [1, 2]
    assert all(nome.startswith('backtest') for _, nome in threads)
    assert getattr(executor, 'sincrono') is False and be.ExecutorSincrono.sincrono is True


def test_detalhe_de_execucao_inexistente(app):
    with pytest.raises(RegraNegocioError, match="^Execução de backtest não encontrada.$"):
        be.detalhar(987654321)


def test_falha_de_negocio_e_inesperada_viram_erro(app, monkeypatch):
    import json

    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.models.base import db
    from fluxocaixa.services import backtest_service
    from fluxocaixa.utils import relogio

    parametro = json.dumps({'ilha': 'UT37', 'perna': 'C', 'anos_teste': [2029],
                            'inicio_historico': 2028, 'modelos': ['MEDIA_HISTORICA'],
                            'mes_referencia': 6, 'qualificadores_ids': None,
                            'data_corte': '2030-05-10'})
    seqs = []
    try:
        for erro, esperado in ((RegraNegocioError("Nenhum modelo válido selecionado"),
                                "Nenhum modelo válido selecionado"),
                               (ValueError("year 0 is out of range"), None),
                               (KeyError("x"), None)):
            e = BacktestRodada(cod_situacao='P', cod_tipo_lancamento='C', txt_parametro=parametro,
                                 dat_inclusao=relogio.agora())
            db.session.add(e)
            db.session.commit()
            seqs.append(e.seq_backtest_execucao)

            def explode(**k):
                raise erro

            monkeypatch.setattr(backtest_service, 'executar_backtest', explode)
            be.executar(e.seq_backtest_execucao)
            db.session.expire_all()
            e = db.session.get(BacktestRodada, seqs[-1])
            assert e.cod_situacao == 'X'
            assert e.dsc_mensagem == (esperado or be.MSG_FALHA.format(seq=seqs[-1]))
            # já processada: nova chamada não reexecuta
            be.executar(seqs[-1])
            assert db.session.get(BacktestRodada, seqs[-1]).cod_situacao == 'X'
    finally:
        db.session.rollback()
        BacktestRodada.query.filter(BacktestRodada.seq_backtest_execucao.in_(seqs)).delete(
            synchronize_session=False)
        db.session.commit()
        db.session.expunge_all()


def test_executor_recusado_marca_erro_e_avisa_fila_cheia(app, monkeypatch):
    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.models.base import db

    class _Desligado:
        sincrono = True

        def submit(self, *a):
            raise RuntimeError("cannot schedule new futures after shutdown")

    monkeypatch.setattr(be, '_executor', _Desligado())
    antes = {e.seq_backtest_execucao for e in BacktestRodada.query.all()}
    try:
        with pytest.raises(RegraNegocioError, match="^Há backtests demais na fila"):
            be.agendar({'perna': 'C', 'anos_teste': [2020]})
        nova = [e for e in BacktestRodada.query.all() if e.seq_backtest_execucao not in antes]
        assert len(nova) == 1 and (nova[0].cod_situacao, nova[0].dsc_mensagem) == (
            'X', "Fila do backtest cheia: o pedido não foi agendado.")
    finally:
        db.session.rollback()
        BacktestRodada.query.filter(~BacktestRodada.seq_backtest_execucao.in_(antes or {0})).delete(
            synchronize_session=False)
        db.session.commit()
        db.session.expunge_all()


def test_lista_mais_recentes_primeiro_e_sem_resultado(app):
    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.models.base import db
    from fluxocaixa.utils import relogio

    novas = []
    try:
        for _ in range(2):
            e = BacktestRodada(cod_situacao='C', cod_tipo_lancamento='D',
                                 txt_parametro='{"ilha": "UT37L"}', txt_resultado='{"x": 1}',
                                 dat_inclusao=relogio.agora())
            db.session.add(e)
            db.session.commit()
            novas.append(e.seq_backtest_execucao)
        lista = be.listar(2)
        assert [e['seq_backtest_execucao'] for e in lista] == novas[::-1]
        assert 'resultado' not in lista[0] and lista[0]['rotulo_situacao'] == 'Concluída'
    finally:
        BacktestRodada.query.filter(BacktestRodada.seq_backtest_execucao.in_(novas)).delete(
            synchronize_session=False)
        db.session.commit()
        db.session.expunge_all()



def test_execucao_ja_concluida_nao_e_reexecutada(app, monkeypatch):
    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.models.base import db
    from fluxocaixa.services import backtest_service
    from fluxocaixa.utils import relogio

    chamadas = []
    monkeypatch.setattr(backtest_service, 'executar_backtest', lambda **k: chamadas.append(1))
    e = BacktestRodada(cod_situacao='C', cod_tipo_lancamento='C', txt_parametro='{"ilha": "UT37C"}',
                         txt_resultado='{"x": 1}', dat_inclusao=relogio.agora())
    db.session.add(e)
    db.session.commit()
    try:
        be.executar(e.seq_backtest_execucao)
        db.session.expire_all()
        e = db.session.get(BacktestRodada, e.seq_backtest_execucao)
        assert (e.cod_situacao, e.txt_resultado, chamadas) == ('C', '{"x": 1}', [])
    finally:
        db.session.delete(e)
        db.session.commit()


def _execucao(situacao='P', parametro=None, perna='C'):
    import json

    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.models.base import db
    from fluxocaixa.utils import relogio

    e = BacktestRodada(cod_situacao=situacao, cod_tipo_lancamento=perna,
                         txt_parametro=json.dumps(parametro or {
                             'ilha': 'UT37X', 'perna': perna, 'anos_teste': [2029],
                             'inicio_historico': 2028, 'modelos': ['MEDIA_HISTORICA'],
                             'mes_referencia': 6, 'qualificadores_ids': None,
                             'data_corte': '2030-05-10'}),
                         dat_inclusao=relogio.agora())
    db.session.add(e)
    db.session.commit()
    return e.seq_backtest_execucao


def _limpar_ut37x():
    from fluxocaixa.models import BacktestCandidato, BacktestRodada
    from fluxocaixa.models.base import db

    db.session.rollback()
    seqs = [e.seq_backtest_execucao for e in BacktestRodada.query.filter(
        BacktestRodada.txt_parametro.like('%UT37X%')).all()]
    if seqs:
        BacktestCandidato.query.filter(BacktestCandidato.seq_backtest_execucao.in_(seqs)).delete(
            synchronize_session=False)
        BacktestRodada.query.filter(BacktestRodada.seq_backtest_execucao.in_(seqs)).delete(
            synchronize_session=False)
    db.session.commit()
    db.session.expunge_all()


RESULTADO_MINIMO = {'resultados_filho': [
    {'seq_qualificador': None, 'num_qualificador': '9.9', 'melhor_modelo': 'MEDIA_HISTORICA',
     'modelos': {'MEDIA_HISTORICA': {'wmape': 1.0, 'anos_medidos': 1,
                                     'detalhes_por_ano': [{'ano_teste': 2029}]}}}],
    'resultados_pai': []}


def test_execucao_marcada_orfa_no_meio_descarta_o_resultado(app, monkeypatch):
    from fluxocaixa.models import BacktestCandidato, BacktestRodada
    from fluxocaixa.models.base import db
    from fluxocaixa.services import backtest_service

    try:
        seq = _execucao()

        def outra_subida(**k):  # outro processo sobe no meio do cálculo
            be.encerrar_orfas()
            return RESULTADO_MINIMO

        monkeypatch.setattr(backtest_service, 'executar_backtest', outra_subida)
        be.executar(seq)
        db.session.expire_all()
        e = db.session.get(BacktestRodada, seq)
        assert (e.cod_situacao, e.dsc_mensagem) == ('X', be.MSG_INTERROMPIDA)
        assert BacktestCandidato.query.filter_by(seq_backtest_execucao=seq).count() == 0
    finally:
        _limpar_ut37x()


def test_fila_real_em_thread_conclui_a_execucao(app, monkeypatch):
    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.models.base import db
    from fluxocaixa.services import backtest_service

    monkeypatch.setattr(backtest_service, 'executar_backtest', lambda **k: RESULTADO_MINIMO)
    fila = be._ExecutorFila()
    monkeypatch.setattr(be, '_executor', fila)
    try:
        seq = _execucao()
        futuro = fila.submit(be.executar, seq)
        futuro.result(10)
        db.session.expire_all()
        e = db.session.get(BacktestRodada, seq)
        assert e.cod_situacao == 'C', e.dsc_mensagem
        assert e.dsc_mensagem.startswith("Backtest concluído: 1 folha(s)")
    finally:
        fila.desligar()
        _limpar_ut37x()


def test_desligar_nao_drena_a_fila():
    fila = be._ExecutorFila()
    rodou, liberar = [], threading.Event()
    fila.submit(lambda: (liberar.wait(2), rodou.append(1)))
    pendente = fila.submit(lambda: rodou.append(2))
    fila.desligar()
    liberar.set()
    assert pendente.cancelled()
    assert 2 not in rodou


def test_recomendacao_por_folha_da_avaliacao_mais_recente(app):
    from fluxocaixa.models import BacktestCandidato
    from fluxocaixa.models.base import db

    def candidato(seq_exec, folha, modelo, recomendado):
        db.session.add(BacktestCandidato(seq_backtest_execucao=seq_exec, seq_qualificador=folha,
                                         ind_folha='S', cod_modelo=modelo, val_wmape=1.0,
                                         ind_recomendado='S' if recomendado else 'N'))

    from fluxocaixa.models import Qualificador

    folhas = [q.seq_qualificador for q in Qualificador.query.filter_by(ind_status='A').limit(3)]
    a, b, c = folhas
    try:
        e1 = _execucao('C')
        candidato(e1, a, 'MEDIA_HISTORICA', True)
        candidato(e1, b, 'MEDIA_HISTORICA', True)
        candidato(e1, c, 'ARIMA', True)
        e2 = _execucao('C')
        candidato(e2, a, 'ARIMA', True)        # exploratória de uma rubrica
        e3 = _execucao('C')                    # só crescimento: nenhum candidato
        e4 = _execucao('C')
        candidato(e4, c, 'ARIMA', False)       # reavaliada sem recomendação
        e5 = _execucao('X')
        candidato(e5, b, 'SARIMA', True)       # erro não conta
        e6 = _execucao('C', perna='D')
        candidato(e6, b, 'LOA', True)          # outra perna
        db.session.commit()
        receita = be.recomendacoes_da_ultima_execucao('C')
        assert {k: receita[k]['modelo'] for k in (a, b) } == {a: 'ARIMA', b: 'MEDIA_HISTORICA'}
        assert c not in receita and e3
        assert be.recomendacoes_da_ultima_execucao()[b]['modelo'] == 'LOA'
    finally:
        _limpar_ut37x()


def test_rotas_de_lista_resumo_e_404(client):
    try:
        seq = _execucao('C')
        lista = client.get('/relatorios/backtest/execucoes').json()['execucoes']
        assert lista[0]['seq_backtest_execucao'] == seq and 'resultado' not in lista[0]
        resumo = client.get(f'/relatorios/backtest/execucoes/{seq}?resumo=1').json()
        assert resumo['situacao'] == 'C' and 'candidatos' not in resumo
        completo = client.get(f'/relatorios/backtest/execucoes/{seq}').json()
        assert completo['candidatos'] == [] and completo['resultado'] is None
        resp = client.get('/relatorios/backtest/execucoes/987654321')
        assert resp.status_code == 404 and resp.json()['error'] == "Execução de backtest não encontrada."
        resp = client.post('/relatorios/backtest/executar', json={'perna': 'X'})
        assert resp.status_code == 400 and resp.json()['error'].startswith("Informe a perna")
    finally:
        _limpar_ut37x()


def test_detalhe_mede_a_cobertura_pela_rubrica(app):
    import json

    from fluxocaixa.models import BacktestCandidato
    from fluxocaixa.models.base import db

    try:
        seq = _execucao('C', parametro={'ilha': 'UT37X', 'anos_teste': [2028, 2029]})
        for modelo, wmape, recomendado in (('MEDIA_HISTORICA', 1.0, 'S'), ('ARIMA', 2.0, 'N')):
            db.session.add(BacktestCandidato(
                seq_backtest_execucao=seq, seq_qualificador=None, num_qualificador='9.8',
                ind_folha='S', cod_modelo=modelo, val_wmape=wmape, ind_recomendado=recomendado,
                txt_anos=json.dumps({'anos': [2029], 'medidos': 1, 'degradados': []})))
        db.session.commit()
        motivos = {c['modelo']: c['motivo'] for c in be.detalhar(seq)['candidatos']}
        # todos mediram 1 ano: o ARIMA perdeu pelo erro, não pela cobertura
        assert motivos == {'MEDIA_HISTORICA': None, 'ARIMA': None}
    finally:
        _limpar_ut37x()


def test_metrica_astronomica_satura():
    assert be._saturar(1e15) == be.LIMITE_METRICA
    assert be._saturar(-1e15) == -be.LIMITE_METRICA
    assert be._saturar(None) is None and be._saturar(3.5) == 3.5


def test_falha_depois_de_virar_orfa_mantem_o_motivo_da_subida(app, monkeypatch):
    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.models.base import db
    from fluxocaixa.services import backtest_service

    def orfa_e_quebra(**k):
        be.encerrar_orfas()
        raise KeyError("x")

    monkeypatch.setattr(backtest_service, 'executar_backtest', orfa_e_quebra)
    try:
        seq = _execucao()
        be.executar(seq)
        db.session.expire_all()
        assert db.session.get(BacktestRodada, seq).dsc_mensagem == be.MSG_INTERROMPIDA
    finally:
        _limpar_ut37x()
