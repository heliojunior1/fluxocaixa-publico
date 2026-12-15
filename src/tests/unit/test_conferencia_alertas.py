"""Unitários — conferência das regras de alerta e ocorrências (alertas
R11–R19, CH-41b).

Ilha: conta 943/0001/AL41C, regras "AL41C …", relógio em junho/2026 (antes de
hoje: regras de outras ilhas e do seed não ficam na vez).
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

BANCO = '943'


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import DomicilioBancario, AlertaMetrica, MetricaApurada, PosicaoFundo
    from fluxocaixa.models.motor_alerta import (
        AlertaAviso, AlertaDisparo, AlertaCriterio, AlertaDestinatario, AlertaLimiar, AlertaApuracao,
    )

    sessao = _db().session
    sessao.rollback()
    for r in AlertaCriterio.query.filter(AlertaCriterio.nom_regra.like("AL41C%")).all():
        AlertaApuracao.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
        for o in AlertaDisparo.query.filter_by(seq_regra_alerta=r.seq_regra_alerta):
            AlertaAviso.query.filter_by(seq_ocorrencia_alerta=o.seq_ocorrencia_alerta).delete()
        AlertaDisparo.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
        AlertaLimiar.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
        AlertaDestinatario.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
        sessao.delete(r)
    sessao.flush()
    for i in AlertaMetrica.query.filter(AlertaMetrica.nom_indicador.like("AL41C%")).all():
        MetricaApurada.query.filter_by(seq_indicador_alerta=i.seq_indicador_alerta).delete()
        sessao.delete(i)
    for c in DomicilioBancario.query.filter_by(cod_banco=BANCO).all():
        PosicaoFundo.query.filter_by(seq_conta=c.seq_conta).delete()
        sessao.delete(c)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.services.alertas import indicador_service

    definir_usuario_corrente(1)
    _limpar()
    indicador_service.garantir_catalogo()
    conta = DomicilioBancario(cod_banco=BANCO, num_agencia='0001', num_conta='AL41C', ind_status='A')
    _db().session.add(conta)
    _db().session.commit()
    relogio_fixo(datetime(2026, 6, 15, 12, tzinfo=timezone.utc))
    yield {'conta': conta.seq_conta, 'fixar': relogio_fixo}
    _limpar()


def _hoje(ilha, dia, mes=6):
    ilha['fixar'](datetime(2026, mes, dia, 12, tzinfo=timezone.utc))


def _saldo(ilha, dia, valor, mes=6):
    from fluxocaixa.models import PosicaoFundo, CanalSaldo
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    _db().session.add(PosicaoFundo(seq_conta=ilha['conta'], seq_fundo=garantir_fundo_geral().seq_fundo,
                                      dat_saldo=date(2026, mes, dia), val_saldo=Decimal(valor), val_aplicacoes=0,
                                      val_resgates=0, seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status='A'))
    _db().session.commit()


def _indicador(codigo):
    from fluxocaixa.models import AlertaMetrica

    return AlertaMetrica.query.filter_by(cod_indicador=codigo).one().seq_indicador_alerta


def _regra(ilha, nome="AL41C saldo", **kw):
    from fluxocaixa.services.alertas import regras

    dados = {'nom_regra': nome, 'seq_indicador_alerta': _indicador('SALDO_CONTA'), 'seq_conta': ilha['conta'],
             'cod_operador': 'MENOR', 'cod_forma_comparacao': 'V', 'val_referencia': '1000',
             'cod_periodicidade': 'M', 'num_dia_periodicidade': '20', 'num_severidade': '2'}
    dados.update(kw)
    return regras.criar(dados)


def _resultados(regra):
    from fluxocaixa.models.motor_alerta import AlertaApuracao

    return AlertaApuracao.query.filter_by(seq_regra_alerta=regra.seq_regra_alerta) \
        .order_by(AlertaApuracao.seq_resultado_alerta).all()


def _ocorrencias(regra):
    from fluxocaixa.models.motor_alerta import AlertaDisparo

    return AlertaDisparo.query.filter_by(seq_regra_alerta=regra.seq_regra_alerta) \
        .order_by(AlertaDisparo.seq_ocorrencia_alerta).all()


def _recarregar(obj):
    _db().session.expire_all()
    return _db().session.get(type(obj), obj.seq_regra_alerta if hasattr(obj, 'seq_regra_alerta')
                             and not hasattr(obj, 'seq_ocorrencia_alerta') else obj.seq_ocorrencia_alerta)


# ------------------------------------------------------------------ conferência

def test_violada_abre_ocorrencia_e_avanca_a_agenda(ilha):
    from fluxocaixa.services.alertas import conferencia

    regra = _regra(ilha)
    assert regra.dat_proxima_conferencia == date(2026, 6, 20)
    _saldo(ilha, 18, '800')
    _hoje(ilha, 20)
    resumo = conferencia.conferir()
    assert (resumo.data, resumo.novas, resumo.conferidas) == (date(2026, 6, 20), 1, 1)
    [resultado] = _resultados(regra)
    assert (resultado.cod_resultado, resultado.val_apurado, resultado.val_referencia, resultado.dat_referencia) == \
        ('VIOLADA', Decimal('800.00'), Decimal('1000.00'), date(2026, 6, 18))
    assert resultado.txt_calculo == "Contas com posição: 1; Posição mais recente: 18/06/2026"
    assert resultado.execucao.cod_origem == 'R' and resultado.execucao.dat_fim is not None
    [o] = _ocorrencias(regra)
    assert (o.cod_situacao, o.num_severidade) == ('A', 2)
    assert o.txt_mensagem == ("Saldo de conta (conta 943/0001/AL41C): apurado R$ 800,00; "
                              "a regra avisa quando for menor que R$ 1.000,00.")
    assert o.dat_abertura == o.dat_ultima_conferencia == o.dat_ultimo_aviso == datetime(2026, 6, 20, 9, 0)
    regra = _recarregar(regra)
    assert regra.dat_proxima_conferencia == date(2026, 7, 20)
    assert regra.dat_ultima_conferencia == date(2026, 6, 20)


def test_fora_da_vez_inativa_e_data_futura(ilha):
    from fluxocaixa.services.alertas import conferencia, regras
    from fluxocaixa.services.validacao import RegraNegocioError

    regra = _regra(ilha)
    inativa = _regra(ilha, "AL41C inativa", cod_periodicidade='D', num_dia_periodicidade='')
    regras.inativar(inativa.seq_regra_alerta, "fim")
    _saldo(ilha, 12, '10')
    _hoje(ilha, 20)
    conferencia.conferir(date(2026, 6, 12))                      # mensal do dia 20: fora da vez
    assert _resultados(regra) == [] and _resultados(inativa) == []
    with pytest.raises(RegraNegocioError, match="^A data de conferência não pode ser futura.$"):
        conferencia.conferir(date(2026, 6, 21))


def test_rotina_atrasada_confere_uma_vez_com_a_data_da_chamada(ilha):
    from fluxocaixa.services.alertas import conferencia

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='')   # próxima 15/06
    _saldo(ilha, 15, '900')
    _hoje(ilha, 18)
    conferencia.conferir()
    assert [r.execucao.dat_conferencia for r in _resultados(regra)] == [date(2026, 6, 18)]
    assert _recarregar(regra).dat_proxima_conferencia == date(2026, 6, 19)


def test_segunda_conferencia_no_dia_nao_duplica(ilha):
    from fluxocaixa.services.alertas import conferencia, regras

    regra = _regra(ilha)
    _saldo(ilha, 18, '800')
    _hoje(ilha, 20)
    conferencia.conferir()
    segunda = conferencia.conferir()
    assert segunda.conferidas == 0 and len(_resultados(regra)) == 1 and len(_ocorrencias(regra)) == 1
    # voltou à vez no mesmo dia (agenda alterada para diária): só sai da vez
    regras.alterar(regra.seq_regra_alerta, {
        'nom_regra': 'AL41C saldo', 'seq_indicador_alerta': _indicador('SALDO_CONTA'), 'seq_conta': ilha['conta'],
        'cod_operador': 'MENOR', 'cod_forma_comparacao': 'V', 'val_referencia': '1000',
        'cod_periodicidade': 'D', 'num_severidade': '2'})
    assert _recarregar(regra).dat_proxima_conferencia == date(2026, 6, 20)
    conferencia.conferir()
    assert len(_resultados(regra)) == 1
    assert _recarregar(regra).dat_proxima_conferencia == date(2026, 6, 21)


def test_continua_normaliza_e_reabre(ilha):
    from fluxocaixa.services.alertas import conferencia

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='')
    _saldo(ilha, 15, '800')
    conferencia.conferir()                                       # 15/06: abre
    regra.num_severidade = 3                                     # severidade congelada na ocorrência
    _db().session.commit()
    _saldo(ilha, 16, '700')
    _hoje(ilha, 16)
    resumo = conferencia.conferir()
    assert (resumo.novas, resumo.continuam) == (0, 1)
    [o] = _ocorrencias(regra)
    assert (o.val_apurado, o.num_severidade, o.dat_ultima_conferencia) == \
        (Decimal('700.00'), 2, datetime(2026, 6, 16, 9, 0))
    assert 'apurado R$ 700,00' in o.txt_mensagem
    _saldo(ilha, 17, '1200')
    _hoje(ilha, 17)
    assert conferencia.conferir().normalizadas == 1
    [o] = _ocorrencias(regra)
    assert (o.cod_situacao, o.dat_normalizacao) == ('N', datetime(2026, 6, 17, 9, 0))
    _hoje(ilha, 18)
    assert conferencia.conferir().dentro == 1                    # dentro sem ocorrência aberta
    _saldo(ilha, 19, '10')
    _hoje(ilha, 19)
    assert conferencia.conferir().novas == 1
    assert [x.cod_situacao for x in _ocorrencias(regra)] == ['N', 'A']
    assert _ocorrencias(regra)[1].num_severidade == 3


def test_sem_dado_nao_abre_nem_normaliza(ilha):
    from fluxocaixa.services.alertas import conferencia

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='')
    _hoje(ilha, 15)
    r = conferencia.conferir()
    assert (r.sem_dado, r.conferidas, r.novas) == (1, 1, 0) and _ocorrencias(regra) == []
    assert _resultados(regra)[0].txt_motivo == "sem saldo carregado"
    _saldo(ilha, 16, '1')
    _hoje(ilha, 16)
    conferencia.conferir()
    _hoje(ilha, 2, 7)                                            # posição de 16/06 saiu da janela de 15 dias
    _db().session.query(type(regra)).filter_by(seq_regra_alerta=regra.seq_regra_alerta) \
        .update({'dat_proxima_conferencia': date(2026, 7, 2)})
    _db().session.commit()
    assert conferencia.conferir().sem_dado == 1
    assert [o.cod_situacao for o in _ocorrencias(regra)] == ['A']


def test_erro_isolado_por_regra(ilha, monkeypatch):
    from fluxocaixa.services.alertas import conferencia, regras

    primeira = _regra(ilha, "AL41C um", cod_periodicidade='D', num_dia_periodicidade='')
    segunda = _regra(ilha, "AL41C dois", cod_periodicidade='D', num_dia_periodicidade='')
    terceira = _regra(ilha, "AL41C tres", cod_periodicidade='D', num_dia_periodicidade='')
    original = regras.avaliar

    def avaliar(regra, data):
        if regra.seq_regra_alerta == segunda.seq_regra_alerta:
            raise RuntimeError("falha de propósito")
        return original(regra, data)

    monkeypatch.setattr(regras, 'avaliar', avaliar)
    resumo = conferencia.conferir()
    assert (resumo.conferidas, resumo.erro) == (2, 1)
    assert resumo.erros == [(segunda.seq_regra_alerta, "AL41C dois", "falha de propósito")]
    assert [r.cod_resultado for r in _resultados(primeira) + _resultados(terceira)] == ['SEM_DADO', 'SEM_DADO']
    [erro] = _resultados(segunda)
    assert (erro.cod_resultado, erro.txt_motivo) == ('ERRO', "falha de propósito")
    assert _recarregar(segunda).dat_proxima_conferencia == date(2026, 6, 16)


def test_erro_sem_mensagem_e_falha_ao_registrar(ilha, monkeypatch):
    from fluxocaixa.services.alertas import conferencia, regras

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='')

    def quebra(*_a):
        raise ValueError()

    monkeypatch.setattr(regras, 'avaliar', quebra)
    resumo = conferencia.conferir()
    assert resumo.erros == [(regra.seq_regra_alerta, "AL41C saldo", "ValueError")]
    monkeypatch.setattr(conferencia.calendario, 'proxima_depois_de', quebra)
    _hoje(ilha, 16)
    regra = _recarregar(regra)
    regra.dat_proxima_conferencia = date(2026, 6, 16)
    _db().session.commit()
    resumo = conferencia.conferir()                              # nem o erro grava: só o resumo
    assert resumo.erros == [(regra.seq_regra_alerta, None, "ValueError")]


def test_antes_da_meta_e_fora_da_vigencia_nao_gravam(ilha):
    from fluxocaixa.services.alertas import conferencia

    meta = _regra(ilha, "AL41C meta", cod_forma_comparacao='M', val_referencia='', cod_periodicidade='D',
                  num_dia_periodicidade='', metas=[{'dat_meta': '2026-06-30', 'val_meta': '5'}])
    vig = _regra(ilha, "AL41C vigencia", cod_periodicidade='D', num_dia_periodicidade='',
                 dat_inicio_vigencia='2026-06-01', dat_fim_vigencia='2026-06-15')
    _hoje(ilha, 16)
    _db().session.query(type(vig)).filter_by(seq_regra_alerta=vig.seq_regra_alerta) \
        .update({'dat_proxima_conferencia': date(2026, 6, 16)})
    _db().session.commit()
    resumo = conferencia.conferir()
    assert (resumo.antes_da_meta, resumo.fora_da_vigencia, resumo.conferidas) == (1, 1, 0)
    assert _resultados(meta) == [] and _resultados(vig) == []


def test_meta_com_data_na_ocorrencia(ilha):
    from fluxocaixa.services.alertas import conferencia, indicador_service

    indicador = indicador_service.criar_indicador('AL41C aplicação', 'LIMITES', 'PERCENTUAL')
    indicador_service.informar_valor(indicador.seq_indicador_alerta, date(2026, 6, 1), '13,6')
    regra = _regra(ilha, "AL41C meta saude", seq_indicador_alerta=indicador.seq_indicador_alerta, seq_conta='',
                   cod_forma_comparacao='M', val_referencia='', cod_periodicidade='D', num_dia_periodicidade='',
                   metas=[{'dat_meta': '2026-06-15', 'val_meta': '14'}, {'dat_meta': '2026-06-30', 'val_meta': '15'}])
    conferencia.conferir()
    [o] = _ocorrencias(regra)
    assert o.txt_mensagem == ("AL41C aplicação: apurado 13,60%; a regra avisa quando for menor que 14,00% "
                              "(meta de 15/06/2026).")
    assert o.val_referencia == Decimal('14.00')


def test_mensagem_com_ipca():
    from types import SimpleNamespace as NS

    from fluxocaixa.services.alertas import ocorrencias

    regra = NS(indicador=NS(cod_unidade='PERCENTUAL', nom_indicador='Variação'), seq_conta=None,
               seq_grupo_conta=None, seq_fundo=None, cod_rubrica_raiz=None, seq_fonte_extracao=None, cod_operador='MAIOR',
               cod_forma_comparacao='I')
    assert ocorrencias.mensagem(regra, {'apurado': Decimal('7'), 'referencia': Decimal('4.5')}) == \
        "Variação: apurado 7,00%; a regra avisa quando for maior que 4,50% (IPCA de 12 meses)."
    assert ocorrencias.texto_do_calculo([]) is None
    assert ocorrencias.texto_do_calculo([('a', '1'), ('b', '2')]) == "a: 1; b: 2"


@pytest.mark.parametrize("repeticao, avisos", [('P', 1), ('S', 3), ('7', 2)])
def test_repeticao_do_aviso(ilha, repeticao, avisos):
    from fluxocaixa.services.alertas import conferencia

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='', cod_repeticao_aviso=repeticao)
    marcas = set()
    for dia in (15, 16, 22):                                     # 22 − 15 = 7 dias
        _saldo(ilha, dia, '1')
        _hoje(ilha, dia)
        regra = _recarregar(regra)
        regra.dat_proxima_conferencia = date(2026, 6, dia)
        _db().session.commit()
        conferencia.conferir()
        marcas.add(_ocorrencias(regra)[0].dat_ultimo_aviso)
    assert len(marcas) == avisos


# ------------------------------------------------------------------ execução na hora

def test_execucao_na_hora(ilha):
    from fluxocaixa.services.alertas import conferencia, regras
    from fluxocaixa.services.validacao import RegraNegocioError

    regra = _regra(ilha)
    _saldo(ilha, 14, '800')
    item = conferencia.executar(regra.seq_regra_alerta)
    assert (item['resultado'], item['efeito']) == ('VIOLADA', 'NOVA')
    assert _resultados(regra)[0].execucao.cod_origem == 'M'
    assert _recarregar(regra).dat_proxima_conferencia == date(2026, 6, 20)       # agenda intacta
    segunda = conferencia.executar(regra.seq_regra_alerta)
    assert segunda['efeito'] == 'CONTINUA' and len(_ocorrencias(regra)) == 1
    assert len(_resultados(regra)) == 2
    regras.inativar(regra.seq_regra_alerta, "fim")
    with pytest.raises(RegraNegocioError, match="^A regra está inativa.$"):
        conferencia.executar(regra.seq_regra_alerta)


def test_execucao_na_hora_fora_da_vigencia_nao_grava(ilha):
    from fluxocaixa.models.motor_alerta import AlertaRodada
    from fluxocaixa.services.alertas import conferencia

    regra = _regra(ilha, dat_inicio_vigencia='2026-07-01')
    antes = AlertaRodada.query.count()
    item = conferencia.executar(regra.seq_regra_alerta)
    assert item['resultado'] == 'FORA_DA_VIGENCIA' and _resultados(regra) == []
    assert AlertaRodada.query.count() == antes


# ------------------------------------------------------------------ reconhecer e painel

def _aberta(ilha, nome="AL41C saldo", severidade='2'):
    from fluxocaixa.services.alertas import conferencia

    from fluxocaixa.models import PosicaoFundo

    regra = _regra(ilha, nome, num_severidade=severidade)
    if not PosicaoFundo.query.filter_by(seq_conta=ilha['conta'], dat_saldo=date(2026, 6, 14)).first():
        _saldo(ilha, 14, '1')
    conferencia.executar(regra.seq_regra_alerta)
    return regra, _ocorrencias(regra)[0]


def test_reconhecer(ilha):
    from fluxocaixa.services.alertas import ocorrencias
    from fluxocaixa.services.validacao import ConflitoError, RegraNegocioError

    _regra_, o = _aberta(ilha)
    for providencia, msg in ((None, "Informe a providência."), ("   ", "Informe a providência."),
                             ("x" * 1001, "A providência deve ter no máximo 1000 caracteres.")):
        with pytest.raises(RegraNegocioError, match=f"^{msg}$"):
            ocorrencias.reconhecer(o.seq_ocorrencia_alerta, providencia, 7)
    ocorrencias.reconhecer(o.seq_ocorrencia_alerta, "  Revisão marcada para 15/10.  ", 7)
    o = ocorrencias.obter(o.seq_ocorrencia_alerta)
    assert (o.cod_situacao, o.dsc_providencia, o.cod_pessoa_reconhecimento, o.dat_reconhecimento) == \
        ('R', "Revisão marcada para 15/10.", 7, datetime(2026, 6, 15, 9, 0))
    with pytest.raises(ConflitoError, match="^A ocorrência já foi reconhecida.$"):
        ocorrencias.reconhecer(o.seq_ocorrencia_alerta, "de novo", 7)
    o.cod_situacao = 'N'
    _db().session.commit()
    with pytest.raises(RegraNegocioError, match="^A ocorrência já foi normalizada.$"):
        ocorrencias.reconhecer(o.seq_ocorrencia_alerta, "x", 7)
    for seq in (0, -1, 99999999, 2 ** 40):
        with pytest.raises(RegraNegocioError, match="^Ocorrência não encontrada.$"):
            ocorrencias.obter(seq)


def test_reconhecida_continua_ate_normalizar(ilha):
    from fluxocaixa.services.alertas import conferencia, ocorrencias

    regra, o = _aberta(ilha)
    ocorrencias.reconhecer(o.seq_ocorrencia_alerta, "ok", 1)
    conferencia.executar(regra.seq_regra_alerta)
    assert [x.cod_situacao for x in _ocorrencias(regra)] == ['R']
    _saldo(ilha, 15, '5000')
    assert conferencia.executar(regra.seq_regra_alerta)['efeito'] == 'NORMALIZADA'
    assert [x.cod_situacao for x in _ocorrencias(regra)] == ['N']


def test_painel_filtros_ordem_e_contadores(ilha):
    from fluxocaixa.models.motor_alerta import AlertaDisparo
    from fluxocaixa.services.alertas import ocorrencias

    antes = ocorrencias.resumo()
    _r1, critica = _aberta(ilha, "AL41C critica", '3')
    _r2, info = _aberta(ilha, "AL41C info", '1')
    _r3, atencao = _aberta(ilha, "AL41C atencao", '2')
    ocorrencias.reconhecer(atencao.seq_ocorrencia_alerta, "ok", 1)
    _r4, normal = _aberta(ilha, "AL41C normal", '2')
    _db().session.query(AlertaDisparo).filter_by(seq_ocorrencia_alerta=normal.seq_ocorrencia_alerta) \
        .update({'cod_situacao': 'N'})
    _db().session.commit()
    meus = {critica.seq_ocorrencia_alerta, info.seq_ocorrencia_alerta, atencao.seq_ocorrencia_alerta,
            normal.seq_ocorrencia_alerta}

    def lista(*a):
        return [o.seq_ocorrencia_alerta for o in ocorrencias.consultar(*a) if o.seq_ocorrencia_alerta in meus]

    assert lista() == [critica.seq_ocorrencia_alerta, atencao.seq_ocorrencia_alerta, info.seq_ocorrencia_alerta]
    assert lista('xyz') == lista()                               # filtro desconhecido vale o padrão
    assert set(lista('todas')) == meus
    assert lista('NORMALIZADA') == [normal.seq_ocorrencia_alerta]
    assert lista('RECONHECIDA') == [atencao.seq_ocorrencia_alerta]
    assert lista('ABERTA', '1') == [info.seq_ocorrencia_alerta]
    assert lista(None, 9) == lista()
    assert lista(None, None, 'CAIXA') == lista() and lista(None, None, 'RECEITA') == []
    depois = ocorrencias.resumo()
    assert (depois['criticas'] - antes['criticas'], depois['atencao'] - antes['atencao'],
            depois['informativas'] - antes['informativas'], depois['aguardando'] - antes['aguardando'],
            depois['regras_ativas'] - antes['regras_ativas']) == (1, 1, 1, 2, 4)


def test_historico_da_ocorrencia(ilha):
    from fluxocaixa.services.alertas import conferencia, ocorrencias

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='')
    _saldo(ilha, 15, '800')
    conferencia.conferir()
    o = _ocorrencias(regra)[0]
    ocorrencias.reconhecer(o.seq_ocorrencia_alerta, "Revisão.", 5)
    _hoje(ilha, 16)
    conferencia.conferir()                                       # sem posição em 16: ainda a de 15 (janela)
    _db().session.query(type(regra)).filter_by(seq_regra_alerta=regra.seq_regra_alerta) \
        .update({'dat_proxima_conferencia': date(2026, 7, 10)})
    _db().session.commit()
    _hoje(ilha, 10, 7)
    conferencia.conferir()                                       # sem dado: posição fora da janela
    _saldo(ilha, 11, '5000', mes=7)
    _hoje(ilha, 11, 7)
    conferencia.conferir()                                       # normaliza
    _hoje(ilha, 20, 7)
    _saldo(ilha, 20, '5000', mes=7)
    conferencia.conferir()                                       # depois da normalização: fora do histórico
    o = ocorrencias.obter(o.seq_ocorrencia_alerta)
    textos = [texto for _q, _t, texto in ocorrencias.historico(o)]
    assert textos == [
        "Ocorrência aberta.",
        "Conferência: apurado R$ 800,00, violada.",
        "Reconhecida pela pessoa nº 5: Revisão.",
        "Conferência: apurado R$ 800,00, violada.",
        "Conferência sem dado: sem saldo carregado.",
        "Conferência: apurado R$ 5.000,00, dentro do limite.",
        "A regra voltou ao limite: ocorrência normalizada.",
    ]


def test_historico_com_erro(ilha, monkeypatch):
    from fluxocaixa.services.alertas import conferencia, ocorrencias, regras

    regra, o = _aberta(ilha)
    monkeypatch.setattr(regras, 'avaliar', lambda *a: (_ for _ in ()).throw(RuntimeError("quebrou")))
    regra = _recarregar(regra)
    regra.dat_proxima_conferencia = date(2026, 6, 15)
    _db().session.commit()
    conferencia.conferir()
    assert ocorrencias.historico(ocorrencias.obter(o.seq_ocorrencia_alerta))[-1][2] == \
        "Conferência com erro: quebrou"


def test_uma_nao_normalizada_por_regra_no_banco(ilha):
    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models.motor_alerta import AlertaDisparo

    regra, o = _aberta(ilha)
    _db().session.add(AlertaDisparo(seq_regra_alerta=regra.seq_regra_alerta, cod_situacao='R', num_severidade=1,
                                       txt_mensagem='x', dat_abertura=datetime(2026, 6, 15),
                                       dat_ultima_conferencia=datetime(2026, 6, 15)))
    with pytest.raises(IntegrityError):
        _db().session.commit()
    _db().session.rollback()
    _db().session.add(AlertaDisparo(seq_regra_alerta=regra.seq_regra_alerta, cod_situacao='N', num_severidade=1,
                                       txt_mensagem='x', dat_abertura=datetime(2026, 6, 15),
                                       dat_ultima_conferencia=datetime(2026, 6, 15)))
    _db().session.commit()                                       # normalizada não conta


# ------------------------------------------------------------------ agenda e telas

def test_job_diario_no_agendador(monkeypatch):
    from apscheduler.schedulers.background import BackgroundScheduler

    from fluxocaixa.extracao import scheduler

    agendador = BackgroundScheduler()
    agendador.start(paused=True)
    monkeypatch.setattr(scheduler, '_scheduler', agendador)
    monkeypatch.delenv('ALERTAS_CONFERENCIA_CRON', raising=False)
    scheduler._agendar_alertas()
    job = agendador.get_job(scheduler.JOB_ALERTAS)
    campos = {f.name: str(f) for f in job.trigger.fields}
    assert (campos['hour'], campos['minute']) == ('13', '0')
    monkeypatch.setenv('ALERTAS_CONFERENCIA_CRON', '30 6 * * 1-5')
    scheduler._agendar_alertas()
    campos = {f.name: str(f) for f in agendador.get_job(scheduler.JOB_ALERTAS).trigger.fields}
    assert (campos['hour'], campos['minute'], campos['day_of_week']) == ('6', '30', '1-5')
    monkeypatch.setenv('ALERTAS_CONFERENCIA_CRON', 'lixo')
    scheduler._agendar_alertas()
    campos = {f.name: str(f) for f in agendador.get_job(scheduler.JOB_ALERTAS).trigger.fields}
    assert (campos['hour'], campos['minute']) == ('13', '0')
    assert len(agendador.get_jobs()) == 1
    agendador.shutdown(wait=False)


def test_corpo_do_job_confere_e_engole_o_erro(monkeypatch):
    from fluxocaixa.extracao import scheduler
    from fluxocaixa.services.alertas import conferencia

    chamadas = []
    monkeypatch.setattr(conferencia, 'conferir', lambda: chamadas.append(1))
    scheduler._executar_conferencia_alertas()
    monkeypatch.setattr(conferencia, 'conferir', lambda: (_ for _ in ()).throw(RuntimeError("x")))
    scheduler._executar_conferencia_alertas()                    # não propaga
    assert chamadas == [1]


def test_telas_do_painel_detalhe_e_home(ilha, client):
    regra, o = _aberta(ilha, "AL41C tela", '3')
    painel = client.get('/alertas/painel?situacao=todas')
    assert painel.status_code == 200 and f'ocorrencia-{o.seq_ocorrencia_alerta}' in painel.text
    detalhe = client.get(f'/alertas/ocorrencias/{o.seq_ocorrencia_alerta}')
    assert 'Ocorrência aberta.' in detalhe.text and 'form-reconhecer' in detalhe.text
    r = client.post(f'/alertas/ocorrencias/{o.seq_ocorrencia_alerta}/reconhecer', data={'providencia': 'Feito.'},
                    follow_redirects=False)
    assert r.status_code == 303
    assert 'Reconhecida pela pessoa' in client.get(f'/alertas/ocorrencias/{o.seq_ocorrencia_alerta}').text
    again = client.post(f'/alertas/ocorrencias/{o.seq_ocorrencia_alerta}/reconhecer', data={'providencia': 'x'},
                        headers={'accept': 'application/json'})
    assert again.status_code == 409 and again.json()['detail'] == "A ocorrência já foi reconhecida."
    assert 'home-ocorrencias' in client.get('/').text
    executar = client.post(f'/alertas/{regra.seq_regra_alerta}/executar', follow_redirects=False)
    assert executar.status_code == 303 and f'/alertas/ocorrencias/{o.seq_ocorrencia_alerta}' in executar.headers['location']
    conferir = client.post('/alertas/conferir', follow_redirects=False)
    assert conferir.status_code == 303 and conferir.headers['location'].endswith('/alertas/painel')


def test_sem_permissao_de_reconhecer_e_executar(ilha, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    regra, o = _aberta(ilha)
    cod = "AL41C_CONS"
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL41C", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    for codigo in ("alerta.consultar", "dashboard.exibir"):
        p = Permissao.query.filter_by(cod_permissao=codigo).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    assert tc.get('/alertas/painel').status_code == 200
    detalhe = tc.get(f'/alertas/ocorrencias/{o.seq_ocorrencia_alerta}').text
    assert 'form-reconhecer' not in detalhe and 'conferir-agora' not in tc.get('/alertas/painel').text
    assert tc.post(f'/alertas/ocorrencias/{o.seq_ocorrencia_alerta}/reconhecer',
                   data={'providencia': 'x'}).status_code == 403
    assert tc.post(f'/alertas/{regra.seq_regra_alerta}/executar').status_code == 403
    assert tc.post('/alertas/conferir').status_code == 403



# ------------------------------------------------------------------ revisão (41b)

def test_execucao_na_hora_de_regra_diaria_nao_avanca_a_agenda(ilha):
    from fluxocaixa.services.alertas import conferencia

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='')      # próxima 15/06 (hoje)
    conferencia.executar(regra.seq_regra_alerta)
    assert _recarregar(regra).dat_proxima_conferencia == date(2026, 6, 15)


def test_erro_depois_do_resultado_nao_deixa_resultado_parcial(ilha, monkeypatch):
    from fluxocaixa.services.alertas import conferencia, ocorrencias

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='')
    _saldo(ilha, 15, '1')
    monkeypatch.setattr(ocorrencias, 'aplicar', lambda *a: (_ for _ in ()).throw(RuntimeError("no meio")))
    conferencia.conferir()
    assert [r.cod_resultado for r in _resultados(regra)] == ['ERRO']          # o VIOLADA pendente saiu
    regra = _recarregar(regra)
    regra.dat_proxima_conferencia = date(2026, 6, 15)
    _db().session.commit()
    with pytest.raises(RuntimeError, match="no meio"):
        conferencia.executar(regra.seq_regra_alerta)
    assert [r.cod_resultado for r in _resultados(regra)] == ['ERRO']          # execução na hora: nada parcial


def test_corrida_pelo_indice_vira_conflito_na_execucao(ilha, monkeypatch):
    from fluxocaixa.models.motor_alerta import AlertaRodada
    from fluxocaixa.services.alertas import conferencia, ocorrencias
    from fluxocaixa.services.validacao import ConflitoError

    regra, _o = _aberta(ilha)
    monkeypatch.setattr(ocorrencias, 'nao_normalizada', lambda seq: None)     # "não vi a outra"
    with pytest.raises(ConflitoError, match="^A regra está sendo conferida agora; tente de novo.$"):
        conferencia.executar(regra.seq_regra_alerta)
    assert len(_ocorrencias(regra)) == 1
    assert AlertaRodada.query.order_by(AlertaRodada.seq_execucao_alerta.desc()).first().dat_fim is not None


def test_erro_de_banco_grava_so_a_mensagem_do_driver(ilha, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.services.alertas import conferencia, regras

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='')
    erro = IntegrityError("INSERT INTO x VALUES (?)", (1,), Exception("UNIQUE constraint failed: x.y"))
    monkeypatch.setattr(regras, 'avaliar', lambda *a: (_ for _ in ()).throw(erro))
    conferencia.conferir()
    assert _resultados(regra)[0].txt_motivo == "UNIQUE constraint failed: x.y"


def test_inativada_entre_a_leitura_e_a_conferencia(ilha, monkeypatch):
    from fluxocaixa.services.alertas import conferencia
    from fluxocaixa.services.validacao import RegraNegocioError

    regra = _regra(ilha)
    monkeypatch.setattr(conferencia, '_conferir_regra', lambda *a: None)
    with pytest.raises(RegraNegocioError, match="^A regra está inativa.$"):
        conferencia.executar(regra.seq_regra_alerta)


def test_historico_ignora_conferencias_anteriores_a_abertura(ilha):
    from fluxocaixa.services.alertas import conferencia, ocorrencias

    regra = _regra(ilha, cod_periodicidade='D', num_dia_periodicidade='')
    _saldo(ilha, 15, '5000')
    conferencia.conferir()                                       # 15/06: dentro do limite, antes da ocorrência
    _saldo(ilha, 16, '1')
    _hoje(ilha, 16)
    conferencia.conferir()
    o = _ocorrencias(regra)[0]
    assert [t for _q, _tipo, t in ocorrencias.historico(o)] == [
        "Ocorrência aberta.", "Conferência: apurado R$ 1,00, violada."]


def test_iniciar_agenda_o_job_de_alertas_mesmo_com_fonte_quebrada(monkeypatch):
    from fluxocaixa.extracao import scheduler
    from fluxocaixa.models import FonteExtracao

    monkeypatch.setenv('EXTRACAO_SCHEDULER', 'true')
    monkeypatch.setattr(scheduler, '_scheduler', None)
    monkeypatch.setattr(scheduler, 'reagendar', lambda fonte: (_ for _ in ()).throw(RuntimeError("fonte")))
    monkeypatch.setattr(FonteExtracao, 'query', type('Q', (), {'filter_by': lambda *a, **k: type(
        'R', (), {'all': lambda *a: [object()]})()})())
    try:
        with pytest.raises(RuntimeError, match="fonte"):
            scheduler.iniciar()
        assert scheduler._scheduler.get_job(scheduler.JOB_ALERTAS) is not None
    finally:
        scheduler.encerrar()


def test_home_sem_permissao_de_alertas_nao_mostra_ocorrencias(ilha, app, client):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    _regra_, _o = _aberta(ilha, "AL41C home", '3')
    home = client.get('/').text
    assert 'home-ocorrencias' in home and 'href="/alertas/painel"' in home
    cod = "AL41C_DASH"
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL41C dashboard", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    p = Permissao.query.filter_by(cod_permissao="dashboard.exibir").one()
    _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    pagina = tc.get('/')
    assert pagina.status_code == 200 and 'home-ocorrencias' not in pagina.text


def test_flash_de_antes_da_meta_sem_motivo_repetido(ilha, client):
    regra = _regra(ilha, "AL41C meta flash", cod_forma_comparacao='M', val_referencia='',
                   metas=[{'dat_meta': '2026-06-30', 'val_meta': '5'}])
    r = client.post(f'/alertas/{regra.seq_regra_alerta}/executar', follow_redirects=True)
    assert 'conferida: antes da data da meta.' in r.text and '(antes da data da meta)' not in r.text


def test_seed_cria_as_duas_regras_sem_grupo_padrao(ilha, monkeypatch):
    from fluxocaixa.models import AgrupamentoConta
    from fluxocaixa.models.motor_alerta import AlertaCriterio
    from fluxocaixa.services import seed

    nomes = ('Fundos aguardando aprovação', 'Caixa abaixo do mínimo')
    monkeypatch.setattr(AlertaCriterio, 'query', AlertaCriterio.query.filter(AlertaCriterio.nom_regra.like('AL41C%')))
    monkeypatch.setattr(AgrupamentoConta, 'query', AgrupamentoConta.query.filter(AgrupamentoConta.seq_grupo_conta < 0))
    criadas = []
    from fluxocaixa.services.alertas import regras as servico

    original = servico.criar
    monkeypatch.setattr(servico, 'criar', lambda dados: criadas.append(dados) or None)
    seed._seed_regras_de_alerta()
    assert [d['nom_regra'] for d in criadas] == list(nomes)
    assert 'seq_conta' in criadas[1] and 'seq_grupo_conta' not in criadas[1]
    assert original is not None
