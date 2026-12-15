"""Steps BDD — aplicar recomendações do backtest mostrando a diferença (R46).

Change: aplicar-recomendacoes-com-diferenca (CH-37b). Ilha: plano de 2244,
ramo 1.972, cenários "Cenário RD37 …", execuções marcadas `"ilha": "RD37"`.
"""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/recomendacao_com_diferenca.feature")

PLANO = 2244


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        BacktestCandidato, BacktestRodada, CenarioDefinicao, CenarioTecnica, Qualificador,
        SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for e in BacktestRodada.query.filter(BacktestRodada.txt_parametro.like('%RD37%')).all():
        BacktestCandidato.query.filter_by(seq_backtest_execucao=e.seq_backtest_execucao).delete()
        sessao.delete(e)
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário RD37 %")).all():
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == PLANO).all()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


@pytest.fixture()
def contexto():
    return {"execucoes": []}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _no(codigo):
    from fluxocaixa.models import Qualificador

    return Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=PLANO).first()


def _folha(codigo):
    from fluxocaixa.models import Qualificador

    existente = _no(codigo)
    if existente is not None:
        return existente
    ramo = codigo.rsplit(".", 1)[0]
    pai = _no(ramo)
    if pai is None:
        pai = Qualificador(num_qualificador=ramo, dsc_qualificador=f"RD37 {ramo}",
                           num_ano_exercicio=PLANO, ind_status='A')
        _db().session.add(pai)
        _db().session.flush()
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"RD37 {codigo}",
                     num_ano_exercicio=PLANO, ind_status='A', cod_qualificador_pai=pai.seq_qualificador)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('as folhas "{a}", "{b}" e "{c}" no plano de 2244'))
def folhas(a, b, c):
    for codigo in (a, b, c):
        _folha(codigo)
    _db().session.commit()


@given(parsers.parse('um cenário "{nome}" de 2244 com padrão "{modelo}" na receita'))
def cenario(contexto, nome, modelo):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    folhas = [_no(c).seq_qualificador for c in ("1.972.1", "1.972.2", "1.972.3")]
    c = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="rd37", ano_base=PLANO, num_periodos=12,
        tipo_cenario_receita=modelo, config_receita={'seq_qualificadores': folhas},
        tipo_cenario_despesa='', config_despesa={}, user_id=1)
    contexto["cenario"] = c.seq_simulador_cenario


@given(parsers.parse('o bloco "{codigo}" marcado com valor fixo anual de {valor:d}'))
def bloco_valor_fixo(contexto, codigo, valor):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(contexto["cenario"], _no(codigo).seq_qualificador, 'VALOR_FIXO',
                     {'valor_anual': valor}, user_id=1)


@given(parsers.parse('o bloco "{codigo}" marcado com o modelo "{modelo}"'))
@given(parsers.parse('a folha "{codigo}" marcada com o modelo "{modelo}"'))
def marcado_modelo(contexto, codigo, modelo):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(contexto["cenario"], _no(codigo).seq_qualificador, 'MODELO',
                     {'modelo': modelo}, user_id=1)


def _execucao(contexto, situacao, pares):
    from fluxocaixa.models import BacktestCandidato, BacktestRodada
    from fluxocaixa.utils import relogio

    e = BacktestRodada(cod_situacao=situacao, cod_tipo_lancamento='C',
                         txt_parametro='{"ilha": "RD37"}', dat_inclusao=relogio.agora())
    _db().session.add(e)
    _db().session.flush()
    for modelo, codigo in pares:
        _db().session.add(BacktestCandidato(
            seq_backtest_execucao=e.seq_backtest_execucao,
            seq_qualificador=_no(codigo).seq_qualificador, ind_folha='S', cod_modelo=modelo,
            val_wmape=1.0, ind_recomendado='S'))
    _db().session.commit()
    contexto["execucoes"].append(e.seq_backtest_execucao)


@given(parsers.re(r'uma execução concluída que recomenda "(?P<modelo>[^"]+)" para "(?P<codigo>[^"]+)"$'))
def execucao_uma(contexto, modelo, codigo):
    _execucao(contexto, 'C', [(modelo, codigo)])


