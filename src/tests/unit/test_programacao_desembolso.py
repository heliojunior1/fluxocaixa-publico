"""Previsão pela programação de desembolso (previsao R47, CH-39b).

Funções puras do método e telas. Ilha das telas: plano/ano-base 2257, ramo
2.966 (e receita 1.966), órgão 966001, cenários "Cenário PD39U …".
"""
import json
from decimal import Decimal

import pytest

from fluxocaixa.services import previsao_programacao_service as pp
from fluxocaixa.services.validacao import RegraNegocioError

ANO = 2257


# ---------------------------------------------------------------------------
# funções puras
# ---------------------------------------------------------------------------

def test_normalizar_ordena_tira_repetidos_e_omite_vazios():
    assert pp.normalizar({'qualificadores': ['2.1', ' 2.0 ', '2.1', None, ''],
                          'fontes': [], 'orgaos': 'b, a', 'fator_execucao': '1,0'}) == \
        {'qualificadores': ['2.0', '2.1'], 'orgaos': ['a', 'b']}
    assert pp.normalizar(None) == {}
    assert pp.normalizar({'fator_execucao': 2}) == {'fator_execucao': 2.0}
    assert pp.normalizar({'fator_execucao': '0,01'}) == {'fator_execucao': 0.01}


@pytest.mark.parametrize("fator", ['0', '-1', '2.01', 'NaN', 'Infinity', 'x'])
def test_fator_fora_do_intervalo(fator):
    with pytest.raises(RegraNegocioError, match=r"^O fator de execução"):
        pp.normalizar({'fator_execucao': fator})


@pytest.mark.parametrize("valor", [5, {'a': 1}, [['x']]])
def test_lista_malformada(valor):
    with pytest.raises(RegraNegocioError, match=r"^Informe uma lista em órgãos a excluir\.$"):
        pp.normalizar({'orgaos_excluidos': valor})


def test_aceita_casa_codigo_exato_e_exclusao():
    linha = (1, '2.1', '1.500', '10', Decimal('5'))
    assert pp.aceita({}, linha)
    assert pp.aceita({'qualificadores': ['2.1']}, linha)
    assert not pp.aceita({'qualificadores': ['2']}, linha)          # sem subárvore
    assert not pp.aceita({'fontes': ['1.501']}, linha)
    assert not pp.aceita({'orgaos': ['11']}, linha)
    assert not pp.aceita({'orgaos_excluidos': ['10']}, linha)
    assert pp.aceita({'orgaos_excluidos': ['11']}, linha)
    assert not pp.aceita({'qualificadores': ['2.1']}, (1, '', '', '10', Decimal('1')))


def test_totais_com_fator_arredonda_mes_a_mes():
    linhas = [(1, '', '', '1', Decimal('0.05')), (1, '', '', '1', Decimal('0.00')),
              (2, '', '', '2', Decimal('10.00'))]
    t = pp.totais(linhas, {'fator_execucao': 0.5})
    assert t[1] == Decimal('0.03')   # 0.025 → HALF_UP
    assert t[2] == Decimal('5.00')
    assert t[3] == Decimal('0.00') and len(t) == 12
    assert pp.totais(linhas, {'orgaos': ['2']})[1] == Decimal('0.00')


def test_descricao_e_rotulo():
    assert pp.descricao({}) == "qualificadores todos; fontes todas; órgãos todos"
    assert pp.descricao({'qualificadores': ['2.1', '2.2'], 'fontes': ['1.500'],
                         'orgaos': ['7']}) == "qualificadores 2.1, 2.2; fontes 1.500; órgãos 7"
    assert pp.descricao({'orgaos_excluidos': ['7', '8']}).endswith("órgãos exceto 7, 8")
    assert pp.rotulo({}) == 'Programação de desembolso'
    assert pp.rotulo({'orgaos': ['7'], 'fator_execucao': 0.9}) == \
        'Programação de desembolso · órgãos 7 · fator 0,90'
    assert pp.rotulo({'qualificadores': ['2.1'], 'fontes': ['1.500'],
                      'orgaos_excluidos': ['8']}) == \
        'Programação de desembolso · qualificadores 2.1 · fontes 1.500 · exceto 8'


