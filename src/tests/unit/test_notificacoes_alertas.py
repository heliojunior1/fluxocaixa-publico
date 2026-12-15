"""Unitários — notificação das ocorrências por e-mail (alertas R20–R24, CH-41c).

Ilha: conta 945/0001/AL41N, regras "AL41N …", relógio em junho/2026. O
servidor SMTP é falso (`smtplib.SMTP` trocado no módulo).
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

BANCO = '945'


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import DomicilioBancario, PosicaoFundo
    from fluxocaixa.models.motor_alerta import (
        AlertaAviso, AlertaDisparo, AlertaCriterio, AlertaDestinatario, AlertaLimiar, AlertaApuracao,
    )

    sessao = _db().session
    sessao.rollback()
    for r in AlertaCriterio.query.filter(AlertaCriterio.nom_regra.like("AL41N%")).all():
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


class _Smtp:
    """Servidor falso: guarda as mensagens; `falhas` levanta nas próximas N."""
    enviadas: list = []
    falhas = 0
    chamadas: list = []

    def __init__(self, host, porta, timeout=None):
        _Smtp.chamadas.append(('conectar', host, porta, timeout))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        _Smtp.chamadas.append(('starttls',))
        _Smtp.contexto = context

    def login(self, usuario, senha):
        _Smtp.chamadas.append(('login', usuario, senha))

    def send_message(self, mensagem):
        if _Smtp.falhas:
            _Smtp.falhas -= 1
            raise OSError(f"recusado para {mensagem['To']}")
        _Smtp.enviadas.append(mensagem)


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.services.alertas import indicador_service, notificacoes

    definir_usuario_corrente(1)
    _limpar()
    indicador_service.garantir_catalogo()
    conta = DomicilioBancario(cod_banco=BANCO, num_agencia='0001', num_conta='AL41N', ind_status='A')
    _db().session.add(conta)
    _db().session.commit()
    relogio_fixo(datetime(2026, 6, 15, 12, tzinfo=timezone.utc))
    _Smtp.enviadas, _Smtp.falhas, _Smtp.chamadas = [], 0, []
    monkeypatch.setattr(notificacoes.smtplib, 'SMTP', _Smtp)
    for nome, valor in (('ALERTA_EMAIL_HABILITADO', 'true'), ('SMTP_HOST', 'smtp.exemplo.test'),
                        ('ALERTA_EMAIL_REMETENTE', 'alertas@exemplo.test'), ('SMTP_PORT', '2525'),
                        ('SMTP_USUARIO', 'conta'), ('SMTP_SENHA', 'segredo-de-teste')):
        monkeypatch.setenv(nome, valor)
    for nome in ('SMTP_STARTTLS', 'ALERTA_EMAIL_NOME_REMETENTE', 'ALERTA_URL_TELA'):
        monkeypatch.delenv(nome, raising=False)
    yield {'conta': conta.seq_conta, 'fixar': relogio_fixo, 'env': monkeypatch}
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


def _regra(ilha, nome="AL41N caixa", **kw):
    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.services.alertas import regras

    dados = {'nom_regra': nome, 'seq_conta': ilha['conta'], 'cod_operador': 'MENOR', 'cod_forma_comparacao': 'V',
             'seq_indicador_alerta': AlertaMetrica.query.filter_by(cod_indicador='SALDO_CONTA').one()
             .seq_indicador_alerta, 'val_referencia': '1000', 'cod_periodicidade': 'D', 'num_severidade': '3',
             'emails': 'b@exemplo.test, a@exemplo.test'}
    dados.update(kw)
    return regras.criar(dados)


def _notificacoes(regra=None):
    from fluxocaixa.models.motor_alerta import AlertaAviso, AlertaDisparo

    _db().session.expire_all()
    consulta = AlertaAviso.query.join(AlertaDisparo)
    if regra is not None:
        consulta = consulta.filter(AlertaDisparo.seq_regra_alerta == regra.seq_regra_alerta)
    return consulta.order_by(AlertaAviso.seq_notificacao_alerta).all()


def _conferir(ilha, dia, mes=6):
    from fluxocaixa.models.motor_alerta import AlertaCriterio
    from fluxocaixa.services.alertas import conferencia

    _hoje(ilha, dia, mes)
    AlertaCriterio.query.filter(AlertaCriterio.nom_regra.like("AL41N%"), AlertaCriterio.ind_status == 'A') \
        .update({'dat_proxima_conferencia': date(2026, mes, dia)}, synchronize_session=False)
    _db().session.commit()
    return conferencia.conferir()


# ------------------------------------------------------------------ registro

def test_abertura_registra_uma_por_destinatario(ilha):
    regra = _regra(ilha)
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    ns = _notificacoes(regra)
    assert [(n.txt_email, n.cod_motivo, n.cod_situacao, n.num_tentativas) for n in ns] == [
        ('a@exemplo.test', 'N', 'PENDENTE', 0), ('b@exemplo.test', 'N', 'PENDENTE', 0)]
    assert {n.txt_assunto for n in ns} == {"[Fluxo de Caixa] Crítico: AL41N caixa"}


def test_regra_sem_destinatario_nao_registra(ilha):
    regra = _regra(ilha, emails='')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    assert _notificacoes(regra) == []


def test_envio_desligado_nasce_nao_enviada(ilha):
    ilha['env'].setenv('ALERTA_EMAIL_HABILITADO', 'false')
    regra = _regra(ilha, emails='a@exemplo.test')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    [n] = _notificacoes(regra)
    assert (n.cod_situacao, n.txt_erro) == ('NAO_ENVIADA', "Envio de e-mail desligado na configuração do ambiente.")


@pytest.mark.parametrize("repeticao, motivos", [
    ('P', ['N']), ('S', ['N', 'C', 'C']), ('7', ['N', 'C']),
])
def test_politica_de_repeticao(ilha, repeticao, motivos):
    regra = _regra(ilha, emails='a@exemplo.test', cod_repeticao_aviso=repeticao)
    for dia in (15, 16, 22):                                     # 22 − 15 = 7 dias
        _saldo(ilha, dia, '1')
        _conferir(ilha, dia)
    assert [n.cod_motivo for n in _notificacoes(regra)] == motivos
    if repeticao != 'P':
        assert _notificacoes(regra)[-1].txt_assunto == "[Fluxo de Caixa] Continua: AL41N caixa"


def test_sete_dias_antes_do_prazo_nao_avisa(ilha):
    regra = _regra(ilha, emails='a@exemplo.test', cod_repeticao_aviso='7')
    for dia in (15, 21):                                         # 6 dias
        _saldo(ilha, dia, '1')
        _conferir(ilha, dia)
    assert [n.cod_motivo for n in _notificacoes(regra)] == ['N']


@pytest.mark.parametrize("avisa, motivos", [('S', ['N', 'Z']), ('N', ['N'])])
def test_aviso_de_normalizacao(ilha, avisa, motivos):
    regra = _regra(ilha, emails='a@exemplo.test', ind_avisa_normalizacao=avisa)
    _saldo(ilha, 15, '1')
    _conferir(ilha, 15)
    _saldo(ilha, 16, '5000')
    _conferir(ilha, 16)
    ns = _notificacoes(regra)
    assert [n.cod_motivo for n in ns] == motivos
    if avisa == 'S':
        assert ns[-1].txt_assunto == "[Fluxo de Caixa] Normalizado: AL41N caixa"


# ------------------------------------------------------------------ envio

def test_envio_uma_mensagem_por_destinatario_e_sem_reenvio(ilha):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha)
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    resumo = notificacoes.enviar_pendentes()
    assert (resumo.enviadas, resumo.falhas) == (2, 0)
    assert [m['To'] for m in _Smtp.enviadas] == ['a@exemplo.test', 'b@exemplo.test']
    m = _Smtp.enviadas[0]
    assert m['Subject'] == "[Fluxo de Caixa] Crítico: AL41N caixa"
    assert m['From'] == "Fluxo de Caixa <alertas@exemplo.test>"
    assert not list(m.iter_attachments())
    corpo = m.get_body(('html',)).get_content()
    assert "Nova ocorrência de alerta" in corpo and "R$ 800,00" in corpo and "R$ 1.000,00" in corpo
    assert "15/06/2026" in corpo and "Fluxo de Caixa &gt; Alertas" in corpo
    assert ('conectar', 'smtp.exemplo.test', 2525, 10) in _Smtp.chamadas
    assert ('starttls',) in _Smtp.chamadas and ('login', 'conta', 'segredo-de-teste') in _Smtp.chamadas
    ns = _notificacoes(regra)
    assert {(n.cod_situacao, n.num_tentativas, n.txt_erro) for n in ns} == {('ENVIADA', 1, None)}
    assert all(n.dat_envio == datetime(2026, 6, 15, 9, 0) for n in ns)
    assert notificacoes.enviar_pendentes().enviadas == 0      # repetição não duplica
    assert len(_Smtp.enviadas) == 2


def test_falha_nova_tentativa_e_desistencia(ilha):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha, emails='a@exemplo.test')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    _Smtp.falhas = 1
    r = notificacoes.enviar_pendentes()
    assert (r.enviadas, r.falhas, r.desistidas) == (0, 1, 0)
    [n] = _notificacoes(regra)
    assert (n.cod_situacao, n.num_tentativas) == ('FALHOU', 1)
    assert n.txt_erro == "Não foi possível enviar o e-mail: recusado para (endereço omitido)"
    from fluxocaixa.services.alertas import ocorrencias

    assert ocorrencias.nao_normalizada(regra.seq_regra_alerta).cod_situacao == 'A'   # ocorrência intacta
    assert notificacoes.enviar_pendentes().enviadas == 1
    [n] = _notificacoes(regra)
    assert (n.cod_situacao, n.num_tentativas, n.txt_erro) == ('ENVIADA', 2, None)


def test_tres_falhas_desiste(ilha):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha, emails='a@exemplo.test')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    _Smtp.falhas = 5
    resumos = [notificacoes.enviar_pendentes() for _ in range(4)]
    assert [(r.falhas, r.desistidas) for r in resumos] == [(1, 0), (1, 0), (1, 1), (0, 0)]
    [n] = _notificacoes(regra)
    assert (n.cod_situacao, n.num_tentativas) == ('DESISTIDA', 3)


def test_servidor_nao_configurado_e_destinatario_que_saiu(ilha):
    from fluxocaixa.services.alertas import notificacoes, regras

    regra = _regra(ilha)
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    ilha['env'].delenv('SMTP_HOST')
    r = notificacoes.enviar_pendentes()
    assert (r.falhas, r.enviadas) == (1, 0)
    # servidor fora: o lote para na primeira; a outra fica na fila sem gastar tentativa
    assert [(n.txt_erro, n.num_tentativas, n.cod_situacao) for n in _notificacoes(regra)] == [
        ("O servidor de e-mail não está configurado neste ambiente.", 1, 'FALHOU'), (None, 0, 'PENDENTE')]
    ilha['env'].setenv('SMTP_HOST', 'smtp.exemplo.test')
    dados = {'nom_regra': 'AL41N caixa', 'seq_conta': ilha['conta'], 'seq_indicador_alerta':
             regra.seq_indicador_alerta, 'cod_operador': 'MENOR', 'cod_forma_comparacao': 'V',
             'val_referencia': '1000', 'cod_periodicidade': 'D', 'num_severidade': '3', 'emails': 'a@exemplo.test'}
    regras.alterar(regra.seq_regra_alerta, dados)
    r = notificacoes.enviar_pendentes()
    assert (r.enviadas, r.nao_enviadas) == (1, 1)
    saiu = [n for n in _notificacoes(regra) if n.txt_email == 'b@exemplo.test'][0]
    assert (saiu.cod_situacao, saiu.txt_erro, saiu.num_tentativas) == \
        ('NAO_ENVIADA', "O destinatário não está mais na regra.", 0)


def test_desligado_na_hora_do_envio(ilha):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha, emails='a@exemplo.test')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    ilha['env'].setenv('ALERTA_EMAIL_HABILITADO', 'false')
    assert notificacoes.enviar_pendentes().nao_enviadas == 1
    [n] = _notificacoes(regra)
    assert (n.cod_situacao, n.txt_erro, n.num_tentativas) == ('NAO_ENVIADA', notificacoes.ENVIO_DESLIGADO, 0)
    assert _Smtp.enviadas == []


def test_erro_inesperado_nao_trava_a_fila(ilha, monkeypatch):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha)
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    original = notificacoes.corpo_da_ocorrencia
    chamadas = []

    def corpo(ocorrencia, motivo):
        chamadas.append(1)
        if len(chamadas) == 1:
            raise KeyError("dado ruim de x@y.com")
        return original(ocorrencia, motivo)

    monkeypatch.setattr(notificacoes, 'corpo_da_ocorrencia', corpo)
    r = notificacoes.enviar_pendentes()
    assert (r.enviadas, r.falhas) == (1, 1)
    primeira = _notificacoes(regra)[0]
    assert (primeira.cod_situacao, primeira.num_tentativas) == ('FALHOU', 1)
    assert primeira.txt_erro == "'dado ruim de (endereço omitido)'"


def test_sem_starttls_sem_login_nome_e_url(ilha):
    from fluxocaixa.services.alertas import notificacoes

    for nome, valor in (('SMTP_STARTTLS', 'false'), ('SMTP_USUARIO', ''), ('ALERTA_EMAIL_NOME_REMETENTE', 'Tesouro'),
                        ('ALERTA_URL_TELA', 'https://exemplo.test/alertas?a=1&b=2')):
        ilha['env'].setenv(nome, valor)
    regra = _regra(ilha, emails='a@exemplo.test', nom_regra='AL41N <script>')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    notificacoes.enviar_pendentes()
    assert not any(c[0] in ('starttls', 'login') for c in _Smtp.chamadas)
    m = _Smtp.enviadas[0]
    assert m['From'] == "Tesouro <alertas@exemplo.test>"
    corpo = m.get_body(('html',)).get_content()
    assert '<a href="https://exemplo.test/alertas?a=1&amp;b=2">' in corpo
    assert 'AL41N &lt;script&gt;' in corpo and '<script>' not in corpo
    assert regra.nom_regra == 'AL41N <script>'


def test_corpo_de_normalizacao_continua_e_gerencial():
    from types import SimpleNamespace as NS

    from fluxocaixa.services.alertas import notificacoes

    o = NS(regra=NS(nom_regra='R', indicador=NS(cod_unidade='PERCENTUAL', cod_categoria='LIMITES')),
           num_severidade=1, txt_mensagem='m', val_apurado=Decimal('47'), val_referencia=Decimal('46.55'),
           dat_referencia=None)
    for motivo, titulo in (('Z', "A regra voltou ao limite"), ('C', "A regra continua violada"),
                           ('N', "Nova ocorrência de alerta")):
        corpo = notificacoes.corpo_da_ocorrencia(o, motivo)
        assert titulo in corpo and "Informativo" in corpo and "46,55%" in corpo and "—" in corpo
        assert notificacoes.AVISO_GERENCIAL in corpo
    o.regra.indicador.cod_categoria = 'CAIXA'
    assert notificacoes.AVISO_GERENCIAL not in notificacoes.corpo_da_ocorrencia(o, 'N')


# ------------------------------------------------------------------ teste e histórico

def test_email_de_teste(ilha):
    from fluxocaixa.services.alertas import notificacoes
    from fluxocaixa.services.validacao import ConflitoError, RegraNegocioError

    assert notificacoes.enviar_teste('  Minha regra ', 'x@exemplo.test;y@exemplo.test') == 2
    assert [m['Subject'] for m in _Smtp.enviadas] == ["[Fluxo de Caixa] TESTE: Minha regra"] * 2
    assert "Nenhuma ocorrência foi registrada." in _Smtp.enviadas[0].get_body(('html',)).get_content()
    notificacoes.enviar_teste('', 'x@exemplo.test')
    assert _Smtp.enviadas[-1]['Subject'] == "[Fluxo de Caixa] TESTE: regra sem nome"
    with pytest.raises(RegraNegocioError, match="^Informe ao menos um destinatário.$"):
        notificacoes.enviar_teste('R', '')
    with pytest.raises(RegraNegocioError, match="^E-mail inválido: sem-arroba.$"):
        notificacoes.enviar_teste('R', 'sem-arroba')
    _Smtp.falhas = 1
    with pytest.raises(ConflitoError, match="^Não foi possível enviar o e-mail: recusado para"):
        notificacoes.enviar_teste('R', 'x@exemplo.test')
    ilha['env'].setenv('ALERTA_EMAIL_HABILITADO', 'false')
    with pytest.raises(ConflitoError, match="^O envio de e-mail está desligado neste ambiente.$"):
        notificacoes.enviar_teste('R', 'x@exemplo.test')


def test_historico_com_os_emails(ilha):
    from fluxocaixa.services.alertas import notificacoes, ocorrencias

    regra = _regra(ilha, emails='a@exemplo.test')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    _Smtp.falhas = 1
    notificacoes.enviar_pendentes()
    o = ocorrencias.nao_normalizada(regra.seq_regra_alerta)
    textos = [t for _q, tipo, t in ocorrencias.historico(o) if tipo == 'EMAIL']
    assert textos == ['E-mail "[Fluxo de Caixa] Crítico: AL41N caixa" para a@exemplo.test: falhou '
                      '(Não foi possível enviar o e-mail: recusado para (endereço omitido)).']
    notificacoes.enviar_pendentes()
    textos = [t for _q, tipo, t in ocorrencias.historico(o) if tipo == 'EMAIL']
    assert textos == ['E-mail "[Fluxo de Caixa] Crítico: AL41N caixa" para a@exemplo.test: enviada.']
    ilha['env'].setenv('ALERTA_EMAIL_HABILITADO', 'false')
    _saldo(ilha, 16, '1')
    from fluxocaixa.models.motor_alerta import AlertaCriterio

    AlertaCriterio.query.filter_by(seq_regra_alerta=regra.seq_regra_alerta).update({'cod_repeticao_aviso': 'S'})
    _db().session.commit()
    _conferir(ilha, 16)
    textos = [t for _q, tipo, t in ocorrencias.historico(o) if tipo == 'EMAIL']
    assert textos[-1] == ('E-mail "[Fluxo de Caixa] Continua: AL41N caixa" para a@exemplo.test: '
                          'não enviada (envio desligado).')


def test_rotas_enviar_pendentes_e_email_de_teste(ilha, client):
    _regra(ilha, emails='a@exemplo.test')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    r = client.post('/alertas/notificacoes/enviar', follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'].endswith('/alertas/painel')
    assert len(_Smtp.enviadas) == 1
    r = client.post('/alertas/email-teste', data={'nom_regra': 'X', 'emails': 'z@exemplo.test'})
    assert r.status_code == 200 and r.json() == {'mensagem': "E-mail de teste enviado a 1 destinatário(s)."}
    ilha['env'].setenv('ALERTA_EMAIL_HABILITADO', 'false')
    r = client.post('/alertas/email-teste', data={'nom_regra': 'X', 'emails': 'z@exemplo.test'},
                    headers={'accept': 'application/json'})
    assert r.status_code == 409 and r.json()['detail'] == "O envio de e-mail está desligado neste ambiente."
    assert 'enviar-pendentes' in client.get('/alertas/painel').text
    assert 'regra-email-teste' in client.get('/alertas/novo').text


def test_job_confere_e_depois_envia(ilha, monkeypatch):
    from fluxocaixa.extracao import scheduler
    from fluxocaixa.services.alertas import conferencia, notificacoes

    ordem = []
    monkeypatch.setattr(conferencia, 'conferir', lambda: ordem.append('conferir') or (_ for _ in ()).throw(
        RuntimeError("conferência")))
    monkeypatch.setattr(notificacoes, 'enviar_pendentes', lambda: ordem.append('enviar'))
    scheduler._executar_conferencia_alertas()
    assert ordem == ['conferir', 'enviar']                     # a falha da conferência não impede o envio
    monkeypatch.setattr(notificacoes, 'enviar_pendentes', lambda: (_ for _ in ()).throw(RuntimeError("envio")))
    scheduler._executar_conferencia_alertas()                  # não propaga


def test_sem_permissao_de_enviar(ilha, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL41N_CONS"
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL41N", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    for codigo in ("alerta.consultar", "alerta.incluir", "dashboard.exibir"):
        p = Permissao.query.filter_by(cod_permissao=codigo).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    assert tc.post('/alertas/notificacoes/enviar').status_code == 403
    assert tc.post('/alertas/email-teste', data={'emails': 'z@exemplo.test'}).status_code == 403
    assert 'regra-email-teste' not in tc.get('/alertas/novo').text
    assert 'enviar-pendentes' not in tc.get('/alertas/painel').text


def test_desligado_por_padrao_e_sem_remetente(ilha):
    from fluxocaixa.services.alertas import notificacoes

    ilha['env'].delenv('ALERTA_EMAIL_HABILITADO')
    assert notificacoes.habilitado() is False
    for valor, esperado in (('true', True), ('SIM', True), ('1', True), ('nao', False), ('  ', False)):
        ilha['env'].setenv('ALERTA_EMAIL_HABILITADO', valor)
        assert notificacoes.habilitado() is esperado
    ilha['env'].delenv('ALERTA_EMAIL_REMETENTE')
    with pytest.raises(notificacoes.FalhaDeEnvio, match="^O servidor de e-mail não está configurado neste ambiente.$"):
        notificacoes.enviar('a@exemplo.test', 's', '<p>x</p>')


def test_ja_enviada_nao_e_tratada_de_novo(ilha):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha, emails='a@exemplo.test')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    notificacoes.enviar_pendentes()
    [n] = _notificacoes(regra)
    assert notificacoes._tratar(n.seq_notificacao_alerta) is None
    assert len(_Smtp.enviadas) == 1


def test_erro_longo_truncado_em_500(ilha):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha, emails='a@exemplo.test')
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    original = _Smtp.send_message
    _Smtp.send_message = lambda self, m: (_ for _ in ()).throw(OSError("x" * 900))
    try:
        notificacoes.enviar_pendentes()
    finally:
        _Smtp.send_message = original
    [n] = _notificacoes(regra)
    assert len(n.txt_erro) == 500 and n.txt_erro.startswith("Não foi possível enviar o e-mail: xxx")


def test_historico_do_destinatario_que_saiu_e_hora_do_envio(ilha):
    from fluxocaixa.services.alertas import notificacoes, ocorrencias, regras

    regra = _regra(ilha)
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    regras.alterar(regra.seq_regra_alerta, {
        'nom_regra': 'AL41N caixa', 'seq_conta': ilha['conta'], 'seq_indicador_alerta': regra.seq_indicador_alerta,
        'cod_operador': 'MENOR', 'cod_forma_comparacao': 'V', 'val_referencia': '1000', 'cod_periodicidade': 'D',
        'num_severidade': '3', 'emails': 'a@exemplo.test'})
    ilha['fixar'](datetime(2026, 6, 15, 18, 30, tzinfo=timezone.utc))
    notificacoes.enviar_pendentes()
    o = ocorrencias.nao_normalizada(regra.seq_regra_alerta)
    emails = [(q, t) for q, tipo, t in ocorrencias.historico(o) if tipo == 'EMAIL']
    assert emails == [   # em ordem de data: o registro da b (09:00) antes do envio da a (15:30)
        (_notificacoes(regra)[1].dat_inclusao,
         'E-mail "[Fluxo de Caixa] Crítico: AL41N caixa" para b@exemplo.test: não enviada '
         '(O destinatário não está mais na regra.).'),
        (datetime(2026, 6, 15, 15, 30), 'E-mail "[Fluxo de Caixa] Crítico: AL41N caixa" para a@exemplo.test: enviada.'),
    ]



# ------------------------------------------------------------------ revisão (41c)

def test_quebra_de_linha_no_nome_nao_vira_cabecalho(ilha, client):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha, emails='a@exemplo.test', nom_regra='AL41N a\r\nBcc: evil@exemplo.test')
    assert regra.nom_regra == 'AL41N a Bcc: evil@exemplo.test'
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    assert notificacoes.enviar_pendentes().enviadas == 1
    m = _Smtp.enviadas[0]
    assert m['Subject'] == "[Fluxo de Caixa] Crítico: AL41N a Bcc: evil@exemplo.test" and m['Bcc'] is None
    r = client.post('/alertas/email-teste', data={'nom_regra': 'X\nY', 'emails': 'z@exemplo.test'})
    assert r.status_code == 200 and _Smtp.enviadas[-1]['Subject'] == "[Fluxo de Caixa] TESTE: X Y"
    ilha['env'].setenv('ALERTA_EMAIL_NOME_REMETENTE', 'Tesouro\nBcc: x@y.z')
    notificacoes.enviar_teste('R', 'z@exemplo.test')
    assert _Smtp.enviadas[-1]['From'] == '"Tesouro Bcc: x@y.z" <alertas@exemplo.test>'   # nome entre aspas
    assert notificacoes.uma_linha(None) == '' and notificacoes.uma_linha(' a \t b ') == 'a b'


def test_starttls_confere_o_certificado(ilha):
    import ssl

    from fluxocaixa.services.alertas import notificacoes

    notificacoes.enviar('a@exemplo.test', 's', '<p>x</p>')
    assert _Smtp.contexto.verify_mode == ssl.CERT_REQUIRED and _Smtp.contexto.check_hostname
    assert ('conectar', 'smtp.exemplo.test', 2525, notificacoes.TIMEOUT_SMTP) in _Smtp.chamadas


@pytest.mark.parametrize("porta", ['abc', '0', '70000', ''])
def test_porta_invalida_e_configuracao(ilha, porta):
    from fluxocaixa.services.alertas import notificacoes

    ilha['env'].setenv('SMTP_PORT', porta)
    if porta == '':
        notificacoes.enviar('a@exemplo.test', 's', '<p>x</p>')          # vazia: padrão 587
        assert ('conectar', 'smtp.exemplo.test', 587, notificacoes.TIMEOUT_SMTP) in _Smtp.chamadas
        return
    with pytest.raises(notificacoes.FalhaDeEnvio, match="^O servidor de e-mail não está configurado neste ambiente.$"):
        notificacoes.enviar('a@exemplo.test', 's', '<p>x</p>')


def test_servidor_fora_para_o_lote_mas_falha_de_destinatario_nao(ilha):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha)
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    original = _Smtp.login
    _Smtp.login = lambda self, u, s: (_ for _ in ()).throw(OSError("autenticação recusada"))
    try:
        r = notificacoes.enviar_pendentes()
    finally:
        _Smtp.login = original
    assert (r.falhas, r.enviadas) == (1, 0)
    assert [n.cod_situacao for n in _notificacoes(regra)] == ['FALHOU', 'PENDENTE']
    _Smtp.falhas = 1                                           # recusa de UM destinatário: o lote segue
    r = notificacoes.enviar_pendentes()
    assert (r.falhas, r.enviadas) == (1, 1)


def test_um_envio_por_vez(ilha):
    from fluxocaixa.services.alertas import notificacoes
    from fluxocaixa.services.validacao import ConflitoError

    assert notificacoes._TRAVA_ENVIO.acquire(blocking=False)
    try:
        with pytest.raises(ConflitoError, match="^O envio das notificações já está em andamento"):
            notificacoes.enviar_pendentes()
    finally:
        notificacoes._TRAVA_ENVIO.release()
    assert notificacoes.enviar_pendentes().enviadas == 0      # trava liberada


def test_assunto_truncado_em_200(ilha):
    from types import SimpleNamespace as NS

    from fluxocaixa.services.alertas import notificacoes

    a = notificacoes.assunto(NS(num_severidade=2), 'N', NS(nom_regra='x' * 300))
    assert len(a) == 200 and a.startswith("[Fluxo de Caixa] Atenção: xxx")


def test_falha_ao_registrar_a_falha_nao_trava(ilha, monkeypatch):
    from fluxocaixa.services.alertas import notificacoes

    regra = _regra(ilha)
    _saldo(ilha, 15, '800')
    _conferir(ilha, 15)
    monkeypatch.setattr(notificacoes, '_tratar', lambda seq: (_ for _ in ()).throw(KeyError("x")))
    monkeypatch.setattr(notificacoes.relogio, 'agora', lambda: (_ for _ in ()).throw(RuntimeError("y")))
    original_get = notificacoes.db.session.get
    monkeypatch.setattr(notificacoes.db.session, 'get', lambda *a: (_ for _ in ()).throw(RuntimeError("banco")))
    r = notificacoes.enviar_pendentes()
    monkeypatch.setattr(notificacoes.db.session, 'get', original_get)
    assert (r.enviadas, r.falhas) == (0, 0)
    assert regra is not None


def test_job_desfaz_a_sobra_da_conferencia_antes_do_envio(ilha, monkeypatch):
    from fluxocaixa.extracao import scheduler
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.services.alertas import conferencia, notificacoes

    def conferir_quebrado():
        _db().session.add(DomicilioBancario(cod_banco=BANCO, num_agencia='9', num_conta='SOBRA', ind_status='A'))
        raise RuntimeError("conferência")

    monkeypatch.setattr(conferencia, 'conferir', conferir_quebrado)
    monkeypatch.setattr(notificacoes, 'enviar_pendentes', lambda: _db().session.commit())
    scheduler._executar_conferencia_alertas()
    assert DomicilioBancario.query.filter_by(num_conta='SOBRA').count() == 0
