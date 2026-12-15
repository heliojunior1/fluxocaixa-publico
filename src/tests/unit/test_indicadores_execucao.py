"""Unitários — indicadores de execução orçamentária do motor de alertas
(alertas R10, CH-41a2): realizado ÷ previsto, variação anual, estimativa de
fechamento e desvio da média histórica, pela raiz da rubrica.

Ilha: plano 2215, ramos 1.946 (receita) e 2.946 (despesa), cenário "AL41E".
"""
from datetime import date, datetime
from decimal import Decimal

import pytest

ANO = 2215


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import Movimento, ProjecaoValor, ProjecaoVersao, Qualificador, SimuladorCenario

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("AL41E%")).all():
        for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).all():
            ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
            sessao.delete(v)
        sessao.flush()
        sessao.delete(c)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(synchronize_session=False)
        sessao.flush()
        for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
            sessao.delete(q)
            sessao.flush()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def ilha(app, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services import qualificador_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    sessao = _db().session

    def q(numero, pai=None, status='A'):
        item = Qualificador(num_qualificador=numero, dsc_qualificador=f"AL41E {numero}", num_ano_exercicio=ANO,
                            ind_status=status, cod_qualificador_pai=pai.seq_qualificador if pai else None)
        sessao.add(item)
        sessao.flush()
        return item

    rec = q("1.946")
    rec1, rec2 = q("1.946.1", rec), q("1.946.2", rec)
    rec_inativa = q("1.946.3", rec, status='I')
    desp = q("2.946")
    desp1 = q("2.946.1", desp)
    outra = q("3.946")
    sessao.commit()
    yield {'rec': rec, 'rec1': rec1, 'rec2': rec2, 'rec_inativa': rec_inativa, 'desp': desp, 'desp1': desp1,
           'outra': outra}
    _limpar()


def _lancar(qualificador, ano, mes, valor, tipo=None, dia=5):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO, TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    if tipo is None:
        tipo = TIPO_CREDITO if qualificador.num_qualificador.startswith('1') else TIPO_DEBITO
    _db().session.add(Movimento(dat_lancamento=date(ano, mes, dia), seq_qualificador=qualificador.seq_qualificador,
                                 val_lancamento=Decimal(valor), cod_tipo_lancamento=tipo,
                                 cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                                 cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


def _cenario(nome="AL41E cenário", ano=ANO):
    from fluxocaixa.models import ProjecaoVersao, SimuladorCenario

    cenario = SimuladorCenario(nom_cenario=nome, dsc_cenario="R10", ano_base=ano, num_periodos=12,
                               cod_periodicidade='MENSAL', ind_status='A')
    _db().session.add(cenario)
    _db().session.commit()
    # SQLite reaproveita seq apagado: versões órfãs de outros testes saem
    ProjecaoVersao.query.filter_by(seq_simulador_cenario=cenario.seq_simulador_cenario).delete()
    _db().session.commit()
    return cenario


def _versao(cenario, valores, nome="v1", publicada=datetime(2215, 1, 2), ano=ANO, periodicidade='MENSAL',
            publicado='S'):
    """`valores`: {(qualificador, tipo): valor por período 1..12 ou dict período→valor}."""
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao

    versao = ProjecaoVersao(seq_simulador_cenario=cenario.seq_simulador_cenario, nom_versao=nome,
                            dat_versao=publicada, ind_publicado=publicado, num_ano_base=ano,
                            cod_periodicidade=periodicidade, dat_publicacao=publicada)
    _db().session.add(versao)
    _db().session.commit()
    for (qualificador, tipo), valor in valores.items():
        por_periodo = valor if isinstance(valor, dict) else {p: valor for p in range(1, 13)}
        for periodo, v in por_periodo.items():
            _db().session.add(ProjecaoValor(seq_projecao_versao=versao.seq_projecao_versao,
                                            seq_qualificador=qualificador.seq_qualificador if qualificador else None,
                                            cod_tipo=tipo, ano=ano, num_periodo=periodo, val_projetado=Decimal(v)))
    _db().session.commit()
    return versao


def _alvo(rubrica, cenario=None, versao='U'):
    from fluxocaixa.services.alertas.indicadores import Alvo

    return Alvo(cod_rubrica_raiz=rubrica.cod_rubrica_raiz,
                seq_simulador_cenario=cenario.seq_simulador_cenario if cenario else None,
                cod_versao_cenario=versao)


def _calcular(codigo, alvo, data):
    from fluxocaixa.services.alertas.execucao import CALCULOS

    return CALCULOS[codigo](alvo, data)


# ------------------------------------------------------------------ contas puras

def test_contas_e_textos():
    from fluxocaixa.services.alertas import execucao as e

    assert e.percentual(Decimal('80'), Decimal('100')) == Decimal('80.00')
    assert e.percentual(Decimal('1'), Decimal('3')) == Decimal('33.33')
    assert e.percentual(Decimal('2'), Decimal('3')) == Decimal('66.67')
    assert e.percentual(Decimal('0.005'), Decimal('100')) == Decimal('0.01')        # HALF_UP
    assert e.variacao(Decimal('80'), Decimal('100')) == Decimal('-20.00')
    assert e.variacao(Decimal('100.005'), Decimal('100')) == Decimal('0.01')        # HALF_UP
    assert e.variacao(Decimal('150'), Decimal('100')) == Decimal('50.00')
    assert e.periodo(1, 9, 2026) == "janeiro a setembro de 2026"
    assert e.periodo(12, 12, 2026) == "dezembro de 2026"
    assert e.fim_do_mes(2024, 2) == date(2024, 2, 29)
    assert e.ultimo_mes_encerrado(date(2026, 1, 31)) == 0
    assert e.ultimo_mes_encerrado(date(2026, 12, 1)) == 11
    assert [e.natureza_do_codigo(c) for c in ("1.2", " 2.1", "3.1", None, "")] == ['C', 'D', None, None, None]


# ------------------------------------------------------------------ rubrica

def test_rubrica_pela_raiz_com_as_folhas_ativas(ilha):
    from fluxocaixa.services.alertas.execucao import resolver

    r = resolver(ilha['rec'].cod_rubrica_raiz, ANO)
    assert (r.raiz, r.codigo, r.natureza) == (ilha['rec'].cod_rubrica_raiz, "1.946", 'C')
    assert r.raizes == {ilha['rec1'].cod_rubrica_raiz, ilha['rec2'].cod_rubrica_raiz}   # inativa fica fora
    folha = resolver(ilha['desp1'].cod_rubrica_raiz, ANO)
    assert folha.raizes == {ilha['desp1'].cod_rubrica_raiz} and folha.natureza == 'D'   # folha: ela mesma
    assert resolver(ilha['outra'].cod_rubrica_raiz, ANO).natureza is None
    assert resolver(ilha['rec_inativa'].cod_rubrica_raiz, ANO) is None                 # inativa: fora do plano
    assert resolver(99999999, ANO) is None and resolver(None, ANO) is None


def test_rubrica_com_dois_nos_da_mesma_raiz_vale_o_mais_alto(ilha):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.alertas.execucao import resolver

    # renumeração deixou a raiz do "1.946.1" também num nó mais baixo
    baixo = Qualificador(num_qualificador="1.946.2.1", dsc_qualificador="AL41E baixo", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=ilha['rec2'].seq_qualificador,
                         cod_rubrica_raiz=ilha['rec'].cod_rubrica_raiz)
    _db().session.add(baixo)
    _db().session.commit()
    r = resolver(ilha['rec'].cod_rubrica_raiz, ANO)
    assert r.codigo == "1.946"
    assert r.raizes == {ilha['rec1'].cod_rubrica_raiz, ilha['rec'].cod_rubrica_raiz}


def test_no_mais_alto_vence_mesmo_com_codigo_maior(ilha):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.alertas.execucao import resolver

    alto = Qualificador(num_qualificador="1.950", dsc_qualificador="AL41E alto", num_ano_exercicio=ANO,
                        ind_status='A')
    _db().session.add(alto)
    _db().session.flush()
    _db().session.add(Qualificador(num_qualificador="1.946.9", dsc_qualificador="AL41E renumerado",
                                   num_ano_exercicio=ANO, ind_status='A',
                                   cod_qualificador_pai=ilha['rec'].seq_qualificador,
                                   cod_rubrica_raiz=alto.cod_rubrica_raiz))
    _db().session.commit()
    assert resolver(alto.cod_rubrica_raiz, ANO).codigo == "1.950"   # nível antes do código


def test_sem_plano_nao_ha_rubrica(ilha, monkeypatch):
    from fluxocaixa.services import qualificador_service
    from fluxocaixa.services.alertas.execucao import resolver

    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: None)
    assert resolver(ilha['rec'].cod_rubrica_raiz, ANO) is None


def test_realizado_em_valor_absoluto_e_estorno_reduz(ilha):
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.alertas.execucao import realizado_mensal, resolver

    _lancar(ilha['desp1'], ANO, 2, "100.00")
    _lancar(ilha['desp1'], ANO, 2, "30.00", tipo=TIPO_CREDITO)    # estorno
    _lancar(ilha['desp1'], ANO - 1, 1, "3.00", dia=1)              # 1º de janeiro entra
    _lancar(ilha['desp1'], ANO - 1, 2, "7.10")
    _lancar(ilha['desp1'], ANO - 2, 2, "9.00")                    # fora da faixa pedida
    from fluxocaixa.models import Movimento

    _lancar(ilha['desp1'], ANO, 4, "55")
    Movimento.query.filter(Movimento.seq_qualificador == ilha['desp1'].seq_qualificador,
                            Movimento.val_lancamento == Decimal('55')).update({'ind_status': 'I'})
    _db().session.commit()                                         # inativo não entra
    r = realizado_mensal(resolver(ilha['desp'].cod_rubrica_raiz, ANO), ANO - 1, ANO)
    assert r == {(ANO, 2): Decimal('70.00'), (ANO - 1, 2): Decimal('7.10'), (ANO - 1, 1): Decimal('3.00')}


def test_linha_legada_sem_raiz_conta_pelo_proprio_seq(ilha):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.alertas.execucao import Rubrica, realizado_mensal

    _lancar(ilha['desp1'], ANO, 2, "12")
    Qualificador.query.filter_by(seq_qualificador=ilha['desp1'].seq_qualificador).update({'cod_rubrica_raiz': None})
    _db().session.commit()
    rubrica = Rubrica(ilha['desp1'].seq_qualificador, "2.946.1", 'D', {ilha['desp1'].seq_qualificador})
    assert realizado_mensal(rubrica, ANO, ANO) == {(ANO, 2): Decimal('12.00')}


# ------------------------------------------------------------------ realizado ÷ previsto

def test_realizado_sobre_previsto_so_meses_encerrados(ilha):
    from fluxocaixa.services.alertas.indicadores import Apuracao

    cenario = _cenario()
    _versao(cenario, {(ilha['rec1'], 'C'): "60", (ilha['rec2'], 'C'): "40", (ilha['desp1'], 'D'): "999",
                      (ilha['rec_inativa'], 'C'): "555"})
    for mes in (1, 2):
        _lancar(ilha['rec1'], ANO, mes, "50")
        _lancar(ilha['rec2'], ANO, mes, "30")
    _lancar(ilha['rec1'], ANO, 3, "1000")                         # mês em curso não entra
    r = _calcular('REC_PREV_REAL', _alvo(ilha['rec'], cenario), date(ANO, 3, 15))
    assert isinstance(r, Apuracao)
    assert r.valor == Decimal('80.00') and r.data_referencia == date(ANO, 2, 28)
    assert r.numeros == [('Previsto', 'R$ 200,00'), ('Arrecadado', 'R$ 160,00'),
                         ('Período', f'janeiro a fevereiro de {ANO}'),
                         ('Versão do cenário', 'v1, publicada em 02/01/2215')]


def test_despesa_realizada_sobre_prevista_em_magnitude(ilha):
    cenario = _cenario()
    _versao(cenario, {(ilha['desp1'], 'D'): "-200", (ilha['rec1'], 'C'): "1"})
    _lancar(ilha['desp1'], ANO, 1, "150")
    r = _calcular('DESP_PREV_REAL', _alvo(ilha['desp'], cenario), date(ANO, 2, 1))
    assert r.valor == Decimal('75.00')
    assert r.numeros[:2] == [('Previsto', 'R$ 200,00'), ('Pago', 'R$ 150,00')]


@pytest.mark.parametrize("caso, motivo", [
    ('janeiro', "ainda não há mês encerrado no exercício"),
    ('sem_cenario', "o cenário não tem versão publicada"),
    ('sem_publicada', "o cenário não tem versão publicada"),
    ('outro_ano', f"o cenário projeta {ANO + 1}, não o exercício de {ANO}"),
    ('sem_previsto', "sem valor previsto no período"),
    ('fora_do_plano', "a rubrica não existe no plano de qualificadores do exercício"),
    ('sem_natureza', "a rubrica não existe no plano de qualificadores do exercício"),
])
def test_realizado_sobre_previsto_sem_dado(ilha, caso, motivo):
    from fluxocaixa.services.alertas.indicadores import SemDado

    cenario = _cenario()
    rubrica, data, alvo_cenario = ilha['rec'], date(ANO, 3, 15), cenario
    if caso == 'janeiro':
        data = date(ANO, 1, 31)
    elif caso == 'sem_cenario':
        alvo_cenario = None
    elif caso == 'sem_publicada':
        _versao(cenario, {(ilha['rec1'], 'C'): "10"}, publicado='N')
    elif caso == 'outro_ano':
        _versao(cenario, {(ilha['rec1'], 'C'): "10"}, ano=ANO + 1)
    elif caso == 'sem_previsto':
        _versao(cenario, {(ilha['rec1'], 'C'): {3: "10"}, (ilha['desp1'], 'D'): "10"})
    elif caso == 'fora_do_plano':
        rubrica = ilha['rec_inativa']
    elif caso == 'sem_natureza':
        rubrica = ilha['outra']
    if caso not in ('sem_publicada', 'outro_ano', 'sem_previsto'):
        _versao(cenario, {(ilha['rec1'], 'C'): "10"})
    r = _calcular('REC_PREV_REAL', _alvo(rubrica, alvo_cenario), data)
    assert isinstance(r, SemDado) and r.motivo == motivo


def test_primeira_ou_ultima_versao_publicada(ilha):
    cenario = _cenario()
    _versao(cenario, {(ilha['rec1'], 'C'): "100"}, nome="inicial", publicada=datetime(2215, 1, 2))
    _versao(cenario, {(ilha['rec1'], 'C'): "50"}, nome="revista", publicada=datetime(2215, 2, 10))
    _versao(cenario, {(ilha['rec1'], 'C'): "1"}, nome="rascunho", publicada=datetime(2215, 3, 1), publicado='N')
    _lancar(ilha['rec1'], ANO, 1, "50")
    ultima = _calcular('REC_PREV_REAL', _alvo(ilha['rec'], cenario, 'U'), date(ANO, 2, 1))
    primeira = _calcular('REC_PREV_REAL', _alvo(ilha['rec'], cenario, 'P'), date(ANO, 2, 1))
    assert (ultima.valor, primeira.valor) == (Decimal('100.00'), Decimal('50.00'))
    assert ultima.numeros[-1] == ('Versão do cenário', 'revista, publicada em 10/02/2215')


def test_previsto_por_periodicidade_e_anual_fora(ilha):
    from fluxocaixa.services.alertas.execucao import previsto_mensal, versao

    cenario = _cenario()
    _versao(cenario, {(ilha['rec1'], 'C'): {1: "10", 2: "20", 3: "5"}}, periodicidade='QUINZENAL')
    v = versao(cenario.seq_simulador_cenario, 'U')
    assert previsto_mensal(v, 'C', {ilha['rec1'].cod_rubrica_raiz}) == {1: Decimal('30'), 2: Decimal('5')}
    outro = _cenario("AL41E anual")
    _versao(outro, {(ilha['rec1'], 'C'): {1: "1200"}}, periodicidade='ANUAL')
    assert previsto_mensal(versao(outro.seq_simulador_cenario, 'U'), 'C', {ilha['rec1'].cod_rubrica_raiz}) == {}
    assert versao(None, 'U') is None


# ------------------------------------------------------------------ estimativa

def test_estimativa_de_fechamento(ilha):
    cenario = _cenario()
    _versao(cenario, {(ilha['rec1'], 'C'): "100"})
    _lancar(ilha['rec1'], ANO, 1, "70")
    _lancar(ilha['rec1'], ANO, 2, "90")
    _lancar(ilha['rec1'], ANO, 3, "5000")                         # mês em curso: vale o previsto
    r = _calcular('EST_REC_ANO', _alvo(ilha['rec'], cenario), date(ANO, 3, 15))
    assert r.valor == Decimal('1160') and r.data_referencia == date(ANO, 2, 28)
    assert r.numeros == [('Arrecadado nos meses encerrados', 'R$ 160,00'),
                         ('Previsto para os meses que faltam', 'R$ 1.000,00'),
                         ('Meses previstos', f'março a dezembro de {ANO}'),
                         ('Versão do cenário', 'v1, publicada em 02/01/2215')]
    janeiro = _calcular('EST_REC_ANO', _alvo(ilha['rec'], cenario), date(ANO, 1, 20))
    assert janeiro.valor == Decimal('1200') and janeiro.data_referencia == date(ANO, 1, 1)
    assert janeiro.numeros[2] == ('Meses previstos', f'janeiro a dezembro de {ANO}')


def test_estimativa_da_despesa_e_sem_versao(ilha):
    from fluxocaixa.services.alertas.indicadores import SemDado

    cenario = _cenario()
    r = _calcular('EST_DESP_ANO', _alvo(ilha['desp'], cenario), date(ANO, 12, 10))
    assert isinstance(r, SemDado) and r.motivo == "o cenário não tem versão publicada"
    _versao(cenario, {(ilha['desp1'], 'D'): "10"})
    _lancar(ilha['desp1'], ANO, 11, "3")
    r = _calcular('EST_DESP_ANO', _alvo(ilha['desp'], cenario), date(ANO, 12, 10))
    assert r.valor == Decimal('13') and r.numeros[0] == ('Pago nos meses encerrados', 'R$ 3,00')
    assert r.numeros[2] == ('Meses previstos', f'dezembro de {ANO}')


# ------------------------------------------------------------------ variação anual

def test_variacao_sobre_o_ano_anterior(ilha):
    for mes, atual, anterior in ((1, "40", "50"), (2, "40", "50")):
        _lancar(ilha['rec1'], ANO, mes, atual)
        _lancar(ilha['rec2'], ANO - 1, mes, anterior)
    _lancar(ilha['rec1'], ANO - 1, 3, "1000")                     # fora do período comparado
    r = _calcular('REC_VAR_ANO', _alvo(ilha['rec']), date(ANO, 3, 1))
    assert r.valor == Decimal('-20.00') and r.data_referencia == date(ANO, 2, 28)
    assert r.numeros == [(f'Arrecadado em {ANO}', 'R$ 80,00'), (f'Arrecadado em {ANO - 1}', 'R$ 100,00'),
                         ('Período', f'janeiro a fevereiro de {ANO}')]


def test_variacao_sem_dado(ilha):
    from fluxocaixa.services.alertas.indicadores import SemDado

    _lancar(ilha['desp1'], ANO, 1, "40")
    sem_base = _calcular('DESP_VAR_ANO', _alvo(ilha['desp']), date(ANO, 2, 1))
    assert isinstance(sem_base, SemDado) and sem_base.motivo == "sem valor no período de comparação"
    janeiro = _calcular('DESP_VAR_ANO', _alvo(ilha['desp']), date(ANO, 1, 31))
    assert janeiro.motivo == "ainda não há mês encerrado no exercício"
    fora = _calcular('DESP_VAR_ANO', _alvo(ilha['outra']), date(ANO, 2, 1))
    assert fora.motivo == "a rubrica não existe no plano de qualificadores do exercício"
    _lancar(ilha['desp1'], ANO - 1, 1, "50")
    r = _calcular('DESP_VAR_ANO', _alvo(ilha['desp']), date(ANO, 2, 1))
    assert r.valor == Decimal('-20.00') and r.numeros[0] == (f'Pago em {ANO}', 'R$ 40,00')


# ------------------------------------------------------------------ desvio da média

def test_desvio_da_media_historica(ilha):
    for ano, valor in ((ANO - 6, "999"), (ANO - 5, "100"), (ANO - 3, "200"), (ANO - 1, "300")):
        _lancar(ilha['desp1'], ano, 2, valor)                     # ANO−6 fica fora dos 5 anos
    _lancar(ilha['desp1'], ANO - 2, 3, "777")                     # outro mês não entra
    _lancar(ilha['desp1'], ANO - 4, 2, "50")                      # mês que zera (estorno) não conta
    _lancar(ilha['desp1'], ANO - 4, 2, "50", tipo='C')
    _lancar(ilha['desp1'], ANO, 2, "300")
    r = _calcular('DESP_MEDIA', _alvo(ilha['desp']), date(ANO, 3, 10))
    assert r.valor == Decimal('50.00') and r.data_referencia == date(ANO, 2, 28)
    assert r.numeros == [(f'Pago em fevereiro de {ANO}', 'R$ 300,00'),
                         ('Média do mesmo mês nos exercícios anteriores', 'R$ 200,00'),
                         ('Exercícios na média', '3')]


def test_desvio_da_media_em_janeiro_olha_dezembro_e_sem_historico(ilha):
    from fluxocaixa.services.alertas.indicadores import SemDado

    r = _calcular('DESP_MEDIA', _alvo(ilha['desp']), date(ANO + 1, 1, 10))
    assert isinstance(r, SemDado) and r.motivo == "sem valor no período de comparação"
    _lancar(ilha['desp1'], ANO - 1, 12, "30")
    _lancar(ilha['desp1'], ANO - 2, 12, "31")
    r = _calcular('DESP_MEDIA', _alvo(ilha['desp']), date(ANO + 1, 1, 10))   # dezembro de ANO, plano de ANO
    assert r.valor == Decimal('-100.00') and r.data_referencia == date(ANO, 12, 31)
    assert r.numeros[1] == ('Média do mesmo mês nos exercícios anteriores', 'R$ 30,50')
    fora = _calcular('DESP_MEDIA', _alvo(ilha['rec_inativa']), date(ANO, 3, 10))
    assert fora.motivo == "a rubrica não existe no plano de qualificadores do exercício"


# ------------------------------------------------------------------ catálogo e regra

def test_catalogo_e_motor_apuram_os_indicadores_de_execucao(ilha):
    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.services.alertas import catalogo, indicador_service
    from fluxocaixa.services.alertas.indicadores import CALCULOS, apurar

    indicador_service.garantir_catalogo()
    codigos = set(catalogo.NATUREZA_DO_ALVO)
    assert codigos == {'REC_PREV_REAL', 'EST_REC_ANO', 'REC_VAR_ANO', 'DESP_VAR_ANO', 'DESP_PREV_REAL',
                       'EST_DESP_ANO', 'DESP_MEDIA'}
    assert codigos <= set(CALCULOS)
    assert all(catalogo.alvo_do_indicador(c) == 'RUBRICA' for c in codigos)
    indicador = AlertaMetrica.query.filter_by(cod_indicador='REC_VAR_ANO').one()
    assert (indicador.cod_categoria, indicador.cod_unidade, indicador.cod_origem_valor) == ('RECEITA', 'PERCENTUAL', 'C')
    _lancar(ilha['rec1'], ANO - 1, 1, "10")
    _lancar(ilha['rec1'], ANO, 1, "15")
    assert apurar(indicador, _alvo(ilha['rec']), date(ANO, 2, 1)).valor == Decimal('50.00')


def test_regra_exige_rubrica_da_natureza_do_indicador_e_cenario(ilha, monkeypatch):
    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.services.alertas import indicador_service, regras
    from fluxocaixa.services.validacao import RegraNegocioError

    indicador_service.garantir_catalogo()

    def dados(codigo, rubrica, **kw):
        seq = AlertaMetrica.query.filter_by(cod_indicador=codigo).one().seq_indicador_alerta
        return {'nom_regra': 'AL41E regra', 'seq_indicador_alerta': seq, 'cod_rubrica_raiz': rubrica.cod_rubrica_raiz,
                'cod_operador': 'MENOR', 'cod_forma_comparacao': 'V', 'val_referencia': '90',
                'cod_periodicidade': 'M', 'num_dia_periodicidade': '5', 'num_severidade': '2', **kw}

    with pytest.raises(RegraNegocioError, match="^Rubrica não encontrada no plano de qualificadores do exercício.$"):
        regras.validar(dados('REC_VAR_ANO', ilha['desp']))
    with pytest.raises(RegraNegocioError, match="^Rubrica não encontrada no plano de qualificadores do exercício.$"):
        regras.validar(dados('DESP_MEDIA', ilha['rec1']))
    regras.validar(dados('DESP_MEDIA', ilha['desp']))
    with pytest.raises(RegraNegocioError, match="cenário"):
        regras.validar(dados('REC_PREV_REAL', ilha['rec']))
    cenario = _cenario()
    _versao(cenario, {(ilha['rec1'], 'C'): "100"})
    normal = regras.validar(dados('REC_PREV_REAL', ilha['rec'], seq_simulador_cenario=str(cenario.seq_simulador_cenario),
                                  cod_versao_cenario='P'))
    assert (normal['seq_simulador_cenario'], normal['cod_versao_cenario']) == (cenario.seq_simulador_cenario, 'P')


def test_avaliar_e_testar_passam_o_cenario_ao_indicador(ilha, relogio_fixo):
    from datetime import timezone

    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.services.alertas import indicador_service, regras

    indicador_service.garantir_catalogo()
    relogio_fixo(datetime(ANO, 3, 15, 12, tzinfo=timezone.utc))
    cenario = _cenario()
    _versao(cenario, {(ilha['rec1'], 'C'): "100"})
    _lancar(ilha['rec1'], ANO, 1, "80")
    _lancar(ilha['rec1'], ANO, 2, "80")
    seq = AlertaMetrica.query.filter_by(cod_indicador='REC_PREV_REAL').one().seq_indicador_alerta
    resultado = regras.testar({'nom_regra': 'AL41E testar', 'seq_indicador_alerta': seq,
                               'cod_rubrica_raiz': ilha['rec'].cod_rubrica_raiz, 'cod_operador': 'MENOR',
                               'cod_forma_comparacao': 'V', 'val_referencia': '90', 'cod_periodicidade': 'M',
                               'num_dia_periodicidade': '1', 'num_severidade': '2',
                               'seq_simulador_cenario': str(cenario.seq_simulador_cenario)})
    assert (resultado['hoje']['resultado'], resultado['hoje']['apurado']) == ('VIOLADA', '80,00%')
    assert len(resultado['periodos']) == 6
    # regra gravada: `avaliar` lê o cenário e a versão da própria regra
    _versao(cenario, {(ilha['rec1'], 'C'): "200"}, nome="v2", publicada=datetime(2215, 2, 1))
    regra = regras.criar({'nom_regra': 'AL41E avaliar', 'seq_indicador_alerta': seq,
                          'cod_rubrica_raiz': ilha['rec'].cod_rubrica_raiz, 'cod_operador': 'MENOR',
                          'cod_forma_comparacao': 'V', 'val_referencia': '90', 'cod_periodicidade': 'M',
                          'num_dia_periodicidade': '1', 'num_severidade': '2', 'cod_versao_cenario': 'P',
                          'seq_simulador_cenario': str(cenario.seq_simulador_cenario)})
    try:
        assert regras.avaliar(regra, date(ANO, 3, 15))['apurado'] == Decimal('80.00')    # primeira: 100/mês
        regra.cod_versao_cenario = 'U'
        assert regras.avaliar(regra, date(ANO, 3, 15))['apurado'] == Decimal('40.00')    # última: 200/mês
    finally:
        _db().session.rollback()
        _db().session.delete(_db().session.get(type(regra), regra.seq_regra_alerta))
        _db().session.commit()


def test_variacao_comparada_ao_ipca(ilha, relogio_fixo):
    from datetime import timezone

    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.services.alertas import indicador_service, regras

    indicador_service.garantir_catalogo()
    relogio_fixo(datetime(ANO, 3, 15, 12, tzinfo=timezone.utc))
    ipca = AlertaMetrica.query.filter_by(cod_indicador='IPCA_12M').one()
    indicador_service.informar_valor(ipca.seq_indicador_alerta, date(ANO, 1, 31), '4,5')
    _lancar(ilha['rec1'], ANO - 1, 1, "100")
    _lancar(ilha['rec1'], ANO, 1, "103")
    seq = AlertaMetrica.query.filter_by(cod_indicador='REC_VAR_ANO').one().seq_indicador_alerta
    try:
        r = regras.testar({'nom_regra': 'AL41E ipca', 'seq_indicador_alerta': seq,
                           'cod_rubrica_raiz': ilha['rec'].cod_rubrica_raiz, 'cod_operador': 'MENOR',
                           'cod_forma_comparacao': 'I', 'cod_periodicidade': 'M', 'num_dia_periodicidade': '1',
                           'num_severidade': '2'})
        assert (r['hoje']['resultado'], r['hoje']['apurado'], r['hoje']['referencia']) == \
            ('VIOLADA', '3,00%', '4,50%')     # cresceu menos que o IPCA
    finally:
        from fluxocaixa.models import MetricaApurada

        MetricaApurada.query.filter_by(seq_indicador_alerta=ipca.seq_indicador_alerta,
                                       dat_referencia=date(ANO, 1, 31)).delete()
        _db().session.commit()


def test_publicada_sem_data_de_publicacao_nao_e_lida(ilha):
    from fluxocaixa.services.alertas.execucao import versao

    cenario = _cenario()
    sem_data = _versao(cenario, {(ilha['rec1'], 'C'): "1"}, nome="sem data")
    sem_data.dat_publicacao = None
    _db().session.commit()
    assert versao(cenario.seq_simulador_cenario, 'P') is None
    _versao(cenario, {(ilha['rec1'], 'C'): "1"}, nome="com data", publicada=datetime(2215, 3, 1))
    assert versao(cenario.seq_simulador_cenario, 'P').nome == "com data"


def test_liquido_invertido_vira_magnitude(ilha):
    """Divergência declarada (design D2): o realizado é a soma COM SINAL da
    identidade; o mês com líquido invertido aparece em magnitude, como o abs
    por mês da referência."""
    from fluxocaixa.models.lancamento import TIPO_DEBITO
    from fluxocaixa.services.alertas.execucao import realizado_mensal, resolver

    _lancar(ilha['rec1'], ANO, 1, "100")
    _lancar(ilha['rec1'], ANO, 1, "530", tipo=TIPO_DEBITO)
    assert realizado_mensal(resolver(ilha['rec'].cod_rubrica_raiz, ANO), ANO, ANO) == {(ANO, 1): Decimal('430.00')}


def test_realizado_em_uma_consulta_para_muitas_folhas(ilha):
    """Guarda do N+1 (revisão M1): o realizado de um nó com muitas folhas é
    uma consulta só, não duas por folha."""
    from sqlalchemy import event

    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.alertas.execucao import realizado_mensal, resolver

    for i in range(30):
        _db().session.add(Qualificador(num_qualificador=f"1.946.1.{i}", dsc_qualificador="AL41E folha",
                                       num_ano_exercicio=ANO, ind_status='A',
                                       cod_qualificador_pai=ilha['rec1'].seq_qualificador))
    _db().session.commit()
    rubrica = resolver(ilha['rec'].cod_rubrica_raiz, ANO)
    assert len(rubrica.raizes) == 31
    consultas = []
    motor = _db().session.get_bind()
    ouvir = lambda *a, **k: consultas.append(1)   # noqa: E731
    event.listen(motor, 'before_cursor_execute', ouvir)
    try:
        realizado_mensal(rubrica, ANO - 1, ANO)
    finally:
        event.remove(motor, 'before_cursor_execute', ouvir)
    assert len(consultas) == 1


def test_formulario_oferece_rubricas_por_natureza_e_testar_pela_rota(ilha, client):
    from fluxocaixa.models import AlertaMetrica, Qualificador
    from fluxocaixa.services.alertas import indicador_service

    indicador_service.garantir_catalogo()
    # dois nós da mesma raiz: o formulário mostra o mais alto, como o cálculo
    _db().session.add(Qualificador(num_qualificador="1.946.2.9", dsc_qualificador="AL41E baixo", num_ano_exercicio=ANO,
                                   ind_status='A', cod_qualificador_pai=ilha['rec2'].seq_qualificador,
                                   cod_rubrica_raiz=ilha['rec'].cod_rubrica_raiz))
    _db().session.commit()
    html = client.get('/alertas/novo').text
    assert f'value="{ilha["rec"].cod_rubrica_raiz}" data-natureza="1"' in html
    assert f'value="{ilha["desp"].cod_rubrica_raiz}" data-natureza="2"' in html
    assert 'AL41E 3.946' not in html and 'AL41E baixo' not in html
    assert html.count(f'value="{ilha["rec"].cod_rubrica_raiz}"') == 1
    seq = AlertaMetrica.query.filter_by(cod_indicador='REC_PREV_REAL').one().seq_indicador_alerta
    r = client.post('/alertas/testar', data={'nom_regra': 'AL41E rota', 'seq_indicador_alerta': str(seq),
                                             'cod_rubrica_raiz': str(ilha['rec'].cod_rubrica_raiz),
                                             'cod_operador': 'MENOR', 'cod_forma_comparacao': 'V',
                                             'val_referencia': '90', 'cod_periodicidade': 'D', 'num_severidade': '2'})
    assert r.status_code == 400 and r.json()['detail'] == "Informe o cenário de previsão."