def test_lista_de_meses():
    assert pp.lista_de_meses([12]) == 'dezembro'
    assert pp.lista_de_meses([12, 11]) == 'novembro e dezembro'
    assert pp.lista_de_meses([1, 3, 5]) == 'janeiro, março e maio'


def test_metodo_so_na_despesa_e_fora_do_formulario_rapido():
    from fluxocaixa.services import metodo_qualificador_service as mq

    assert mq.pernas_do_metodo(mq.PROGRAMACAO, {}) == ('D',)
    assert mq.rotulo(mq.PROGRAMACAO, {}) == 'Programação de desembolso'
    assert all(cod != mq.PROGRAMACAO for cod, _ in mq.opcoes_do_formulario('D', None))


# ---------------------------------------------------------------------------
# telas e execução
# ---------------------------------------------------------------------------

def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, ProgramacaoDesembolso, Qualificador, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário PD39U %")).all():
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    ProgramacaoDesembolso.query.filter(ProgramacaoDesembolso.num_ano == ANO).delete(
        synchronize_session=False)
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
    if _db().session.get(Orgao, 966001) is None:
        criar_orgao(966001, "Órgão PD39U")
    seqs = {}
    for codigo, pai in (("2.966", None), ("2.966.1", "2.966"), ("2.966.2", "2.966"),
                        ("1.966", None), ("1.966.1", "1.966")):
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"PD39U {codigo}",
                         num_ano_exercicio=ANO, ind_status='A',
                         cod_qualificador_pai=seqs.get(pai))
        _db().session.add(q)
        _db().session.flush()
        seqs[codigo] = q.seq_qualificador
    _db().session.commit()
    yield seqs
    _limpar()


def _cenario(nome, periodos=12, periodicidade=None):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    seq = criar_simulador_cenario(
        nom_cenario=f"Cenário PD39U {nome}", dsc_cenario="pd39u", ano_base=ANO,
        num_periodos=periodos, tipo_cenario_receita='', config_receita={},
        tipo_cenario_despesa='', config_despesa={}, user_id=1).seq_simulador_cenario
    if periodicidade:
        _db().session.get(SimuladorCenario, seq).cod_periodicidade = periodicidade
        _db().session.commit()
    return seq


def _cota(mes, valor):
    from fluxocaixa.services.programacao_service import registrar_cota

    registrar_cota(num_ano=ANO, num_mes=mes, cod_orgao=966001, val_cota=Decimal(valor),
                   dsc_referencia_ato="decreto-pd39u")


def _marcar(cenario, seq, config=None):
    from fluxocaixa.services.metodo_qualificador_service import PROGRAMACAO, definir_marcacao

    definir_marcacao(cenario, seq, PROGRAMACAO, config or {}, user_id=1)


def test_painel_da_despesa_oferece_o_metodo_com_as_opcoes(ilha, client):
    cenario = _cenario("painel")
    _cota(3, '10')
    html = client.get(f"/simulador/{cenario}/metodos?no={ilha['2.966.1']}").text
    assert '<option value="PROGRAMACAO"' in html
    assert 'data-testid="campos-programacao"' in html
    assert '<option value="966001"' in html
    assert 'programacao-sem-cronograma' not in html


def test_painel_da_receita_nao_oferece_o_metodo(ilha, client):
    cenario = _cenario("receita")
    html = client.get(f"/simulador/{cenario}/metodos?no={ilha['1.966.1']}").text
    assert '<option value="PROGRAMACAO"' not in html
    assert 'data-testid="campos-programacao"' not in html


def test_painel_sem_cronograma_avisa_e_mantem_codigo_gravado(ilha, client):
    cenario = _cenario("gravado")
    _marcar(cenario, ilha['2.966.1'], {'orgaos': ['123456']})
    html = client.get(f"/simulador/{cenario}/metodos?no={ilha['2.966.1']}").text
    assert 'programacao-sem-cronograma' in html
    assert '<option value="123456" selected>' in html


