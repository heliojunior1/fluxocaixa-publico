"""Steps BDD — prever despesa pela programação de desembolso (R47).

Change: prever-despesa-pela-programacao-de-desembolso (CH-39b). Ilha: plano e
ano-base 2256 (realizado em 2255), ramo 2.967 (e receita 1.967), órgãos
967001/967002, fonte 1.967 vigente em 2256, cenários "Cenário PD39 …".
"""
import json
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/programacao_desembolso.feature")

PLANO = 2256


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, FonteRecurso, Movimento, ProgramacaoDesembolso,
        ProjecaoValor, ProjecaoVersao, Qualificador, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário PD39 %")).all():
        for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).all():
            ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
            sessao.delete(v)
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    ProgramacaoDesembolso.query.filter(ProgramacaoDesembolso.num_ano == PLANO).delete(
        synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.cod_fonte_stn == '967').delete(synchronize_session=False)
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
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"PD39 {codigo}",
                     num_ano_exercicio=PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('o plano de 2256 com o bloco "{bloco}" e as folhas "{f1}" e "{f2}"'))
def plano(bloco, f1, f2):
    _no(bloco)
    _no(f1)
    _no(f2)
    _db().session.commit()


@given(parsers.parse('a receita "{codigo}" no plano de 2256'))
def receita(codigo):
    _no(codigo)
    _db().session.commit()


@given(parsers.parse('os órgãos 967001 e 967002 e a fonte "1.967" vigente em 2256'))
def orgaos_e_fonte():
    from fluxocaixa.models import Orgao
    from fluxocaixa.services.fonte_recurso_service import criar_fonte
    from fluxocaixa.services.orgao_service import criar_orgao

    for cod in (967001, 967002):
        if _db().session.get(Orgao, cod) is None:
            criar_orgao(cod, f"Órgão PD39 {cod}")
    criar_fonte('1', '967', 'Fonte PD39', PLANO)
    _db().session.commit()


def _criar(nome, despesa='', config_despesa=None):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    return criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="pd39", ano_base=PLANO, num_periodos=12,
        tipo_cenario_receita='', config_receita={},
        tipo_cenario_despesa=despesa, config_despesa=config_despesa or {},
        user_id=1).seq_simulador_cenario


@given(parsers.parse('um cenário "{nome}" com ano-base 2256'))
def cenario(contexto, nome):
    contexto["cenario"] = _criar(nome)


def _cota(valor, orgao, mes, qualificador=None, fonte=None):
    from fluxocaixa.models import FonteRecurso
    from fluxocaixa.services.programacao_service import registrar_cota

    seq_fonte = None
    if fonte:
        seq_fonte = FonteRecurso.query.filter_by(cod_fonte_stn=fonte.split('.')[1],
                                                 num_exercicio_vigencia=PLANO).one().seq_fonte_recurso
    registrar_cota(num_ano=PLANO, num_mes=mes, cod_orgao=orgao, val_cota=Decimal(valor),
                   dsc_referencia_ato="decreto-pd39",
                   seq_qualificador=_no(qualificador).seq_qualificador if qualificador else None,
                   seq_fonte_recurso=seq_fonte)


@given(parsers.re(r'cotas de (?P<valor>[\d.]+) do órgão (?P<orgao>\d+) em 2256-(?P<mes>\d+)$'))
def cotas(valor, orgao, mes):
    _cota(valor, int(orgao), int(mes))


@given(parsers.parse('cotas de {valor} do órgão {orgao:d} em 2256-{mes:d} na fonte "{fonte}"'))
def cotas_fonte(valor, orgao, mes, fonte):
    _cota(valor, orgao, mes, fonte=fonte)


@given(parsers.parse('cotas de {valor} do órgão {orgao:d} em 2256-{mes:d} para o qualificador "{codigo}"'))
def cotas_qualificador(valor, orgao, mes, codigo):
    _cota(valor, orgao, mes, qualificador=codigo)


@given(parsers.parse('a folha "{codigo}" com {valor} de realizado em {ano:d}'))
def realizado(codigo, valor, ano):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=date(ano, 3, 10), seq_qualificador=_no(codigo).seq_qualificador,
        val_lancamento=Decimal(valor), cod_tipo_lancamento=TIPO_DEBITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


def _marcar(contexto, codigo, config):
    from fluxocaixa.services.metodo_qualificador_service import PROGRAMACAO, definir_marcacao
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        definir_marcacao(contexto["cenario"], _no(codigo).seq_qualificador, PROGRAMACAO,
                         config, user_id=1)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = str(exc)


@when(parsers.re(r'marco (a folha|o bloco) "(?P<codigo>[^"]+)" com a programação$'))
def marca(contexto, codigo):
    _marcar(contexto, codigo, {})
    assert contexto["erro"] is None, contexto["erro"]


@when(parsers.parse('marco a folha "{codigo}" com a programação e o fator "{fator}"'))
def marca_fator(contexto, codigo, fator):
    _marcar(contexto, codigo, {'fator_execucao': fator})
    assert contexto["erro"] is None, contexto["erro"]


