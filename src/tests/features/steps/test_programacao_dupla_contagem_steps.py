"""Steps BDD — prévia e dupla contagem da programação de desembolso (R48).

Change: previa-e-dupla-contagem-da-programacao (CH-39c). Ilha: plano e
ano-base 2258 (aderência em 2257), ramos 2.965 e 2.964 (e receita 1.965),
órgãos 965001/965002, cenários "Cenário DC39 …".
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/programacao_dupla_contagem.feature")

PLANO = 2258


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, Movimento, ProgramacaoDesembolso, Qualificador,
        SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário DC39 %")).all():
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    ProgramacaoDesembolso.query.filter(ProgramacaoDesembolso.num_ano.in_((PLANO, PLANO - 1))).delete(
        synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == PLANO).all()
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(
            [q.seq_qualificador for q in quals])).delete(synchronize_session=False)
    sessao.flush()
    sessao.expunge_all()
    for q in sorted(Qualificador.query.filter(Qualificador.num_ano_exercicio == PLANO).all(),
                    key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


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


def _no(codigo):
    from fluxocaixa.models import Qualificador

    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=PLANO).first()
    if q is not None:
        return q
    pai = _no(codigo.rsplit(".", 1)[0]) if codigo.count(".") >= 2 else None
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"DC39 {codigo}",
                     num_ano_exercicio=PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('o plano de 2258 com o bloco "{b1}" e as folhas "{f1}" e "{f2}" '
                     'e o bloco "{b2}" com a folha "{f3}"'))
def plano(b1, f1, f2, b2, f3):
    for codigo in (b1, f1, f2, b2, f3):
        _no(codigo)
    _db().session.commit()


@given(parsers.parse('a receita "{codigo}" no plano de 2258'))
def receita(codigo):
    _no(codigo)
    _db().session.commit()


@given('os órgãos 965001 e 965002')
def orgaos():
    from fluxocaixa.models import Orgao
    from fluxocaixa.services.orgao_service import criar_orgao

    for cod in (965001, 965002):
        if _db().session.get(Orgao, cod) is None:
            criar_orgao(cod, f"Órgão DC39 {cod}")


@given(parsers.parse('um cenário "{nome}" com ano-base 2258'))
def cenario(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    contexto["cenario"] = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="dc39", ano_base=PLANO, num_periodos=12,
        tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='', config_despesa={},
        user_id=1).seq_simulador_cenario


@given(parsers.parse('hoje é {dia:d}/{mes:d}/{ano:d}'))
def hoje(relogio_fixo, dia, mes, ano):
    relogio_fixo(datetime(ano, mes, dia, 12, tzinfo=timezone.utc))


def _cota(valor, orgao, ano, mes):
    from fluxocaixa.services.programacao_service import registrar_cota

    registrar_cota(num_ano=ano, num_mes=mes, cod_orgao=orgao, val_cota=Decimal(valor),
                   dsc_referencia_ato="decreto-dc39")


@given(parsers.parse('cotas de {valor} do órgão {orgao:d} em 2257 de janeiro a março'))
def cotas_trimestre(valor, orgao):
    for mes in (1, 2, 3):
        _cota(valor, orgao, PLANO - 1, mes)


@given(parsers.parse('cotas de {valor} do órgão {orgao:d} em 2258-{mes:d}'))
def cotas(valor, orgao, mes):
    _cota(valor, orgao, PLANO, mes)


@given(parsers.parse('realizado de {valor} por mês em "{codigo}" em 2257 de janeiro a março'))
def realizado(valor, codigo):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    for mes in (1, 2, 3):
        _db().session.add(Movimento(
            dat_lancamento=date(PLANO - 1, mes, 10), seq_qualificador=_no(codigo).seq_qualificador,
            val_lancamento=Decimal(valor), cod_tipo_lancamento=TIPO_DEBITO,
            cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
            cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


@when(parsers.parse('peço a prévia do nó "{codigo}" com o fator "{fator}"'))
def pede_previa(contexto, codigo, fator):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.previsao_programacao_service import previa
    from fluxocaixa.services.validacao import RegraNegocioError

    simulador = _db().session.get(SimuladorCenario, contexto["cenario"])
    try:
        contexto["previa"] = previa(simulador, _no(codigo), {'fator_execucao': fator})
        contexto["erro"] = None
    except RegraNegocioError as exc:
        contexto["erro"] = str(exc)


@then(parsers.parse('o projetado anual é {valor}'))
def projetado(contexto, valor):
    assert contexto["previa"]["anual"] == float(valor), contexto["previa"]


@then(parsers.parse('a aderência de 2257 é {razao} em {meses:d} meses'))
def aderencia(contexto, razao, meses):
    ad = contexto["previa"]["aderencia"]
    assert (ad["ano"], ad["meses"], ad["razao"]) == (PLANO - 1, meses, float(razao)), ad


@then(parsers.parse('a aderência diz "{motivo}"'))
def aderencia_motivo(contexto, motivo):
    assert contexto["previa"]["aderencia"]["motivo"] == motivo


@then(parsers.parse('a prévia diz "{motivo}"'))
def previa_motivo(contexto, motivo):
    assert contexto["previa"]["motivo_lacuna"].startswith(motivo)


@then(parsers.parse('a recusa diz "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto["erro"] == mensagem


def _gravar(contexto, codigo, metodo, config):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao
    from fluxocaixa.services.previsao_programacao_service import avisos_da_gravacao

    seq = _no(codigo).seq_qualificador
    definir_marcacao(contexto["cenario"], seq, metodo, config, user_id=1)
    contexto["avisos"] = avisos_da_gravacao(contexto["cenario"], seq)


@given(parsers.parse('o nó "{codigo}" marcado com a programação dos órgãos "{orgaos}"'))
@when(parsers.parse('marco o nó "{codigo}" com a programação dos órgãos "{orgaos}"'))
def marca_orgaos(contexto, codigo, orgaos):
    _gravar(contexto, codigo, 'PROGRAMACAO', {'orgaos': orgaos.split(',')})


@when(parsers.parse('marco o nó "{codigo}" com a programação excluindo os órgãos "{orgaos}"'))
def marca_excluindo(contexto, codigo, orgaos):
    _gravar(contexto, codigo, 'PROGRAMACAO', {'orgaos_excluidos': orgaos.split(',')})


@when(parsers.parse('marco a folha "{codigo}" com valor fixo anual de {valor:d}'))
def marca_valor_fixo(contexto, codigo, valor):
    _gravar(contexto, codigo, 'VALOR_FIXO', {'valor_anual': valor})


@then(parsers.parse('a gravação avisa "{aviso}"'))
def gravacao_avisa(contexto, aviso):
    assert aviso in contexto["avisos"], contexto["avisos"]


@then('a gravação não avisa')
def gravacao_nao_avisa(contexto):
    assert contexto["avisos"] == []


@when("executo o cenário")
def executa(contexto):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    contexto["resultado"] = executar_simulacao(contexto["cenario"])


@then(parsers.parse('a execução avisa "{aviso}"'))
def execucao_avisa(contexto, aviso):
    avisos = contexto["resultado"]["execucao_marcacoes"]["avisos"]
    assert aviso in avisos, avisos


@then('a execução não avisa cotas em comum')
def execucao_sem_comum(contexto):
    avisos = contexto["resultado"]["execucao_marcacoes"]["avisos"]
    assert not any('em comum no ano' in a for a in avisos), avisos