def test_formulario_grava_a_configuracao(ilha, client):
    from fluxocaixa.models import CenarioTecnica

    cenario = _cenario("form")
    r = client.post(f"/simulador/{cenario}/metodos", follow_redirects=False, data={
        'seq_qualificador': str(ilha['2.966.1']), 'cod_metodo': 'PROGRAMACAO',
        'prog_orgaos_excluidos': ['966002', '966001'], 'prog_fontes': ['1.500'],
        'prog_fator_execucao': '0,8'})
    assert r.status_code == 303, r.text[:300]
    m = CenarioTecnica.query.filter_by(seq_simulador_cenario=cenario,
                                      seq_qualificador=ilha['2.966.1']).one()
    assert json.loads(m.json_configuracao) == {
        'fontes': ['1.500'], 'orgaos_excluidos': ['966001', '966002'], 'fator_execucao': 0.8}


def test_horizonte_maior_que_o_ano_repete_e_avisa(ilha):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("horizonte", periodos=24)
    _cota(2, '100')
    _marcar(cenario, ilha['2.966.1'])
    resultado = executar_simulacao(cenario)
    df = resultado['projecao_despesa_detalhada']
    fev = df[(df['seq_qualificador'] == ilha['2.966.1']) & (df['data'].dt.month == 2)]
    assert sorted(round(float(v), 2) for v in fev['valor_projetado']) == [100.0, 100.0]
    assert resultado['execucao_marcacoes']['status'][ilha['2.966.1']]['status'] == 'PROJETADA'
    assert pp.MSG_HORIZONTE.format(ano=ANO) in resultado['execucao_marcacoes']['avisos']


def test_cenario_de_um_ano_nao_avisa_horizonte(ilha):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("um ano")
    _cota(2, '100')
    _marcar(cenario, ilha['2.966.1'])
    avisos = executar_simulacao(cenario)['execucao_marcacoes']['avisos']
    assert pp.MSG_HORIZONTE.format(ano=ANO) not in avisos


def test_cenario_anual_recebe_a_soma_do_ano(ilha):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("anual", periodos=1, periodicidade='ANUAL')
    _cota(2, '100')
    _cota(9, '50.5')
    _marcar(cenario, ilha['2.966.1'], {'fator_execucao': 2})
    df = executar_simulacao(cenario)['projecao_despesa_detalhada']
    linhas = df[df['seq_qualificador'] == ilha['2.966.1']]
    assert round(float(linhas['valor_projetado'].sum()), 2) == 301.0


def test_grade_lida_uma_vez_por_execucao(ilha, monkeypatch):
    from fluxocaixa.services import programacao_service
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("uma leitura")
    _cota(2, '100')
    _marcar(cenario, ilha['2.966.1'])
    _marcar(cenario, ilha['2.966.2'], {'orgaos': ['966001']})  # duas marcações, uma leitura
    leituras = []
    original = programacao_service.grade
    monkeypatch.setattr(programacao_service, 'grade', lambda ano: leituras.append(ano) or original(ano))
    executar_simulacao(cenario)
    assert leituras == [ANO]


def test_sigla_inativa_recusa_e_marcacao_gravada_continua(ilha):
    from fluxocaixa.models import MetodoPrevisao
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("inativo")
    _cota(2, '100')
    _marcar(cenario, ilha['2.966.1'])
    tipo = MetodoPrevisao.query.filter_by(cod_sigla='PROGRAMACAO').one()
    tipo.ind_status = 'I'
    _db().session.commit()
    try:
        with pytest.raises(RegraNegocioError, match="PROGRAMACAO está inativo"):
            _marcar(cenario, ilha['2.966'])
        df = executar_simulacao(cenario)['projecao_despesa_detalhada']
        assert round(float(df[df['seq_qualificador'] == ilha['2.966.1']]['valor_projetado'].sum()), 2) == 100.0
    finally:
        tipo.ind_status = 'A'
        _db().session.commit()


def test_visualizar_mostra_o_cronograma_lido(ilha, client):
    cenario = _cenario("visualizar")
    _cota(2, '100')
    _marcar(cenario, ilha['2.966.1'], {'fator_execucao': 0.5})
    html = client.get(f"/simulador/{cenario}").text
    assert 'data-testid="programacao-lida"' in html
    assert 'Programação de desembolso de 2257' in html
    assert 'data-testid="programacao-lida-2.966.1"' in html


