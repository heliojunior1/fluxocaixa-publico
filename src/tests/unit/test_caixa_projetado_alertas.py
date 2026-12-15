"""Unitários — menor caixa projetado e folga sobre o colchão (alertas R25–R26,
CH-42). Ilha: ano 2201, conta 947/0001/AL42 no grupo "AL42" (feito padrão
do DFC por monkeypatch), cenários "AL42 …"; colchão por monkeypatch.
"""
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

ANO = 2201
BANCO = '947'
MILHAO = Decimal('1000000')


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, Movimento, ProjecaoValor, ProjecaoVersao, Qualificador,
        PosicaoFundo, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("AL42%")).all():
        for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).all():
            ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
            sessao.delete(v)
        sessao.flush()
        sessao.delete(c)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_([q.seq_qualificador for q in quals])) \
            .delete(synchronize_session=False)
        for q in quals:
            sessao.delete(q)
    contas = DomicilioBancario.query.filter_by(cod_banco=BANCO).all()
    for c in contas:
        PosicaoFundo.query.filter_by(seq_conta=c.seq_conta).delete()
        AgrupamentoContaItem.query.filter_by(seq_conta=c.seq_conta).delete()
    AgrupamentoConta.query.filter_by(txt_sigla="AL42").delete()
    sessao.flush()
    for c in contas:
        sessao.delete(c)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def ilha(app, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, Qualificador
    from fluxocaixa.services import colchao_liquidez_service
    from fluxocaixa.services.alertas import caixa_projetado

    definir_usuario_corrente(1)
    _limpar()
    sessao = _db().session
    conta = DomicilioBancario(cod_banco=BANCO, num_agencia='0001', num_conta='AL42', ind_status='A')
    grupo = AgrupamentoConta(txt_sigla='AL42', dsc_grupo_conta='Grupo AL42', ind_padrao_dfc='N', ind_status='A')
    sessao.add_all([conta, grupo])
    sessao.flush()
    sessao.add(AgrupamentoContaItem(seq_grupo_conta=grupo.seq_grupo_conta, seq_conta=conta.seq_conta))
    rec = Qualificador(num_qualificador="1.942", dsc_qualificador="AL42 receita", num_ano_exercicio=ANO, ind_status='A')
    desp = Qualificador(num_qualificador="2.942", dsc_qualificador="AL42 despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add_all([rec, desp])
    sessao.commit()
    seq_grupo = grupo.seq_grupo_conta
    monkeypatch.setattr(caixa_projetado, '_grupo_padrao', lambda: _db().session.get(AgrupamentoConta, seq_grupo))
    colchao = {'valor': None}
    monkeypatch.setattr(colchao_liquidez_service, 'colchao_liquidez_vigente',
                        lambda data=None: None if colchao['valor'] is None
                        else NS(val_parametro=colchao['valor'], dat_referencia=date(ANO, 1, 2)))
    yield {'conta': conta.seq_conta, 'rec': rec, 'desp': desp, 'colchao': colchao}
    _limpar()


def _saldo(ilha, dia: date, valor):
    from fluxocaixa.models import PosicaoFundo, CanalSaldo
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
    _db().session.add(PosicaoFundo(seq_conta=ilha['conta'], seq_fundo=garantir_fundo_geral().seq_fundo,
                                      dat_saldo=dia, val_saldo=Decimal(valor), val_aplicacoes=0, val_resgates=0,
                                      seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status='A'))
    _db().session.commit()


def _cenario(ilha, previsto: dict, periodicidade='MENSAL', ano=ANO, nome="AL42 cenário", publicada=True):
    """previsto: {(tipo, mês): milhões}."""
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao, SimuladorCenario

    c = SimuladorCenario(nom_cenario=nome, dsc_cenario="R25", ano_base=ano, num_periodos=12,
                         cod_periodicidade='MENSAL', ind_status='A')
    _db().session.add(c)
    _db().session.commit()
    ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()   # seq reaproveitado
    _db().session.commit()
    if publicada:
        v = ProjecaoVersao(seq_simulador_cenario=c.seq_simulador_cenario, nom_versao="Versão 1",
                           dat_versao=datetime(ANO, 10, 1), ind_publicado='S', num_ano_base=ano,
                           cod_periodicidade=periodicidade, dat_publicacao=datetime(ANO, 10, 1))
        _db().session.add(v)
        _db().session.commit()
        for (tipo, mes), milhoes in previsto.items():
            q = ilha['rec'] if tipo == 'C' else ilha['desp']
            _db().session.add(ProjecaoValor(seq_projecao_versao=v.seq_projecao_versao, seq_qualificador=q.seq_qualificador,
                                            cod_tipo=tipo, ano=ano, num_periodo=mes,
                                            val_projetado=Decimal(milhoes) * MILHAO * (-1 if tipo == 'D' else 1)))
        _db().session.commit()
    return c


def _lancar(ilha, tipo, dia: date, milhoes):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    q = ilha['rec'] if tipo == 'C' else ilha['desp']
    _db().session.add(Movimento(dat_lancamento=dia, seq_qualificador=q.seq_qualificador,
                                 val_lancamento=Decimal(milhoes) * MILHAO, cod_tipo_lancamento=tipo,
                                 cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                                 cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


PREVISTO = {('C', 10): 30, ('C', 11): 40, ('C', 12): 50, ('D', 10): 25, ('D', 11): 75, ('D', 12): 45}


def _alvo(cenario, versao='U'):
    from fluxocaixa.services.alertas.indicadores import Alvo

    return Alvo(seq_simulador_cenario=cenario.seq_simulador_cenario if cenario else None, cod_versao_cenario=versao)


def _apurar(codigo, alvo, data):
    from fluxocaixa.services.alertas.caixa_projetado import CALCULOS

    return CALCULOS[codigo](alvo, data)


def test_vale_da_trajetoria(ilha):
    _saldo(ilha, date(ANO, 10, 9), 100 * MILHAO)
    c = _cenario(ilha, PREVISTO)
    r = _apurar('CAIXA_MIN_PROJ', _alvo(c), date(ANO, 10, 12))
    assert (r.valor, r.data_referencia) == (70 * MILHAO, date(ANO, 10, 9))
    assert r.numeros == [
        ('Saldo do grupo padrão do DFC', 'R$ 100.000.000,00'), ('Posição do saldo', '09/10/2201'),
        ('Mês do menor saldo', 'novembro de 2201'), ('Saldo projetado em 31/12', 'R$ 75.000.000,00'),
        ('Projeção a partir do', "saldo da última posição bancária, mais o que falta do previsto no mês dessa "
                                 "posição e o previsto inteiro dos meses seguintes"),
        ('Versão do cenário', 'Versão 1, publicada em 01/10/2201')]


def test_mes_da_posicao_desconta_o_realizado_com_piso_zero(ilha):
    from fluxocaixa.services.alertas import caixa_projetado

    _saldo(ilha, date(ANO, 10, 9), 100 * MILHAO)
    c = _cenario(ilha, PREVISTO)
    _lancar(ilha, 'C', date(ANO, 10, 1), 10)                     # falta receber 20 em outubro
    _lancar(ilha, 'D', date(ANO, 10, 5), 40)                     # pagou mais que o previsto: falta 0
    _lancar(ilha, 'D', date(ANO, 10, 10), 999)                   # depois da posição: não conta
    _lancar(ilha, 'C', date(ANO, 10, 2), 500)
    from fluxocaixa.models import Movimento

    Movimento.query.filter(Movimento.val_lancamento == 500 * MILHAO).update({'ind_status': 'I'})
    _db().session.commit()                                       # inativo não conta
    leitura = caixa_projetado.ler(_alvo(c), date(ANO, 10, 12))
    t = caixa_projetado.trajetoria(leitura, date(ANO, 10, 12))
    assert t.meses == [(10, 120 * MILHAO), (11, 85 * MILHAO), (12, 90 * MILHAO)]
    assert caixa_projetado.realizado_no_mes('D', date(ANO, 10, 9)) == 40 * MILHAO


def test_posicao_do_ano_anterior_usa_os_doze_meses(ilha):
    from fluxocaixa.services.alertas import caixa_projetado

    _saldo(ilha, date(ANO - 1, 12, 28), 10 * MILHAO)
    c = _cenario(ilha, {('C', 1): 5, ('D', 1): 20, ('D', 12): 1})
    t = caixa_projetado.trajetoria(caixa_projetado.ler(_alvo(c), date(ANO, 1, 5)), date(ANO, 1, 5))
    assert len(t.meses) == 12 and t.meses[0] == (1, -5 * MILHAO) and t.fim_do_ano() == (12, -6 * MILHAO)
    assert t.menor() == (12, -6 * MILHAO)


def test_empate_fica_com_o_primeiro_mes():
    from fluxocaixa.services.alertas.caixa_projetado import Trajetoria

    t = Trajetoria([(10, Decimal(5)), (11, Decimal(3)), (12, Decimal(3))])
    assert t.menor() == (11, Decimal(3)) and t.abaixo_de(Decimal(4)) == [11, 12] and t.abaixo_de(Decimal(3)) == []


@pytest.mark.parametrize("caso, motivo", [
    ('sem_saldo', "sem saldo carregado"),
    ('sem_grupo', "nenhum grupo de contas é o padrão do DFC"),
    ('sem_cenario', "o cenário não tem versão publicada"),
    ('sem_publicada', "o cenário não tem versão publicada"),
    ('outro_ano', f"o cenário projeta {ANO + 1}, não o exercício de {ANO}"),
    ('anual', "o cenário não tem previsão mensal: a versão publicada é de periodicidade anual"),
])
def test_sem_dado(ilha, monkeypatch, caso, motivo):
    from fluxocaixa.services.alertas import caixa_projetado

    if caso != 'sem_saldo':
        _saldo(ilha, date(ANO, 10, 9), MILHAO)
    if caso == 'sem_grupo':
        monkeypatch.setattr(caixa_projetado, '_grupo_padrao', lambda: None)
    c = _cenario(ilha, PREVISTO, periodicidade='ANUAL' if caso == 'anual' else 'MENSAL',
                 ano=ANO + 1 if caso == 'outro_ano' else ANO, publicada=caso != 'sem_publicada')
    ilha['colchao']['valor'] = Decimal(1)
    for codigo in ('CAIXA_MIN_PROJ', 'FOLGA_COLCHAO_PROJ'):
        r = _apurar(codigo, _alvo(None if caso == 'sem_cenario' else c), date(ANO, 10, 12))
        assert r.motivo == motivo


def test_folga_negativa_lista_os_meses_abaixo(ilha):
    _saldo(ilha, date(ANO, 10, 9), 100 * MILHAO)
    c = _cenario(ilha, PREVISTO)
    ilha['colchao']['valor'] = Decimal(80) * MILHAO
    r = _apurar('FOLGA_COLCHAO_PROJ', _alvo(c), date(ANO, 10, 12))
    assert r.valor == -10 * MILHAO
    assert dict(r.numeros)['Meses abaixo do colchão'] == "novembro, dezembro"
    assert dict(r.numeros)['Colchão mínimo de liquidez'] == "R$ 80.000.000,00"
    assert dict(r.numeros)['Colchão informado com posição de'] == "02/01/2201"
    assert dict(r.numeros)['Menor saldo projetado'] == "R$ 70.000.000,00"
    assert dict(r.numeros)['Projeção a partir do'].startswith("saldo do grupo padrão do DFC em 09/10/2201")


def test_folga_positiva_e_sem_colchao(ilha):
    _saldo(ilha, date(ANO, 10, 9), 100 * MILHAO)
    c = _cenario(ilha, {('C', 10): 30, ('D', 11): 75})
    assert _apurar('FOLGA_COLCHAO_PROJ', _alvo(c), date(ANO, 10, 12)).motivo == \
        "colchão mínimo de liquidez não informado"
    ilha['colchao']['valor'] = Decimal(20) * MILHAO
    r = _apurar('FOLGA_COLCHAO_PROJ', _alvo(c), date(ANO, 10, 12))
    assert r.valor == 35 * MILHAO and dict(r.numeros)['Meses abaixo do colchão'] == "nenhum"


def test_catalogo_sugestao_e_regra_testada(ilha, relogio_fixo):
    from datetime import timezone

    from fluxocaixa.models import AlertaMetrica
    from fluxocaixa.services.alertas import catalogo, indicador_service, regras
    from fluxocaixa.services.validacao import RegraNegocioError

    indicador_service.garantir_catalogo()
    for codigo in ('CAIXA_MIN_PROJ', 'FOLGA_COLCHAO_PROJ'):
        i = AlertaMetrica.query.filter_by(cod_indicador=codigo).one()
        assert (i.cod_categoria, i.cod_unidade, i.cod_origem_valor) == ('CAIXA', 'REAIS', 'C')
        assert catalogo.alvo_do_indicador(codigo) is None
        assert catalogo.sugestao(codigo, 'estadual')['operador'] == 'MENOR'
        assert catalogo.sugestao(codigo, 'municipal')['limite'] == '0.00'
        assert catalogo.sugestao(codigo, 'outro')['limite'] == '0.00'   # limite gerencial: qualquer esfera
    relogio_fixo(datetime(ANO, 10, 12, 12, tzinfo=timezone.utc))
    _saldo(ilha, date(ANO, 10, 9), 100 * MILHAO)
    c = _cenario(ilha, PREVISTO)
    ilha['colchao']['valor'] = Decimal(80) * MILHAO
    seq = AlertaMetrica.query.filter_by(cod_indicador='FOLGA_COLCHAO_PROJ').one().seq_indicador_alerta
    dados = {'nom_regra': 'AL42 ruptura', 'seq_indicador_alerta': seq, 'cod_operador': 'MENOR',
             'cod_forma_comparacao': 'V', 'val_referencia': '0', 'cod_periodicidade': 'D', 'num_severidade': '3'}
    with pytest.raises(RegraNegocioError, match="^Informe o cenário de previsão.$"):
        regras.testar(dados)
    r = regras.testar({**dados, 'seq_simulador_cenario': str(c.seq_simulador_cenario)})
    assert (r['hoje']['resultado'], r['hoje']['apurado']) == ('VIOLADA', 'R$ -10.000.000,00')



def test_costuras_reais_grupo_padrao_colchao_por_data_e_versao(app, relogio_fixo):
    """Sem monkeypatch: o grupo padrão real do DFC, o colchão real com duas
    datas de referência, versão primeira/última e valor de outro ano."""
    from datetime import timezone

    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import (
        DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, ParametroDesembolso, ProjecaoValor, ProjecaoVersao,
        PosicaoFundo, SimuladorCenario, CanalSaldo,
    )
    from fluxocaixa.services.alertas.caixa_projetado import CALCULOS, SEM_COLCHAO
    from fluxocaixa.services.alertas.indicadores import Alvo
    from fluxocaixa.services.classificacao_conta_service import definir_padrao_dfc, grupo_padrao_dfc
    from fluxocaixa.services.colchao_liquidez_service import informar_colchao_liquidez
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    definir_usuario_corrente(1)
    _limpar()
    sessao = _db().session
    anterior = grupo_padrao_dfc()
    anterior = anterior.seq_grupo_conta if anterior else None
    relogio_fixo(datetime(ANO, 10, 12, 12, tzinfo=timezone.utc))
    try:
        conta = DomicilioBancario(cod_banco=BANCO, num_agencia='0001', num_conta='AL42R', ind_status='A')
        grupo = AgrupamentoConta(txt_sigla='AL42', dsc_grupo_conta='Grupo AL42 real', ind_padrao_dfc='N', ind_status='A')
        sessao.add_all([conta, grupo])
        sessao.flush()
        sessao.add(AgrupamentoContaItem(seq_grupo_conta=grupo.seq_grupo_conta, seq_conta=conta.seq_conta))
        manual = CanalSaldo.query.filter_by(txt_sigla="MANUAL").one()
        sessao.add(PosicaoFundo(seq_conta=conta.seq_conta, seq_fundo=garantir_fundo_geral().seq_fundo,
                                   dat_saldo=date(ANO, 10, 9), val_saldo=100 * MILHAO, val_aplicacoes=0,
                                   val_resgates=0, seq_tipo_origem=manual.seq_tipo_origem_saldo, ind_status='A'))
        c = SimuladorCenario(nom_cenario="AL42 real", dsc_cenario="R25", ano_base=ANO, num_periodos=12,
                             cod_periodicidade='MENSAL', ind_status='A')
        sessao.add(c)
        sessao.commit()
        ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        for nome, quando, despesa_nov in (("inicial", datetime(ANO, 9, 1), 10), ("revista", datetime(ANO, 10, 1), 75)):
            v = ProjecaoVersao(seq_simulador_cenario=c.seq_simulador_cenario, nom_versao=nome, dat_versao=quando,
                               ind_publicado='S', num_ano_base=ANO, cod_periodicidade='MENSAL', dat_publicacao=quando)
            sessao.add(v)
            sessao.flush()
            sessao.add(ProjecaoValor(seq_projecao_versao=v.seq_projecao_versao, cod_tipo='D', ano=ANO, num_periodo=11,
                                     val_projetado=despesa_nov * MILHAO))
            sessao.add(ProjecaoValor(seq_projecao_versao=v.seq_projecao_versao, cod_tipo='D', ano=ANO + 1,
                                     num_periodo=1, val_projetado=999 * MILHAO))     # outro ano: fora
        sessao.commit()
        definir_padrao_dfc(grupo.seq_grupo_conta)
        alvo_u = Alvo(seq_simulador_cenario=c.seq_simulador_cenario, cod_versao_cenario='U')
        alvo_p = Alvo(seq_simulador_cenario=c.seq_simulador_cenario, cod_versao_cenario='P')
        assert CALCULOS['CAIXA_MIN_PROJ'](alvo_u, date(ANO, 10, 12)).valor == 25 * MILHAO
        assert CALCULOS['CAIXA_MIN_PROJ'](alvo_p, date(ANO, 10, 12)).valor == 90 * MILHAO
        assert CALCULOS['FOLGA_COLCHAO_PROJ'](alvo_u, date(ANO, 10, 12)).motivo == SEM_COLCHAO
        informar_colchao_liquidez('10', date(ANO, 3, 1))
        informar_colchao_liquidez('20', date(ANO, 10, 1))
        assert CALCULOS['FOLGA_COLCHAO_PROJ'](alvo_u, date(ANO, 10, 12)).valor == 25 * MILHAO - 20
        assert CALCULOS['FOLGA_COLCHAO_PROJ'](alvo_u, date(ANO, 9, 30)).motivo == "sem saldo carregado"
        assert CALCULOS['FOLGA_COLCHAO_PROJ'](alvo_u, date(ANO, 2, 1)).motivo == SEM_COLCHAO   # colchão pela data
    finally:
        sessao.rollback()
        definir_padrao_dfc(anterior)
        ParametroDesembolso.query.filter(ParametroDesembolso.dat_referencia >= date(ANO, 1, 1),
                                         ParametroDesembolso.dat_referencia <= date(ANO, 12, 31)).delete()
        for c in SimuladorCenario.query.filter_by(nom_cenario="AL42 real").all():
            for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).all():
                ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
                sessao.delete(v)
            sessao.flush()
            sessao.delete(c)
        sessao.commit()
        _limpar()
