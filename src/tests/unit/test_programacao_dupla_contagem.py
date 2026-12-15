"""Prévia e dupla contagem da programação de desembolso (previsao R48, CH-39c).

Ilha das telas: plano/ano-base 2260 (ano anterior 2259), ramo 2.963 e 2.962,
órgão 963001, cenários "Cenário DC39U …".
"""
from datetime import date
from decimal import Decimal

import pytest

from fluxocaixa.services import previsao_programacao_service as pp

ANO = 2260


@pytest.mark.parametrize("a, b, cruzam", [
    ({}, {}, True),
    ({'orgaos': ['1']}, {'orgaos': ['1', '2']}, True),
    ({'orgaos': ['1']}, {'orgaos': ['2']}, False),
    ({'orgaos': ['1']}, {'orgaos_excluidos': ['1']}, False),
    ({'orgaos_excluidos': ['1']}, {'orgaos': ['1']}, False),
    ({'orgaos': ['1', '2']}, {'orgaos_excluidos': ['1']}, True),
    ({'orgaos_excluidos': ['1']}, {'orgaos_excluidos': ['2']}, True),
    ({'fontes': ['1.500']}, {'fontes': ['1.501']}, False),
    ({'fontes': ['1.500']}, {}, True),
    ({'qualificadores': ['2.1']}, {'qualificadores': ['2.2']}, False),
    ({'qualificadores': ['2.1']}, {}, True),
])
def test_podem_cruzar(a, b, cruzam):
    assert pp.podem_cruzar(a, b) is cruzam
    assert pp.podem_cruzar(b, a) is cruzam


def test_em_comum_sem_fator():
    linhas = [(1, '', '', '1', Decimal('100')), (2, '', '', '2', Decimal('50')),
              (3, '2.1', '', '1', Decimal('7'))]
    assert pp.em_comum(linhas, {'orgaos': ['1']}, {'fator_execucao': 2}) == Decimal('107')
    assert pp.em_comum(linhas, {'orgaos': ['1']}, {'orgaos': ['2']}) == Decimal('0')
    assert pp.em_comum(linhas, {'qualificadores': ['2.1']}, {}) == Decimal('7')


def test_moeda():
    assert pp.moeda(Decimal('5000')) == 'R$ 5.000,00'
    assert pp.moeda(Decimal('1234567.891')) == 'R$ 1.234.567,89'
    assert pp.moeda(0) == 'R$ 0,00'


@pytest.mark.parametrize("ano, hoje, meses", [
    (2025, date(2026, 6, 15), 12), (2026, date(2026, 6, 15), 5), (2026, date(2026, 1, 15), 0),
    (2025, date(2026, 1, 15), 12), (2027, date(2026, 6, 15), 0),
])
def test_meses_encerrados(ano, hoje, meses):
    assert pp.meses_encerrados(ano, hoje) == meses


# ---------------------------------------------------------------------------
# telas
# ---------------------------------------------------------------------------

def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, Movimento, ProgramacaoDesembolso, Qualificador,
        SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário DC39U %")).all():
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    ProgramacaoDesembolso.query.filter(ProgramacaoDesembolso.num_ano.in_((ANO, ANO - 1))).delete(
        synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(
            [q.seq_qualificador for q in quals])).delete(synchronize_session=False)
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
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services.orgao_service import criar_orgao

    definir_usuario_corrente(1)
    _limpar()
    if _db().session.get(Orgao, 963001) is None:
        criar_orgao(963001, "Órgão DC39U")
    seqs = {}
    for codigo, pai in (("2.963", None), ("2.963.1", "2.963"), ("2.962", None),
                        ("2.962.1", "2.962"), ("1.963", None), ("1.963.1", "1.963")):
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"DC39U {codigo}",
                         num_ano_exercicio=ANO, ind_status='A', cod_qualificador_pai=seqs.get(pai))
        _db().session.add(q)
        _db().session.flush()
        seqs[codigo] = q.seq_qualificador
    _db().session.commit()
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    seqs['cenario'] = criar_simulador_cenario(
        nom_cenario="Cenário DC39U base", dsc_cenario="dc39u", ano_base=ANO, num_periodos=12,
        tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='', config_despesa={},
        user_id=1).seq_simulador_cenario
    yield seqs
    _limpar()