def test_versao_reconstruida_devolve_o_cronograma(ilha):
    from fluxocaixa.services.projecao_versao_service import (
        resultado_da_versao, salvar_projecao_como_versao,
    )

    cenario = _cenario("versao")
    _cota(2, '100')
    _marcar(cenario, ilha['2.966.1'])
    salvar_projecao_como_versao(cenario, "v1", user_id=1, publicar=True)
    resultado, _versao = resultado_da_versao(cenario)
    assert resultado['programacao']['marcacoes'][0]['totais_mensais'][1] == 100.0


def test_catalogo_semeado_com_a_sigla():
    from fluxocaixa.models.tipo_modelo_previsao import CATALOGO_PADRAO

    assert ('PROGRAMACAO', 'Programação de desembolso', 'D') in CATALOGO_PADRAO


def test_aviso_sem_cronograma_uma_vez_so(ilha):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("aviso unico")
    _marcar(cenario, ilha['2.966.1'])
    _marcar(cenario, ilha['2.966.2'])
    avisos = executar_simulacao(cenario)['execucao_marcacoes']['avisos']
    assert avisos.count(pp.MSG_SEM_CRONOGRAMA.format(ano=ANO)) == 1


def test_versao_publicada_mostra_o_cronograma_lido(ilha, client):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    cenario = _cenario("publicada")
    _cota(2, '100')
    _marcar(cenario, ilha['2.966.1'])
    salvar_projecao_como_versao(cenario, "v1", user_id=1, publicar=True)
    _cota(2, '999')   # retificada depois: a tela da versão publicada não muda
    html = client.get(f"/simulador/{cenario}").text
    assert 'versão publicada' in html
    assert 'data-testid="programacao-lida-2.966.1"' in html
    assert '2.966.1 — R$ 100' in html


# ---------------------------------------------------------------------------
# achados da revisão independente
# ---------------------------------------------------------------------------

def test_limites_da_configuracao():
    with pytest.raises(RegraNegocioError, match=r"^Informe no máximo 200 códigos em fontes\.$"):
        pp.normalizar({'fontes': [str(i) for i in range(201)]})
    assert len(pp.normalizar({'fontes': [str(i) for i in range(200)]})['fontes']) == 200
    with pytest.raises(RegraNegocioError, match=r"^Código longo demais em qualificadores"):
        pp.normalizar({'qualificadores': ['x' * 31]})
    assert pp.normalizar({'qualificadores': ['x' * 30]}) == {'qualificadores': ['x' * 30]}


def test_orgao_perde_zeros_a_esquerda():
    assert pp.normalizar({'orgaos': ['0966001', '966001'], 'fontes': ['01.500']}) == \
        {'orgaos': ['966001'], 'fontes': ['01.500']}
    assert pp.normalizar({'orgaos_excluidos': ['007']}) == {'orgaos_excluidos': ['7']}


@pytest.mark.parametrize("fator, esperado", [
    ('0.999999999999999999999', {}), ('0,12345', {'fator_execucao': 0.1235}),
])
def test_fator_quantizado(fator, esperado):
    assert pp.normalizar({'fator_execucao': fator}) == esperado


def test_fator_que_arredonda_para_zero_e_recusado():
    with pytest.raises(RegraNegocioError, match=r"^O fator de execução"):
        pp.normalizar({'fator_execucao': '1e-400'})
    with pytest.raises(RegraNegocioError, match=r"^O fator de execução"):
        pp.normalizar({'fator_execucao': '0.00004'})


def test_rotulo_nao_cresce_com_a_lista():
    assert pp.rotulo({'orgaos': [str(i) for i in range(1, 9)]}) == \
        'Programação de desembolso · órgãos 1, 2, 3, 4, 5 +3'


def test_horizonte_menor_que_o_ano_sem_valor_e_lacuna(ilha):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("seis meses", periodos=6)
    _cota(9, '100')
    _marcar(cenario, ilha['2.966.1'])
    execucao = executar_simulacao(cenario)['execucao_marcacoes']
    assert execucao['status'][ilha['2.966.1']]['status'] == 'LACUNA'


