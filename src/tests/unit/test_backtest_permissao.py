"""Permissão e limites do backtest (previsao R52, controle-acesso R28, CH-58)."""
from datetime import date

import pytest

from fluxocaixa.services import backtest_execucao_service as be
from fluxocaixa.services.validacao import RegraNegocioError

HOJE = date(2030, 5, 10)

# a validação do pedido consulta o catálogo de métodos: o app (e o banco de
# teste) precisa existir antes, inclusive quando o arquivo roda sozinho
pytestmark = pytest.mark.usefixtures('app')


@pytest.mark.parametrize("treino, teste, mensagem", [
    ([2008], [2029], "O histórico de treino deve começar entre 2009 e 2028."),
    ([1899], [1905], "O histórico de treino deve começar entre 1900 e 1904."),
])
def test_treino_fora_da_janela_e_recusado(treino, teste, mensagem):
    with pytest.raises(RegraNegocioError) as erro:
        be.validar_pedido({'perna': 'C', 'anos_teste': teste, 'anos_treino': treino}, HOJE)
    assert str(erro.value) == mensagem


@pytest.mark.parametrize("treino, teste", [([2009], [2029]), ([1900], [1905])])
def test_treino_no_limite_e_aceito(treino, teste):
    p = be.validar_pedido({'perna': 'C', 'anos_teste': teste, 'anos_treino': treino}, HOJE)
    assert p['inicio_historico'] == treino[0]


def test_sem_treino_o_inicio_padrao_respeita_o_piso():
    p = be.validar_pedido({'perna': 'C', 'anos_teste': [1902]}, HOJE)
    assert p['inicio_historico'] == 1900


class _Parado:
    sincrono = True

    def submit(self, *a):
        return None


@pytest.fixture()
def fila_parada(app, monkeypatch):
    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.models.base import db

    monkeypatch.setattr(be, '_executor', _Parado())
    antes = {e.seq_backtest_execucao for e in BacktestRodada.query.all()}
    yield
    db.session.rollback()
    BacktestRodada.query.filter(~BacktestRodada.seq_backtest_execucao.in_(antes or {0})).delete(
        synchronize_session=False)
    db.session.commit()


def test_cota_de_duas_ativas_por_pessoa(fila_parada):
    pedido = {'perna': 'C', 'anos_teste': [2020]}
    be.agendar(dict(pedido), 9591)
    be.agendar(dict(pedido), 9591)
    with pytest.raises(RegraNegocioError) as erro:
        be.agendar(dict(pedido), 9591)
    assert str(erro.value) == "Você já tem 2 backtests na fila; aguarde um terminar."
    assert be.agendar(dict(pedido), 9592).cod_pessoa_inclusao == 9592


def test_execucao_terminada_libera_a_cota(fila_parada):
    from fluxocaixa.models.base import db

    pedido = {'perna': 'C', 'anos_teste': [2020]}
    primeira = be.agendar(dict(pedido), 9593)
    be.agendar(dict(pedido), 9593)
    primeira.cod_situacao = be.CONCLUIDA
    db.session.commit()
    assert be.agendar(dict(pedido), 9593).seq_backtest_execucao


def test_pedido_sem_pessoa_nao_tem_cota(fila_parada):
    pedido = {'perna': 'C', 'anos_teste': [2020]}
    for _ in range(3):
        be.agendar(dict(pedido))


def test_rota_de_execucao_exige_permissao_de_execucao():
    from fluxocaixa.web.relatorios import router

    rota = next(r for r in router.routes if getattr(r, 'name', '') == 'relatorio_backtest_executar')
    codigos = [getattr(d.dependency, '__requer_permissao__', None) for d in rota.dependencies]
    assert codigos == ['backtest.incluir']


def test_consulta_e_operador_nao_executam():
    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS

    assert 'backtest.incluir' not in MATRIZ_PERFIS['CONSULTA']
    assert 'backtest.incluir' not in MATRIZ_PERFIS['OPERADOR']
    assert 'relatorio_backtest.emitir' in MATRIZ_PERFIS['CONSULTA']
    assert 'backtest.incluir' in MATRIZ_PERFIS['GESTOR_FINANCEIRO']


@pytest.mark.parametrize("dados, mensagem", [
    ({'anos_teste': [1905, 2029]},
     "Os anos de teste e o histórico de treino devem caber em 20 anos (a partir de 1900)."),
    ({'anos_teste': [1900]},
     "Os anos de teste e o histórico de treino devem caber em 20 anos (a partir de 1900)."),
    ({'anos_teste': [2025, 2029], 'anos_treino': [2005]},
     "O histórico de treino deve começar entre 2009 e 2024."),
    ({'anos_teste': [2029], 'anos_treino': ['abc']}, "Informe os anos de treino como números inteiros."),
    ({'anos_teste': [2029], 'anos_treino': 2009}, "Informe os anos de treino como números inteiros."),
    ({'anos_teste': [2029], 'anos_treino': '2009'}, "Informe os anos de treino como números inteiros."),
    ({'anos_teste': [2029], 'anos_treino': [True]}, "Informe os anos de treino como números inteiros."),
    ({'anos_teste': [2029], 'anos_treino': [2009.9]}, "Informe os anos de treino como números inteiros."),
    ({'anos_teste': [2029], 'anos_treino': [1e400]}, "Informe os anos de treino como números inteiros."),
    ({'anos_teste': [2029], 'anos_treino': [None, 2010]}, "Informe os anos de treino como números inteiros."),
    ({'anos_teste': [1e400]}, "Informe ao menos um ano de teste."),
    ({'anos_teste': [2029], 'qualificadores_ids': [1e400]}, "Qualificadores inválidos."),
])
def test_pedido_mal_formado_ou_espalhado_e_recusado(dados, mensagem):
    with pytest.raises(RegraNegocioError) as erro:
        be.validar_pedido({'perna': 'C', **dados}, HOJE)
    assert str(erro.value) == mensagem


def test_anos_espalhados_dentro_da_janela_passam():
    p = be.validar_pedido({'perna': 'C', 'anos_teste': [2010, 2029]}, HOJE)
    assert p['inicio_historico'] == 2009 and p['anos_teste'] == [2010, 2029]
    assert be.validar_pedido({'perna': 'C', 'anos_teste': [2029], 'anos_treino': [2009.0]},
                             HOJE)['inicio_historico'] == 2009


def test_execucao_em_andamento_conta_na_cota(fila_parada):
    from fluxocaixa.models.base import db

    pedido = {'perna': 'C', 'anos_teste': [2020]}
    primeira = be.agendar(dict(pedido), 9594)
    primeira.cod_situacao = be.EM_EXECUCAO
    db.session.commit()
    be.agendar(dict(pedido), 9594)
    with pytest.raises(RegraNegocioError, match="^Você já tem 2 backtests na fila"):
        be.agendar(dict(pedido), 9594)
