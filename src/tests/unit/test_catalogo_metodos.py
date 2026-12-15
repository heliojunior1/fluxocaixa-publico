"""Catálogo de métodos com situação e planilha estrita (previsao R45, CH-38)."""
from decimal import Decimal

import pytest

from fluxocaixa.services import catalogo_metodos_service as cat
from fluxocaixa.services.preprocessamento_adapters import valor_da_planilha_de_previsao as valor
from fluxocaixa.services.validacao import RegraNegocioError


@pytest.mark.parametrize("texto, esperado", [
    ('1000', '1000'), ('1000,5', '1000.5'), ('1000.55', '1000.55'), ('1.000,00', '1000.00'),
    ('12.345.678,9', '12345678.9'), ('-5', '-5'), (' 1 000,00', '1000.00'), ('0,1', '0.1'),
])
def test_valores_aceitos(texto, esperado):
    assert valor(texto) == Decimal(esperado)


@pytest.mark.parametrize("texto", ['+5', '5,', ',5', '.5', '5.', '\u22125', '1e3', '1.000,',
                                   '\uff11\uff12\uff13', '1\u00a0000', '1\t000'])
def test_bordas_invalidas_como_a_referencia(texto):
    with pytest.raises(ValueError):
        valor(texto)


@pytest.mark.parametrize("texto, mensagem", [
    ('1.000', "Valor ambíguo '1.000': use 1000 ou 1.000,00."),
    ('150.000', "Valor ambíguo '150.000': use 1000 ou 1.000,00."),
    ('-1.000', "Valor ambíguo '-1.000': use 1000 ou 1.000,00."),
    ('10,005', "Valor com mais de duas casas decimais '10,005'."),
    ('1.000,005', "Valor com mais de duas casas decimais '1.000,005'."),
    ('1E3', "Valor inválido '1E3'."),
    ('1,000.00', "Valor inválido '1,000.00'."),
    ('1.0000,00', "Valor inválido '1.0000,00'."),
    ('abc', "Valor inválido 'abc'."),
])
def test_valores_recusados(texto, mensagem):
    with pytest.raises(ValueError) as erro:
        valor(texto)
    assert str(erro.value) == mensagem


@pytest.fixture()
def catalogo(app):
    from fluxocaixa.models import MetodoPrevisao
    from fluxocaixa.models.base import db

    situacao = {t.cod_sigla: t.ind_status for t in MetodoPrevisao.query.all()}
    yield
    for t in MetodoPrevisao.query.all():
        t.ind_status = situacao.get(t.cod_sigla, 'A')
    db.session.commit()


def test_exigir_metodo_ativo(catalogo):
    from fluxocaixa.models import MetodoPrevisao
    from fluxocaixa.models.base import db

    cat.exigir_metodo_ativo('ARIMA')
    cat.exigir_metodo_ativo(None)
    with pytest.raises(RegraNegocioError, match="^Modelo de previsão 'XPTO' não encontrado.$"):
        cat.exigir_metodo_ativo('XPTO')
    MetodoPrevisao.query.filter_by(cod_sigla='LOA').one().ind_status = 'I'
    db.session.commit()
    with pytest.raises(RegraNegocioError) as erro:
        cat.exigir_metodo_ativo('LOA')
    assert str(erro.value) == "O método de previsão LOA está inativo e não pode ser usado no cenário."
    ativas = cat.siglas_ativas()
    assert 'LOA' not in ativas and 'ARIMA' in ativas
    assert cat.ativo('ARIMA', ativas) and not cat.ativo('LOA', ativas) and cat.ativo('X', None)


def test_catalogo_vazio_nao_trava(monkeypatch):
    monkeypatch.setattr(cat, '_catalogo', lambda: {})
    cat.exigir_metodo_ativo('QUALQUER')
    assert cat.siglas_ativas() is None


