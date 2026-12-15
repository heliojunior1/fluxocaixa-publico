"""Steps BDD — avaliador restrito em decimal e cadastro de fórmula (previsao R35).

Change: avaliar-formulas-em-decimal-com-validacao-estrita. Ilhas 2153/2154,
ramo 1.954, parâmetro global ipca_bdd54, cenário "Cenário BDD54".
"""
import json
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/formula_decimal.feature")

ANO_PLANO, ANO_HIST = 2154, 2153
CENARIO = "Cenário BDD54"


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, Movimento, Qualificador, RubricaCalculo, SimuladorCenario,
    )
    from fluxocaixa.models.formula import CenarioPremissa, VariavelMacro

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter_by(nom_cenario=CENARIO).all():
        CenarioPremissa.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO_PLANO,
                                      Qualificador.num_qualificador.like("1.954%")).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        RubricaCalculo.query.filter(RubricaCalculo.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    VariavelMacro.query.filter_by(nom_parametro="ipca_bdd54").delete()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _q(codigo):
    from fluxocaixa.models import Qualificador

    return Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ANO_PLANO,
                                        ind_status='A').one()


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


# --- avaliador ----------------------------------------------------------------

@when(parsers.parse('avalio "{expressao}" com base "{base}"'))
def avalio(contexto, expressao, base):
    from fluxocaixa.services.avaliador_formula import avaliar_em_centavos

    contexto["resultado"] = avaliar_em_centavos(expressao, {"base": Decimal(base)})


@when(parsers.parse('tento avaliar "{expressao}" com base "{base}"'))
def tento_avaliar(contexto, expressao, base):
    from fluxocaixa.services.avaliador_formula import avaliar_em_centavos

    _capturar(contexto, avaliar_em_centavos, expressao, {"base": Decimal(base)})


@then(parsers.parse('o resultado é "{valor}"'))
def resultado(contexto, valor):
    assert contexto["resultado"] == Decimal(valor)


def _validar(contexto, expressao):
    from fluxocaixa.services.formula_engine import validar_formula

    contexto["validacao"] = validar_formula(expressao)


@when(parsers.parse('valido a expressão "{expressao}"'))
def valido(contexto, expressao):
    _validar(contexto, expressao)


@when("valido uma expressão com 4001 caracteres")
def valido_longa(contexto):
    _validar(contexto, "base" + " + 1" * 999 + "1")


@when("valido uma expressão com 51 níveis de parênteses")
def valido_profunda(contexto):
    _validar(contexto, "(" * 51 + "base" + ")" * 51)


@then(parsers.parse('a validação recusa com "{trecho}"'))
def recusa(contexto, trecho):
    ok, erro = contexto["validacao"]
    assert ok is False and trecho in erro, erro


# --- dados --------------------------------------------------------------------

