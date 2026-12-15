"""Steps BDD — regras e indicadores de alerta (alertas R1–R9).

Change: criar-regras-e-indicadores-de-alerta (CH-41a). Ilha: contas
941/0001/AL41-1 e AL41-2, grupo "Grupo AL41", fundo "AL41", regras e
indicadores com nome "AL41 …"/"al41 …".
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../alertas/regras_alerta.feature")

BANCO = "941"


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    dia, mes, ano = (int(p) for p in texto.split("/"))
    return date(ano, mes, dia)


def _decimal(texto):
    return Decimal(texto.replace(".", "").replace(",", "."))


def _limpar():
    from fluxocaixa.models import (
        DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, AlertaMetrica, MetricaApurada, AlertaCriterio,
        AlertaDestinatario, AlertaLimiar, PosicaoFundo,
    )

    sessao = _db().session
    sessao.rollback()
    regras = AlertaCriterio.query.filter(AlertaCriterio.nom_regra.ilike("al41%")).all()
    for r in regras:
        AlertaLimiar.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
        AlertaDestinatario.query.filter_by(seq_regra_alerta=r.seq_regra_alerta).delete()
        sessao.delete(r)
    sessao.flush()
    for i in AlertaMetrica.query.filter(AlertaMetrica.nom_indicador.ilike("al41%")).all():
        MetricaApurada.query.filter_by(seq_indicador_alerta=i.seq_indicador_alerta).delete()
        sessao.delete(i)
    pessoal = AlertaMetrica.query.filter_by(cod_indicador='PESSOAL_RCL').first()
    if pessoal:
        MetricaApurada.query.filter_by(seq_indicador_alerta=pessoal.seq_indicador_alerta).delete()
    contas = DomicilioBancario.query.filter_by(cod_banco=BANCO).all()
    seqs = [c.seq_conta for c in contas]
    if seqs:
        PosicaoFundo.query.filter(PosicaoFundo.seq_conta.in_(seqs)).delete(synchronize_session=False)
        AgrupamentoContaItem.query.filter(AgrupamentoContaItem.seq_conta.in_(seqs)).delete(synchronize_session=False)
    AgrupamentoConta.query.filter_by(txt_sigla="AL41").delete()
    sessao.flush()
    for c in contas:
        sessao.delete(c)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    monkeypatch.delenv("ESFERA_ENTE", raising=False)
    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _conta(num):
    from fluxocaixa.models import DomicilioBancario

    return DomicilioBancario.query.filter_by(cod_banco=BANCO, num_conta=num).first()


def _indicador(codigo):
    from fluxocaixa.models import AlertaMetrica

    return AlertaMetrica.query.filter_by(cod_indicador=codigo).one()


@given(parsers.parse('hoje é {texto}'))
def hoje(relogio_fixo, texto):
    d = _data(texto)
    relogio_fixo(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))


@given(parsers.parse('a conta "{a}" com saldo de {va} em {da} e a conta "{b}" com saldo de {vb} em {db}'))
def contas(a, va, da, b, vb, db):
    from fluxocaixa.models import DomicilioBancario, PosicaoFundo, CanalSaldo
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    fundo = garantir_fundo_geral()
    for num, valor, dia in ((a, va, da), (b, vb, db)):
        conta = DomicilioBancario(cod_banco=BANCO, num_agencia="0001", num_conta=num, ind_status="A")
        _db().session.add(conta)
        _db().session.flush()
        _db().session.add(PosicaoFundo(seq_conta=conta.seq_conta, seq_fundo=fundo.seq_fundo,
                                          dat_saldo=_data(dia), val_saldo=_decimal(valor), val_aplicacoes=0,
                                          val_resgates=0, seq_tipo_origem=manual.seq_tipo_origem_saldo,
                                          ind_status="A"))
    _db().session.commit()


@given(parsers.parse('o grupo de contas "{nome}" com as duas contas'))
def grupo(contexto, nome):
    from fluxocaixa.models import AgrupamentoConta, AgrupamentoContaItem

    g = AgrupamentoConta(txt_sigla="AL41", dsc_grupo_conta=nome, ind_padrao_dfc='N', ind_status='A')
    _db().session.add(g)
    _db().session.flush()
    for num in ("AL41-1", "AL41-2"):
        _db().session.add(AgrupamentoContaItem(seq_grupo_conta=g.seq_grupo_conta, seq_conta=_conta(num).seq_conta))
    _db().session.commit()
    contexto["grupo"] = g.seq_grupo_conta


def _base(nome="AL41 base", **extra):
    dados = {'nom_regra': nome, 'seq_indicador_alerta': _indicador('SALDO_CONTA').seq_indicador_alerta,
             'seq_conta': _conta("AL41-1").seq_conta, 'cod_operador': 'MENOR', 'cod_forma_comparacao': 'V',
             'val_referencia': '1000,00', 'cod_periodicidade': 'M', 'num_dia_periodicidade': '20',
             'num_severidade': '3'}
    dados.update(extra)
    return dados


def _tentar(contexto, funcao, *args):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["resultado"] = funcao(*args)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = str(exc)


def _criar(contexto, nome, conta, valor, dia):
    from fluxocaixa.services.alertas import regras

    _tentar(contexto, regras.criar, _base(nome, seq_conta=_conta(conta).seq_conta, val_referencia=valor,
                                          num_dia_periodicidade=dia))


@given(parsers.parse('a regra "{nome}" sobre o saldo da conta "{conta}" menor que {valor}, mensal no dia {dia}'))
@when(parsers.parse('crio a regra "{nome}" sobre o saldo da conta "{conta}" menor que {valor}, mensal no dia {dia}'))
def cria_regra(contexto, nome, conta, valor, dia):
    _criar(contexto, nome, conta, valor, dia)


def _regra(nome):
    from fluxocaixa.models import AlertaCriterio

    return (AlertaCriterio.query.filter(AlertaCriterio.nom_regra == nome)
            .order_by(AlertaCriterio.ind_status.asc(), AlertaCriterio.seq_regra_alerta.desc()).first())


@then(parsers.parse('a regra fica ativa com a próxima conferência em {texto}'))
def proxima(contexto, texto):
    assert contexto["erro"] is None, contexto["erro"]
    regra = contexto["resultado"]
    assert regra.ind_status == 'A' and regra.dat_proxima_conferencia == _data(texto)


@then(parsers.parse('o texto da regra é "{texto}"'))
def texto_regra(contexto, texto):
    from fluxocaixa.services.alertas import regras

    assert regras.texto(contexto["resultado"]) == texto


@then(parsers.parse('a recusa diz "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto["erro"] == mensagem


@given(parsers.parse('a regra "{nome}" inativada com "{justificativa}"'))
@when(parsers.parse('inativo a regra "{nome}" com "{justificativa}"'))
def inativa(contexto, nome, justificativa):
    from fluxocaixa.services.alertas import regras

    _tentar(contexto, regras.inativar, _regra(nome).seq_regra_alerta, justificativa)


@when(parsers.re(r'inativo a regra "(?P<nome>[^"]+)" com ""$'))
def inativa_vazio(contexto, nome):
    inativa(contexto, nome, "")


@when(parsers.parse('altero a regra inativa "{nome}"'))
def altera_inativa(contexto, nome):
    from fluxocaixa.services.alertas import regras

    _tentar(contexto, regras.alterar, _regra(nome).seq_regra_alerta, _base(nome))


@when(parsers.parse('reativo a regra "{nome}"'))
def reativa(contexto, nome):
    from fluxocaixa.services.alertas import regras

    _tentar(contexto, regras.reativar, _regra(nome).seq_regra_alerta)


@then(parsers.parse('a regra "{nome}" está ativa'))
def esta_ativa(contexto, nome):
    assert contexto["erro"] is None and _regra(nome).ind_status == 'A'


@when(parsers.re(r'crio uma regra com (?P<campo>\w+) igual a "(?P<valor>[^"]*)"'))
def cria_com_campo(contexto, campo, valor):
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.alertas import regras

    extra = {campo: valor}
    if campo == 'seq_conta':
        extra = {'seq_conta': None}
    elif campo == 'seq_fundo':
        extra = {'seq_conta': None, 'seq_fundo': FundoInvestimento.query.first().seq_fundo}
    _tentar(contexto, regras.criar, _base("AL41 recusa", **extra))


@when(parsers.parse('crio uma regra semanal no dia {dia:d}'))
def semanal(contexto, dia):
    from fluxocaixa.services.alertas import regras

    _tentar(contexto, regras.criar, _base("AL41 semanal", cod_periodicidade='S', num_dia_periodicidade=str(dia)))


@when(parsers.parse('crio uma regra com vigência de {inicio} a {fim}'))
def vigencia(contexto, inicio, fim):
    from fluxocaixa.services.alertas import regras

    _tentar(contexto, regras.criar, _base("AL41 vigência", dat_inicio_vigencia=_data(inicio).isoformat(),
                                          dat_fim_vigencia=_data(fim).isoformat()))


@when(parsers.parse('crio uma regra com as metas {d1} = {v1} e {d2} = {v2}'))
def metas(contexto, d1, v1, d2, v2):
    from fluxocaixa.services.alertas import regras

    _tentar(contexto, regras.criar, _base("AL41 metas", cod_forma_comparacao='M', metas=[
        {'dat_meta': _data(d1).isoformat(), 'val_meta': v1}, {'dat_meta': _data(d2).isoformat(), 'val_meta': v2}]))


def _testar(contexto, dados, hoje=None):
    from fluxocaixa.services.alertas import regras

    _tentar(contexto, regras.testar, dados, None, hoje)


@when(parsers.parse('testo a regra "{nome}" sobre o saldo do grupo "{grupo_nome}" menor que {valor}, diária'))
def quando_testo_grupo(contexto, nome, grupo_nome, valor):
    _testar(contexto, _base(nome, seq_conta=None, seq_grupo_conta=contexto["grupo"], val_referencia=valor,
                            cod_periodicidade='D', num_dia_periodicidade=None))


@then(parsers.parse('o teste dispararia com apurado "{apurado}" na posição de {texto}'))
def dispararia(contexto, apurado, texto):
    assert contexto["erro"] is None, contexto["erro"]
    r = contexto["resultado"]
    assert r['dispararia'] and r['hoje']['apurado'] == apurado and r['hoje']['data_referencia'] == texto, r


@then(parsers.parse('o teste tem {n:d} períodos anteriores'))
def periodos(contexto, n):
    assert len(contexto["resultado"]['periodos']) == n


@then(parsers.parse('nenhuma regra "{nome}" foi gravada'))
def nao_gravada(nome):
    assert _regra(nome) is None


@when(parsers.parse('testo a regra "{nome}" sobre o saldo da conta "{conta}" menor que {valor}, diária, em {texto}'))
def quando_testo_em(contexto, nome, conta, valor, texto):
    _testar(contexto, _base(nome, seq_conta=_conta(conta).seq_conta, val_referencia=valor,
                            cod_periodicidade='D', num_dia_periodicidade=None), _data(texto))


@then(parsers.parse('o resultado de hoje é "{resultado}" com "{motivo}"'))
def resultado_hoje(contexto, resultado, motivo):
    h = contexto["resultado"]['hoje']
    assert (h['resultado'], h['motivo']) == (resultado, motivo), h


@when(parsers.parse('testo a regra "{nome}" sobre o saldo da conta "{conta}" com as metas {d1} = {v1} e {d2} = {v2}'))
def quando_testo_metas(contexto, nome, conta, d1, v1, d2, v2):
    _testar(contexto, _base(nome, seq_conta=_conta(conta).seq_conta, cod_forma_comparacao='M',
                            cod_periodicidade='D', num_dia_periodicidade=None,
                            metas=[{'dat_meta': _data(d1).isoformat(), 'val_meta': v1},
                                   {'dat_meta': _data(d2).isoformat(), 'val_meta': v2}]))


@then(parsers.parse('a meta de {texto} está "{situacao}"'))
def meta_situacao(contexto, texto, situacao):
    assert contexto["erro"] is None, contexto["erro"]
    [meta] = [m for m in contexto["resultado"]['metas'] if m['data'] == texto]
    assert meta['situacao'] == situacao, contexto["resultado"]['metas']


@when(parsers.parse('informo {valor} para "{codigo}" em {texto}'))
def informa(contexto, valor, codigo, texto):
    from fluxocaixa.services.alertas import indicador_service

    _tentar(contexto, indicador_service.informar_valor, _indicador(codigo).seq_indicador_alerta,
            _data(texto).isoformat(), valor)


@then(parsers.parse('o valor vigente de "{codigo}" em {texto} é {valor}'))
def vigente(codigo, texto, valor):
    from fluxocaixa.services.alertas.indicadores import Alvo, apurar

    apuracao = apurar(_indicador(codigo), Alvo(), _data(texto))
    assert apuracao.valor == _decimal(valor)


@when(parsers.parse('crio o indicador "{nome}" na categoria "{categoria}" em "{unidade}"'))
def cria_indicador(contexto, nome, categoria, unidade):
    from fluxocaixa.services.alertas import indicador_service

    _tentar(contexto, indicador_service.criar_indicador, nome, categoria, unidade)


@then(parsers.parse('o indicador tem código "{prefixo}" e é informado'))
def codigo_usr(contexto, prefixo):
    i = contexto["resultado"]
    assert i.cod_indicador == f"{prefixo}{i.seq_indicador_alerta}" and i.cod_origem_valor == 'I'


@given(parsers.parse('a esfera do ente "{esfera}"'))
def esfera(monkeypatch, esfera):
    monkeypatch.setenv("ESFERA_ENTE", esfera)


@then(parsers.parse('o limite sugerido para "{codigo}" é "{limite}"'))
def limite(codigo, limite):
    from fluxocaixa.services.alertas import catalogo

    assert catalogo.sugestao(codigo)['limite'] == limite


@then(parsers.parse('"{codigo}" não tem limite sugerido'))
def sem_limite(codigo):
    from fluxocaixa.services.alertas import catalogo

    assert catalogo.sugestao(codigo) is None
