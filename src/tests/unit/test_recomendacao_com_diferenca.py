"""Recomendações do backtest com o método atual (previsao R46, CH-37b).

Ilha: planos de 2245 e 2250 (espelho pela raiz), ramo 1.971, cenários "Cenário RD37U …", execuções
marcadas `"ilha": "RD37U"`.
"""
import re

import pytest

PLANO = 2245
ESPELHO = 2250


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        BacktestCandidato, BacktestRodada, CenarioDefinicao, CenarioTecnica, Qualificador,
        SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for e in BacktestRodada.query.filter(BacktestRodada.txt_parametro.like('%RD37U%')).all():
        BacktestCandidato.query.filter_by(seq_backtest_execucao=e.seq_backtest_execucao).delete()
        sessao.delete(e)
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário RD37U %")).all():
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio.in_((PLANO, ESPELHO))).all()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


@pytest.fixture()
def ilha(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Qualificador

    definir_usuario_corrente(1)
    _limpar()
    bloco = Qualificador(num_qualificador="1.971", dsc_qualificador="RD37U bloco",
                         num_ano_exercicio=PLANO, ind_status='A')
    _db().session.add(bloco)
    _db().session.flush()
    folhas = {}
    for n in (1, 2, 3):
        q = Qualificador(num_qualificador=f"1.971.{n}", dsc_qualificador=f"RD37U folha {n}",
                         num_ano_exercicio=PLANO, ind_status='A',
                         cod_qualificador_pai=bloco.seq_qualificador)
        _db().session.add(q)
        _db().session.flush()
        folhas[q.num_qualificador] = q.seq_qualificador
    _db().session.commit()
    yield {'bloco': bloco.seq_qualificador, **folhas}
    _limpar()


def _cenario(ilha, nome, padrao=''):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    config = {'seq_qualificadores': [ilha['1.971.1'], ilha['1.971.2'], ilha['1.971.3']]} if padrao else {}
    return criar_simulador_cenario(
        nom_cenario=f"Cenário RD37U {nome}", dsc_cenario="rd37u", ano_base=PLANO, num_periodos=12,
        tipo_cenario_receita=padrao, config_receita=config,
        tipo_cenario_despesa='', config_despesa={}, user_id=1).seq_simulador_cenario


def _execucao(pares, situacao='C'):
    from fluxocaixa.models import BacktestCandidato, BacktestRodada
    from fluxocaixa.utils import relogio

    e = BacktestRodada(cod_situacao=situacao, cod_tipo_lancamento='C',
                         txt_parametro='{"ilha": "RD37U"}', dat_inclusao=relogio.agora())
    _db().session.add(e)
    _db().session.flush()
    for modelo, seq in pares:
        _db().session.add(BacktestCandidato(
            seq_backtest_execucao=e.seq_backtest_execucao, seq_qualificador=seq, ind_folha='S',
            cod_modelo=modelo, val_wmape=2.5, ind_recomendado='S'))
    _db().session.commit()
    return e.seq_backtest_execucao


def _recs(cenario, seq_backtest=None):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.metodo_qualificador_service import recomendacoes_aplicaveis

    return {r['num_qualificador']: r for r in recomendacoes_aplicaveis(
        _db().session.get(SimuladorCenario, cenario), seq_backtest)}


def test_sem_marcacao_nem_padrao_a_origem_e_nenhuma(ilha):
    cenario = _cenario(ilha, "nenhum")
    _execucao([('ARIMA', ilha['1.971.1'])])
    r = _recs(cenario)['1.971.1']
    assert (r['metodo_atual'], r['origem'], r['rotulo_atual'], r['muda_metodo'], r['herdado_de']) \
        == (None, 'NENHUM', 'Sem método', True, None)


def test_rotulos_e_herdado_de(ilha):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    cenario = _cenario(ilha, "herda")
    definir_marcacao(cenario, ilha['bloco'], 'VALOR_FIXO', {'valor_anual': 100}, user_id=1)
    _execucao([('ARIMA', ilha['1.971.1'])])
    r = _recs(cenario)['1.971.1']
    assert (r['rotulo_atual'], r['herdado_de'], r['rotulo_modelo']) == ('Valor fixo', '1.971', 'ARIMA')


def test_rotulo_do_padrao_e_do_modelo():
    from fluxocaixa.services.metodo_qualificador_service import _rotulo_do_atual

    assert _rotulo_do_atual('MANUAL') == 'Manual (ajustes)'
    assert _rotulo_do_atual('HOLT_WINTERS') == 'Holt-Winters'
    assert _rotulo_do_atual('PERCENTUAL') == 'Percentual sobre o realizado'
    assert _rotulo_do_atual('X_DESCONHECIDO') == 'X_DESCONHECIDO'


def test_fonte_pendente_e_em_execucao_recusadas(ilha):
    from fluxocaixa.services.backtest_execucao_service import recomendacoes_da_fonte
    from fluxocaixa.services.validacao import RegraNegocioError

    for situacao, rotulo in (('P', 'Pendente'), ('E', 'Em execução')):
        seq = _execucao([('ARIMA', ilha['1.971.1'])], situacao)
        with pytest.raises(RegraNegocioError) as erro:
            recomendacoes_da_fonte(seq)
        assert str(erro.value) == f"A execução de backtest {seq} não está concluída ({rotulo})."


def test_execucoes_concluidas_so_as_concluidas(ilha):
    from fluxocaixa.services.backtest_execucao_service import execucoes_concluidas

    concluida = _execucao([('ARIMA', ilha['1.971.1'])])
    erro = _execucao([('ARIMA', ilha['1.971.1'])], 'X')
    seqs = [e['seq_backtest_execucao'] for e in execucoes_concluidas()]
    assert concluida in seqs and erro not in seqs
    assert seqs == sorted(seqs, reverse=True)
    assert len(execucoes_concluidas(1)) == 1


def test_tela_marca_so_o_que_muda_e_esconde_o_resto(ilha, client):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    cenario = _cenario(ilha, "tela", 'ARIMA')
    definir_marcacao(cenario, ilha['bloco'], 'MODELO', {'modelo': 'SARIMA'}, user_id=1)
    _execucao([('SARIMA', ilha['1.971.1']), ('ARIMA', ilha['1.971.2'])])
    html = client.get(f'/simulador/{cenario}/metodos').text
    muda = re.search(r'<label[^>]*data-testid="rec-1\.971\.2"[^>]*>\s*<input[^>]*>', html).group(0)
    igual = re.search(r'<label[^>]*data-testid="rec-1\.971\.1"[^>]*>\s*<input[^>]*>', html).group(0)
    assert ' checked' in muda and 'data-muda="1"' in muda and ' hidden' not in muda
    assert ' checked' not in igual and 'data-muda="0"' in igual and ' hidden' in igual
    assert 'mesmo método, vira próprio' in html
    assert 'SARIMA (herdado de 1.971)' in html
    assert 'Só onde a sugestão muda o método atual' in html


def test_tela_com_fonte_em_erro_mostra_a_recusa_sem_cair(ilha, client):
    cenario = _cenario(ilha, "erro", 'ARIMA')
    seq = _execucao([('SARIMA', ilha['1.971.1'])], 'X')
    r = client.get(f'/simulador/{cenario}/metodos?backtest={seq}')
    assert r.status_code == 200
    assert f"A execução de backtest {seq} não está concluída (Erro)." in r.text
    assert 'data-testid="recomendacoes"' not in r.text


def test_tela_informa_quantas_foram_aplicadas(ilha, client):
    cenario = _cenario(ilha, "aviso", 'ARIMA')
    html = client.get(f'/simulador/{cenario}/metodos?aplicadas=3').text
    assert '3 recomendação(ões) aplicada(s) ao cenário.' in html


def test_tela_lista_execucoes_e_marca_a_escolhida(ilha, client):
    cenario = _cenario(ilha, "fonte", 'ARIMA')
    seq = _execucao([('SARIMA', ilha['1.971.1'])])
    html = client.get(f'/simulador/{cenario}/metodos?backtest={seq}').text
    assert f'<option value="{seq}" selected>' in html
    assert f'<input type="hidden" name="backtest" value="{seq}">' in html


def test_aplicar_usa_so_a_execucao_escolhida(ilha, client):
    from fluxocaixa.models import CenarioTecnica

    cenario = _cenario(ilha, "aplica", 'ARIMA')
    primeira = _execucao([('SARIMA', ilha['1.971.1'])])
    _execucao([('HOLT_WINTERS', ilha['1.971.2'])])
    # a folha 1.971.2 só é recomendada pela OUTRA execução: fora da fonte, recusa tudo
    r = client.post(f'/simulador/{cenario}/recomendacoes', follow_redirects=True,
                    data={'backtest': str(primeira),
                          'seq_qualificador': [str(ilha['1.971.1']), str(ilha['1.971.2'])]})
    assert "A recomendação de 1.971.2 não está mais disponível nesta fonte" in r.text
    assert CenarioTecnica.query.filter_by(seq_simulador_cenario=cenario).count() == 0
    r = client.post(f'/simulador/{cenario}/recomendacoes', follow_redirects=False,
                    data={'backtest': str(primeira), 'seq_qualificador': [str(ilha['1.971.1'])]})
    assert r.status_code == 303
    assert r.headers['location'].endswith(f'aplicadas=1&backtest={primeira}')
    gravadas = {m.seq_qualificador for m in CenarioTecnica.query.filter_by(seq_simulador_cenario=cenario)}
    assert gravadas == {ilha['1.971.1']}


def test_aplicar_de_fonte_em_erro_nao_grava(ilha, client):
    from fluxocaixa.models import CenarioTecnica

    cenario = _cenario(ilha, "aplica erro", 'ARIMA')
    seq = _execucao([('SARIMA', ilha['1.971.1'])], 'X')
    r = client.post(f'/simulador/{cenario}/recomendacoes', follow_redirects=True,
                    data={'backtest': str(seq), 'seq_qualificador': [str(ilha['1.971.1'])]})
    assert f"A execução de backtest {seq} não está concluída (Erro)." in r.text
    assert CenarioTecnica.query.filter_by(seq_simulador_cenario=cenario).count() == 0


def test_aplicar_vazio_recusado_no_servico(ilha):
    from fluxocaixa.services.metodo_qualificador_service import aplicar_recomendacoes
    from fluxocaixa.services.validacao import RegraNegocioError

    cenario = _cenario(ilha, "vazio", 'ARIMA')
    with pytest.raises(RegraNegocioError, match=r"^Informe ao menos uma recomendação aceita\.$"):
        aplicar_recomendacoes(cenario, [])


def test_fonte_padrao_vazia_volta_sem_erro(ilha, client):
    cenario = _cenario(ilha, "vazia", 'ARIMA')
    _execucao([('SARIMA', ilha['1.971.1'])])
    r = client.get(f'/simulador/{cenario}/metodos?backtest=&aplicadas=')
    assert r.status_code == 200
    assert 'data-testid="rec-1.971.1"' in r.text
    assert 'aviso-recomendacoes-aplicadas' not in r.text


def test_fonte_invalida_e_aviso_forjado(ilha, client):
    cenario = _cenario(ilha, "forjado", 'ARIMA')
    r = client.get(f'/simulador/{cenario}/metodos?backtest=abc&aplicadas=-3')
    assert r.status_code == 200
    assert "Valor inválido para &#39;execução de backtest&#39;." in r.text
    assert 'aviso-recomendacoes-aplicadas' not in r.text
    r = client.get(f'/simulador/{cenario}/metodos?aplicadas=0')
    assert 'aviso-recomendacoes-aplicadas' not in r.text


def test_painel_aparece_com_execucao_mesmo_sem_recomendacao(ilha, client):
    cenario = _cenario(ilha, "sem rec", 'ARIMA')
    seq = _execucao([])
    html = client.get(f'/simulador/{cenario}/metodos').text
    assert 'data-testid="painel-recomendacoes"' in html
    assert f'<option value="{seq}"' in html


def test_seletor_mostra_escolhida_antiga(ilha, client, monkeypatch):
    from fluxocaixa.services import backtest_execucao_service as svc

    cenario = _cenario(ilha, "antiga", 'ARIMA')
    antiga = _execucao([('SARIMA', ilha['1.971.1'])])
    _execucao([('ARIMA', ilha['1.971.2'])])
    original = svc.execucoes_concluidas
    monkeypatch.setattr(svc, 'execucoes_concluidas', lambda limite=10: original(1))
    html = client.get(f'/simulador/{cenario}/metodos?backtest={antiga}').text
    assert f'<option value="{antiga}" selected>' in html


def test_selecionar_fonte_preserva_o_no(ilha, client):
    cenario = _cenario(ilha, "no", 'ARIMA')
    _execucao([('SARIMA', ilha['1.971.1'])])
    html = client.get(f"/simulador/{cenario}/metodos?no={ilha['1.971.1']}").text
    form = re.search(r'data-testid="form-fonte-recomendacoes".*?</form>', html, re.S).group(0)
    assert f'<input type="hidden" name="no" value="{ilha["1.971.1"]}">' in form


def test_linha_leva_o_modelo_exibido(ilha, client):
    cenario = _cenario(ilha, "exibido", 'ARIMA')
    _execucao([('SARIMA', ilha['1.971.1'])])
    html = client.get(f'/simulador/{cenario}/metodos').text
    assert f'<input type="hidden" name="modelo_{ilha["1.971.1"]}" value="SARIMA">' in html


def test_modelo_mudou_desde_a_tela_recusa_tudo(ilha, client):
    from fluxocaixa.models import CenarioTecnica

    cenario = _cenario(ilha, "mudou", 'ARIMA')
    _execucao([('SARIMA', ilha['1.971.1']), ('SARIMA', ilha['1.971.2'])])
    _execucao([('HOLT_WINTERS', ilha['1.971.1'])])
    r = client.post(f'/simulador/{cenario}/recomendacoes', follow_redirects=True, data={
        'seq_qualificador': [str(ilha['1.971.1']), str(ilha['1.971.2'])],
        f"modelo_{ilha['1.971.1']}": 'SARIMA', f"modelo_{ilha['1.971.2']}": 'sarima'})
    assert "A recomendação de 1.971.1 mudou de SARIMA para HOLT_WINTERS; recarregue a tela." in r.text
    assert CenarioTecnica.query.filter_by(seq_simulador_cenario=cenario).count() == 0


def test_folha_fora_das_recomendacoes_recusa_tudo(ilha):
    from fluxocaixa.models import CenarioTecnica
    from fluxocaixa.services.metodo_qualificador_service import aplicar_recomendacoes
    from fluxocaixa.services.validacao import RegraNegocioError

    cenario = _cenario(ilha, "fora", 'ARIMA')
    _execucao([('SARIMA', ilha['1.971.1'])])
    with pytest.raises(RegraNegocioError) as erro:
        aplicar_recomendacoes(cenario, [ilha['1.971.1'], ilha['1.971.3']], user_id=1)
    assert str(erro.value) == ("A recomendação de 1.971.3 não está mais disponível nesta fonte; "
                               "recarregue a tela.")
    with pytest.raises(RegraNegocioError, match="A recomendação de 99999999 não"):
        aplicar_recomendacoes(cenario, [99999999], user_id=1)
    assert CenarioTecnica.query.filter_by(seq_simulador_cenario=cenario).count() == 0


def test_aplica_todas_e_devolve_quantas(ilha):
    from fluxocaixa.services.metodo_qualificador_service import aplicar_recomendacoes

    cenario = _cenario(ilha, "todas", 'ARIMA')
    _execucao([('SARIMA', ilha['1.971.1']), ('HOLT_WINTERS', ilha['1.971.2'])])
    assert aplicar_recomendacoes(cenario, [ilha['1.971.1'], ilha['1.971.2']], user_id=1,
                                 modelos={ilha['1.971.1']: 'SARIMA'}) == 2


def test_folha_espelho_mais_recente_vence_pela_raiz(ilha):
    from fluxocaixa.models import Qualificador

    folha = _db().session.get(Qualificador, ilha['1.971.1'])
    espelho = Qualificador(num_qualificador="1.971.1", dsc_qualificador="RD37U espelho",
                           num_ano_exercicio=ESPELHO, ind_status='A',
                           cod_rubrica_raiz=folha.cod_rubrica_raiz)
    _db().session.add(espelho)
    _db().session.commit()
    cenario = _cenario(ilha, "espelho", 'ARIMA')
    _execucao([('SARIMA', espelho.seq_qualificador)])   # antiga, erro menor (2,5)
    seq = _execucao([('HOLT_WINTERS', ilha['1.971.1'])])
    from fluxocaixa.models import BacktestCandidato

    BacktestCandidato.query.filter_by(seq_backtest_execucao=seq).one().val_wmape = 9.0
    _db().session.commit()
    assert _recs(cenario)['1.971.1']['modelo'] == 'HOLT_WINTERS'


def test_ordem_da_tela_pelo_erro(ilha):
    from fluxocaixa.models import BacktestCandidato

    cenario = _cenario(ilha, "ordem", 'ARIMA')
    seq = _execucao([('SARIMA', ilha['1.971.1']), ('HOLT_WINTERS', ilha['1.971.2'])])
    BacktestCandidato.query.filter_by(seq_backtest_execucao=seq,
                                      seq_qualificador=ilha['1.971.1']).one().val_wmape = 9.0
    _db().session.commit()
    # só as folhas da ilha: candidatos órfãos de outros testes podem apontar
    # para um seq reaproveitado pelo SQLite
    assert [k for k in _recs(cenario) if k in ('1.971.1', '1.971.2')] == ['1.971.2', '1.971.1']