@when(parsers.parse('marco a folha "{codigo}" com a programação excluindo o órgão "{orgao}"'))
def marca_excluindo(contexto, codigo, orgao):
    _marcar(contexto, codigo, {'orgaos_excluidos': [orgao]})
    assert contexto["erro"] is None, contexto["erro"]


@when(parsers.parse('marco a folha "{codigo}" com a programação na fonte "{fonte}"'))
def marca_fonte(contexto, codigo, fonte):
    _marcar(contexto, codigo, {'fontes': [fonte]})
    assert contexto["erro"] is None, contexto["erro"]


@when(parsers.parse('marco a folha "{codigo}" com a programação do qualificador "{qualificador}"'))
def marca_qualificador(contexto, codigo, qualificador):
    _marcar(contexto, codigo, {'qualificadores': [qualificador]})
    assert contexto["erro"] is None, contexto["erro"]


@when(parsers.parse('marco a folha "{codigo}" com a configuração {configuracao}'))
def marca_config(contexto, codigo, configuracao):
    _marcar(contexto, codigo, json.loads(configuracao))


@when("executo o cenário")
def executa(contexto):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    contexto["resultado"] = executar_simulacao(contexto["cenario"])


def _execucao(contexto):
    return contexto["resultado"].get("execucao_marcacoes") or {}


@then(parsers.parse('a folha "{codigo}" é projetada em {valor} no mês {mes:d}'))
def projetada(contexto, codigo, valor, mes):
    df = contexto["resultado"]["projecao_despesa_detalhada"]
    linhas = df[(df["seq_qualificador"] == _no(codigo).seq_qualificador)
                & (df["data"].dt.month == mes)]
    assert round(float(linhas["valor_projetado"].sum()), 2) == float(valor), (
        _execucao(contexto).get("status"), _execucao(contexto).get("avisos"))


@then(parsers.parse('a folha "{codigo}" fica em lacuna com "{motivo}"'))
def lacuna(contexto, codigo, motivo):
    status = _execucao(contexto)["status"][_no(codigo).seq_qualificador]
    assert status["status"] == "LACUNA", status
    assert status["nota"].startswith(motivo), status


@then(parsers.parse('a execução avisa "{aviso}"'))
def avisa(contexto, aviso):
    assert any(a.startswith(aviso) for a in _execucao(contexto)["avisos"]), _execucao(contexto)["avisos"]


@when(parsers.parse('crio o cenário "{nome}" com a programação como padrão da despesa'))
def cria_padrao(contexto, nome):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        _criar(nome, 'PROGRAMACAO', {'seq_qualificadores': [_no("2.967.1").seq_qualificador]})
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = str(exc)


@then(parsers.parse('a recusa diz "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto["erro"] == mensagem


@then(parsers.parse('a recusa contém "{trecho}"'))
def recusa_contem(contexto, trecho):
    assert trecho in (contexto["erro"] or ""), contexto["erro"]


@then(parsers.parse('a recusa começa com "{inicio}"'))
def recusa_comeca(contexto, inicio):
    assert (contexto["erro"] or "").startswith(inicio), contexto["erro"]


@then(parsers.parse('a marcação de "{codigo}" guarda {configuracao}'))
def guarda(contexto, codigo, configuracao):
    from fluxocaixa.models import CenarioTecnica

    assert contexto["erro"] is None, contexto["erro"]
    m = CenarioTecnica.query.filter_by(seq_simulador_cenario=contexto["cenario"],
                                      seq_qualificador=_no(codigo).seq_qualificador).one()
    assert json.loads(m.json_configuracao) == json.loads(configuracao)


@when(parsers.parse('salvo a versão "{nome}" do cenário'))
def salva_versao(contexto, nome):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    contexto["versao"] = salvar_projecao_como_versao(contexto["cenario"], nome, user_id=1)


@then(parsers.parse('a versão guarda a programação de 2256 de "{codigo}" com {valor} em março '
                    'e a configuração {configuracao}'))
def versao_guarda(contexto, codigo, valor, configuracao):
    resumo = json.loads(contexto["versao"].json_resumo)
    programacao = resumo["programacao"]
    assert programacao["ano"] == PLANO and programacao["lido_em"]
    [marcacao] = [m for m in programacao["marcacoes"] if m["codigo"] == codigo]
    assert marcacao["totais_mensais"][2] == float(valor)
    assert len(marcacao["totais_mensais"]) == 12
    assert marcacao["configuracao"] == json.loads(configuracao)


@then("a programação de desembolso não foi lida")
def nao_lida(contexto):
    assert "programacao" not in _execucao(contexto)


@when(parsers.parse('peço um backtest da despesa com o método "{metodo}"'))
def backtest(contexto, metodo):
    from fluxocaixa.services.backtest_execucao_service import validar_pedido
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        validar_pedido({'perna': 'D', 'anos_teste': [2024], 'modelos': [metodo]})
        contexto["erro"] = None
    except RegraNegocioError as exc:
        contexto["erro"] = str(exc)
