"""Unitários — cadastro de fórmula e prévia (previsao R35).

Change: avaliar-formulas-em-decimal-com-validacao-estrita. Ilhas 2155/2156,
ramo 1.955, parâmetro global `taxa_u55`.
"""
import json
from datetime import date
from decimal import Decimal

import pytest


@pytest.fixture()
def ilha(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import (
        CenarioExpressao, Movimento, Qualificador, RubricaCalculo, SimuladorCenario,
    )
    from fluxocaixa.models.base import db
    from fluxocaixa.models.formula import CenarioPremissa, VariavelMacro
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    def limpar():
        db.session.rollback()
        for c in SimuladorCenario.query.filter_by(nom_cenario="Cenário U55").all():
            CenarioPremissa.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
            CenarioExpressao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
            db.session.delete(c)
        quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == 2156).all()
        seqs = [q.seq_qualificador for q in quals]
        if seqs:
            RubricaCalculo.query.filter(RubricaCalculo.seq_qualificador.in_(seqs)).delete(
                synchronize_session=False)
            Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
                synchronize_session=False)
        db.session.flush()
        for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
            db.session.delete(q)
            db.session.flush()
        VariavelMacro.query.filter(VariavelMacro.nom_parametro.like("taxa_u55%")).delete(
            synchronize_session=False)
        db.session.commit()
        db.session.expunge_all()

    definir_usuario_corrente(1)
    limpar()
    pai = Qualificador(num_qualificador="1.955", dsc_qualificador="U55 bloco",
                       num_ano_exercicio=2156, ind_status='A')
    db.session.add(pai)
    db.session.flush()
    folhas = {}
    for codigo in ("1.955.1", "1.955.2"):
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"U55 {codigo}",
                         num_ano_exercicio=2156, ind_status='A',
                         cod_qualificador_pai=pai.seq_qualificador)
        db.session.add(q)
        db.session.flush()
        folhas[codigo] = q.seq_qualificador
    for mes in range(1, 13):
        db.session.add(Movimento(
            dat_lancamento=date(2155, mes, 5), seq_qualificador=folhas["1.955.1"],
            val_lancamento=Decimal("10.00"), cod_tipo_lancamento=TIPO_CREDITO,
            cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
            cod_pessoa_inclusao=1, ind_status='A'))
    db.session.add(VariavelMacro(nom_parametro="taxa_u55", cod_tipo='P', ind_status='A'))
    db.session.add(VariavelMacro(nom_parametro="taxa_u55_inativa", cod_tipo='P', ind_status='I'))
    db.session.commit()
    yield {"pai": pai.seq_qualificador, **folhas}
    limpar()


def _criar(seq, nome="Fórmula U55", expressao="base * 2"):
    from fluxocaixa.services import formula_service

    return formula_service.criar(seq, nome, expressao)


def test_nome_repetido_e_aceito(ilha):
    """R35 (como a referência): nome obrigatório, sem unicidade."""
    _criar(ilha["1.955.1"])
    assert _criar(ilha["1.955.2"], nome="Fórmula U55").nom_formula == "Fórmula U55"


def test_uma_formula_por_qualificador_em_qualquer_situacao(ilha):
    from fluxocaixa.models.base import db
    from fluxocaixa.services.validacao import RegraNegocioError

    f = _criar(ilha["1.955.1"])
    with pytest.raises(RegraNegocioError, match=r'\("Fórmula U55", ativa\): altere a existente.'):
        _criar(ilha["1.955.1"], nome="Outra U55")
    f.ind_status = 'I'
    db.session.commit()
    with pytest.raises(RegraNegocioError, match=r'\("Fórmula U55", inativa\)'):
        _criar(ilha["1.955.1"], nome="Outra U55")


def test_qualificador_inativo_recusado(ilha):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.validacao import RegraNegocioError

    db.session.get(Qualificador, ilha["1.955.2"]).ind_status = 'I'
    db.session.commit()
    with pytest.raises(RegraNegocioError, match="A fórmula só se aplica a qualificador ativo."):
        _criar(ilha["1.955.2"])


def test_parametro_inativo_nao_e_variavel_conhecida(ilha):
    from fluxocaixa.services.validacao import RegraNegocioError

    _criar(ilha["1.955.1"], expressao="base * (1 + taxa_u55)")  # ativo: aceito
    with pytest.raises(RegraNegocioError, match="A variável taxa_u55_inativa não é a base"):
        _criar(ilha["1.955.2"], nome="Outra U55", expressao="base * taxa_u55_inativa")


def test_alterar_valida_variaveis_e_nao_revalida_qualificador_que_nao_mudou(ilha):
    """Referência: a folha que virou pai ainda deixa editar/inativar a fórmula."""
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services import formula_service
    from fluxocaixa.services.validacao import RegraNegocioError

    f = _criar(ilha["1.955.1"])
    with pytest.raises(RegraNegocioError, match="As variáveis nada_u55, outra_u55 não são"):
        formula_service.alterar(f.seq_rubrica_formula, f.nom_formula,
                                "base * nada_u55 + outra_u55", confirmado=True)
    db.session.add(Qualificador(num_qualificador="1.955.1.1", dsc_qualificador="U55 filho",
                                num_ano_exercicio=2156, ind_status='A',
                                cod_qualificador_pai=ilha["1.955.1"]))
    db.session.commit()
    alterada = formula_service.alterar(f.seq_rubrica_formula, f.nom_formula, "base * 3",
                                       ind_status='I', confirmado=True)
    assert alterada.dsc_formula_expressao == "base * 3" and alterada.ind_status == 'I'