def _cota(ano, mes, valor):
    from fluxocaixa.services.programacao_service import registrar_cota

    registrar_cota(num_ano=ano, num_mes=mes, cod_orgao=963001, val_cota=Decimal(valor),
                   dsc_referencia_ato="decreto-dc39u")


def test_rota_da_previa_devolve_json(ilha, client):
    _cota(ANO, 2, '100')
    r = client.get(f"/simulador/{ilha['cenario']}/metodos/programacao/previa",
                   params={'no': ilha['2.963'], 'orgaos': ['963001'], 'fator_execucao': '0,5'})
    assert r.status_code == 200, r.text
    dados = r.json()
    assert dados['anual'] == 50.0 and dados['mensal']['2'] == 50.0
    assert dados['configuracao'] == {'orgaos': ['963001'], 'fator_execucao': 0.5}
    assert 'aderencia' in dados


@pytest.mark.parametrize("params, mensagem", [
    ({'fator_execucao': '9'}, "O fator de execução da programação deve ser maior que 0 e no máximo 2."),
    ({'orgaos': ['1'], 'orgaos_excluidos': ['2']},
     "Informe os órgãos a incluir ou os órgãos a excluir da programação: só uma das duas listas."),
])
def test_rota_da_previa_recusa_configuracao(ilha, client, params, mensagem):
    r = client.get(f"/simulador/{ilha['cenario']}/metodos/programacao/previa",
                   params={'no': ilha['2.963'], **params})
    assert r.status_code == 400 and r.json()['detail'] == mensagem


def test_rota_da_previa_recusa_receita_e_no_inexistente(ilha, client):
    url = f"/simulador/{ilha['cenario']}/metodos/programacao/previa"
    r = client.get(url, params={'no': ilha['1.963.1']})
    assert r.status_code == 400 and r.json()['detail'] == pp.MSG_SO_DESPESA
    for no in ('99999999', '99999999999999999999'):
        r = client.get(url, params={'no': no})
        assert r.status_code == 400 and r.json()['detail'] == "Qualificador inexistente."
    assert client.get(url).status_code == 400


