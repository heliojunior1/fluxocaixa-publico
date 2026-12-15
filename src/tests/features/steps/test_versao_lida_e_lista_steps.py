"""Steps BDD — versão lida pelo DFC e lista de cenários (R50, R51).

Change: faixa-da-versao-lida-e-lista-de-cenarios (CH-40b + CH-40c). Ilha:
plano e ano-base 2230, ramo 2.959, cenários "Cenário VL40 …".
"""
import re

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/versao_lida_e_lista.feature")

PLANO = 2230


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, ProjecaoValor, ProjecaoVersao, Qualificador,
        SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário VL40 %")).all():
        for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).all():
            ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
            sessao.delete(v)
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    sessao.expunge_all()
    for q in sorted(Qualificador.query.filter(Qualificador.num_ano_exercicio == PLANO).all(),
                    key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


@pytest.fixture()
def contexto():
    return {"versoes": {}}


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
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"VL40 {codigo}",
                     num_ano_exercicio=PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('o plano de 2230 com a despesa "{codigo}"'))
def plano(codigo):
    _no(codigo)
    _db().session.commit()


@given(parsers.parse('um cenário "{nome}" de 2230'))
def cenario(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    contexto["cenario"] = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="vl40", ano_base=PLANO, num_periodos=12,
        tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='', config_despesa={},
        user_id=1).seq_simulador_cenario
    _sem_versoes_orfas(contexto["cenario"])


def _sem_versoes_orfas(seq):
    """O SQLite reaproveita o seq de cenário apagado por outro teste, e versões
    órfãs dele passariam por versões deste cenário."""
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao

    for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=seq).all():
        ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
        _db().session.delete(v)
    _db().session.commit()


def _publicar(contexto, nome, justificativa=None):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    v = salvar_projecao_como_versao(contexto["cenario"], nome, user_id=1, publicar=True,
                                    justificativa=justificativa)
    contexto["versoes"][nome] = v.seq_projecao_versao


@given(parsers.parse('as versões "{a}" e "{b}" publicadas nessa ordem'))
def duas_versoes(contexto, a, b):
    _publicar(contexto, a)
    _publicar(contexto, b)


@given(parsers.parse('a versão "{nome}" publicada'))
def uma_versao(contexto, nome):
    _publicar(contexto, nome)


@given(parsers.parse('a versão "{nome}" publicada com a justificativa "{justificativa}"'))
def versao_com_justificativa(contexto, nome, justificativa):
    _publicar(contexto, nome, justificativa)


@given('o cenário inativado')
def inativado(contexto):
    from fluxocaixa.models import SimuladorCenario

    _db().session.get(SimuladorCenario, contexto["cenario"]).ind_status = 'I'
    _db().session.commit()


@given(parsers.parse('a folha "{codigo}" marcada com a programação sem cronograma'))
def marcada(contexto, codigo):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(contexto["cenario"], _no(codigo).seq_qualificador, 'PROGRAMACAO', {}, user_id=1)


@given(parsers.parse('a folha "{codigo}" marcada como sem projeção'))
def sem_projecao(contexto, codigo):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    _no(codigo)
    _db().session.commit()
    definir_marcacao(contexto["cenario"], _no(codigo).seq_qualificador, 'SEM_PROJECAO',
                     {'motivo': 'vl40'}, user_id=1)


@when('abro a tela do cenário')
def abre(contexto, client):
    contexto["html"] = client.get(f"/simulador/{contexto['cenario']}").text
    contexto["historico"] = client.get(f"/simulador/{contexto['cenario']}/historico").text


@when('abro o histórico do cenário')
def abre_historico(contexto, client):
    contexto["historico"] = client.get(f"/simulador/{contexto['cenario']}/historico").text


@when(parsers.parse('abro o detalhe da versão "{nome}"'))
def abre_detalhe(contexto, client, nome):
    contexto["detalhe"] = client.get(
        f"/simulador/{contexto['cenario']}/historico/{contexto['versoes'][nome]}").text