@given(parsers.parse('a folha "{codigo}" de 2154 com lançamentos em 2153'))
def folha(codigo):
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    pai = Qualificador.query.filter_by(num_qualificador="1.954", num_ano_exercicio=ANO_PLANO).first()
    if pai is None:
        pai = Qualificador(num_qualificador="1.954", dsc_qualificador="BDD54 bloco",
                           num_ano_exercicio=ANO_PLANO, ind_status='A')
        _db().session.add(pai)
        _db().session.flush()
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BDD54 {codigo}",
                     num_ano_exercicio=ANO_PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador)
    _db().session.add(q)
    _db().session.flush()
    for mes in range(1, 13):
        _db().session.add(Movimento(
            dat_lancamento=date(ANO_HIST, mes, 10), seq_qualificador=q.seq_qualificador,
            val_lancamento=Decimal("100.00") * mes, cod_tipo_lancamento=TIPO_CREDITO,
            cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
            cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


@given(parsers.parse('o parâmetro global "{nome}"'))
def parametro(nome):
    from fluxocaixa.services import parametro_global_service

    parametro_global_service.criar(nome, "BDD54", "P")


@given(parsers.parse('a fórmula de biblioteca "{expressao}" na folha "{codigo}"'))
def formula_biblioteca(expressao, codigo):
    from fluxocaixa.models import RubricaCalculo

    _db().session.add(RubricaCalculo(
        seq_qualificador=_q(codigo).seq_qualificador, nom_formula="Fórmula BDD54",
        dsc_formula_expressao=expressao, cod_metodo_base="MEDIA_SIMPLES",
        json_config_base=json.dumps({"anos": [ANO_HIST]}), ind_status='A'))
    _db().session.commit()


@given(parsers.parse('um cenário "{nome}" com a folha "{codigo}" marcada com fórmula e ipca_bdd54 = "{valor}"'))
def cenario(contexto, nome, codigo, valor):
    from fluxocaixa.models.formula import CenarioPremissa
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="bdd54", ano_base=ANO_PLANO, num_periodos=12,
        tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='',
        config_despesa={}, user_id=1, json_config_base=json.dumps({"anos": [ANO_HIST]}))
    definir_marcacao(c.seq_simulador_cenario, _q(codigo).seq_qualificador, 'FORMULA', {},
                     user_id=1)
    _db().session.add(CenarioPremissa(seq_simulador_cenario=c.seq_simulador_cenario,
                                            nom_parametro="ipca_bdd54",
                                            val_parametro=Decimal(valor)))
    _db().session.commit()
    contexto["cenario"] = c.seq_simulador_cenario


# --- quando/então ---------------------------------------------------------------

@when(parsers.parse('executo o cenário "{nome}"'))
def executo(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    contexto["resultado_simulacao"] = executar_simulacao(contexto["cenario"])


@then(parsers.parse('a folha "{codigo}" fica como lacuna citando "{trecho}"'))
def lacuna(contexto, codigo, trecho):
    status = contexto["resultado_simulacao"]["execucao_marcacoes"]["status"][_q(codigo).seq_qualificador]
    assert status["status"] == "LACUNA" and trecho in status["nota"], status


@when(parsers.re(r'cadastro na biblioteca a fórmula "(?P<nome>[^"]*)" com a expressão '
                 r'"(?P<expressao>[^"]*)" para "(?P<codigo>[^"]+)"'))
def cadastro(contexto, nome, expressao, codigo):
    from fluxocaixa.services import formula_service

    _capturar(contexto, formula_service.criar, _q(codigo).seq_qualificador, nome, expressao)


@then(parsers.parse('recebo a mensagem "{mensagem}"'))
def mensagem(contexto, mensagem):
    assert contexto["erro"] is not None and mensagem in str(contexto["erro"]), contexto["erro"]


def _alterar(contexto, codigo, expressao, confirmado):
    from fluxocaixa.models import RubricaCalculo
    from fluxocaixa.services import formula_service

    f = RubricaCalculo.query.filter_by(seq_qualificador=_q(codigo).seq_qualificador).one()
    _capturar(contexto, formula_service.alterar, f.seq_rubrica_formula, f.nom_formula,
              expressao, confirmado=confirmado)


@when(parsers.parse('altero a expressão da fórmula da folha "{codigo}" para "{expressao}" sem confirmar'))
def altero_sem(contexto, codigo, expressao):
    _alterar(contexto, codigo, expressao, False)


@when(parsers.parse('altero a expressão da fórmula da folha "{codigo}" para "{expressao}" confirmando'))
def altero_com(contexto, codigo, expressao):
    _alterar(contexto, codigo, expressao, True)
    assert contexto["erro"] is None, contexto["erro"]


@then(parsers.parse('recebo um pedido de confirmação citando "{nome}"'))
def pedido(contexto, nome):
    from fluxocaixa.services.validacao import ConfirmacaoNecessariaError

    assert isinstance(contexto["erro"], ConfirmacaoNecessariaError), contexto["erro"]
    assert nome in contexto["erro"].impacto["cenarios"]


@then(parsers.parse('a fórmula da folha "{codigo}" é "{expressao}"'))
def formula_e(codigo, expressao):
    from fluxocaixa.models import RubricaCalculo

    _db().session.expire_all()
    f = RubricaCalculo.query.filter_by(seq_qualificador=_q(codigo).seq_qualificador,
                                       ind_status='A').one()
    assert f.dsc_formula_expressao == expressao


@when(parsers.parse('peço a prévia de "{expressao}" para "{codigo}" sem cenário'))
def previa(contexto, expressao, codigo):
    from fluxocaixa.services import formula_service

    # sem cenário: base padrão = média simples do ano do qualificador − 1 (2153)
    contexto["previa"] = formula_service.previa(expressao, _q(codigo).seq_qualificador)


@then(parsers.parse('a prévia não traz meses e diz "{mensagem}"'))
def previa_erro_unico(contexto, mensagem):
    assert contexto["previa"]["meses"] == [] and contexto["previa"]["erro"] == mensagem, contexto["previa"]


@then("o valor de janeiro da prévia é o dobro da base")
def dobro(contexto):
    meses = contexto["previa"]["meses"]
    assert contexto["previa"]["erro"] is None, contexto["previa"]
    assert [m["mes"] for m in meses] == list(range(1, 13))
    assert meses[0]["base"] == 100.0 and meses[0]["valor"] == 200.0



@given(parsers.parse('a fórmula da folha "{codigo}" inativada'))
def formula_inativada(codigo):
    from fluxocaixa.models import RubricaCalculo

    f = RubricaCalculo.query.filter_by(seq_qualificador=_q(codigo).seq_qualificador).one()
    f.ind_status = 'I'
    _db().session.commit()


@when(parsers.parse('reativo pela edição a fórmula da folha "{codigo}"'))
def reativo_pela_edicao(contexto, codigo):
    from fluxocaixa.models import RubricaCalculo
    from fluxocaixa.services import formula_service

    f = RubricaCalculo.query.filter_by(seq_qualificador=_q(codigo).seq_qualificador).one()
    _capturar(contexto, formula_service.alterar, f.seq_rubrica_formula, f.nom_formula,
              f.dsc_formula_expressao, ind_status='A')
    assert contexto["erro"] is None, contexto["erro"]


@then(parsers.parse('a fórmula da folha "{codigo}" está ativa'))
def formula_ativa(codigo):
    from fluxocaixa.models import RubricaCalculo

    _db().session.expire_all()
    assert RubricaCalculo.query.filter_by(
        seq_qualificador=_q(codigo).seq_qualificador).one().ind_status == 'A'


@then("a fórmula é gravada")
def formula_gravada(contexto):
    assert contexto["erro"] is None, contexto["erro"]


@when(parsers.parse('troco o qualificador da fórmula da folha "{origem}" para "{destino}"'))
def troco_qualificador(contexto, origem, destino):
    from fluxocaixa.models import RubricaCalculo
    from fluxocaixa.services import formula_service

    f = RubricaCalculo.query.filter_by(seq_qualificador=_q(origem).seq_qualificador).one()
    _capturar(contexto, formula_service.alterar, f.seq_rubrica_formula, f.nom_formula,
              f.dsc_formula_expressao, seq_qualificador=_q(destino).seq_qualificador)


@when(parsers.parse('inativo a fórmula da folha "{codigo}" sem confirmar'))
def inativo_sem_confirmar(contexto, codigo):
    from fluxocaixa.models import RubricaCalculo
    from fluxocaixa.services import formula_service

    f = RubricaCalculo.query.filter_by(seq_qualificador=_q(codigo).seq_qualificador).one()
    _capturar(contexto, formula_service.inativar, f.seq_rubrica_formula)