def test_formula_grava_sem_metodo_de_base_proprio(ilha):
    f = _criar(ilha["1.955.1"])
    assert f.cod_metodo_base == 'MEDIA_SIMPLES' and f.json_config_base == '{}'


def test_inativar_o_inativo_so_regrava(ilha):
    from fluxocaixa.services import formula_service

    f = _criar(ilha["1.955.1"])
    formula_service.inativar(f.seq_rubrica_formula)
    assert formula_service.inativar(f.seq_rubrica_formula).ind_status == 'I'


def _cenario():
    from fluxocaixa.models.base import db
    from fluxocaixa.models.formula import CenarioPremissa
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(
        nom_cenario="Cenário U55", dsc_cenario="u55", ano_base=2156, num_periodos=12,
        tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='', config_despesa={},
        user_id=1, json_config_base=json.dumps({"anos": [2155]}))
    db.session.add(CenarioPremissa(seq_simulador_cenario=c.seq_simulador_cenario,
                                         nom_parametro="taxa_u55", val_parametro=Decimal("0.5")))
    db.session.commit()
    return c.seq_simulador_cenario


def test_formula_propria_de_cenario_valida_variaveis(ilha):
    from fluxocaixa.services.formula_cenario_service import definir_formula_propria
    from fluxocaixa.services.validacao import RegraNegocioError

    seq = _cenario()
    with pytest.raises(RegraNegocioError, match="A variável nada_u55 não é a base"):
        definir_formula_propria(seq, ilha["1.955.1"], "base * nada_u55", user_id=1)


def test_previa_com_cenario_usa_base_e_parametros_dele(ilha):
    from fluxocaixa.services import formula_service

    seq = _cenario()
    r = formula_service.previa("base * (1 + taxa_u55)", ilha["1.955.1"], seq_simulador_cenario=seq)
    assert r["erro"] is None
    assert r["meses"][0]["base"] == 10.0 and r["meses"][0]["valor"] == 15.0


def test_previa_mes_sem_base_so_entra_se_a_expressao_nao_usa_base(ilha):
    from fluxocaixa.services import formula_service

    # 1.955.2 não tem realizado: com `base` é erro único (R40); sem `base`, os 12 meses
    r = formula_service.previa("base * 2", ilha["1.955.2"])
    assert r["meses"] == [] and r["erro"] == "Fórmula não pôde ser avaliada: sem série nos anos da base para a variável base."
    r = formula_service.previa("100 * 2", ilha["1.955.2"])
    assert len(r["meses"]) == 12 and r["meses"][0]["base"] is None and r["meses"][0]["valor"] == 200.0


def test_previa_com_cenario_inexistente_recusa(ilha):
    from fluxocaixa.services import formula_service
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="Cenário de previsão não encontrado."):
        formula_service.previa("base * 2", ilha["1.955.1"], seq_simulador_cenario=99999999)


def test_rota_validar_usa_a_regra_da_gravacao(ilha, client):
    resp = client.post("/formulas/validar", json={"expressao": "base * nada_u55"})
    corpo = resp.json()
    assert corpo["valida"] is False and "A variável nada_u55 não é a base" in corpo["erro"]



def _lancar(seq, ano, mes, valor):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.base import db
    from fluxocaixa.models.lancamento import TIPO_CREDITO, TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    db.session.add(Movimento(
        dat_lancamento=date(ano, mes, 5), seq_qualificador=seq, val_lancamento=abs(Decimal(valor)),
        cod_tipo_lancamento=TIPO_CREDITO if Decimal(valor) >= 0 else TIPO_DEBITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    db.session.commit()


def test_previa_em_magnitude_e_so_meses_com_base(ilha):
    """Referência: base em magnitude (média dos absolutos de cada ano); com
    `base`, só os meses que têm base entram — e dentro do período carregado
    o mês sem lançamento tem base ZERO (R40), não fica de fora."""
    from fluxocaixa.services import formula_service

    _lancar(ilha["1.955.2"], 2155, 3, "-40.00")     # despesa: base 40, não -40
    r = formula_service.previa("base * 2", ilha["1.955.2"])
    assert r["erro"] is None
    meses = {m["mes"]: (m["base"], m["valor"]) for m in r["meses"]}
    assert meses[3] == (40.0, 80.0)
    assert {1, 2, 3} <= set(meses)
    assert all(v == (0.0, 0.0) for mes, v in meses.items() if mes != 3)


def test_troca_de_qualificador_grava(ilha):
    from fluxocaixa.services import formula_service

    f = _criar(ilha["1.955.1"])
    alterada = formula_service.alterar(f.seq_rubrica_formula, f.nom_formula, "base * 2",
                                       seq_qualificador=ilha["1.955.2"], confirmado=True)
    assert alterada.seq_qualificador == ilha["1.955.2"]


def test_mensagens_do_cadastro(ilha):
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="O nome da fórmula deve ter no máximo 100 caracteres."):
        _criar(ilha["1.955.1"], nome="x" * 101)
    with pytest.raises(RegraNegocioError, match="Qualificador financeiro não encontrado."):
        _criar(99999999)
    with pytest.raises(RegraNegocioError, match="A rubrica \\(qualificador financeiro\\) da fórmula é obrigatória."):
        _criar(None)
