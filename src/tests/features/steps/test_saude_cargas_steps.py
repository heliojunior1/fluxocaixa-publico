"""Steps BDD — saúde das cargas (extracao R38–R39, alertas R27; CH-43).

Ilha: sistema "SAUDE43B", conta 951/0001/S43B, fontes "S43B …".
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../extracao-configuravel/saude_cargas.feature")


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    dia, mes, ano = (int(p) for p in texto.split("/"))
    return date(ano, mes, dia)


def _limpar():
    from fluxocaixa.models import DomicilioBancario, PosicaoFundo, SistemaExterno
    from fluxocaixa.models.extracao import ExecucaoExtracao, FonteExtracao
    from fluxocaixa.models.motor_alerta import AlertaCriterio

    sessao = _db().session
    sessao.rollback()
    fontes = FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("S43B%")).all()
    seqs = [f.seq_fonte_extracao for f in fontes]
    if seqs:
        AlertaCriterio.query.filter(AlertaCriterio.seq_fonte_extracao.in_(seqs)).delete(synchronize_session=False)
        ExecucaoExtracao.query.filter(ExecucaoExtracao.seq_fonte_extracao.in_(seqs)).delete(synchronize_session=False)
        sessao.flush()
        for f in fontes:
            sessao.delete(f)
    sistema = SistemaExterno.query.filter_by(txt_sigla="SAUDE43C").first()
    if sistema is not None:
        PosicaoFundo.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).delete()
    DomicilioBancario.query.filter_by(cod_banco='951').delete()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto(app, _admin_pronto, relogio_fixo):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield {'fixar': relogio_fixo}
    _limpar()


@given(parsers.parse("hoje é {data} para a saúde das cargas"))
def hoje(contexto, data):
    d = _data(data)
    contexto['fixar'](datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))


@given(parsers.parse('a fonte de saldo "{nome}" executou hoje e o último saldo gravado é de {data}'))
def fonte(contexto, nome, data):
    from fluxocaixa.models import DomicilioBancario, PosicaoFundo, SistemaExterno, CanalSaldo
    from fluxocaixa.models.extracao import ExecucaoExtracao, FonteExtracao
    from fluxocaixa.services.fundo_service import garantir_fundo_geral
    from fluxocaixa.utils import relogio

    sessao = _db().session
    sistema = SistemaExterno.query.filter_by(txt_sigla="SAUDE43C").first()
    if sistema is None:
        sistema = SistemaExterno(txt_sigla="SAUDE43C", dsc_sistema_origem="Sistema BDD da saúde")
        sessao.add(sistema)
        sessao.flush()
    f = FonteExtracao(nom_fonte=nome, cod_tipo_conector="FAKE_S43", cod_destino='SALDO_FUNDO',
                      seq_sistema_origem=sistema.seq_sistema_origem, json_config={}, ind_status='A')
    conta = DomicilioBancario(cod_banco='951', num_agencia='0001', num_conta='S43B', ind_status='A')
    sessao.add_all([f, conta])
    sessao.flush()
    sessao.add(ExecucaoExtracao(seq_fonte_extracao=f.seq_fonte_extracao, dat_inicio_execucao=relogio.agora(),
                                cod_disparo='AGENDADO', cod_status='SUCESSO', dat_janela_inicio=relogio.hoje(),
                                dat_janela_fim=relogio.hoje()))
    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    sessao.add(PosicaoFundo(seq_conta=conta.seq_conta, seq_fundo=garantir_fundo_geral().seq_fundo,
                               dat_saldo=_data(data), val_saldo=Decimal('1'), val_aplicacoes=0, val_resgates=0,
                               seq_tipo_origem=manual.seq_tipo_origem_saldo,
                               seq_sistema_origem=sistema.seq_sistema_origem, ind_status='A'))
    sessao.commit()
    contexto['fonte'] = f.seq_fonte_extracao


@when("consulto a saúde das cargas")
def consultar(contexto, client):
    r = client.get('/api/saude/cargas')
    assert r.status_code == 200
    contexto['cargas'] = {c['nome']: c for c in r.json()['cargas']}


@when("o seed de domínio roda duas vezes")
def seed_duas_vezes(contexto):
    from fluxocaixa.services.seed_dominio import seed_dominio

    seed_dominio()
    seed_dominio()


@then(parsers.parse('a fonte "{nome}" espera {data}, tem {atraso:d} dia útil de atraso e está "{estado}"'))
def saude(contexto, nome, data, atraso, estado):
    c = contexto['cargas'][nome]
    assert (c['data_esperada'], c['dias_atraso'], c['estado']) == (_data(data).isoformat(), atraso, estado)


@then(parsers.parse('existe {n:d} regra "{nome}" sobre a fonte'))
def regra(contexto, n, nome):
    from fluxocaixa.models.motor_alerta import AlertaCriterio

    regras = AlertaCriterio.query.filter_by(seq_fonte_extracao=contexto['fonte']).all()
    assert [r.nom_regra for r in regras] == [nome] * n
