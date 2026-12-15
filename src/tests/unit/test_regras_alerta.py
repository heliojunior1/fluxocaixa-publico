"""Motor de alertas — regras e indicadores (alertas R1–R9, CH-41a).

Funções puras e telas. Ilha das telas: conta 942/0001/AL41U, regras e
indicadores "AL41U …".
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from fluxocaixa.services.alertas import calendario, catalogo
from fluxocaixa.services.alertas.formatador import formatar


# ------------------------------------------------------------- calendário

@pytest.mark.parametrize("periodicidade, dia, inicio, esperado", [
    ('D', None, date(2026, 6, 15), date(2026, 6, 15)),
    ('S', 1, date(2026, 6, 15), date(2026, 6, 15)),        # segunda é segunda
    ('S', 5, date(2026, 6, 15), date(2026, 6, 19)),        # próxima sexta
    ('S', 1, date(2026, 6, 16), date(2026, 6, 22)),        # passou da segunda
    ('M', 20, date(2026, 6, 15), date(2026, 6, 20)),
    ('M', 10, date(2026, 6, 15), date(2026, 7, 10)),
    ('M', 15, date(2026, 6, 15), date(2026, 6, 15)),
    ('M', 5, date(2026, 12, 20), date(2027, 1, 5)),
    ('Q', None, date(2026, 6, 15), date(2026, 9, 1)),
    ('Q', None, date(2026, 5, 1), date(2026, 5, 1)),
    ('Q', None, date(2026, 9, 2), date(2027, 1, 1)),
])
def test_primeira_conferencia(periodicidade, dia, inicio, esperado):
    assert calendario.primeira_a_partir_de(periodicidade, dia, inicio) == esperado


def test_proxima_depois_de_e_anteriores():
    assert calendario.proxima_depois_de('D', None, date(2026, 6, 15)) == date(2026, 6, 16)
    assert calendario.proxima_depois_de('M', 15, date(2026, 6, 15)) == date(2026, 7, 15)
    assert calendario.anteriores('D', date(2026, 6, 15))[:2] == [date(2026, 6, 14), date(2026, 6, 13)]
    assert calendario.anteriores('S', date(2026, 6, 15))[0] == date(2026, 6, 8)
    assert calendario.anteriores('M', date(2026, 3, 31)) == [
        date(2026, 2, 28), date(2026, 1, 31), date(2025, 12, 31), date(2025, 11, 30),
        date(2025, 10, 31), date(2025, 9, 30)]
    assert calendario.anteriores('Q', date(2024, 6, 30))[:2] == [date(2024, 2, 29), date(2023, 10, 30)]
    assert len(calendario.anteriores('D', date(2026, 6, 15))) == 6


# ------------------------------------------------------------- formatação

@pytest.mark.parametrize("valor, unidade, texto", [
    (Decimal('1234.56'), 'REAIS', 'R$ 1.234,56'), (Decimal('-5'), 'REAIS', 'R$ -5,00'), (Decimal('-0.001'), 'REAIS', 'R$ 0,00'), (Decimal('-1'), 'DIAS', '-1 dia'), (Decimal('1234'), 'QUANTIDADE', '1.234'),
    (Decimal('12.345'), 'PERCENTUAL', '12,35%'), (Decimal('1'), 'DIAS', '1 dia'),
    (Decimal('3'), 'DIAS', '3 dias'), (Decimal('7.6'), 'QUANTIDADE', '8'), (None, 'REAIS', '—'),
    (Decimal('1000000'), 'REAIS', 'R$ 1.000.000,00'),
])
def test_formatar(valor, unidade, texto):
    assert formatar(valor, unidade) == texto


# ------------------------------------------------------------- catálogo e e-mails

def test_sugestao_por_esfera(monkeypatch):
    monkeypatch.delenv("ESFERA_ENTE", raising=False)
    assert catalogo.esfera_do_ente() == 'estadual'
    assert catalogo.sugestao('PESSOAL_RCL') == {'limite': '46.55', 'operador': 'MAIOR_IGUAL',
                                                'texto_legal': catalogo.SUGESTOES['PESSOAL_RCL']['estadual'][2]}
    monkeypatch.setenv("ESFERA_ENTE", "MUNICIPAL ")
    assert catalogo.sugestao('MIN_SAUDE')['limite'] == '15.00'
    monkeypatch.setenv("ESFERA_ENTE", "qualquer")
    assert catalogo.esfera_do_ente() == 'estadual'
    assert catalogo.sugestao('IPCA_12M') is None
    assert catalogo.alvo_do_indicador('SALDO_CONTA') == 'CONTA'
    assert catalogo.alvo_do_indicador('FUNDO_PEND') is None


def test_normalizar_emails():
    from fluxocaixa.services.alertas.regras import normalizar_emails
    from fluxocaixa.services.validacao import RegraNegocioError

    assert normalizar_emails(None) == []
    assert normalizar_emails("A@B.COM; c@d.org,\n a@b.com") == ['a@b.com', 'c@d.org']
    assert normalizar_emails(['x@y.com']) == ['x@y.com']
    for ruim in ('sem-arroba', 'a@b', 'a@@b.com', 'x' * 250 + '@b.com', '<img/src=x>@x.com', 'a@b..c', 'x@y.z'):
        with pytest.raises(RegraNegocioError, match=r"^E-mail inválido: "):
            normalizar_emails(ruim)


# ------------------------------------------------------------- avaliação

class _Indicador(SimpleNamespace):
    pass


def _regra(**kw):
    base = dict(dat_inicio_vigencia=None, dat_fim_vigencia=None, cod_forma_comparacao='V',
                val_referencia=Decimal('100'), metas=[], seq_conta=None, seq_grupo_conta=None, seq_fundo=None,
                cod_rubrica_raiz=None, seq_simulador_cenario=None, cod_versao_cenario=None, seq_fonte_extracao=None,
                cod_operador='MENOR',
                indicador=_Indicador(cod_origem_valor='C', cod_indicador='X'))
    base.update(kw)
    return SimpleNamespace(**base)


@pytest.mark.parametrize("operador, apurado, violada", [
    ('MENOR', '99.99', True), ('MENOR', '100', False), ('MENOR_IGUAL', '100', True),
    ('MAIOR', '100', False), ('MAIOR', '100.01', True), ('MAIOR_IGUAL', '100', True),
    ('MAIOR_IGUAL', '99.99', False),
])
def test_avaliar_compara_pelo_operador(monkeypatch, operador, apurado, violada):
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.alertas.indicadores import Apuracao

    monkeypatch.setattr(regras, 'apurar', lambda *a: Apuracao(Decimal(apurado), date(2026, 6, 1), []))
    r = regras.avaliar(_regra(cod_operador=operador), date(2026, 6, 15))
    assert r['resultado'] == (regras.VIOLADA if violada else regras.DENTRO)


def test_avaliar_vigencia_meta_e_sem_dado(monkeypatch):
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.alertas.indicadores import Apuracao, SemDado

    monkeypatch.setattr(regras, 'apurar', lambda *a: Apuracao(Decimal('50'), date(2026, 6, 1), []))
    dia = date(2026, 6, 15)
    assert regras.avaliar(_regra(dat_inicio_vigencia=date(2026, 6, 16)), dia)['resultado'] == regras.FORA_DA_VIGENCIA
    assert regras.avaliar(_regra(dat_fim_vigencia=date(2026, 6, 14)), dia)['resultado'] == regras.FORA_DA_VIGENCIA
    assert regras.avaliar(_regra(dat_inicio_vigencia=dia, dat_fim_vigencia=dia), dia)['resultado'] == regras.VIOLADA
    metas = [SimpleNamespace(dat_meta=date(2026, 6, 1), val_meta=Decimal('10')),
             SimpleNamespace(dat_meta=date(2026, 6, 10), val_meta=Decimal('60')),
             SimpleNamespace(dat_meta=date(2026, 7, 1), val_meta=Decimal('1'))]
    r = regras.avaliar(_regra(cod_forma_comparacao='M', metas=metas), dia)
    assert (r['resultado'], r['referencia'], r['meta']) == (regras.VIOLADA, Decimal('60'), date(2026, 6, 10))
    assert regras.avaliar(_regra(cod_forma_comparacao='M', metas=metas), date(2026, 5, 31))['resultado'] \
        == regras.ANTES_DA_META
    monkeypatch.setattr(regras, 'apurar', lambda *a: SemDado('sem saldo carregado'))
    assert regras.avaliar(_regra(), dia) == {'resultado': regras.SEM_DADO, 'motivo': 'sem saldo carregado'}


def test_avaliar_ipca_sem_valor_e_com_valor(app, monkeypatch):
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.alertas.indicadores import Apuracao, SemDado

    chamadas = []

    def falso(indicador, alvo, data):
        chamadas.append(getattr(indicador, 'cod_indicador', None))
        if getattr(indicador, 'cod_indicador', None) == 'IPCA_12M':
            return SemDado('sem valor informado') if len(chamadas) < 3 else Apuracao(Decimal('4.5'), data, [])
        return Apuracao(Decimal('5'), data, [])

    monkeypatch.setattr(regras, 'apurar', falso)
    r = regras.avaliar(_regra(cod_forma_comparacao='I', cod_operador='MAIOR'), date(2026, 6, 15))
    assert r == {'resultado': regras.SEM_DADO, 'motivo': 'sem valor informado para o IPCA de 12 meses'}
    r = regras.avaliar(_regra(cod_forma_comparacao='I', cod_operador='MAIOR'), date(2026, 6, 15))
    assert (r['resultado'], r['referencia']) == (regras.VIOLADA, Decimal('4.5'))


# ------------------------------------------------------------- serviços com banco

def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        DomicilioBancario, AlertaMetrica, MetricaApurada, AlertaCriterio, AlertaDestinatario, AlertaLimiar,
        PosicaoFundo,
    )

    sessao = _db().session
    sessao.rollback()
    for r in AlertaCriterio.query.filter(AlertaCriterio.nom_regra.ilike("al41u%")).all():
        AlertaLimiar.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
        AlertaDestinatario.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
        sessao.delete(r)
    sessao.flush()
    for i in AlertaMetrica.query.filter(AlertaMetrica.nom_indicador.ilike("al41u%")).all():
        MetricaApurada.query.filter_by(seq_indicador_alerta=i.seq_indicador_alerta).delete()
        sessao.delete(i)
    for c in DomicilioBancario.query.filter_by(cod_banco='942').all():
        PosicaoFundo.query.filter_by(seq_conta=c.seq_conta).delete()
        sessao.delete(c)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def ilha(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import DomicilioBancario

    definir_usuario_corrente(1)
    _limpar()
    conta = DomicilioBancario(cod_banco='942', num_agencia='0001', num_conta='AL41U', ind_status='A')
    _db().session.add(conta)
    _db().session.commit()
    yield {'conta': conta.seq_conta}
    _limpar()


def _indicador(codigo):
    from fluxocaixa.models import AlertaMetrica

    return AlertaMetrica.query.filter_by(cod_indicador=codigo).one().seq_indicador_alerta


def _dados(nome, **kw):
    dados = {'nom_regra': nome, 'seq_indicador_alerta': _indicador('FUNDO_PEND'), 'cod_operador': 'MAIOR',
             'cod_forma_comparacao': 'V', 'val_referencia': '3', 'cod_periodicidade': 'D', 'num_severidade': '2'}
    dados.update(kw)
    return dados


def test_saldo_conta_janela_de_15_dias_e_conta_inativa(ilha):
    from fluxocaixa.models import DomicilioBancario, PosicaoFundo, CanalSaldo
    from fluxocaixa.services.alertas.indicadores import Alvo, SemDado, saldo_conta
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    fundo = garantir_fundo_geral()
    for dia, valor in ((date(2026, 5, 31), '10'), (date(2026, 6, 1), '20')):
        _db().session.add(PosicaoFundo(seq_conta=ilha['conta'], seq_fundo=fundo.seq_fundo, dat_saldo=dia,
                                          val_saldo=Decimal(valor), val_aplicacoes=0, val_resgates=0,
                                          seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status='A'))
    _db().session.commit()
    alvo = Alvo(seq_conta=ilha['conta'])
    assert saldo_conta(alvo, date(2026, 6, 15)).valor == Decimal('20')     # 01/06 está na janela
    assert saldo_conta(alvo, date(2026, 6, 16)).valor == Decimal('20')     # data − 15 ainda entra
    assert isinstance(saldo_conta(alvo, date(2026, 6, 17)), SemDado)        # 01/06 saiu da janela
    assert saldo_conta(alvo, date(2026, 5, 31)).valor == Decimal('10')
    conta = _db().session.get(DomicilioBancario, ilha['conta'])
    conta.ind_status, conta.dat_inativacao = 'I', date(2026, 6, 10)
    _db().session.commit()
    assert isinstance(saldo_conta(alvo, date(2026, 6, 15)), SemDado)
    # antes da inativação a conta conta (histórico do "testar")
    assert saldo_conta(alvo, date(2026, 6, 9)).valor == Decimal('20')


def test_saldo_fundo_e_fundos_pendentes(ilha):
    from fluxocaixa.models import PosicaoFundo, CanalSaldo
    from fluxocaixa.services.alertas.indicadores import Alvo, SemDado, fundos_pendentes, saldo_fundo
    from fluxocaixa.services.fundo_service import contar_pendentes, garantir_fundo_geral

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    fundo = garantir_fundo_geral()
    _db().session.add(PosicaoFundo(seq_conta=ilha['conta'], seq_fundo=fundo.seq_fundo, dat_saldo=date(2240, 1, 5),
                                      val_saldo=Decimal('7'), val_aplicacoes=0, val_resgates=0,
                                      seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status='A'))
    _db().session.commit()
    r = saldo_fundo(Alvo(seq_fundo=fundo.seq_fundo), date(2240, 1, 10))
    assert r.valor == Decimal('7') and r.data_referencia == date(2240, 1, 5)
    assert isinstance(saldo_fundo(Alvo(seq_fundo=fundo.seq_fundo), date(2240, 1, 30)), SemDado)
    assert fundos_pendentes(Alvo(), date(2026, 1, 1)).valor == Decimal(contar_pendentes())


def test_alvo_que_nao_serve_e_dois_alvos(ilha):
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="^O alvo informado não serve para este indicador.$"):
        regras.validar(_dados("AL41U alvo", seq_conta=ilha['conta']))
    with pytest.raises(RegraNegocioError, match="^Conta bancária não encontrada.$"):
        regras.validar(_dados("AL41U alvo", seq_indicador_alerta=_indicador('SALDO_CONTA'), seq_conta=99999999))
    with pytest.raises(RegraNegocioError, match="^Grupo de contas não encontrado.$"):
        regras.validar(_dados("AL41U alvo", seq_indicador_alerta=_indicador('SALDO_CONTA'), seq_grupo_conta=99999999))
    with pytest.raises(RegraNegocioError, match="^O alvo informado não serve para este indicador.$"):
        regras.validar(_dados("AL41U alvo", seq_indicador_alerta=_indicador('SALDO_CONTA'),
                              seq_conta=ilha['conta'], seq_grupo_conta=1))
    with pytest.raises(RegraNegocioError, match="^Fundo não encontrado.$"):
        regras.validar(_dados("AL41U alvo", seq_indicador_alerta=_indicador('SALDO_FUNDO'), seq_fundo=99999999))


def test_validacoes_restantes(ilha):
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.validacao import RegraNegocioError

    casos = [
        ({'nom_regra': 'x' * 101}, regras.MSG_NOME_LONGO),
        ({'cod_operador': 'IGUAL'}, regras.MSG_OPERADOR),
        ({'cod_periodicidade': 'X'}, regras.MSG_PERIODICIDADE),
        ({'num_severidade': '4'}, regras.MSG_SEVERIDADE),
        ({'cod_forma_comparacao': 'M', 'metas': [{'dat_meta': '2026-01-01', 'val_meta': ''}]},
         regras.MSG_META_INCOMPLETA),
        ({'cod_periodicidade': 'S', 'num_dia_periodicidade': '0'}, regras.MSG_DIA_SEMANA),
        ({'cod_periodicidade': 'M', 'num_dia_periodicidade': ''}, regras.MSG_DIA_MES),
        ({'val_referencia': 'abc'}, "Valor inválido: abc."),
        ({'dat_inicio_vigencia': '31/12'}, "Data inválida: 31/12."),
        ({'cod_rubrica_raiz': '1', 'seq_indicador_alerta': _indicador('FUNDO_PEND')}, regras.MSG_ALVO_NAO_SERVE),
    ]
    for extra, mensagem in casos:
        with pytest.raises(RegraNegocioError) as erro:
            regras.validar(_dados("AL41U val", **extra))
        assert str(erro.value) == mensagem, extra
    # vigência de um dia vale (como a referência); fim antes do início, não
    regras.validar(_dados("AL41U val", dat_inicio_vigencia='2026-06-01', dat_fim_vigencia='2026-06-01'))
    with pytest.raises(RegraNegocioError, match=regras.MSG_VIGENCIA):
        regras.validar(_dados("AL41U val", dat_inicio_vigencia='2026-06-02', dat_fim_vigencia='2026-06-01'))


def test_cenario_sem_versao_publicada(ilha):
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario
    from fluxocaixa.services.validacao import RegraNegocioError

    seq = criar_simulador_cenario(nom_cenario="AL41U cenário", dsc_cenario="x", ano_base=2026, num_periodos=12,
                                  tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='',
                                  config_despesa={}, user_id=1).seq_simulador_cenario
    # o SQLite reaproveita o seq apagado: versões órfãs de outro teste
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao

    for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=seq).all():
        ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
        _db().session.delete(v)
    _db().session.commit()
    try:
        exige = SimpleNamespace(cod_indicador='REC_PREV_REAL')
        with pytest.raises(RegraNegocioError, match=f"^{regras.MSG_CENARIO_SEM_VERSAO}$"):
            regras._validar_cenario(exige, {'seq_simulador_cenario': seq})
        with pytest.raises(RegraNegocioError, match=f"^{regras.MSG_CENARIO_NAO_ENCONTRADO}$"):
            regras._validar_cenario(exige, {'seq_simulador_cenario': '99999999'})
        # B1: indicador que não usa cenário não o guarda
        assert regras._validar_cenario(SimpleNamespace(cod_indicador='FUNDO_PEND'),
                                       {'seq_simulador_cenario': seq, 'cod_versao_cenario': 'P'}) == \
            {'seq_simulador_cenario': None, 'cod_versao_cenario': None}
    finally:
        from fluxocaixa.models import SimuladorCenario

        _db().session.delete(_db().session.get(SimuladorCenario, seq))
        _db().session.commit()


def test_criar_guarda_destinos_e_proxima_respeita_vigencia(ilha, relogio_fixo):
    from datetime import datetime, timezone

    from fluxocaixa.services.alertas import regras

    relogio_fixo(datetime(2026, 6, 15, 12, tzinfo=timezone.utc))
    r = regras.criar(_dados("AL41U destinos", emails="B@x.com, a@x.com", dat_inicio_vigencia='2026-07-02',
                            ind_avisa_normalizacao='on', cod_repeticao_aviso='7', num_severidade='1'))
    assert [d.txt_email for d in r.destinos] == ['a@x.com', 'b@x.com']
    assert r.dat_proxima_conferencia == date(2026, 7, 2)
    assert (r.ind_avisa_normalizacao, r.cod_repeticao_aviso, r.num_severidade) == ('S', '7', 1)
    assert regras.texto(r) == ("Avisar 2 destinatário(s) quando Fundos pendentes de aprovação for maior que 3, "
                               "conferindo todo dia, a partir de 02/07/2026, com severidade Informativo.")
    r2 = regras.alterar(r.seq_regra_alerta, _dados("AL41U destinos", cod_periodicidade='S',
                                                   num_dia_periodicidade='3', dat_fim_vigencia='2026-12-31'))
    assert r2.dat_proxima_conferencia == date(2026, 6, 17) and r2.destinos == []
    assert regras.texto(r2).endswith("conferindo toda quarta-feira, até 31/12/2026, com severidade Atenção.")


def test_texto_com_metas_e_quadrimestral(ilha):
    from fluxocaixa.services.alertas import regras

    r = regras.criar(_dados("AL41U metas", cod_forma_comparacao='M', cod_periodicidade='Q',
                            metas=[{'dat_meta': '2026-11-30', 'val_meta': '4'}, {'dat_meta': '2026-06-30', 'val_meta': '2'}],
                            dat_inicio_vigencia='2026-01-01', dat_fim_vigencia='2026-12-31'))
    assert regras.texto(r) == (
        "Avisar 0 destinatário(s) quando Fundos pendentes de aprovação for maior que a meta de cada data "
        "(2 até 30/06/2026; 4 até 30/11/2026), conferindo no fechamento de cada quadrimestre, "
        "de 01/01/2026 a 31/12/2026, com severidade Atenção.")


def test_reativar_recusas(ilha):
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.validacao import RegraNegocioError

    r = regras.criar(_dados("AL41U reat"))
    regras.inativar(r.seq_regra_alerta, "x")
    with pytest.raises(RegraNegocioError, match="^A regra já está inativa.$"):
        regras.inativar(r.seq_regra_alerta, "y")
    regras.criar(_dados("AL41U reat"))
    with pytest.raises(RegraNegocioError, match="^Já existe uma regra ativa com este nome.$"):
        regras.reativar(r.seq_regra_alerta)
    with pytest.raises(RegraNegocioError, match="^Regra de alerta não encontrada.$"):
        regras.obter(99999999)


def test_indicador_do_gestor_inativar(ilha):
    from fluxocaixa.services.alertas import indicador_service as svc
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match=f"^{svc.MSG_SISTEMA}$"):
        svc.inativar_indicador(_indicador('IPCA_12M'))
    for args, msg in (((None, 'LIMITES', 'REAIS'), svc.MSG_NOME), (('AL41U i', 'X', 'REAIS'), svc.MSG_CATEGORIA),
                      (('AL41U i', 'LIMITES', 'X'), svc.MSG_UNIDADE)):
        with pytest.raises(RegraNegocioError, match=f"^{msg}$"):
            svc.criar_indicador(*args)
    ind = svc.criar_indicador("AL41U indicador", 'LIMITES', 'PERCENTUAL')
    regra = regras.criar(_dados("AL41U usa", seq_indicador_alerta=ind.seq_indicador_alerta))
    with pytest.raises(RegraNegocioError, match=f"^{svc.MSG_EM_USO}$"):
        svc.inativar_indicador(ind.seq_indicador_alerta)
    regras.inativar(regra.seq_regra_alerta, "fim")
    svc.inativar_indicador(ind.seq_indicador_alerta)
    with pytest.raises(RegraNegocioError, match=f"^{regras.MSG_INDICADOR_INATIVO}$"):
        regras.reativar(regra.seq_regra_alerta)
    # inativo é "não encontrado" (referência): sem valor, sem regra nova
    with pytest.raises(RegraNegocioError, match=f"^{svc.MSG_NAO_ENCONTRADO}$"):
        svc.informar_valor(ind.seq_indicador_alerta, '2026-01-01', '1')
    with pytest.raises(RegraNegocioError, match=f"^{regras.MSG_INDICADOR_NAO_ENCONTRADO}$"):
        regras.criar(_dados("AL41U usa 2", seq_indicador_alerta=ind.seq_indicador_alerta))
    ativo = svc.criar_indicador("AL41U indicador 2", 'LIMITES', 'PERCENTUAL')
    for args, msg in (((ativo.seq_indicador_alerta, '2026-01-01', ''), svc.MSG_VALOR),
                      ((ativo.seq_indicador_alerta, '', '1'), svc.MSG_DATA)):
        with pytest.raises(RegraNegocioError, match=f"^{msg}$"):
            svc.informar_valor(*args)


def test_informar_mesma_data_substitui(ilha):
    from fluxocaixa.services.alertas import indicador_service as svc

    ind = svc.criar_indicador("AL41U subst", 'LIMITES', 'PERCENTUAL')
    svc.informar_valor(ind.seq_indicador_alerta, '2026-01-01', '1,5')
    svc.informar_valor(ind.seq_indicador_alerta, date(2026, 1, 1), '2')
    historico = svc.historico(ind.seq_indicador_alerta)
    assert [(v.dat_referencia, v.val_informado) for v in historico] == [(date(2026, 1, 1), Decimal('2.00'))]


def test_garantir_catalogo_idempotente(app):
    from fluxocaixa.services.alertas import indicador_service as svc

    svc.garantir_catalogo()
    assert svc.garantir_catalogo() == 0


# ------------------------------------------------------------- telas e permissões

def test_rotas_criar_testar_e_inativar(ilha, client):
    from fluxocaixa.models import AlertaCriterio

    dados = _dados("AL41U tela")
    r = client.post('/alertas/testar', data=dados)
    assert r.status_code == 200 and 'dispararia' in r.json()
    assert AlertaCriterio.query.filter_by(nom_regra="AL41U tela").count() == 0
    r = client.post('/alertas/testar', data={**dados, 'cod_operador': ''})
    assert r.status_code == 400 and r.json()['detail'] == "Informe o operador da condição."
    assert client.post('/alertas/novo', data=dados, follow_redirects=False).status_code == 303
    regra = AlertaCriterio.query.filter_by(nom_regra="AL41U tela").one()
    html = client.get('/alertas').text
    assert f'data-testid="regra-{regra.seq_regra_alerta}"' in html
    assert client.get(f'/alertas/edit/{regra.seq_regra_alerta}').status_code == 200
    client.post(f'/alertas/{regra.seq_regra_alerta}/inativar', data={'justificativa': 'x'}, follow_redirects=False)
    assert f'reativar-regra-{regra.seq_regra_alerta}' in client.get('/alertas?situacao=inativo').text
    assert client.post(f'/alertas/{regra.seq_regra_alerta}/reativar', follow_redirects=False).status_code == 303


def test_tipo_de_alvo_do_form_descarta_os_outros(ilha, client):
    from fluxocaixa.models import AlertaCriterio

    dados = _dados("AL41U alvo form", seq_indicador_alerta=_indicador('SALDO_CONTA'), tipo_alvo='seq_conta',
                   seq_conta=ilha['conta'], seq_grupo_conta='1', val_referencia='10')
    assert client.post('/alertas/novo', data=dados, follow_redirects=False).status_code == 303
    regra = AlertaCriterio.query.filter_by(nom_regra="AL41U alvo form").one()
    assert (regra.seq_conta, regra.seq_grupo_conta) == (ilha['conta'], None)


def test_tela_de_indicadores_e_valor(ilha, client):
    html = client.get('/alertas/indicadores').text
    assert 'data-testid="indicador-PESSOAL_RCL"' in html and 'data-testid="esfera-ente"' in html
    from fluxocaixa.services.alertas import indicador_service as svc

    r = client.post(f"/alertas/indicadores/{_indicador('IPCA_12M')}/valor",
                    data={'dat_referencia': '2026-01-01', 'val_informado': '4,2'}, follow_redirects=False)
    assert r.status_code == 303
    assert svc.historico(_indicador('IPCA_12M'))[0].val_informado == Decimal('4.20')
    r = client.post('/alertas/indicadores', data={'nom_indicador': 'AL41U tela ind', 'cod_categoria': 'LIMITES',
                                                  'cod_unidade': 'REAIS'}, follow_redirects=False)
    assert r.status_code == 303


def test_sem_permissao_de_reativar_e_de_indicador(ilha, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from fluxocaixa.services.alertas import regras
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    regra = regras.criar(_dados("AL41U perm"))
    regras.inativar(regra.seq_regra_alerta, "x")
    cod = "AL41U_CONS"
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL41U", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    for codigo in ("alerta.consultar", "alerta.alterar", "dashboard.exibir"):
        p = Permissao.query.filter_by(cod_permissao=codigo).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    assert f'reativar-regra-{regra.seq_regra_alerta}' not in tc.get('/alertas?situacao=inativo').text
    assert tc.post(f'/alertas/{regra.seq_regra_alerta}/reativar').status_code == 403
    assert tc.post(f"/alertas/indicadores/{_indicador('IPCA_12M')}/valor",
                   data={'dat_referencia': '2026-01-01', 'val_informado': '1'}).status_code == 403
    assert 'form-valor-IPCA_12M' not in tc.get('/alertas/indicadores').text


def test_meta_do_proprio_dia_ja_vale(monkeypatch):
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.alertas.indicadores import Apuracao

    monkeypatch.setattr(regras, 'apurar', lambda *a: Apuracao(Decimal('50'), date(2026, 6, 1), []))
    metas = [SimpleNamespace(dat_meta=date(2026, 6, 15), val_meta=Decimal('60'))]
    r = regras.avaliar(_regra(cod_forma_comparacao='M', metas=metas), date(2026, 6, 15))
    assert r['resultado'] == regras.VIOLADA


def test_testar_compara_o_valor_de_hoje_com_cada_meta(ilha, monkeypatch):
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.alertas.indicadores import Apuracao, SemDado

    monkeypatch.setattr(regras, 'apurar', lambda ind, alvo, data: SemDado('x') if data.year == 2030
                        else Apuracao(Decimal('5'), data, []))
    saida = regras.testar(_dados("AL41U meta sd", cod_forma_comparacao='M', metas=[
        {'dat_meta': '2030-01-01', 'val_meta': '1'}, {'dat_meta': '2026-01-01', 'val_meta': '9'}]),
        hoje=date(2026, 6, 15))
    # como a referência: o valor de HOJE (5) contra cada meta, avisando quando "maior que"
    assert {m['data']: m['situacao'] for m in saida['metas']} == {'01/01/2026': 'atingida',
                                                                   '01/01/2030': 'não atingida'}
    monkeypatch.setattr(regras, 'apurar', lambda *a: SemDado('x'))
    saida = regras.testar(_dados("AL41U meta sd", cod_forma_comparacao='M', metas=[
        {'dat_meta': '2026-01-01', 'val_meta': '9'}]), hoje=date(2026, 6, 15))
    assert [m['situacao'] for m in saida['metas']] == [None]


def test_texto_com_cenario(ilha):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.alertas import regras

    s = SimpleNamespace(nom_cenario='Cenário AL41U')
    regra = SimpleNamespace(indicador=SimpleNamespace(nom_indicador='Ind', cod_unidade='REAIS'),
                            seq_conta=None, seq_grupo_conta=None, seq_fundo=None, cod_rubrica_raiz=None,
                            seq_fonte_extracao=None, seq_simulador_cenario=1, cod_versao_cenario='P', destinos=[], cod_operador='MENOR',
                            cod_forma_comparacao='V', val_referencia=Decimal('1'), metas=[],
                            cod_periodicidade='D', num_dia_periodicidade=None, dat_inicio_vigencia=None,
                            dat_fim_vigencia=None, num_severidade=2)
    original = _db().session.get
    try:
        _db().session.get = lambda modelo, seq: s if modelo is SimuladorCenario else original(modelo, seq)
        assert ", pela primeira versão publicada do Cenário AL41U, conferindo" in regras.texto(regra)
        regra.cod_versao_cenario = 'U'
        assert ", pela última versão publicada do Cenário AL41U," in regras.texto(regra)
    finally:
        del _db().session.get


def test_referencia_e_a_posicao_mais_recente_do_grupo(ilha):
    from fluxocaixa.models import DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, PosicaoFundo, CanalSaldo
    from fluxocaixa.services.alertas.indicadores import Alvo, saldo_conta
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    fundo = garantir_fundo_geral()
    outra = DomicilioBancario(cod_banco='942', num_agencia='0001', num_conta='AL41U-B', ind_status='A')
    _db().session.add(outra)
    _db().session.flush()
    # a conta de seq MENOR tem a posição MAIS RECENTE
    for seq, dia in ((ilha['conta'], date(2241, 3, 12)), (outra.seq_conta, date(2241, 3, 10))):
        _db().session.add(PosicaoFundo(seq_conta=seq, seq_fundo=fundo.seq_fundo, dat_saldo=dia,
                                          val_saldo=Decimal('1'), val_aplicacoes=0, val_resgates=0,
                                          seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status='A'))
    grupo = AgrupamentoConta(txt_sigla='AL41U', dsc_grupo_conta='Grupo AL41U', ind_padrao_dfc='N', ind_status='A')
    _db().session.add(grupo)
    _db().session.flush()
    for seq in (ilha['conta'], outra.seq_conta):
        _db().session.add(AgrupamentoContaItem(seq_grupo_conta=grupo.seq_grupo_conta, seq_conta=seq))
    _db().session.commit()
    try:
        r = saldo_conta(Alvo(seq_grupo_conta=grupo.seq_grupo_conta), date(2241, 3, 15))
        assert (r.valor, r.data_referencia) == (Decimal('2'), date(2241, 3, 12))
    finally:
        AgrupamentoContaItem.query.filter_by(seq_grupo_conta=grupo.seq_grupo_conta).delete()
        _db().session.delete(grupo)
        _db().session.commit()



# ------------------------------------------------------------- achados da revisão

def test_alterar_mantendo_email_e_meta(ilha, client):
    """A1: trocar a coleção inteira violava as únicas (409)."""
    from fluxocaixa.models import AlertaCriterio
    from fluxocaixa.services.alertas import regras

    r = regras.criar(_dados("AL41U manter", emails="a@x.com, b@x.com", cod_forma_comparacao='M',
                            metas=[{'dat_meta': '2026-06-30', 'val_meta': '2'}, {'dat_meta': '2026-12-31', 'val_meta': '4'}]))
    regras.alterar(r.seq_regra_alerta, _dados("AL41U manter", emails="a@x.com, c@x.com", cod_forma_comparacao='M',
                                              metas=[{'dat_meta': '2026-06-30', 'val_meta': '3'}]))
    _db().session.expire_all()
    regra = _db().session.get(AlertaCriterio, r.seq_regra_alerta)
    assert [d.txt_email for d in regra.destinos] == ['a@x.com', 'c@x.com']
    assert [(m.dat_meta, m.val_meta) for m in regra.metas] == [(date(2026, 6, 30), Decimal('3.00'))]
    resp = client.post(f'/alertas/edit/{r.seq_regra_alerta}', follow_redirects=False, data={
        **_dados("AL41U manter renomeada", emails="a@x.com, c@x.com", cod_forma_comparacao='M'),
        'meta_data': ['2026-06-30'], 'meta_valor': ['3']})
    assert resp.status_code == 303
    _db().session.expire_all()
    assert _db().session.get(AlertaCriterio, r.seq_regra_alerta).nom_regra == "AL41U manter renomeada"


def test_alterar_so_o_nome_mantem_a_proxima_conferencia(ilha, relogio_fixo):
    from datetime import datetime, timezone

    from fluxocaixa.services.alertas import regras

    relogio_fixo(datetime(2026, 6, 15, 12, tzinfo=timezone.utc))
    r = regras.criar(_dados("AL41U agenda"))
    assert r.dat_proxima_conferencia == date(2026, 6, 15)
    relogio_fixo(datetime(2026, 6, 20, 12, tzinfo=timezone.utc))
    r = regras.alterar(r.seq_regra_alerta, _dados("AL41U agenda 2"))
    assert r.dat_proxima_conferencia == date(2026, 6, 15)   # conferência vencida não é pulada
    r = regras.alterar(r.seq_regra_alerta, _dados("AL41U agenda 2", cod_periodicidade='M', num_dia_periodicidade='25'))
    assert r.dat_proxima_conferencia == date(2026, 6, 25)


def test_proxima_nula_e_recalculada_ao_alterar(ilha, relogio_fixo):
    from datetime import datetime, timezone

    from fluxocaixa.services.alertas import regras

    relogio_fixo(datetime(2026, 6, 15, 12, tzinfo=timezone.utc))
    r = regras.criar(_dados("AL41U sem proxima"))
    r.dat_proxima_conferencia = None
    _db().session.commit()
    r = regras.alterar(r.seq_regra_alerta, _dados("AL41U sem proxima"))
    assert r.dat_proxima_conferencia == date(2026, 6, 15)


@pytest.mark.parametrize("campo, valor", [
    ('val_referencia', '1e999999'), ('val_referencia', '1e20'), ('val_referencia', 'NaN'),
    ('seq_indicador_alerta', '²'), ('seq_simulador_cenario', '99999999999999999999'),
    ('num_severidade', '9' * 30), ('cod_forma_comparacao', 'X'), ('cod_repeticao_aviso', 'Z'),
    ('num_severidade', '9' * 5000), ('seq_indicador_alerta', '9' * 5000), ('seq_conta', '9' * 5000),
    ('val_referencia', '9999999999999999,999'),
])
def test_entradas_extremas_sao_recusadas(ilha, client, campo, valor):
    r = client.post('/alertas/testar', data={**_dados("AL41U extremo"), campo: valor})
    assert r.status_code == 400, r.text[:200]


def test_seq_de_regra_gigante_nao_estoura(ilha, client):
    assert client.post('/alertas/testar', data={**_dados("AL41U x"), 'seq_regra_alerta': '9' * 30}).status_code == 400
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="^Regra de alerta não encontrada.$"):
        regras.obter(10 ** 20)


@pytest.mark.parametrize("texto, valor", [
    ('1.000', '1000.00'), ('500.000', '500000.00'), ('1.234.567,89', '1234567.89'), ('1,5', '1.50'),
    ('1.5', '1.50'), ('-1.000', '-1000.00'), ('12.34', '12.34'),
])
def test_decimal_com_milhar(texto, valor):
    from fluxocaixa.services.alertas.regras import _decimal

    assert _decimal(texto) == Decimal(valor)


def test_limite_de_destinatarios():
    from fluxocaixa.services.alertas.regras import MSG_DESTINATARIOS, normalizar_emails
    from fluxocaixa.services.validacao import RegraNegocioError

    assert len(normalizar_emails([f"a{i}@x.com" for i in range(50)])) == 50
    with pytest.raises(RegraNegocioError, match=f"^{MSG_DESTINATARIOS}$"):
        normalizar_emails([f"a{i}@x.com" for i in range(51)])


def test_padroes_da_referencia_e_avisar_normalizacao(ilha, client):
    from fluxocaixa.models import AlertaCriterio
    from fluxocaixa.services.alertas import regras

    r = regras.criar(_dados("AL41U padrões"))
    assert (r.cod_repeticao_aviso, r.ind_avisa_normalizacao) == ('7', 'S')
    client.post('/alertas/novo', data={**_dados("AL41U sem aviso"), 'avisa_normalizacao_presente': '1'},
                follow_redirects=False)
    assert AlertaCriterio.query.filter_by(nom_regra="AL41U sem aviso").one().ind_avisa_normalizacao == 'N'


def test_justificativa_longa_e_nome_truncado(ilha):
    from fluxocaixa.services.alertas import indicador_service as svc
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.validacao import RegraNegocioError

    r = regras.criar(_dados("AL41U longa"))
    with pytest.raises(RegraNegocioError, match=f"^{regras.MSG_JUSTIFICATIVA_LONGA}$"):
        regras.inativar(r.seq_regra_alerta, "x" * 501)
    nome = "AL41U " + "n" * 120
    svc.criar_indicador(nome, 'LIMITES', 'REAIS')
    with pytest.raises(RegraNegocioError, match=f"^{svc.MSG_NOME_REPETIDO}$"):
        svc.criar_indicador(nome[:100] + "outro final", 'LIMITES', 'REAIS')


def test_nome_de_indicador_inativo_pode_repetir(ilha):
    from fluxocaixa.services.alertas import indicador_service as svc

    i = svc.criar_indicador("AL41U repetível", 'LIMITES', 'REAIS')
    svc.inativar_indicador(i.seq_indicador_alerta)
    assert svc.criar_indicador("AL41U repetível", 'LIMITES', 'REAIS').ind_status == 'A'


def test_rubrica_pela_raiz_atravessa_exercicios(ilha, monkeypatch):
    """R5: o alvo é a raiz; o rótulo e a validação usam o qualificador dessa
    raiz no plano do exercício corrente, mesmo depois da abertura."""
    from types import SimpleNamespace as NS

    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.alertas import regras

    antigo = Qualificador(num_qualificador="2.941", dsc_qualificador="AL41U rubrica", num_ano_exercicio=2242,
                          ind_status='A')
    _db().session.add(antigo)
    _db().session.flush()
    novo = Qualificador(num_qualificador="2.941", dsc_qualificador="AL41U rubrica renovada", num_ano_exercicio=2243,
                        ind_status='A', cod_rubrica_raiz=antigo.cod_rubrica_raiz)
    _db().session.add(novo)
    _db().session.commit()
    try:
        from fluxocaixa.services import qualificador_service

        monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: 2243)
        assert regras._rubrica_do_exercicio(antigo.cod_rubrica_raiz).seq_qualificador == novo.seq_qualificador
        regra = NS(seq_conta=None, seq_grupo_conta=None, seq_fundo=None, seq_fonte_extracao=None,
                   cod_rubrica_raiz=antigo.cod_rubrica_raiz)
        assert regras.rotulo_do_alvo(regra) == "rubrica 2.941 AL41U rubrica renovada"
        assert regras._rubrica_do_exercicio(99999999) is None
        assert regras.rotulo_do_alvo(NS(**{**vars(regra), 'cod_rubrica_raiz': 99999999})) == \
            "rubrica fora do plano do exercício"
    finally:
        _db().session.delete(novo)
        _db().session.delete(antigo)
        _db().session.commit()


def test_form_sem_tipo_de_alvo_usa_o_unico_preenchido(ilha, client):
    from fluxocaixa.models import AlertaCriterio

    dados = _dados("AL41U sem tipo", seq_indicador_alerta=_indicador('SALDO_CONTA'), seq_conta=ilha['conta'],
                   val_referencia='10')
    assert client.post('/alertas/novo', data=dados, follow_redirects=False).status_code == 303
    assert AlertaCriterio.query.filter_by(nom_regra="AL41U sem tipo").one().seq_conta == ilha['conta']


def test_editar_regra_inativa_recusa_ao_abrir(ilha, client):
    from fluxocaixa.services.alertas import regras

    r = regras.criar(_dados("AL41U abrir"))
    regras.inativar(r.seq_regra_alerta, "x")
    resp = client.get(f'/alertas/edit/{r.seq_regra_alerta}', follow_redirects=False)
    assert resp.status_code in (303, 400)


def test_tela_de_indicadores_formata_valores(ilha, client):
    from fluxocaixa.services.alertas import indicador_service as svc

    svc.informar_valor(_indicador('IPCA_12M'), '2026-01-31', '4,25')
    html = client.get('/alertas/indicadores').text
    assert '31/01/2026: 4,25%' in html
    assert 'avisar quando for maior ou igual a 46,55%' in html
