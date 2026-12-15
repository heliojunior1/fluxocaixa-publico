"""Steps BDD — notificação das ocorrências por e-mail (alertas R20–R24).

Change: notificar-ocorrencias-por-email (CH-41c). Ilha: conta
946/0001/AL41M-1, regras "AL41M …"; servidor SMTP falso.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../alertas/notificacao_alertas.feature")

BANCO = "946"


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
    for r in AlertaCriterio.query.filter(AlertaCriterio.nom_regra.like("AL41M%")).all():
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


class _Servidor:
    recusar = 0
    enviadas: list = []

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, **kw):
        pass

    def login(self, *a):
        pass

    def send_message(self, mensagem):
        if _Servidor.recusar:
            _Servidor.recusar -= 1
            raise OSError("servidor indisponível")
        _Servidor.enviadas.append(mensagem)


@pytest.fixture()
def contexto(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services.alertas import indicador_service, notificacoes

    definir_usuario_corrente(1)
    _limpar()
    indicador_service.garantir_catalogo()
    _Servidor.recusar, _Servidor.enviadas = 0, []
    monkeypatch.setattr(notificacoes.smtplib, 'SMTP', _Servidor)
    yield {'fixar': relogio_fixo, 'env': monkeypatch}
    _limpar()


@given(parsers.parse("hoje é {data} para o envio"))
def hoje(contexto, data):
    d = _data(data)
    contexto['fixar'](datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))


@given("o envio de e-mail ligado com um servidor de teste")
def ligado(contexto):
    for nome, valor in (('ALERTA_EMAIL_HABILITADO', 'true'), ('SMTP_HOST', 'smtp.exemplo.test'),
                        ('ALERTA_EMAIL_REMETENTE', 'alertas@exemplo.test')):
        contexto['env'].setenv(nome, valor)


@given("o envio de e-mail desligado")
def desligado(contexto):
    contexto['env'].setenv('ALERTA_EMAIL_HABILITADO', 'false')


@given("o servidor de e-mail recusa a próxima mensagem")
def recusa_proxima(contexto):
    _Servidor.recusar = 1


@given(parsers.parse('a regra crítica "{nome}" sobre o saldo da conta "{numero}" menor que {valor} '
                     'com os destinatários "{emails}"'))
def regra(contexto, nome, numero, valor, emails):
    from fluxocaixa.models import DomicilioBancario, AlertaMetrica
    from fluxocaixa.services.alertas import regras

    conta = DomicilioBancario(cod_banco=BANCO, num_agencia='0001', num_conta=numero, ind_status='A')
    _db().session.add(conta)
    _db().session.commit()
    contexto['conta'] = conta.seq_conta
    seq = AlertaMetrica.query.filter_by(cod_indicador='SALDO_CONTA').one().seq_indicador_alerta
    contexto['regra'] = regras.criar({
        'nom_regra': nome, 'seq_indicador_alerta': seq, 'seq_conta': conta.seq_conta, 'cod_operador': 'MENOR',
        'cod_forma_comparacao': 'V', 'val_referencia': valor, 'cod_periodicidade': 'D', 'num_severidade': '3',
        'emails': emails}).seq_regra_alerta


@when(parsers.parse('a conta "{numero}" fica com saldo de {valor} e a regra é conferida em {data}'))
def conferir(contexto, numero, valor, data):
    from fluxocaixa.models import PosicaoFundo, CanalSaldo
    from fluxocaixa.services.alertas import conferencia
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    _db().session.add(PosicaoFundo(seq_conta=contexto['conta'], seq_fundo=garantir_fundo_geral().seq_fundo,
                                      dat_saldo=_data(data), val_saldo=_decimal(valor), val_aplicacoes=0,
                                      val_resgates=0, seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status='A'))
    _db().session.commit()
    conferencia.executar(contexto['regra'])


@when("as notificações pendentes são enviadas")
def enviar(contexto):
    from fluxocaixa.services.alertas import notificacoes

    contexto['resumo'] = notificacoes.enviar_pendentes()


@when(parsers.parse('peço o e-mail de teste da regra "{nome}" para "{emails}"'))
def pedir_email_de_teste(contexto, nome, emails):
    from fluxocaixa.services.alertas import notificacoes
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        notificacoes.enviar_teste(nome, emails)
    except RegraNegocioError as erro:
        contexto['erro'] = str(erro)


def _notificacoes(contexto):
    from fluxocaixa.models.motor_alerta import AlertaAviso, AlertaDisparo

    _db().session.expire_all()
    return (AlertaAviso.query.join(AlertaDisparo)
            .filter(AlertaDisparo.seq_regra_alerta == contexto['regra']).all())


@then(parsers.parse('há {n:d} notificações pendentes com o assunto "{assunto}"'))
def pendentes(contexto, n, assunto):
    ns = _notificacoes(contexto)
    assert len(ns) == n and {(x.cod_situacao, x.txt_assunto) for x in ns} == {('PENDENTE', assunto)}


@then(parsers.parse("o resumo do envio traz {enviadas:d} enviada e {falhas:d} falha"))
def resumo(contexto, enviadas, falhas):
    r = contexto['resumo']
    assert (r.enviadas, r.falhas) == (enviadas, falhas)


@then(parsers.parse('as {n:d} notificações estão "{situacao}"'))
def situacao(contexto, n, situacao):
    assert [x.cod_situacao for x in _notificacoes(contexto)] == [situacao] * n


@then(parsers.parse('a ocorrência continua "{situacao}"'))
def ocorrencia(contexto, situacao):
    from fluxocaixa.services.alertas import ocorrencias

    assert ocorrencias.SITUACOES[ocorrencias.nao_normalizada(contexto['regra']).cod_situacao] == situacao


@then(parsers.parse('o histórico da ocorrência mostra "{texto}"'))
def historico(contexto, texto):
    from fluxocaixa.services.alertas import ocorrencias

    o = ocorrencias.nao_normalizada(contexto['regra'])
    assert any(texto in t for _q, _tipo, t in ocorrencias.historico(o))


@then(parsers.parse('a recusa diz "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto.get('erro') == mensagem