def _faixa(html):
    return re.search(r'data-testid="faixa-versao-dfc" data-estado="(\w+)".*?</div>', html, re.S)


@then(parsers.parse('a faixa está no estado "{estado}" e diz "{texto}"'))
def faixa_diz(contexto, estado, texto):
    faixa = _faixa(contexto["html"])
    assert faixa.group(1) == estado and texto in faixa.group(0), faixa.group(0)


@then(parsers.parse('a faixa está no estado "{estado}" e cita a versão "{nome}"'))
def faixa_cita(contexto, estado, nome):
    faixa = _faixa(contexto["html"])
    assert faixa.group(1) == estado
    assert f'O DFC projetado lê a versão &#34;{nome}&#34;' in faixa.group(0) \
        or f'O DFC projetado lê a versão "{nome}"' in faixa.group(0), faixa.group(0)


@then(parsers.parse('na lista de versões só "{nome}" tem a marca "Lida pelo DFC"'))
def so_uma_lida(contexto, nome):
    marcas = re.findall(r'data-testid="lida-pelo-dfc-(\d+)"', contexto["historico"])
    assert marcas == [str(contexto["versoes"][nome])]


@then('na lista de versões nenhuma tem a marca "Lida pelo DFC"')
def nenhuma_lida(contexto):
    assert 'lida-pelo-dfc-' not in contexto["historico"]


@then(parsers.parse('a versão "{nome}" mostra "{texto}"'))
def versao_mostra(contexto, nome, texto):
    bloco = re.search(rf'data-testid="ressalva-texto-{contexto["versoes"][nome]}">(.*?)</div>',
                      contexto["historico"], re.S)
    assert bloco and texto in bloco.group(1), contexto["historico"][-2000:]


@then(parsers.parse('os insumos mostram a rubrica "{codigo}" com o método "{metodo}"'))
def insumos_rubrica(contexto, codigo, metodo):
    linha = re.search(rf'data-testid="insumo-rubrica-{re.escape(codigo)}">.*?</tr>', contexto["detalhe"], re.S)
    assert linha and f'<td class="px-2 py-1">{metodo}</td>' in linha.group(0)


@then('os insumos mostram a ressalva')
def insumos_ressalva(contexto):
    assert 'data-testid="insumo-ressalva"' in contexto["detalhe"]


@when(parsers.parse('listo os cenários "{situacao}"'))
def lista(contexto, client, situacao):
    contexto["lista"] = client.get(f"/simulador?situacao={situacao}").text


@then('o cenário aparece com o botão de reativar')
def com_reativar(contexto):
    assert f'data-testid="reativar-{contexto["cenario"]}"' in contexto["lista"]


@when('reativo o cenário pela lista')
def reativa(contexto, client):
    r = client.post(f"/simulador/{contexto['cenario']}/reativar", follow_redirects=False,
                    data={'voltar': 'lista', 'situacao': 'inativo'})
    contexto["resposta"] = r


@then(parsers.parse('volto para a lista com "{mensagem}"'))
def volta(contexto, client, mensagem):
    r = contexto["resposta"]
    assert r.status_code == 303 and r.headers['location'] == '/simulador?situacao=inativo'
    assert mensagem in client.get(r.headers['location']).text


@then('o cenário aparece entre os ativos')
def entre_ativos(contexto, client):
    assert f'data-testid="cenario-{contexto["cenario"]}"' in client.get("/simulador").text


@then(parsers.parse('a recusa diz "{mensagem}"'))
def recusa(contexto, mensagem):
    r = contexto["resposta"]
    assert r.status_code == 400, r.status_code
    assert r.json()['detail'] == mensagem


@then(parsers.parse('o filtro está em "{situacao}"'))
def filtro(contexto, situacao):
    assert f'<option value="{situacao}" selected>' in contexto["lista"]


@then('a lista tem a coluna Situação')
def coluna(contexto):
    assert 'data-testid="coluna-situacao"' in contexto["lista"]