def test_meses_zerados_so_do_horizonte(ilha):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("tres meses", periodos=3)
    _cota(1, '100')
    _cota(3, '100')
    _marcar(cenario, ilha['2.966.1'])
    avisos = executar_simulacao(cenario)['execucao_marcacoes']['avisos']
    assert pp.MSG_MESES_ZERADOS.format(no='2.966.1', meses='fevereiro', ano=ANO) in avisos


def test_semanal_de_um_ano_nao_avisa_horizonte(ilha):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("semanal", periodos=52, periodicidade='SEMANAL')
    for mes in range(1, 13):
        _cota(mes, '120')
    _marcar(cenario, ilha['2.966.1'])
    avisos = executar_simulacao(cenario)['execucao_marcacoes']['avisos']
    assert pp.MSG_HORIZONTE.format(ano=ANO) not in avisos


@pytest.mark.parametrize("metodo, config, sigla", [
    ('VALOR_FIXO', {'valor_anual': 1200}, 'VALOR_FIXO'),
    ('PROGRAMACAO', {}, 'PROGRAMACAO'),
    ('MODELO', {'modelo': 'MEDIA_HISTORICA'}, 'MEDIA_HISTORICA'),
])
def test_descendente_com_metodo_proprio_avisa(ilha, metodo, config, sigla):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario(f"descendente {metodo}")
    _cota(2, '100')
    _marcar(cenario, ilha['2.966'])
    definir_marcacao(cenario, ilha['2.966.2'], metodo, config, user_id=1)
    avisos = executar_simulacao(cenario)['execucao_marcacoes']['avisos']
    assert pp.MSG_DESCENDENTE.format(outra='2.966.2', sigla=sigla, no='2.966') in avisos


def test_um_aviso_por_descendente_proprio(ilha):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("sem descendente")
    _cota(2, '100')
    _marcar(cenario, ilha['2.966'])
    _marcar(cenario, ilha['2.966.1'], {})
    avisos = executar_simulacao(cenario)['execucao_marcacoes']['avisos']
    # 2.966.1 é descendente: avisa; 2.966.2 segue no bloco
    assert sum('tem método próprio' in a for a in avisos) == 1


def test_bloco_sem_realizado_avisa_pelo_codigo(ilha):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    cenario = _cenario("sem realizado")
    _cota(2, '100')
    _marcar(cenario, ilha['2.966'])
    avisos = executar_simulacao(cenario)['execucao_marcacoes']['avisos']
    assert pp.MSG_SEM_REALIZADO_AVISO.format(no='2.966') in avisos


def _realizado(seq, valor, ano=ANO - 1):
    from datetime import date

    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=date(ano, 5, 10), seq_qualificador=seq, val_lancamento=Decimal(valor),
        cod_tipo_lancamento=TIPO_DEBITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


def test_rateio_fecha_no_centavo(ilha):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    try:
        _realizado(ilha['2.966.1'], '100')
        _realizado(ilha['2.966.2'], '200')
        cenario = _cenario("centavo")
        _cota(2, '100')
        _marcar(cenario, ilha['2.966'])
        df = executar_simulacao(cenario)['projecao_despesa_detalhada']
        fev = df[df['data'].dt.month == 2]
        valores = {seq: round(float(fev[fev['seq_qualificador'] == seq]['valor_projetado'].sum()), 2)
                   for seq in (ilha['2.966.1'], ilha['2.966.2'])}
        assert valores == {ilha['2.966.1']: 33.33, ilha['2.966.2']: 66.67}
    finally:
        Movimento.query.filter(Movimento.seq_qualificador.in_(
            [ilha['2.966.1'], ilha['2.966.2']])).delete(synchronize_session=False)
        _db().session.commit()


def test_publicar_com_lacuna_do_metodo_exige_justificativa(ilha):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    cenario = _cenario("publicar")
    _marcar(cenario, ilha['2.966.1'])   # sem cronograma: lacuna
    with pytest.raises(RegraNegocioError):
        salvar_projecao_como_versao(cenario, "v1", user_id=1, publicar=True)
