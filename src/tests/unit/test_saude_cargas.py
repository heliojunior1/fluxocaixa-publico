"""Unitários — saúde das cargas pela data do dado e indicador de defasagem
(extracao-configuravel R38–R39, alertas R27, CH-43).

Ilha: sistema "SAUDE43", conta 950/0001/S43, fontes "S43 …". Hoje fixado em
quarta-feira, 16/12/2026 (sem feriado na semana).
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import DomicilioBancario, EtlStaging, PosicaoFundo, SistemaExterno
    from fluxocaixa.models.extracao import ExecucaoExtracao, FonteExtracao
    from fluxocaixa.models.motor_alerta import (
        AlertaAviso, AlertaDisparo, AlertaCriterio, AlertaDestinatario, AlertaLimiar, AlertaApuracao,
    )

    sessao = _db().session
    sessao.rollback()
    fontes = FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("S43%")).all()
    seqs = [f.seq_fonte_extracao for f in fontes]
    if seqs:
        for r in AlertaCriterio.query.filter(AlertaCriterio.seq_fonte_extracao.in_(seqs)).all():
            for o in AlertaDisparo.query.filter_by(seq_regra_alerta=r.seq_regra_alerta):
                AlertaAviso.query.filter_by(seq_ocorrencia_alerta=o.seq_ocorrencia_alerta).delete()
            for modelo in (AlertaApuracao, AlertaDisparo, AlertaLimiar, AlertaDestinatario):
                modelo.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
            sessao.delete(r)
        EtlStaging.query.filter(EtlStaging.seq_fonte_extracao.in_(seqs)).delete(synchronize_session=False)
        ExecucaoExtracao.query.filter(ExecucaoExtracao.seq_fonte_extracao.in_(seqs)).delete(synchronize_session=False)
        sessao.flush()
        for f in fontes:
            sessao.delete(f)
    sistema = SistemaExterno.query.filter_by(txt_sigla="SAUDE43").first()
    if sistema is not None:
        PosicaoFundo.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).delete()
    DomicilioBancario.query.filter_by(cod_banco='950').delete()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import DomicilioBancario, SistemaExterno
    from fluxocaixa.services.alertas import indicador_service

    definir_usuario_corrente(1)
    _limpar()
    indicador_service.garantir_catalogo()
    sistema = SistemaExterno.query.filter_by(txt_sigla="SAUDE43").first()
    if sistema is None:
        sistema = SistemaExterno(txt_sigla="SAUDE43", dsc_sistema_origem="Sistema de teste da saúde")
        _db().session.add(sistema)
    conta = DomicilioBancario(cod_banco='950', num_agencia='0001', num_conta='S43', ind_status='A')
    _db().session.add(conta)
    _db().session.commit()
    relogio_fixo(datetime(2026, 12, 16, 12, tzinfo=timezone.utc))
    yield {'sistema': sistema.seq_sistema_origem, 'conta': conta.seq_conta, 'fixar': relogio_fixo}
    _limpar()


def _fonte(ilha, nome="S43 saldo", destino='SALDO_FUNDO', defasagem=0, status='A'):
    from fluxocaixa.models.extracao import FonteExtracao

    f = FonteExtracao(nom_fonte=nome, cod_tipo_conector="FAKE_S43", cod_destino=destino,
                      seq_sistema_origem=ilha['sistema'], json_config={}, num_defasagem_dias=defasagem,
                      ind_status=status)
    _db().session.add(f)
    _db().session.commit()
    return f


def _outro_sistema() -> int:
    from fluxocaixa.models import SistemaExterno

    s = SistemaExterno.query.filter_by(txt_sigla="SAUDE43B").first()
    if s is None:
        s = SistemaExterno(txt_sigla="SAUDE43B", dsc_sistema_origem="Sistema sem saldo")
        _db().session.add(s)
        _db().session.commit()
    return s.seq_sistema_origem


def _saldo(ilha, dia: date):
    from fluxocaixa.models import PosicaoFundo, CanalSaldo
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    _db().session.add(PosicaoFundo(seq_conta=ilha['conta'], seq_fundo=garantir_fundo_geral().seq_fundo,
                                      dat_saldo=dia, val_saldo=Decimal('1'), val_aplicacoes=0, val_resgates=0,
                                      seq_tipo_origem=manual.seq_tipo_origem_saldo,
                                      seq_sistema_origem=ilha['sistema'], ind_status='A'))
    _db().session.commit()


def _execucao(fonte, inicio: datetime, status='SUCESSO', fim: date | None = None, inseridas=0):
    from fluxocaixa.models.extracao import ExecucaoExtracao

    e = ExecucaoExtracao(seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=inicio,
                         cod_disparo='MANUAL', cod_status=status, dat_janela_inicio=fim or inicio.date(),
                         dat_janela_fim=fim or inicio.date(), qtd_linhas_inseridas=inseridas)
    _db().session.add(e)
    _db().session.commit()
    return e


# ------------------------------------------------------------------ frescor

def test_data_esperada_dia_util_e_defasagem(ilha):
    from types import SimpleNamespace as NS

    from fluxocaixa.services.saude_cargas_service import data_esperada

    assert data_esperada(NS(num_defasagem_dias=0), date(2026, 12, 16)) == date(2026, 12, 15)
    assert data_esperada(NS(num_defasagem_dias=0), date(2026, 12, 14)) == date(2026, 12, 11)   # segunda → sexta
    assert data_esperada(NS(num_defasagem_dias=2), date(2026, 12, 16)) == date(2026, 12, 11)
    assert data_esperada(NS(num_defasagem_dias=None), date(2026, 12, 16)) == date(2026, 12, 15)
    assert data_esperada(NS(num_defasagem_dias=0), date(2026, 12, 28)) == date(2026, 12, 24)   # 25/12 feriado


def test_dias_uteis_de_atraso_e_estado():
    from fluxocaixa.services.saude_cargas_service import dias_uteis_de_atraso, estado

    sem_feriado = set()
    assert dias_uteis_de_atraso(None, date(2026, 12, 15), sem_feriado) is None
    assert dias_uteis_de_atraso(date(2026, 12, 15), date(2026, 12, 15), sem_feriado) == 0
    assert dias_uteis_de_atraso(date(2026, 12, 16), date(2026, 12, 15), sem_feriado) == 0
    assert dias_uteis_de_atraso(date(2026, 12, 14), date(2026, 12, 15), sem_feriado) == 1
    assert dias_uteis_de_atraso(date(2026, 12, 11), date(2026, 12, 15), sem_feriado) == 2   # fim de semana não conta
    assert dias_uteis_de_atraso(date(2026, 12, 11), date(2026, 12, 15), {date(2026, 12, 14)}) == 1
    assert [estado(x) for x in (0, 1, 2, 5, None)] == ['OK', 'AMARELO', 'VERMELHO', 'VERMELHO', 'VERMELHO']


def test_execucao_diaria_que_nao_traz_o_d_menos_1(ilha):
    from fluxocaixa.services.saude_cargas_service import avaliar

    fonte = _fonte(ilha)
    _saldo(ilha, date(2026, 12, 14))
    _execucao(fonte, datetime(2026, 12, 16, 8, 0))
    r = avaliar(fonte)
    assert (r['data_esperada'], r['ultima_data'], r['dias_atraso'], r['estado']) == \
        ('2026-12-15', '2026-12-14', 1, 'AMARELO')
    assert (r['ultima_execucao'], r['status_ultima_execucao']) == ('2026-12-16 08:00:00', 'SUCESSO')


def test_fim_de_semana_nao_e_atraso(ilha):
    from fluxocaixa.services.saude_cargas_service import avaliar

    fonte = _fonte(ilha)
    _saldo(ilha, date(2026, 12, 11))
    r = avaliar(fonte, date(2026, 12, 14))
    assert (r['dias_atraso'], r['estado']) == (0, 'OK')


def test_ultima_data_por_destino(ilha):
    from fluxocaixa.models import EtlStaging, PosicaoFundo
    from fluxocaixa.services.saude_cargas_service import ultima_data

    saldo = _fonte(ilha)
    assert ultima_data(saldo) is None
    _saldo(ilha, date(2026, 12, 10))
    _saldo(ilha, date(2026, 12, 12))
    PosicaoFundo.query.filter_by(seq_sistema_origem=ilha['sistema'], dat_saldo=date(2026, 12, 12)) \
        .update({'ind_status': 'I'})
    _db().session.commit()
    assert ultima_data(saldo) == date(2026, 12, 10)                 # inativo não conta
    saldo.seq_sistema_origem = _outro_sistema()                     # saldo de outro sistema não conta
    assert ultima_data(saldo) is None
    lanc = _fonte(ilha, "S43 lançamento", 'LANCAMENTO')
    e = _execucao(lanc, datetime(2026, 12, 16, 8))
    for dia in (date(2026, 12, 9), date(2026, 12, 11)):
        _db().session.add(EtlStaging(seq_fonte_extracao=lanc.seq_fonte_extracao,
                                     seq_execucao_extracao=e.seq_execucao_extracao, dat_referencia=dia))
    _db().session.commit()
    assert ultima_data(lanc) == date(2026, 12, 11)
    anul = _fonte(ilha, "S43 anulação", 'ANULACAO')
    _execucao(anul, datetime(2026, 12, 15, 8), fim=date(2026, 12, 14), inseridas=3)
    _execucao(anul, datetime(2026, 12, 16, 8), status='SEM_DADOS', fim=date(2026, 12, 15))   # evento: dia sem anulação vale
    _execucao(anul, datetime(2026, 12, 16, 9), status='ERRO', fim=date(2026, 12, 16))        # erro não conta
    assert ultima_data(anul) == date(2026, 12, 15)


def test_consulta_ordena_do_pior_e_ignora_inativa(ilha):
    from fluxocaixa.services.saude_cargas_service import consultar

    b = _fonte(ilha, "S43 b sem dado")
    _fonte(ilha, "S43 inativa", status='I')
    em_dia = _fonte(ilha, "S43 a em dia", defasagem=0)
    _saldo(ilha, date(2026, 12, 15))
    for f in (b, em_dia):   # duas fontes no sistema: cada uma precisa da própria janela com linhas
        _execucao(f, datetime(2026, 12, 16, 8), fim=date(2026, 12, 15), inseridas=1)
    r = consultar()
    meus = [c for c in r['cargas'] if c['nome'].startswith("S43")]
    assert r['data_referencia'] == '2026-12-16'
    assert [(c['nome'], c['estado']) for c in meus] == [("S43 a em dia", 'OK'), ("S43 b sem dado", 'OK')]
    meus[0]['estado'] = None
    _fonte(ilha, "S43 c atrasada").seq_sistema_origem = _outro_sistema()
    _db().session.commit()
    nomes = [c['nome'] for c in consultar()['cargas'] if c['nome'].startswith("S43")]
    assert nomes == ["S43 c atrasada", "S43 a em dia", "S43 b sem dado"]   # pior primeiro, depois o nome
    assert all(c['nome'] != "S43 inativa" for c in meus)


def test_pior_do_destino(ilha):
    from fluxocaixa.services.saude_cargas_service import pior_do_destino

    assert pior_do_destino('ANULACAO_INEXISTENTE') is None
    _fonte(ilha, "S43 com dado")
    _saldo(ilha, date(2026, 12, 15))
    outra = _fonte(ilha, "S43 atrasada", defasagem=0)
    outra.seq_sistema_origem = _outro_sistema()                  # sistema sem saldo: nunca tem dado
    _db().session.commit()
    pior = pior_do_destino('SALDO_FUNDO')
    assert pior['estado'] == 'VERMELHO'


def test_endpoint_e_permissao(ilha, client, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    _fonte(ilha, "S43 endpoint")
    r = client.get('/api/saude/cargas')
    assert r.status_code == 200
    item = [c for c in r.json()['cargas'] if c['nome'] == "S43 endpoint"][0]
    assert set(item) == {'seq_fonte_extracao', 'nome', 'destino', 'data_esperada', 'ultima_data', 'dias_atraso',
                         'estado', 'ultima_execucao', 'status_ultima_execucao'}
    cod = "S43_SEM"
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil S43", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    p = Permissao.query.filter_by(cod_permissao="dashboard.exibir").one()
    _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    assert tc.get('/api/saude/cargas', headers={'accept': 'application/json'}).status_code == 403


# ------------------------------------------------------------------ indicador e regra padrão

def test_indicador_defasagem(ilha):
    from fluxocaixa.services.alertas.cargas import FONTE_INATIVA, SEM_DADO_CARGA, defasagem
    from fluxocaixa.services.alertas.indicadores import Alvo

    fonte = _fonte(ilha, defasagem=1)
    assert defasagem(Alvo(seq_fonte_extracao=fonte.seq_fonte_extracao), date(2026, 12, 16)).motivo == SEM_DADO_CARGA
    _saldo(ilha, date(2026, 12, 9))
    r = defasagem(Alvo(seq_fonte_extracao=fonte.seq_fonte_extracao), date(2026, 12, 16))
    assert (r.valor, r.data_referencia) == (Decimal(3), date(2026, 12, 9))              # esperada 14/12
    assert r.numeros == [("Última data do dado", "09/12/2026"), ("Data esperada", "14/12/2026"),
                         ("Defasagem da fonte (dias úteis)", "1")]
    fonte.ind_status = 'I'
    _db().session.commit()
    assert defasagem(Alvo(seq_fonte_extracao=fonte.seq_fonte_extracao), date(2026, 12, 16)).motivo == FONTE_INATIVA
    assert defasagem(Alvo(seq_fonte_extracao=99999999), date(2026, 12, 16)).motivo == FONTE_INATIVA
    assert defasagem(Alvo(), date(2026, 12, 16)).motivo == FONTE_INATIVA


def test_regra_padrao_criada_uma_vez_e_inativada_nao_volta(ilha):
    from fluxocaixa.models.motor_alerta import AlertaCriterio
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.alertas.cargas import garantir_regras_padrao
    from fluxocaixa.services.seed_dominio import seed_dominio

    fonte = _fonte(ilha, "S43 padrão")
    seed_dominio()
    seed_dominio()
    [regra] = AlertaCriterio.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).all()
    assert (regra.nom_regra, regra.cod_operador, regra.val_referencia, regra.cod_periodicidade,
            regra.num_severidade, regra.ind_status) == \
        ("Dias desde a última carga — S43 padrão", 'MAIOR', Decimal('1.00'), 'D', 2, 'A')
    assert regras.rotulo_do_alvo(regra) == "carga S43 padrão"
    regras.inativar(regra.seq_regra_alerta, "não quero")
    assert garantir_regras_padrao() == 0
    assert AlertaCriterio.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).count() == 1


def test_regra_padrao_com_nome_ocupado_nao_insiste(ilha):
    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.models.motor_alerta import AlertaCriterio
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.alertas.cargas import garantir_regras_padrao

    fonte = _fonte(ilha, "S43 ocupado")
    outra = _fonte(ilha, "S43 outra")
    seq = AlertaMetrica.query.filter_by(cod_indicador='FUNDO_PEND').one().seq_indicador_alerta
    ocupante = regras.criar({'nom_regra': "Dias desde a última carga — S43 ocupado", 'seq_indicador_alerta': seq,
                             'cod_operador': 'MAIOR', 'cod_forma_comparacao': 'V', 'val_referencia': '1',
                             'cod_periodicidade': 'D', 'num_severidade': '1'})
    try:
        garantir_regras_padrao()
        [regra] = AlertaCriterio.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).all()
        assert regra.nom_regra == f"Dias desde a última carga — S43 ocupado #{fonte.seq_fonte_extracao}"
        assert AlertaCriterio.query.filter_by(seq_fonte_extracao=outra.seq_fonte_extracao).count() == 1
    finally:
        _db().session.delete(_db().session.get(AlertaCriterio, ocupante.seq_regra_alerta))
        _db().session.commit()


def test_alvo_carga_na_regra_e_no_formulario(ilha, client):
    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.validacao import RegraNegocioError

    fonte = _fonte(ilha, "S43 form")
    seq = AlertaMetrica.query.filter_by(cod_indicador='DEFASAGEM').one().seq_indicador_alerta
    base = {'nom_regra': 'S43 regra', 'seq_indicador_alerta': seq, 'cod_operador': 'MAIOR',
            'cod_forma_comparacao': 'V', 'val_referencia': '1', 'cod_periodicidade': 'D', 'num_severidade': '2'}
    with pytest.raises(RegraNegocioError, match="^Informe a carga.$"):
        regras.validar(base)
    with pytest.raises(RegraNegocioError, match="^Fonte de extração não encontrada.$"):
        regras.validar({**base, 'seq_fonte_extracao': '99999999'})
    normal = regras.validar({**base, 'seq_fonte_extracao': str(fonte.seq_fonte_extracao)})
    assert normal['seq_fonte_extracao'] == fonte.seq_fonte_extracao
    html = client.get('/alertas/novo').text
    assert 'data-testid="regra-carga"' in html and 'S43 form' in html
    _saldo(ilha, date(2026, 12, 15))
    r = client.post('/alertas/testar', data={**base, 'seq_fonte_extracao': str(fonte.seq_fonte_extracao)})
    assert r.status_code == 200 and r.json()['hoje']['resultado'] == 'DENTRO_DO_LIMITE'
    assert 'carga S43 form' in r.json()['texto']


def test_kpi_mostra_o_pior_da_fonte(ilha):
    from fluxocaixa.services.relatorio.kpis_service import _defasagem_destino

    _fonte(ilha, "S43 kpi")
    _saldo(ilha, date(2026, 12, 11))
    agora = datetime(2026, 12, 16, 12)
    r = _defasagem_destino('SALDO_FUNDO', {'SALDO_FUNDO'}, {'SALDO_FUNDO': agora - timedelta(hours=3)}, agora, None)
    assert r['horas'] == 3 and r['estado'] in ('AMARELO', 'VERMELHO')
    assert r['data_esperada'] == '2026-12-15'


def test_ultima_execucao_e_a_mais_recente(ilha):
    from fluxocaixa.services.saude_cargas_service import avaliar

    fonte = _fonte(ilha)
    _execucao(fonte, datetime(2026, 12, 16, 9, 0), status='ERRO')
    _execucao(fonte, datetime(2026, 12, 15, 9, 0), status='SUCESSO')
    r = avaliar(fonte)
    assert (r['ultima_execucao'], r['status_ultima_execucao']) == ('2026-12-16 09:00:00', 'ERRO')


def test_sem_indicador_ativo_nao_cria_regra_padrao(ilha):
    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.models.motor_alerta import AlertaCriterio
    from fluxocaixa.services.alertas.cargas import garantir_regras_padrao

    fonte = _fonte(ilha, "S43 sem indicador")
    indicador = AlertaMetrica.query.filter_by(cod_indicador='DEFASAGEM').one()
    indicador.ind_status = 'I'
    _db().session.commit()
    try:
        assert garantir_regras_padrao() == 0
        assert AlertaCriterio.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).count() == 0
    finally:
        indicador = AlertaMetrica.query.filter_by(cod_indicador='DEFASAGEM').one()
        indicador.ind_status = 'A'
        _db().session.commit()



def test_duas_fontes_no_mesmo_sistema_nao_se_escondem(ilha):
    from fluxocaixa.services.saude_cargas_service import avaliar

    viva = _fonte(ilha, "S43 viva")
    morta = _fonte(ilha, "S43 morta")
    _saldo(ilha, date(2026, 12, 15))
    _execucao(viva, datetime(2026, 12, 16, 8), fim=date(2026, 12, 15), inseridas=1)
    _execucao(morta, datetime(2026, 11, 2, 8), fim=date(2026, 11, 2), inseridas=1)
    _execucao(morta, datetime(2026, 12, 16, 8), status='ERRO', fim=date(2026, 12, 15))
    assert (avaliar(viva)['estado'], avaliar(viva)['ultima_data']) == ('OK', '2026-12-15')
    assert (avaliar(morta)['estado'], avaliar(morta)['ultima_data']) == ('VERMELHO', '2026-11-02')
    _execucao(viva, datetime(2026, 12, 16, 9), fim=date(2026, 12, 16), inseridas=1)
    assert avaliar(viva)['ultima_data'] == '2026-12-15'          # limitado pelo saldo de fato


def test_lancamento_pela_data_de_registro_e_sem_futuro(ilha):
    from fluxocaixa.models import EtlStaging
    from fluxocaixa.services.saude_cargas_service import ultima_data

    lanc = _fonte(ilha, "S43 lanc", 'LANCAMENTO')
    e = _execucao(lanc, datetime(2026, 12, 16, 8))
    for referencia, registro in ((date(2026, 12, 31), None),            # movimento futuro: fora
                                 (None, date(2026, 12, 14)),            # só registro: vale
                                 (date(2026, 11, 2), date(2026, 12, 15))):   # retroativo: vale o registro
        _db().session.add(EtlStaging(seq_fonte_extracao=lanc.seq_fonte_extracao, dat_registro=registro,
                                     seq_execucao_extracao=e.seq_execucao_extracao, dat_referencia=referencia))
    _db().session.commit()
    assert ultima_data(lanc) == date(2026, 12, 15)


def test_posicao_contabil_pela_data_da_posicao(ilha):
    from fluxocaixa.models import PosicaoContabilConta
    from fluxocaixa.services.saude_cargas_service import avaliar

    pos = _fonte(ilha, "S43 posição", 'POSICAO_CONTABIL')
    _execucao(pos, datetime(2026, 12, 16, 8), fim=date(2026, 12, 16), inseridas=5)
    colunas = {c.name for c in PosicaoContabilConta.__table__.columns}
    dados = {'dat_posicao': date(2026, 12, 1), 'seq_fonte_extracao': pos.seq_fonte_extracao, 'ind_status': 'A'}
    for coluna in PosicaoContabilConta.__table__.columns:
        if not coluna.nullable and not coluna.primary_key and coluna.name not in dados and coluna.default is None:
            dados[coluna.name] = '0' if str(coluna.type).startswith(('VARCHAR', 'String')) else 0
    try:
        _db().session.add(PosicaoContabilConta(**{k: v for k, v in dados.items() if k in colunas}))
        _db().session.commit()
        r = avaliar(pos)
        assert (r['ultima_data'], r['estado']) == ('2026-12-01', 'VERMELHO')   # a janela de hoje não engana
    finally:
        _db().session.rollback()
        PosicaoContabilConta.query.filter_by(seq_fonte_extracao=pos.seq_fonte_extracao).delete()
        _db().session.commit()


def test_fonte_criada_ganha_a_regra_padrao(ilha):
    from fluxocaixa.models.motor_alerta import AlertaCriterio
    from fluxocaixa.services.extracao_service import criar_fonte
    from tests.features.conftest_extracao import garantir_conector_fake

    garantir_conector_fake()
    fonte = criar_fonte(nom_fonte="S43 nova pela tela", cod_tipo_conector="FAKE", cod_destino="SALDO_FUNDO",
                        sigla_sistema="SAUDE43", json_config={"caminho": "/s43"})
    assert [r.nom_regra for r in AlertaCriterio.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao)] == \
        ["Dias desde a última carga — S43 nova pela tela"]


def test_nome_longo_ganha_o_seq(ilha):
    from fluxocaixa.models.motor_alerta import AlertaCriterio
    from fluxocaixa.services.alertas.cargas import garantir_regras_padrao

    a = _fonte(ilha, "S43 " + "x" * 100)
    garantir_regras_padrao()
    [regra] = AlertaCriterio.query.filter_by(seq_fonte_extracao=a.seq_fonte_extracao).all()
    assert len(regra.nom_regra) == 100 and regra.nom_regra.endswith(f" #{a.seq_fonte_extracao}")