def test_semeadura_so_insere_o_que_falta_e_nao_reativa(catalogo):
    from fluxocaixa.models import MetodoPrevisao
    from fluxocaixa.models.base import db
    from fluxocaixa.models.tipo_modelo_previsao import CATALOGO_PADRAO
    from fluxocaixa.services.seed_dominio import seed_dominio

    MetodoPrevisao.query.filter_by(cod_sigla='SARIMA').one().ind_status = 'I'
    MetodoPrevisao.query.filter_by(cod_sigla='PROPOSTA_SETORIAL').delete()
    db.session.commit()
    seed_dominio()
    db.session.commit()
    siglas = {t.cod_sigla: t for t in MetodoPrevisao.query.all()}
    assert set(siglas) >= {s for s, _d, _p in CATALOGO_PADRAO}
    assert siglas['SARIMA'].ind_status == 'I' and siglas['PROPOSTA_SETORIAL'].ind_status == 'A'
    assert siglas['LOA'].cod_tipo_lancamento_aplicavel == 'D'


def test_backtest_recusa_inativo_e_filtra_o_padrao(catalogo):
    from datetime import date

    from fluxocaixa.models import MetodoPrevisao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.backtest_execucao_service import validar_pedido

    MetodoPrevisao.query.filter_by(cod_sigla='XGBOOST').one().ind_status = 'I'
    db.session.commit()
    with pytest.raises(RegraNegocioError, match="XGBOOST está inativo"):
        validar_pedido({'perna': 'C', 'anos_teste': [2029], 'modelos': ['XGBOOST']}, date(2030, 5, 1))
    padrao = validar_pedido({'perna': 'C', 'anos_teste': [2029]}, date(2030, 5, 1))['modelos']
    assert 'XGBOOST' not in padrao and 'ARIMA' in padrao


def test_tela_de_metodos_nao_oferece_inativo(catalogo, client):
    import re

    from fluxocaixa.models import Qualificador, SimuladorCenario, MetodoPrevisao
    from fluxocaixa.models.base import db

    MetodoPrevisao.query.filter_by(cod_sigla='HOLT_WINTERS').one().ind_status = 'I'
    MetodoPrevisao.query.filter_by(cod_sigla='PERCENTUAL').one().ind_status = 'I'
    db.session.commit()
    cenario = SimuladorCenario.query.filter_by(ind_status='A').first()
    folha = next(q for q in Qualificador.query.filter_by(ind_status='A').all()
                 if q.is_folha() and q.tipo_fluxo == 'receita')
    html = client.get(f'/simulador/{cenario.seq_simulador_cenario}/metodos?no={folha.seq_qualificador}').text
    opcoes_modelo = re.findall(r'<option value="([A-Z_]+)"', html)
    assert 'HOLT_WINTERS' not in opcoes_modelo and 'PERCENTUAL' not in opcoes_modelo
    assert 'ARIMA' in opcoes_modelo and 'VALOR_FIXO' in opcoes_modelo  # o painel existe



def test_tela_de_criacao_esconde_inativo(catalogo, client):
    from fluxocaixa.models import MetodoPrevisao
    from fluxocaixa.models.base import db

    MetodoPrevisao.query.filter_by(cod_sigla='ARIMA').one().ind_status = 'I'
    db.session.commit()
    html = client.get('/simulador/novo').text
    assert '<option value="ARIMA"' not in html and '<option value="SARIMA"' in html


def test_pedido_de_backtest_sem_modelo_ativo_na_perna(catalogo):
    from datetime import date

    from fluxocaixa.models import MetodoPrevisao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.backtest_execucao_service import validar_pedido

    MetodoPrevisao.query.filter_by(cod_sigla='MEDIA_HISTORICA').one().ind_status = 'I'
    db.session.commit()
    with pytest.raises(RegraNegocioError, match="^Nenhum modelo válido selecionado$"):
        validar_pedido({'perna': 'D', 'anos_teste': [2029]}, date(2030, 5, 1))


def test_tela_do_backtest_esconde_inativo(catalogo, client):
    from fluxocaixa.models import MetodoPrevisao
    from fluxocaixa.models.base import db

    MetodoPrevisao.query.filter_by(cod_sigla='LIGHTGBM').one().ind_status = 'I'
    db.session.commit()
    html = client.get('/relatorios/backtest').text
    assert 'value="LIGHTGBM"' not in html and 'value="XGBOOST"' in html
