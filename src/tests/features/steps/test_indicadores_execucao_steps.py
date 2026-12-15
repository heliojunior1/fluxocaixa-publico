"""Steps BDD — indicadores de execução orçamentária (alertas R10).

Change: calcular-indicadores-de-execucao-orcamentaria (CH-41a2). Ilha: plano
2214, ramos 1.947 e 2.947, cenários "AL41E2 …", regras "AL41E2 …".
"""
from datetime import date, datetime
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../alertas/indicadores_execucao.feature")

ANO = 2214
MESES = {"janeiro": 1, "fevereiro": 2, "março": 3}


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
        Movimento, ProjecaoValor, ProjecaoVersao, Qualificador, AlertaCriterio, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    AlertaCriterio.query.filter(AlertaCriterio.nom_regra.like("AL41E2%")).delete(synchronize_session=False)
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("AL41E2%")).all():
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
def contexto(app, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import qualificador_service
    from fluxocaixa.services.alertas import indicador_service

    definir_usuario_corrente(1)
    _limpar()
    indicador_service.garantir_catalogo()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    yield {}
    _limpar()


def _rubrica(numero):
    from fluxocaixa.models import Qualificador

    return Qualificador.query.filter_by(num_qualificador=numero, num_ano_exercicio=ANO).one()


@given(parsers.parse('o plano de {ano:d} com a receita "{rec}" de folhas "{f1}" e "{f2}" e a despesa "{desp}" '
                     'com a folha "{f3}"'))
def plano(contexto, ano, rec, f1, f2, desp, f3):
    from fluxocaixa.models import Qualificador

    def q(numero, pai=None):
        item = Qualificador(num_qualificador=numero, dsc_qualificador=f"AL41E2 {numero}", num_ano_exercicio=ano,
                            ind_status='A', cod_qualificador_pai=pai.seq_qualificador if pai else None)
        _db().session.add(item)
        _db().session.flush()
        return item

    r, d = q(rec), q(desp)
    q(f1, r), q(f2, r), q(f3, d)
    _db().session.commit()


def _cenario(contexto, nome):
    from fluxocaixa.models import ProjecaoVersao, SimuladorCenario

    cenario = SimuladorCenario(nom_cenario=nome, dsc_cenario="R10", ano_base=ANO, num_periodos=12,
                               cod_periodicidade='MENSAL', ind_status='A')
    _db().session.add(cenario)
    _db().session.commit()
    ProjecaoVersao.query.filter_by(seq_simulador_cenario=cenario.seq_simulador_cenario).delete()   # seq reaproveitado
    _db().session.commit()
    contexto['cenario'] = cenario
    return cenario


@given(parsers.parse('o cenário "{nome}" com versão publicada prevendo {valor} por mês na "{numero}"'))
def cenario_publicado(contexto, nome, valor, numero):
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao

    cenario = _cenario(contexto, nome)
    versao = ProjecaoVersao(seq_simulador_cenario=cenario.seq_simulador_cenario, nom_versao="v1",
                            dat_versao=datetime(ANO, 1, 2), ind_publicado='S', num_ano_base=ANO,
                            cod_periodicidade='MENSAL', dat_publicacao=datetime(ANO, 1, 2))
    _db().session.add(versao)
    _db().session.commit()
    seq = _rubrica(numero).seq_qualificador
    for periodo in range(1, 13):
        _db().session.add(ProjecaoValor(seq_projecao_versao=versao.seq_projecao_versao, seq_qualificador=seq,
                                        cod_tipo='C', ano=ANO, num_periodo=periodo, val_projetado=_decimal(valor)))
    _db().session.commit()


@given(parsers.parse('o cenário "{nome}" sem versão publicada'))
def cenario_sem_versao(contexto, nome):
    _cenario(contexto, nome)


def _lancar(numero, ano, mes, valor):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO, TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    q = _rubrica(numero)
    _db().session.add(Movimento(
        dat_lancamento=date(ano, mes, 5), seq_qualificador=q.seq_qualificador, val_lancamento=_decimal(valor),
        cod_tipo_lancamento=TIPO_CREDITO if numero.startswith('1') else TIPO_DEBITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento, cod_pessoa_inclusao=1,
        ind_status='A'))
    _db().session.commit()


@given(parsers.parse('lançamentos de {valor} na "{numero}" em janeiro e fevereiro de {ano:d} '
                     'e de {outro} em março de {ano2:d}'))
def lancamentos(contexto, valor, numero, ano, outro, ano2):
    _lancar(numero, ano, 1, valor)
    _lancar(numero, ano, 2, valor)
    _lancar(numero, ano2, 3, outro)


@given(parsers.parse('pagamentos de {v1}, {v2} e {v3} na "{numero}" em fevereiro de {a1:d}, {a2:d} e {a3:d}'))
def pagamentos_historicos(contexto, v1, v2, v3, numero, a1, a2, a3):
    for valor, ano in ((v1, a1), (v2, a2), (v3, a3)):
        _lancar(numero, ano, 2, valor)


@given(parsers.parse('pagamentos de {valor} na "{numero}" em fevereiro de {ano:d}'))
def pagamento(contexto, valor, numero, ano):
    _lancar(numero, ano, 2, valor)


@when(parsers.parse('apuro o indicador "{codigo}" da rubrica "{numero}" em {data}'))
def apurar(contexto, codigo, numero, data):
    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.services.alertas.indicadores import Alvo
    from fluxocaixa.services.alertas.indicadores import apurar as apurar_indicador

    cenario = contexto.get('cenario')
    alvo = Alvo(cod_rubrica_raiz=_rubrica(numero).cod_rubrica_raiz,
                seq_simulador_cenario=cenario.seq_simulador_cenario if cenario else None, cod_versao_cenario='U')
    indicador = AlertaMetrica.query.filter_by(cod_indicador=codigo).one()
    contexto['resultado'] = apurar_indicador(indicador, alvo, _data(data))


@when(parsers.parse('crio a regra "{nome}" sobre o indicador "{codigo}" e a rubrica "{numero}" com o cenário "{cenario}"'))
def criar_regra_com_cenario(contexto, nome, codigo, numero, cenario):
    criar_regra(contexto, nome, codigo, numero, cenario)


@when(parsers.parse('crio a regra "{nome}" sobre o indicador "{codigo}" e a rubrica "{numero}"'))
def criar_regra(contexto, nome, codigo, numero, cenario=None):
    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.services.alertas import regras
    from fluxocaixa.services.validacao import RegraNegocioError

    seq = AlertaMetrica.query.filter_by(cod_indicador=codigo).one().seq_indicador_alerta
    contexto['erro'] = None
    try:
        regras.criar({'nom_regra': nome, 'seq_indicador_alerta': seq,
                      'cod_rubrica_raiz': _rubrica(numero).cod_rubrica_raiz, 'cod_operador': 'MENOR',
                      'cod_forma_comparacao': 'V', 'val_referencia': '0', 'cod_periodicidade': 'D',
                      'num_severidade': '2', 'seq_simulador_cenario': cenario})
    except RegraNegocioError as erro:
        contexto['erro'] = str(erro)


@then(parsers.parse('o resultado é {valor} com referência em {data}'))
def resultado_valor(contexto, valor, data):
    from fluxocaixa.services.alertas.indicadores import Apuracao

    r = contexto['resultado']
    assert isinstance(r, Apuracao), r
    assert (r.valor, r.data_referencia) == (_decimal(valor), _data(data))


@then(parsers.parse('o resultado é "sem dado" com "{motivo}"'))
def resultado_sem_dado(contexto, motivo):
    from fluxocaixa.services.alertas.indicadores import SemDado

    r = contexto['resultado']
    assert isinstance(r, SemDado) and r.motivo == motivo


@then(parsers.parse('a recusa diz "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto.get('erro') == mensagem
