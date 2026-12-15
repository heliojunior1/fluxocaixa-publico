"""Steps BDD — conferência das regras e ocorrências (alertas R11–R18).

Change: conferir-regras-e-registrar-ocorrencias (CH-41b). Ilha: conta
944/0001/AL41B-1, regras "AL41B …", relógio em 2026 (antes de hoje).
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../alertas/conferencia_alertas.feature")

BANCO = "944"
SITUACOES = {'Aberta': 'A', 'Reconhecida': 'R', 'Normalizada': 'N'}


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    dia, mes, ano = (int(p) for p in texto.split("/"))
    return date(ano, mes, dia)


def _decimal(texto):
    return Decimal(texto.replace(".", "").replace(",", "."))


def _limpar():
    from fluxocaixa.models import DomicilioBancario, PosicaoFundo
    from fluxocaixa.models.motor_alerta import (
        AlertaAviso, AlertaDisparo, AlertaCriterio, AlertaDestinatario, AlertaLimiar, AlertaApuracao,
    )

    sessao = _db().session
    sessao.rollback()
    for r in AlertaCriterio.query.filter(AlertaCriterio.nom_regra.like("AL41B%")).all():
        for o in AlertaDisparo.query.filter_by(seq_regra_alerta=r.seq_regra_alerta):
            AlertaAviso.query.filter_by(seq_ocorrencia_alerta=o.seq_ocorrencia_alerta).delete()
        for modelo in (AlertaApuracao, AlertaDisparo, AlertaLimiar, AlertaDestinatario):
            modelo.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
        sessao.delete(r)
    for c in DomicilioBancario.query.filter_by(cod_banco=BANCO).all():
        PosicaoFundo.query.filter_by(seq_conta=c.seq_conta).delete()
        sessao.delete(c)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto(app, _admin_pronto, relogio_fixo):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services.alertas import indicador_service

    definir_usuario_corrente(1)
    _limpar()
    indicador_service.garantir_catalogo()
    yield {'fixar': relogio_fixo}
    _limpar()


def _fixar(contexto, dia: date):
    contexto['fixar'](datetime(dia.year, dia.month, dia.day, 12, tzinfo=timezone.utc))


def _regra_por_nome(nome):
    from fluxocaixa.models.motor_alerta import AlertaCriterio

    _db().session.expire_all()
    return AlertaCriterio.query.filter_by(nom_regra=nome).one()


def _saldo(contexto, valor, dia: date):
    from fluxocaixa.models import PosicaoFundo, CanalSaldo
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    _db().session.add(PosicaoFundo(seq_conta=contexto['conta'], seq_fundo=garantir_fundo_geral().seq_fundo,
                                      dat_saldo=dia, val_saldo=_decimal(valor), val_aplicacoes=0, val_resgates=0,
                                      seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status='A'))
    _db().session.commit()


def _dados(contexto, nome, **kw):
    from fluxocaixa.models import AlertaMetrica

    dados = {'nom_regra': nome, 'seq_conta': contexto['conta'],
             'seq_indicador_alerta': AlertaMetrica.query.filter_by(cod_indicador='SALDO_CONTA').one()
             .seq_indicador_alerta, 'cod_operador': 'MENOR', 'cod_forma_comparacao': 'V',
             'val_referencia': '1000', 'cod_periodicidade': 'M', 'num_dia_periodicidade': '20', 'num_severidade': '2'}
    dados.update(kw)
    return dados


@given(parsers.parse("hoje é {data} para a conferência"))
def hoje(contexto, data):
    _fixar(contexto, _data(data))


@given(parsers.parse('a conta "{numero}" com saldo de {valor} em {data}'))
def conta(contexto, numero, valor, data):
    from fluxocaixa.models import DomicilioBancario

    c = DomicilioBancario(cod_banco=BANCO, num_agencia='0001', num_conta=numero, ind_status='A')
    _db().session.add(c)
    _db().session.commit()
    contexto['conta'] = c.seq_conta
    _saldo(contexto, valor, _data(data))


@given(parsers.parse('a regra "{nome}" sobre o saldo da conta menor que {valor}, mensal no dia {dia:d}'))
def regra(contexto, nome, valor, dia):
    from fluxocaixa.services.alertas import regras

    regras.criar(_dados(contexto, nome, val_referencia=valor, num_dia_periodicidade=str(dia)))
    contexto['regra'] = nome


@given(parsers.parse('mais duas regras diárias "{um}" e "{dois}", e a "{falha}" falha ao conferir'))
def regras_com_falha(contexto, monkeypatch, um, dois, falha):
    from fluxocaixa.services.alertas import regras

    for nome in (um, dois):
        regras.criar(_dados(contexto, nome, cod_periodicidade='D', num_dia_periodicidade=''))
    alvo = _regra_por_nome(falha).seq_regra_alerta
    original = regras.avaliar

    def avaliar(regra, data):
        if regra.seq_regra_alerta == alvo:
            raise RuntimeError("falha de propósito")
        return original(regra, data)

    monkeypatch.setattr(regras, 'avaliar', avaliar)


@when(parsers.parse("a conferência de {data} roda"))
def conferir(contexto, data):
    from fluxocaixa.services.alertas import conferencia

    _fixar(contexto, _data(data))
    contexto['resumo'] = conferencia.conferir()


@when(parsers.parse("a conferência de {data} é pedida em {hoje_}"))
def conferir_futura(contexto, data, hoje_):
    from fluxocaixa.services.alertas import conferencia
    from fluxocaixa.services.validacao import RegraNegocioError

    _fixar(contexto, _data(hoje_))
    try:
        conferencia.conferir(_data(data))
    except RegraNegocioError as erro:
        contexto['erro'] = str(erro)


@when(parsers.parse("a regra é executada na hora em {data}"))
def executar(contexto, data):
    from fluxocaixa.services.alertas import conferencia

    _fixar(contexto, _data(data))
    conferencia.executar(_regra_por_nome(contexto['regra']).seq_regra_alerta)


@when(parsers.parse("o saldo da conta passa a {valor} em {data}"))
def novo_saldo(contexto, valor, data):
    _saldo(contexto, valor, _data(data))


@when(parsers.parse('reconheço a ocorrência com "{providencia}"'))
def reconhecer(contexto, providencia):
    from fluxocaixa.services.alertas import ocorrencias
    from fluxocaixa.services.validacao import RegraNegocioError

    o = ocorrencias.nao_normalizada(_regra_por_nome(contexto['regra']).seq_regra_alerta)
    try:
        ocorrencias.reconhecer(o.seq_ocorrencia_alerta, providencia, 1)
    except RegraNegocioError as erro:
        contexto['erro'] = str(erro)


def _resultados(nome):
    from fluxocaixa.models.motor_alerta import AlertaApuracao

    return AlertaApuracao.query.filter_by(seq_regra_alerta=_regra_por_nome(nome).seq_regra_alerta) \
        .order_by(AlertaApuracao.seq_resultado_alerta).all()


def _ocorrencias(nome):
    from fluxocaixa.models.motor_alerta import AlertaDisparo

    return AlertaDisparo.query.filter_by(seq_regra_alerta=_regra_por_nome(nome).seq_regra_alerta).all()


@then(parsers.parse('o resultado da regra é "{resultado}"'))
def resultado(contexto, resultado):
    assert _resultados(contexto['regra'])[-1].cod_resultado == resultado


@then(parsers.parse('a regra "{nome}" tem o resultado "{resultado}"'))
def resultado_da_regra(contexto, nome, resultado):
    assert [r.cod_resultado for r in _resultados(nome)] == [resultado]


@then("a regra não tem resultado")
def sem_resultado(contexto):
    assert _resultados(contexto['regra']) == []


@then(parsers.parse('a regra tem {n:d} ocorrência "{situacao}" com a mensagem "{mensagem}"'))
def ocorrencia_com_mensagem(contexto, n, situacao, mensagem):
    lista = [o for o in _ocorrencias(contexto['regra']) if o.cod_situacao == SITUACOES[situacao]]
    assert len(lista) == n and lista[0].txt_mensagem == mensagem


@then(parsers.parse('a regra tem {n:d} ocorrência "{situacao}"'))
def ocorrencia(contexto, n, situacao):
    assert len([o for o in _ocorrencias(contexto['regra']) if o.cod_situacao == SITUACOES[situacao]]) == n


@then(parsers.parse("a regra tem {r:d} resultado e {o:d} ocorrência"))
def contagem(contexto, r, o):
    assert (len(_resultados(contexto['regra'])), len(_ocorrencias(contexto['regra']))) == (r, o)


@then(parsers.parse("a próxima conferência da regra é {data}"))
def proxima(contexto, data):
    assert _regra_por_nome(contexto['regra']).dat_proxima_conferencia == _data(data)


@then(parsers.parse("o resumo traz {conferidas:d} conferidas e {erros:d} com erro"))
def resumo(contexto, conferidas, erros):
    r = contexto['resumo']
    assert (r.conferidas, r.erro) == (conferidas, erros)


@then(parsers.parse('a recusa diz "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto.get('erro') == mensagem