def test_previa_mede_aderencia_do_ano_anterior_sem_o_fator(ilha):
    from fluxocaixa.models import Movimento, Qualificador, SimuladorCenario
    from fluxocaixa.models.lancamento import TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _cota(ANO - 1, 1, '1000')
    _cota(ANO - 1, 6, '1000')   # depois do último mês encerrado: fora da conta
    for mes, valor in ((1, '250'), (6, '999')):   # junho: depois do último mês encerrado
        _db().session.add(Movimento(
            dat_lancamento=date(ANO - 1, mes, 10), seq_qualificador=ilha['2.963.1'],
            val_lancamento=Decimal(valor), cod_tipo_lancamento=TIPO_DEBITO,
            cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
            cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()
    simulador = _db().session.get(SimuladorCenario, ilha['cenario'])
    no = _db().session.get(Qualificador, ilha['2.963'])
    dados = pp.previa(simulador, no, {'fator_execucao': 2}, hoje=date(ANO - 1, 3, 20))
    assert dados['aderencia'] == {'ano': ANO - 1, 'meses': 2, 'programado': 1000.0,
                                  'realizado': 250.0, 'razao': 0.25}


def test_gravar_pela_tela_mostra_os_avisos(ilha, client):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(ilha['cenario'], ilha['2.963'], 'PROGRAMACAO', {}, user_id=1)
    r = client.post(f"/simulador/{ilha['cenario']}/metodos", follow_redirects=False, data={
        'seq_qualificador': str(ilha['2.962']), 'cod_metodo': 'PROGRAMACAO'})
    assert r.status_code == 303
    destino = r.headers['location']
    assert destino.endswith(f"no={ilha['2.962']}&gravado=1")   # nenhum texto na URL
    html = client.get(destino).text
    assert 'data-testid="avisos-gravacao"' in html
    assert pp.MSG_CRUZAM.format(a='2.962', b='2.963') in html


def test_gravar_sem_sobreposicao_nao_mostra_aviso(ilha, client):
    r = client.post(f"/simulador/{ilha['cenario']}/metodos", follow_redirects=False, data={
        'seq_qualificador': str(ilha['2.963']), 'cod_metodo': 'PROGRAMACAO'})
    assert 'avisos-gravacao' not in client.get(r.headers['location']).text


def test_remover_marcacao_nao_quebra(ilha, client):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(ilha['cenario'], ilha['2.963'], 'PROGRAMACAO', {}, user_id=1)
    r = client.post(f"/simulador/{ilha['cenario']}/metodos", follow_redirects=False, data={
        'seq_qualificador': str(ilha['2.963']), 'cod_metodo': ''})
    assert r.status_code == 303 and 'gravado' not in r.headers['location']


def test_aviso_na_url_nao_e_refletido_e_gravado_invalido_nao_quebra(ilha, client):
    url = f"/simulador/{ilha['cenario']}/metodos?no={ilha['2.963']}&aviso=texto+forjado&gravado=abc"
    r = client.get(url)
    assert r.status_code == 200
    assert 'texto forjado' not in r.text and 'avisos-gravacao' not in r.text


def test_muitos_avisos_tem_teto_e_contagem(ilha, client):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    for n in range(2, 27):   # 25 folhas a mais sob 2.963, todas com método próprio
        q = Qualificador(num_qualificador=f"2.963.{n}", dsc_qualificador=f"DC39U 2.963.{n}",
                         num_ano_exercicio=ANO, ind_status='A', cod_qualificador_pai=ilha['2.963'])
        _db().session.add(q)
        _db().session.flush()
        definir_marcacao(ilha['cenario'], q.seq_qualificador, 'VALOR_FIXO', {'valor_anual': 1},
                         user_id=1)
    definir_marcacao(ilha['cenario'], ilha['2.963'], 'PROGRAMACAO', {}, user_id=1)
    html = client.get(f"/simulador/{ilha['cenario']}/metodos?no={ilha['2.963']}&gravado=1").text
    assert html.count('tem método próprio (VALOR_FIXO)') == pp.MAXIMO_AVISOS_NA_TELA
    assert pp.MSG_MAIS_AVISOS.format(n=5) in html


def test_previa_valida_o_no_como_a_gravacao(ilha):
    from fluxocaixa.models import Qualificador, SimuladorCenario
    from fluxocaixa.services.validacao import RegraNegocioError

    simulador = _db().session.get(SimuladorCenario, ilha['cenario'])
    inativo = Qualificador(num_qualificador="2.963.9", dsc_qualificador="DC39U inativo",
                           num_ano_exercicio=ANO, ind_status='I', cod_qualificador_pai=ilha['2.963'])
    _db().session.add(inativo)
    _db().session.commit()
    with pytest.raises(RegraNegocioError, match="^Qualificador inexistente ou inativo$"):
        pp.previa(simulador, inativo, {})
    outro = Qualificador.query.filter(Qualificador.num_ano_exercicio != ANO,
                                      Qualificador.ind_status == 'A').first()
    if outro is not None:
        with pytest.raises(RegraNegocioError, match=r"é do exercício"):
            pp.previa(simulador, outro, {})


def test_programacao_aninhada_nao_avisa_cruzamento_mas_descendente(ilha):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(ilha['cenario'], ilha['2.963'], 'PROGRAMACAO', {}, user_id=1)
    definir_marcacao(ilha['cenario'], ilha['2.963.1'], 'PROGRAMACAO', {}, user_id=1)
    avisos_folha = pp.avisos_da_gravacao(ilha['cenario'], ilha['2.963.1'])
    avisos_no = pp.avisos_da_gravacao(ilha['cenario'], ilha['2.963'])
    esperado = pp.ATENCAO + pp.MSG_DESCENDENTE.format(outra='2.963.1', sigla='PROGRAMACAO', no='2.963')
    assert avisos_folha == [esperado]
    assert avisos_no == [esperado]


def test_sem_marcacao_gravada_nao_avisa(ilha):
    assert pp.avisos_da_gravacao(ilha['cenario'], ilha['2.963']) == []


def test_opcoes_recuam_ao_ano_anterior(ilha, client):
    _cota(ANO - 1, 4, '10')
    html = client.get(f"/simulador/{ilha['cenario']}/metodos?no={ilha['2.963']}").text
    assert 'data-testid="programacao-opcoes-anteriores"' in html
    assert f'Sem cronograma em {ANO}: as opções vêm de {ANO - 1}.' in html
    assert '<option value="963001"' in html
    assert 'data-testid="programacao-sem-cronograma"' in html


def test_opcoes_do_ano_sem_recuo(ilha, client):
    _cota(ANO, 4, '10')
    html = client.get(f"/simulador/{ilha['cenario']}/metodos?no={ilha['2.963']}").text
    assert 'programacao-opcoes-anteriores' not in html
    assert 'btn-programacao-previa' in html


def test_previa_sem_valor_com_o_filtro(ilha):
    from fluxocaixa.models import Qualificador, SimuladorCenario

    _cota(ANO, 3, '100')
    simulador = _db().session.get(SimuladorCenario, ilha['cenario'])
    no = _db().session.get(Qualificador, ilha['2.963'])
    dados = pp.previa(simulador, no, {'orgaos': ['1']})
    assert dados['motivo_lacuna'] == pp.MSG_SEM_VALOR.format(
        ano=ANO, no='2.963', descricao='qualificadores todos; fontes todas; órgãos 1')
    assert 'anual' not in dados


def test_outro_metodo_nao_cruza(ilha):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(ilha['cenario'], ilha['2.962'], 'VALOR_FIXO', {'valor_anual': 10}, user_id=1)
    definir_marcacao(ilha['cenario'], ilha['2.963'], 'PROGRAMACAO', {}, user_id=1)
    assert pp.avisos_da_gravacao(ilha['cenario'], ilha['2.963']) == []
    assert pp.avisos_da_gravacao(ilha['cenario'], ilha['2.962']) == []


def test_ancestral_com_outro_metodo_nao_avisa(ilha):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(ilha['cenario'], ilha['2.963'], 'VALOR_FIXO', {'valor_anual': 10}, user_id=1)
    definir_marcacao(ilha['cenario'], ilha['2.963.1'], 'PROGRAMACAO', {}, user_id=1)
    assert pp.avisos_da_gravacao(ilha['cenario'], ilha['2.963.1']) == []


def test_codigos_em_ordem_na_mensagem(ilha):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(ilha['cenario'], ilha['2.962'], 'PROGRAMACAO', {}, user_id=1)
    definir_marcacao(ilha['cenario'], ilha['2.963'], 'PROGRAMACAO', {}, user_id=1)
    assert pp.avisos_da_gravacao(ilha['cenario'], ilha['2.963']) == [
        pp.MSG_CRUZAM.format(a='2.962', b='2.963')]


def test_aninhados_nao_avisam_cotas_em_comum_no_calculo(ilha):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    irma = Qualificador(num_qualificador="2.963.2", dsc_qualificador="DC39U 2.963.2",
                        num_ano_exercicio=ANO, ind_status='A', cod_qualificador_pai=ilha['2.963'])
    _db().session.add(irma)
    _db().session.commit()
    _cota(ANO, 3, '100')
    definir_marcacao(ilha['cenario'], ilha['2.963'], 'PROGRAMACAO', {}, user_id=1)
    definir_marcacao(ilha['cenario'], ilha['2.963.1'], 'PROGRAMACAO', {}, user_id=1)
    avisos = executar_simulacao(ilha['cenario'])['execucao_marcacoes']['avisos']
    assert not any('em comum no ano' in a for a in avisos), avisos
    assert any('tem método próprio (PROGRAMACAO)' in a for a in avisos), avisos


def test_sem_cotas_em_nenhum_ano_nao_recua(ilha, client):
    html = client.get(f"/simulador/{ilha['cenario']}/metodos?no={ilha['2.963']}").text
    assert 'programacao-opcoes-anteriores' not in html
    assert 'data-testid="programacao-sem-cronograma"' in html


def test_sem_o_sinal_de_gravacao_a_tela_nao_mostra_avisos(ilha, client):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(ilha['cenario'], ilha['2.963'], 'PROGRAMACAO', {}, user_id=1)
    definir_marcacao(ilha['cenario'], ilha['2.962'], 'PROGRAMACAO', {}, user_id=1)
    html = client.get(f"/simulador/{ilha['cenario']}/metodos?no={ilha['2.962']}").text
    assert 'avisos-gravacao' not in html
    html = client.get(f"/simulador/{ilha['cenario']}/metodos?no={ilha['2.962']}&gravado=1").text
    assert 'avisos-gravacao' in html
