"""Steps BDD — caixa projetado e colchão (alertas R25–R26, CH-42).

Ilha: ano 2205, conta 948/0001/AL42B no grupo "AL42B" (padrão do DFC por
monkeypatch), cenários "AL42B …"; colchão por monkeypatch.
"""
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../alertas/caixa_projetado_colchao.feature")

BANCO = '948'
MILHAO = Decimal('1000000')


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
        DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, ProjecaoValor, ProjecaoVersao, PosicaoFundo, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("AL42B%")).all():
        for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).all():
            ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
            sessao.delete(v)
        sessao.flush()
        sessao.delete(c)
    contas = DomicilioBancario.query.filter_by(cod_banco=BANCO).all()
    for c in contas:
        PosicaoFundo.query.filter_by(seq_conta=c.seq_conta).delete()
        AgrupamentoContaItem.query.filter_by(seq_conta=c.seq_conta).delete()
    AgrupamentoConta.query.filter_by(txt_sigla="AL42B").delete()
    sessao.flush()
    for c in contas:
        sessao.delete(c)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto(app, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import colchao_liquidez_service

    definir_usuario_corrente(1)
    _limpar()
    colchao = {'valor': None}
    monkeypatch.setattr(colchao_liquidez_service, 'colchao_liquidez_vigente',
                        lambda data=None: None if colchao['valor'] is None
                        else NS(val_parametro=colchao['valor'], dat_referencia=date(2205, 1, 2)))
    yield {'colchao': colchao, 'monkeypatch': monkeypatch}
    _limpar()


@given(parsers.parse("o grupo padrão do DFC com posição de {valor} em {data}"))
def grupo(contexto, valor, data):
    from fluxocaixa.models import DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, PosicaoFundo, CanalSaldo
    from fluxocaixa.services.alertas import caixa_projetado
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    sessao = _db().session
    conta = DomicilioBancario(cod_banco=BANCO, num_agencia='0001', num_conta='AL42B', ind_status='A')
    g = AgrupamentoConta(txt_sigla='AL42B', dsc_grupo_conta='Grupo AL42B', ind_padrao_dfc='N', ind_status='A')
    sessao.add_all([conta, g])
    sessao.flush()
    sessao.add(AgrupamentoContaItem(seq_grupo_conta=g.seq_grupo_conta, seq_conta=conta.seq_conta))
    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    sessao.add(PosicaoFundo(seq_conta=conta.seq_conta, seq_fundo=garantir_fundo_geral().seq_fundo,
                               dat_saldo=_data(data), val_saldo=_decimal(valor), val_aplicacoes=0, val_resgates=0,
                               seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status='A'))
    sessao.commit()
    seq = g.seq_grupo_conta
    contexto['monkeypatch'].setattr(caixa_projetado, '_grupo_padrao', lambda: _db().session.get(AgrupamentoConta, seq))


@given(parsers.parse('o cenário "{nome}" de {ano:d} publicado com receita de {r1:d}, {r2:d} e {r3:d} milhões '
                     'e despesa de {d1:d}, {d2:d} e {d3:d} milhões de outubro a dezembro'))
def cenario(contexto, nome, ano, r1, r2, r3, d1, d2, d3):
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao, SimuladorCenario

    c = SimuladorCenario(nom_cenario=nome, dsc_cenario="R25", ano_base=ano, num_periodos=12,
                         cod_periodicidade='MENSAL', ind_status='A')
    _db().session.add(c)
    _db().session.commit()
    ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
    v = ProjecaoVersao(seq_simulador_cenario=c.seq_simulador_cenario, nom_versao="Versão 1",
                       dat_versao=datetime(ano, 10, 1), ind_publicado='S', num_ano_base=ano,
                       cod_periodicidade='MENSAL', dat_publicacao=datetime(ano, 10, 1))
    _db().session.add(v)
    _db().session.commit()
    for tipo, valores in (('C', (r1, r2, r3)), ('D', (d1, d2, d3))):
        for mes, milhoes in zip((10, 11, 12), valores):
            _db().session.add(ProjecaoValor(seq_projecao_versao=v.seq_projecao_versao, cod_tipo=tipo, ano=ano,
                                            num_periodo=mes, val_projetado=Decimal(milhoes) * MILHAO))
    _db().session.commit()
    contexto['cenario'] = c.seq_simulador_cenario


@given(parsers.parse("o colchão mínimo de liquidez de {valor}"))
def colchao(contexto, valor):
    contexto['colchao']['valor'] = _decimal(valor)


@when(parsers.parse('apuro "{codigo}" em {data}'))
def apurar(contexto, codigo, data):
    from fluxocaixa.services.alertas.caixa_projetado import CALCULOS
    from fluxocaixa.services.alertas.indicadores import Alvo

    contexto['r'] = CALCULOS[codigo](Alvo(seq_simulador_cenario=contexto['cenario'], cod_versao_cenario='U'),
                                     _data(data))


@then(parsers.parse('o resultado é "sem dado" com "{motivo}"'))
def sem_dado(contexto, motivo):
    assert contexto['r'].motivo == motivo


@then(parsers.parse('o resultado é {valor} com "{rotulo}" igual a "{texto}"'))
def resultado(contexto, valor, rotulo, texto):
    r = contexto['r']
    assert r.valor == _decimal(valor) and dict(r.numeros)[rotulo] == texto
