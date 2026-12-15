"""Unitários — a base da fórmula entra em MAGNITUDE (previsao R36, regra da
referência: a fórmula não tem sinal; o sinal é da perna).

Change: base-da-formula-em-magnitude. Antes a base de uma rubrica de DESPESA
entrava negativa (soma com sinal da série) e o motor tirava o absoluto só do
RESULTADO: `base * 1.1` saía certo por acaso, mas `base + 100` sobre 1.000 de
despesa projetava 900 em vez de 1.100. Ilhas 2177/2178, ramo 2.977.
"""
from datetime import date
from decimal import Decimal

import pytest


@pytest.fixture()
def despesa(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.models.lancamento import TIPO_CREDITO, TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    def limpar():
        db.session.rollback()
        quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == 2178).all()
        seqs = [q.seq_qualificador for q in quals]
        if seqs:
            Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
                synchronize_session=False)
        db.session.flush()
        for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
            db.session.delete(q)
            db.session.flush()
        db.session.commit()
        db.session.expunge_all()

    definir_usuario_corrente(1)
    limpar()
    pai = Qualificador(num_qualificador="2.977", dsc_qualificador="U77 despesa",
                       num_ano_exercicio=2178, ind_status='A')
    db.session.add(pai)
    db.session.flush()
    folha = Qualificador(num_qualificador="2.977.1", dsc_qualificador="U77 folha",
                         num_ano_exercicio=2178, ind_status='A',
                         cod_qualificador_pai=pai.seq_qualificador)
    db.session.add(folha)
    db.session.flush()
    manual = resolver_origem("Manual").cod_origem_lancamento

    def lancar(ano, mes, valor, tipo):
        db.session.add(Movimento(
            dat_lancamento=date(ano, mes, 5), seq_qualificador=folha.seq_qualificador,
            val_lancamento=Decimal(valor), cod_tipo_lancamento=tipo,
            cod_origem_lancamento=manual, cod_pessoa_inclusao=1, ind_status='A'))

    # carga da perna desde antes da ilha (R40: o período carregado começa no
    # primeiro lançamento da despesa — não pode depender do resto da suíte)
    irma = Qualificador(num_qualificador="2.977.9", dsc_qualificador="U77 carga",
                        num_ano_exercicio=2178, ind_status='A',
                        cod_qualificador_pai=pai.seq_qualificador)
    db.session.add(irma)
    db.session.flush()
    db.session.add(Movimento(
        dat_lancamento=date(2175, 1, 5), seq_qualificador=irma.seq_qualificador,
        val_lancamento=Decimal("1.00"), cod_tipo_lancamento=TIPO_DEBITO,
        cod_origem_lancamento=manual, cod_pessoa_inclusao=1, ind_status='A'))
    lancar(2177, 1, "1000.00", TIPO_DEBITO)     # despesa: soma com sinal = -1000
    lancar(2176, 2, "100.00", TIPO_CREDITO)     # fevereiro: +100 num ano…
    lancar(2177, 2, "60.00", TIPO_DEBITO)       # …e -60 no outro
    lancar(2177, 3, "100.00", TIPO_CREDITO)     # estorno que SUPERA o lançamento do mês
    db.session.commit()
    yield folha.seq_qualificador
    limpar()


def test_base_mensal_em_magnitude(despesa):
    from fluxocaixa.services.formula_engine import calcular_base

    assert calcular_base(despesa, 1, 'MEDIA_SIMPLES', {'anos': [2177]}) == 1000.0
    # média dos ABSOLUTOS de cada ano (100 e 60), não o absoluto da média (20)
    assert calcular_base(despesa, 2, 'MEDIA_SIMPLES', {'anos': [2176, 2177]}) == 80.0


def test_base_anual_em_magnitude(despesa):
    from fluxocaixa.services.formula_engine import calcular_base_anual

    # como na referência: soma das bases MENSAIS em magnitude —
    # 1000 + 60 + 100 = 1160; o absoluto do total do ano daria 960
    assert calcular_base_anual(despesa, 'MEDIA_SIMPLES', {'anos': [2177]}) == 1160.0


def test_formula_com_soma_projeta_a_despesa_certa(despesa):
    from fluxocaixa.services.formula_engine import projetar_com_formula

    df = projetar_com_formula(despesa, 2178, 1, "base + 100", 'MEDIA_SIMPLES',
                              {'anos': [2177]}, {})
    assert float(df.iloc[0]['valor_projetado']) == 1100.0



def test_media_ponderada_em_magnitude(despesa):
    from fluxocaixa.services.formula_engine import calcular_base

    config = {'anos': [2176, 2177], 'pesos': {'2176': 1, '2177': 3}}
    assert calcular_base(despesa, 2, 'MEDIA_PONDERADA', config) == 70.0   # (100·1 + 60·3) / 4


def test_valor_fixo_em_magnitude_e_recusado_negativo_no_cadastro(app):
    from fluxocaixa.services.formula_engine import calcular_base, calcular_base_anual
    from fluxocaixa.services.validacao import RegraNegocioError
    from fluxocaixa.web.cenario_form import parse_config_base

    assert calcular_base(1, 1, 'VALOR_FIXO', {'valor': -500}) == 500.0   # dado legado
    assert calcular_base_anual(1, 'VALOR_FIXO', {'valor': -500}) == 500.0
    with pytest.raises(RegraNegocioError, match="O valor fixo da base é magnitude"):
        parse_config_base({'valor_fixo': '-10'}, 'VALOR_FIXO')