@given(parsers.parse('uma execução concluída que recomenda "{m1}" para "{f1}" e "{m2}" para "{f2}"'))
def execucao_duas(contexto, m1, f1, m2, f2):
    _execucao(contexto, 'C', [(m1, f1), (m2, f2)])


@given("uma execução em erro")
def execucao_erro(contexto):
    _execucao(contexto, 'X', [("ARIMA", "1.972.1")])


def _listar(contexto, seq_backtest=None):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.metodo_qualificador_service import recomendacoes_aplicaveis
    from fluxocaixa.services.validacao import RegraNegocioError

    simulador = _db().session.get(SimuladorCenario, contexto["cenario"])
    try:
        contexto["recs"] = {r['num_qualificador']: r for r in
                            recomendacoes_aplicaveis(simulador, seq_backtest)}
        contexto["erro"] = None
    except RegraNegocioError as exc:
        contexto["erro"] = str(exc)


@when("a tela de métodos lista as recomendações")
def lista(contexto):
    _listar(contexto)


@when("a tela de métodos lista as recomendações da primeira execução")
def lista_primeira(contexto):
    _listar(contexto, contexto["execucoes"][0])


@when("a tela de métodos lista as recomendações dessa execução")
def lista_essa(contexto):
    _listar(contexto, contexto["execucoes"][-1])


@when(parsers.parse("a tela de métodos lista as recomendações da execução {seq:d}"))
def lista_seq(contexto, seq):
    _listar(contexto, seq)


@then(parsers.parse('"{codigo}" aparece com método atual "{metodo}", origem "{origem}" e muda o método'))
def muda(contexto, codigo, metodo, origem):
    r = contexto["recs"][codigo]
    assert (r['metodo_atual'], r['origem'], r['muda_metodo']) == (metodo, origem, True)


@then(parsers.parse('"{codigo}" aparece com método atual "{metodo}", origem "{origem}" e não muda o método'))
def nao_muda(contexto, codigo, metodo, origem):
    r = contexto["recs"][codigo]
    assert (r['metodo_atual'], r['origem'], r['muda_metodo']) == (metodo, origem, False)


@then(parsers.parse('a lista tem só "{codigo}" com "{modelo}"'))
def so_uma(contexto, codigo, modelo):
    assert {k: r['modelo'] for k, r in contexto["recs"].items()} == {codigo: modelo}


@then(parsers.parse('a recusa diz "{mensagem}"'))
def recusa(contexto, mensagem):
    esperado = mensagem.replace("{n}", str(contexto["execucoes"][-1])) if contexto["execucoes"] else mensagem
    assert contexto["erro"] == esperado


@when("aplico as recomendações sem marcar nenhuma")
def aplica_nada(contexto, client):
    r = client.post(f"/simulador/{contexto['cenario']}/recomendacoes", data={},
                    follow_redirects=True)
    contexto["erro"] = "Informe ao menos uma recomendação aceita." \
        if "Informe ao menos uma recomendação aceita." in r.text else r.text[:300]


@when(parsers.parse('aplico pela tela as recomendações de "{f1}" e "{f2}"'))
def aplica(contexto, client, f1, f2):
    r = client.post(f"/simulador/{contexto['cenario']}/recomendacoes",
                    data={"seq_qualificador": [str(_no(f1).seq_qualificador),
                                               str(_no(f2).seq_qualificador)]},
                    follow_redirects=True)
    assert r.status_code == 200, r.text[:300]
    contexto["html"] = r.text


@then(parsers.parse('a tela informa "{mensagem}"'))
def tela_informa(contexto, mensagem):
    assert mensagem in contexto["html"]


@then(parsers.parse('a folha "{codigo}" fica com marcação própria do modelo "{modelo}"'))
def marcacao_propria(contexto, codigo, modelo):
    import json

    from fluxocaixa.models import CenarioTecnica

    m = CenarioTecnica.query.filter_by(seq_simulador_cenario=contexto["cenario"],
                                      seq_qualificador=_no(codigo).seq_qualificador).one()
    assert (m.cod_metodo, json.loads(m.json_configuracao)['modelo']) == ('MODELO', modelo)


@then("nenhuma marcação é gravada no cenário")
def nada_gravado(contexto):
    from fluxocaixa.models import CenarioTecnica

    assert CenarioTecnica.query.filter_by(seq_simulador_cenario=contexto["cenario"]).count() == 0
