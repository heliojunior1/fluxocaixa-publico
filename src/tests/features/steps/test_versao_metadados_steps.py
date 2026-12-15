"""Steps BDD — metadados da versão, travas e reativação (previsao R37).

Change fixar-metadados-da-versao-e-travar-cenario. Cenários "MET34 ...".
"""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

JUSTIFICATIVA = "Lacunas aceitas no teste dos metadados da versão."

scenarios("../previsao/versao_metadados.feature")


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao, SimuladorCenario

    _db().session.rollback()
    seqs = [c.seq_simulador_cenario for c in SimuladorCenario.query.filter(
        SimuladorCenario.nom_cenario.like("MET34%"))]
    if seqs:
        versoes = [v.seq_projecao_versao for v in ProjecaoVersao.query.filter(
            ProjecaoVersao.seq_simulador_cenario.in_(seqs))]
        if versoes:
            ProjecaoValor.query.filter(ProjecaoValor.seq_projecao_versao.in_(versoes)).delete(
                synchronize_session=False)
            ProjecaoVersao.query.filter(ProjecaoVersao.seq_projecao_versao.in_(versoes)).delete(
                synchronize_session=False)
        from fluxocaixa.models import SimuladorCenarioHistorico

        SimuladorCenarioHistorico.query.filter(
            SimuladorCenarioHistorico.seq_simulador_cenario.in_(seqs)).delete(synchronize_session=False)
    _db().session.commit()
    for seq in seqs:  # cascatas do ORM (configs, ajustes, métodos)
        c = SimuladorCenario.query.get(seq)
        if c is not None:
            _db().session.delete(c)
    _db().session.commit()
    # delete em massa não tira a versão do mapa de identidade, e o SQLite
    # reaproveita o id: a versão nova colidiria com a apagada
    _db().session.expunge_all()


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


@pytest.fixture()
def contexto():
    return {"cenarios": {}}


def _cenario(contexto, nome):
    return contexto["cenarios"][nome]


def _versao(nome_versao, nome_cenario=None):
    from fluxocaixa.models import ProjecaoVersao, SimuladorCenario

    consulta = ProjecaoVersao.query.filter_by(nom_versao=nome_versao)
    if nome_cenario:
        consulta = consulta.join(SimuladorCenario, SimuladorCenario.seq_simulador_cenario
                                 == ProjecaoVersao.seq_simulador_cenario).filter(
            SimuladorCenario.nom_cenario.like("MET34%"))
    return consulta.order_by(ProjecaoVersao.seq_projecao_versao.desc()).first()


def _tentar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except (RegraNegocioError, ValueError) as exc:
        _db().session.rollback()
        contexto["erro"] = exc


@given(parsers.parse('o cenário manual "{nome}" de {ano:d} com periodicidade "{periodicidade}"'))
def cenario(contexto, nome, ano, periodicidade):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(nom_cenario=nome, dsc_cenario="R37", ano_base=ano, num_periodos=12,
                                tipo_cenario_receita="MANUAL", config_receita={},
                                tipo_cenario_despesa="MANUAL", config_despesa={},
                                cod_periodicidade=periodicidade, user_id=1)
    # SQLite reaproveita o id de cenário apagado e não impõe a FK: versões
    # órfãs de outro teste "pertenceriam" a este cenário novo
    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao

    orfas = [v.seq_projecao_versao for v in ProjecaoVersao.query.filter_by(
        seq_simulador_cenario=c.seq_simulador_cenario)]
    if orfas:
        ProjecaoValor.query.filter(ProjecaoValor.seq_projecao_versao.in_(orfas)).delete(synchronize_session=False)
        ProjecaoVersao.query.filter(ProjecaoVersao.seq_projecao_versao.in_(orfas)).delete(synchronize_session=False)
        _db().session.commit()
    contexto["cenarios"].setdefault(nome, c)
    contexto.setdefault("todos", []).append(c.seq_simulador_cenario)


def _salvar(contexto, nome_versao, nome_cenario, publicar=False):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    return salvar_projecao_como_versao(_cenario(contexto, nome_cenario).seq_simulador_cenario,
                                       nom_versao=nome_versao, publicar=publicar, justificativa=JUSTIFICATIVA)


@given(parsers.parse('um rascunho "{versao}" salvo no cenário "{nome}"'))
def rascunho(contexto, versao, nome):
    _salvar(contexto, versao, nome)


@given(parsers.parse('a versão "{versao}" salva e publicada no cenário "{nome}"'))
@when(parsers.parse('salvo e publico a versão "{versao}" do cenário "{nome}"'))
def salvar_publicada(contexto, versao, nome):
    _salvar(contexto, versao, nome, publicar=True)


def _alterar(contexto, nome, **mudancas):
    from fluxocaixa.services.simulador_cenario_service import atualizar_simulador_cenario

    c = _cenario(contexto, nome)
    _db().session.refresh(c)
    dados = dict(nom_cenario=c.nom_cenario, dsc_cenario=c.dsc_cenario, ano_base=c.ano_base,
                 num_periodos=c.num_periodos, tipo_cenario_receita="MANUAL", config_receita={},
                 tipo_cenario_despesa="MANUAL", config_despesa={},
                 cod_periodicidade=c.cod_periodicidade or "MENSAL")
    dados.update(mudancas)
    _tentar(contexto, atualizar_simulador_cenario, seq_simulador_cenario=c.seq_simulador_cenario, **dados)


@given(parsers.parse('o cenário "{nome}" passa a ter ano-base {ano:d} e periodicidade "{periodicidade}"'))
def passa_a_ter(contexto, nome, ano, periodicidade):
    _alterar(contexto, nome, ano_base=ano, cod_periodicidade=periodicidade)
    assert contexto["erro"] is None, contexto["erro"]


@when(parsers.parse('altero o cenário "{nome}" para ano-base {ano:d}'))
def altera_ano(contexto, nome, ano):
    _alterar(contexto, nome, ano_base=ano)


@when(parsers.parse('altero o cenário "{nome}" para periodicidade "{periodicidade}"'))
def altera_periodicidade(contexto, nome, periodicidade):
    _alterar(contexto, nome, cod_periodicidade=periodicidade)


@when(parsers.parse('altero o cenário "{nome}" para {n:d} períodos e o nome "{novo}"'))
def altera_periodos(contexto, nome, n, novo):
    _alterar(contexto, nome, num_periodos=n, nom_cenario=novo)
    assert contexto["erro"] is None, contexto["erro"]


@then(parsers.parse('o cenário "{novo}" tem {n:d} períodos'))
def tem_periodos(contexto, novo, n):
    from fluxocaixa.models import SimuladorCenario

    _db().session.expire_all()
    assert SimuladorCenario.query.filter_by(nom_cenario=novo).one().num_periodos == n


@when(parsers.parse('publico a versão "{versao}" do cenário "{nome}"'))
def publico(contexto, versao, nome):
    from fluxocaixa.services.projecao_versao_service import publicar_versao

    _tentar(contexto, publicar_versao, _versao(versao).seq_projecao_versao, justificativa=JUSTIFICATIVA,
            seq_simulador_cenario=_cenario(contexto, nome).seq_simulador_cenario)


@then(parsers.parse('a operação é recusada com "{mensagem}"'))
def recusada(contexto, mensagem):
    assert contexto["erro"] is not None and str(contexto["erro"]) == mensagem, contexto["erro"]


@then(parsers.parse('a versão "{versao}" tem ano-base {ano:d}, periodicidade "{periodicidade}" e data de publicação'))
def tem_metadados(versao, ano, periodicidade):
    v = _versao(versao)
    assert (v.num_ano_base, v.cod_periodicidade, v.ind_publicado) == (ano, periodicidade, "S")
    assert v.dat_publicacao is not None


@then(parsers.parse('publicar de novo a versão "{versao}" é recusado com "{mensagem}"'))
def republicar(contexto, versao, mensagem):
    from fluxocaixa.services.projecao_versao_service import publicar_versao

    _tentar(contexto, publicar_versao, _versao(versao).seq_projecao_versao, justificativa=JUSTIFICATIVA)
    recusada(contexto, mensagem)


@given(parsers.parse('uma versão publicada "{versao}" sem metadados no cenário "{nome}", publicada depois'))
def sem_metadados(contexto, versao, nome):
    from datetime import timedelta

    from fluxocaixa.models import ProjecaoVersao
    from fluxocaixa.utils import relogio

    _db().session.add(ProjecaoVersao(seq_simulador_cenario=_cenario(contexto, nome).seq_simulador_cenario,
                                     nom_versao=versao, ind_publicado="S",
                                     dat_publicacao=relogio.agora() + timedelta(days=1)))
    _db().session.commit()


@then(parsers.parse('a última publicada interpretável do cenário "{nome}" é "{versao}"'))
def ultima(contexto, nome, versao):
    from fluxocaixa.services.projecao_versao_service import ultima_publicada_interpretavel

    _db().session.expire_all()
    v, _ = ultima_publicada_interpretavel(_cenario(contexto, nome).seq_simulador_cenario)
    assert v is not None and v.nom_versao == versao, v and v.nom_versao


@then(parsers.parse('o DFC projetado do cenário "{nome}" avisa "{aviso}"'))
def dfc_avisa(contexto, nome, aviso):
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_data

    c = _cenario(contexto, nome)
    dfc = get_dfc_data("ano", c.ano_base, None, list(range(1, 13)), "projetado", c.seq_simulador_cenario)
    assert aviso.replace('\\"', '"') in dfc["avisos"], dfc["avisos"]


@given(parsers.parse('o cenário "{nome}" inativado'))
def inativado(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import delete_simulador

    delete_simulador(_cenario(contexto, nome).seq_simulador_cenario, user_id=1)


@then(parsers.parse('salvar versão no cenário "{nome}" é recusado com "{mensagem}"'))
def salvar_recusado(contexto, nome, mensagem):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    _tentar(contexto, salvar_projecao_como_versao, _cenario(contexto, nome).seq_simulador_cenario,
            nom_versao="X")
    recusada(contexto, mensagem)


@then(parsers.parse('publicar a versão "{versao}" do cenário "{nome}" é recusado com "{mensagem}"'))
def publicar_recusado(contexto, versao, nome, mensagem):
    publico(contexto, versao, nome)
    recusada(contexto, mensagem)


@then(parsers.parse('apagar a versão "{versao}" do cenário "{nome}" é recusado com "{mensagem}"'))
def apagar_recusado(contexto, versao, nome, mensagem):
    from fluxocaixa.services.projecao_versao_service import deletar_versao

    _tentar(contexto, deletar_versao, _versao(versao).seq_projecao_versao,
            seq_simulador_cenario=_cenario(contexto, nome).seq_simulador_cenario)
    recusada(contexto, mensagem)


@then(parsers.parse('alterar o cenário "{nome}" é recusado com "{mensagem}"'))
def alterar_recusado(contexto, nome, mensagem):
    _alterar(contexto, nome, dsc_cenario="outra")
    recusada(contexto, mensagem)


@then(parsers.parse('atualizar o realizado da versão "{versao}" é recusado com "{mensagem}"'))
def realizado_recusado(contexto, versao, mensagem):
    from fluxocaixa.services.projecao_versao_service import atualizar_realizados_de_lancamentos

    _tentar(contexto, atualizar_realizados_de_lancamentos, _versao(versao).seq_projecao_versao)
    recusada(contexto, mensagem)


@when(parsers.parse('reativo o cenário "{nome}"'))
def reativo(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import reativar_simulador

    reativar_simulador(_cenario(contexto, nome).seq_simulador_cenario, user_id=1)


@then(parsers.parse('o cenário "{nome}" está ativo'))
def ativo(contexto, nome):
    _db().session.expire_all()
    assert _cenario(contexto, nome).ind_status == "A"


@then(parsers.parse('reativar de novo o cenário "{nome}" é recusado com "{mensagem}"'))
def reativar_de_novo(contexto, nome, mensagem):
    from fluxocaixa.services.simulador_cenario_service import reativar_simulador

    _tentar(contexto, reativar_simulador, _cenario(contexto, nome).seq_simulador_cenario)
    recusada(contexto, mensagem)


@then(parsers.parse('reativar o primeiro cenário "{nome}" é recusado com "{mensagem}"'))
def reativar_primeiro(contexto, nome, mensagem):
    from fluxocaixa.services.simulador_cenario_service import reativar_simulador

    _tentar(contexto, reativar_simulador, contexto["todos"][0])
    recusada(contexto, mensagem)


@when(parsers.parse('publico pela rota a versão "{versao}" na URL do cenário "{nome}"'))
def publico_rota(contexto, client, versao, nome):
    contexto["resp"] = client.post(
        f"/simulador/{_cenario(contexto, nome).seq_simulador_cenario}/historico/"
        f"{_versao(versao).seq_projecao_versao}/publicar", data={"justificativa": JUSTIFICATIVA},
        headers={"accept": "application/json"})


@then(parsers.parse('a rota responde com a mensagem "{mensagem}"'))
def rota_mensagem(contexto, mensagem):
    resp = contexto["resp"]
    assert resp.status_code == 400 and resp.json()["detail"] == mensagem, resp.text[:300]


@given(parsers.parse('um usuário com as permissões de previsão "{permissoes}"'))
def usuario(contexto, app, permissoes):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao

    from ..conftest_permissoes import criar_usuario_com_perfil

    cod = "BDD34_PREV"
    sessao = _db().session
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil de teste R37", ind_status="A")
        sessao.add(perfil)
        sessao.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    for codigo in set(permissoes.split(",")) | {"dashboard.exibir"}:
        sessao.add(PerfilPermissao(seq_perfil=perfil.seq_perfil,
                                   seq_permissao=Permissao.query.filter_by(cod_permissao=codigo).one().seq_permissao))
    sessao.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    cliente = TestClient(app, follow_redirects=False)
    assert cliente.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["cliente"] = cliente


@then(parsers.parse('esse usuário não publica a versão "{versao}" pela rota (403)'))
def nao_publica(contexto, versao):
    c = _cenario(contexto, "MET34 A")
    r = contexto["cliente"].post(f"/simulador/{c.seq_simulador_cenario}/historico/"
                                 f"{_versao(versao).seq_projecao_versao}/publicar", data={"justificativa": JUSTIFICATIVA})
    assert r.status_code == 403


@then("esse usuário não salva com publicar pela rota (403)")
def nao_salva_publicando(contexto):
    c = _cenario(contexto, "MET34 A")
    r = contexto["cliente"].post(f"/simulador/{c.seq_simulador_cenario}/historico/salvar",
                                 data={"nom_versao": "Tentativa", "publicar": "S", "justificativa": JUSTIFICATIVA})
    assert r.status_code == 403
    from fluxocaixa.models import ProjecaoVersao

    assert ProjecaoVersao.query.filter_by(nom_versao="Tentativa").count() == 0


@then("esse usuário não reativa o cenário pela rota (403)")
def nao_reativa(contexto):
    c = _cenario(contexto, "MET34 A")
    assert contexto["cliente"].post(f"/simulador/{c.seq_simulador_cenario}/reativar").status_code == 403


# --- revisão: leitura pelos metadados, rotas, caminho por qualificador --------

def _qual(num):
    from fluxocaixa.models import Qualificador

    q = Qualificador.query.filter_by(num_qualificador=num).first()
    if q is None:
        q = Qualificador(num_qualificador=num, dsc_qualificador=f"Rubrica {num}")
        _db().session.add(q)
        _db().session.commit()
    return q


@given(parsers.re(r'uma versão publicada "(?P<nome>[^"]+)" calculada (?P<per>QUINZENAL|MENSAL) em (?P<ano>\d+) '
                  r'no cenário "(?P<cen>[^"]+)" com receita "(?P<valor>[^"]+)" no período (?P<p>\d+) de '
                  r'"(?P<num>[^"]+)"(?P<antes>, publicada antes)?$'))
def versao_direta(contexto, nome, per, ano, cen, valor, p, num, antes):
    from datetime import timedelta
    from decimal import Decimal

    from fluxocaixa.models import ProjecaoValor, ProjecaoVersao
    from fluxocaixa.utils import relogio

    quando = relogio.agora() - timedelta(days=3 if antes else 0)
    v = ProjecaoVersao(seq_simulador_cenario=_cenario(contexto, cen).seq_simulador_cenario, nom_versao=nome,
                       ind_publicado="S", num_ano_base=int(ano), cod_periodicidade=per, dat_publicacao=quando)
    _db().session.add(v)
    _db().session.flush()
    _db().session.add(ProjecaoValor(seq_projecao_versao=v.seq_projecao_versao,
                                    seq_qualificador=_qual(num).seq_qualificador, cod_tipo="C", ano=int(ano),
                                    num_periodo=int(p), val_projetado=Decimal(valor)))
    _db().session.commit()


@then(parsers.parse('o DFC do cenário "{cen}" põe a receita "{valor}" de "{num}" no mês {mes:d}'))
def dfc_mes(contexto, cen, valor, num, mes):
    from decimal import Decimal

    from fluxocaixa.services.relatorio.dfc_projecao import resolver_projecao

    mapa, origem = resolver_projecao(_cenario(contexto, cen).seq_simulador_cenario, 2041)
    seq = _qual(num).seq_qualificador
    assert origem["nom_versao"] == "Q"
    assert {k: v for k, v in mapa.items() if k[0] == seq} == {(seq, "C", mes): Decimal(valor)}


@then(parsers.parse('o detalhe da versão "{nome}" põe o período {p:d} no mês {mes:d}'))
def detalhe_mes(nome, p, mes):
    from fluxocaixa.services.projecao_versao_service import get_versao_detalhe

    linhas = get_versao_detalhe(_versao(nome).seq_projecao_versao)["receita"]
    assert [(linha["num_periodo"], linha["mes"]) for linha in linhas] == [(p, mes)]


@then(parsers.parse('a tela do cenário "{cen}" mostra a receita "{valor}" em fevereiro de 2041'))
def tela(contexto, cen, valor):
    from datetime import date

    from fluxocaixa.services.projecao_versao_service import resultado_da_versao

    resultado, versao = resultado_da_versao(_cenario(contexto, cen).seq_simulador_cenario)
    assert versao.nom_versao == "Q"
    linhas = resultado["projecao_receita"].to_dict("records")
    assert linhas == [{"data": date(2041, 2, 1), "valor_projetado": float(valor)}]


@then(parsers.parse('o previsão × realizado põe a versão "{nome}" no mês {mes:d} para "{num}"'))
def previsao_realizado(nome, mes, num):
    from fluxocaixa.services.previsao_service import _acumular

    linhas = {}
    _acumular(_versao(nome), 'final', None, linhas, {})
    raiz = _qual(num).cod_rubrica_raiz
    por_ano = linhas[('C', raiz)]
    assert list(por_ano) == [_versao(nome).num_ano_base]
    (valores,) = por_ano.values()
    assert list(valores.final.mensal) == [mes], valores.final.mensal


@then(parsers.parse('comparar as versões "{a}" e "{b}" é recusado com "{mensagem}"'))
def comparar(contexto, a, b, mensagem):
    from fluxocaixa.services.projecao_versao_service import comparar_versoes

    _tentar(contexto, comparar_versoes, _versao(a).seq_projecao_versao, _versao(b).seq_projecao_versao)
    recusada(contexto, mensagem)


@given(parsers.parse('um rascunho "{nome}" sem metadados no cenário "{cen}"'))
def rascunho_sem_metadados(contexto, nome, cen):
    from fluxocaixa.models import ProjecaoVersao

    _db().session.add(ProjecaoVersao(seq_simulador_cenario=_cenario(contexto, cen).seq_simulador_cenario,
                                     nom_versao=nome, ind_publicado="N"))
    _db().session.commit()


@then(parsers.parse('o repositório não acha última publicada do cenário "{cen}"'))
def sem_ultima(contexto, cen):
    from fluxocaixa.repositories.projecao_versao_repository import get_ultima_publicada

    assert get_ultima_publicada(_cenario(contexto, cen).seq_simulador_cenario) is None


def _resp_msg(resp):
    assert resp.status_code == 400, (resp.status_code, resp.text[:200])
    return resp.json()["detail"]


@then(parsers.parse('pela URL do cenário "{cen}" o detalhe, o atualizar realizado e o apagar da versão "{nome}" '
                    'respondem "{mensagem}"'))
def rotas_versao(contexto, client, cen, nome, mensagem):
    c = _cenario(contexto, cen).seq_simulador_cenario
    v = _versao(nome).seq_projecao_versao
    h = {"accept": "application/json"}
    assert _resp_msg(client.get(f"/simulador/{c}/historico/{v}", headers=h)) == mensagem
    # sem seguir o redirect: a recusa tem de vir da PRÓPRIA rota
    assert _resp_msg(client.post(f"/simulador/{c}/historico/{v}/atualizar-realizado", headers=h,
                                 follow_redirects=False)) == mensagem
    assert _resp_msg(client.post(f"/simulador/{c}/historico/{v}/deletar", headers=h,
                                 follow_redirects=False)) == mensagem


@then(parsers.parse('pela URL do cenário "{cen}" comparar "{a}" com "{b}" responde "{mensagem}"'))
def rota_comparar(contexto, client, cen, a, b, mensagem):
    c = _cenario(contexto, cen).seq_simulador_cenario
    r = client.get(f"/simulador/{c}/historico/comparar?v1={_versao(a).seq_projecao_versao}"
                   f"&v2={_versao(b).seq_projecao_versao}", headers={"accept": "application/json"})
    assert _resp_msg(r) == mensagem


@when(parsers.parse('altero por qualificador o cenário "{nome}" para ano-base {ano:d}'))
def altera_por_qualificador(contexto, nome, ano):
    from fluxocaixa.services.simulador_cenario_service import atualizar_cenario_por_qualificador

    c = _cenario(contexto, nome)
    _db().session.refresh(c)
    _tentar(contexto, atualizar_cenario_por_qualificador, c.seq_simulador_cenario, nom_cenario=c.nom_cenario,
            dsc_cenario=c.dsc_cenario, ano_base=ano, num_periodos=c.num_periodos, marcacoes={},
            cod_periodicidade=c.cod_periodicidade or "MENSAL")


@given(parsers.parse('um rascunho "{nome}" com {n:d} lacuna no cenário "{cen}"'))
def rascunho_lacuna(contexto, nome, n, cen):
    import json

    from fluxocaixa.models import ProjecaoVersao

    c = _cenario(contexto, cen)
    _db().session.add(ProjecaoVersao(seq_simulador_cenario=c.seq_simulador_cenario, nom_versao=nome,
                                     ind_publicado="N", num_ano_base=c.ano_base, cod_periodicidade="MENSAL",
                                     json_resumo=json.dumps({"lacunas": n, "rubricas_sem_projecao": ["1.734.9"]})))
    _db().session.commit()


@when(parsers.re(r'publico pela rota a versão "(?P<nome>[^"]+)" do cenário "(?P<cen>[^"]+)" '
                 r'(?P<modo>sem justificativa|justificando)$'))
def publico_rota_lacuna(contexto, client, nome, cen, modo):
    c = _cenario(contexto, cen).seq_simulador_cenario
    dados = {"justificativa": JUSTIFICATIVA} if modo == "justificando" else {}
    contexto["resp"] = client.post(f"/simulador/{c}/historico/{_versao(nome).seq_projecao_versao}/publicar",
                                   data=dados, headers={"accept": "application/json"})


@then(parsers.parse('a rota recusa com uma mensagem que contém "{trecho}"'))
def rota_recusa_trecho(contexto, trecho):
    resp = contexto["resp"]
    assert resp.status_code >= 400 and trecho in resp.text, resp.text[:300]


@then(parsers.parse('a versão "{nome}" fica publicada por quem está logado'))
def publicada_por(contexto, nome):
    from fluxocaixa.models import Usuario

    _db().session.expire_all()
    v = _versao(nome)
    admin = Usuario.query.filter_by(nom_usuario="admin").one()
    assert v.ind_publicado == "S" and v.cod_pessoa_publicacao == admin.seq_usuario


@given(parsers.parse('o último cenário "{nome}" inativado'))
def ultimo_inativado(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import delete_simulador

    delete_simulador(contexto["todos"][-1], user_id=1)


@when(parsers.parse('reativo o primeiro cenário "{nome}"'))
def reativo_primeiro(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import reativar_simulador

    reativar_simulador(contexto["todos"][0], user_id=1)


@then(parsers.parse('o primeiro cenário "{nome}" está ativo'))
def primeiro_ativo(contexto, nome):
    from fluxocaixa.models import SimuladorCenario

    _db().session.expire_all()
    assert SimuladorCenario.query.get(contexto["todos"][0]).ind_status == "A"



@then(parsers.parse('atualizar o realizado da versão "{nome}" com "{valor}" de "{num}" em {dia} grava no período {p:d}'))
def realizado_periodo(nome, valor, num, dia, p):
    from datetime import date
    from decimal import Decimal

    from fluxocaixa.models import Movimento, ProjecaoValor
    from fluxocaixa.services.dominio_lancamento import TIPO_ENTRADA, resolver_origem, resolver_tipo
    from fluxocaixa.services.projecao_versao_service import atualizar_realizados_de_lancamentos

    d, m, a = dia.split("/")
    lanc = Movimento(dat_lancamento=date(int(a), int(m), int(d)), seq_qualificador=_qual(num).seq_qualificador,
                      val_lancamento=Decimal(valor), cod_tipo_lancamento=resolver_tipo(TIPO_ENTRADA).cod_tipo_lancamento,
                      cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                      cod_pessoa_inclusao=1, ind_status="A")
    _db().session.add(lanc)
    _db().session.commit()
    try:
        v = _versao(nome)
        atualizar_realizados_de_lancamentos(v.seq_projecao_versao, ate_data=date(2041, 12, 31))
        _db().session.expire_all()
        linha = ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).one()
        assert (linha.num_periodo, linha.val_realizado) == (p, Decimal(valor))
    finally:
        Movimento.query.filter_by(seq_lancamento=lanc.seq_lancamento).delete()
        _db().session.commit()


@then(parsers.parse('comparar "{a}" com "{b}" rotula o período {p:d} como "{rotulo}" no mês {mes:d}'))
def comparar_rotulo(a, b, p, rotulo, mes):
    from fluxocaixa.services.projecao_versao_service import comparar_versoes

    linhas = comparar_versoes(_versao(a).seq_projecao_versao, _versao(b).seq_projecao_versao)["linhas"]
    assert [(linha["num_periodo"], linha["rotulo_periodo"], linha["mes"]) for linha in linhas] == [(p, rotulo, mes)]


@then(parsers.parse('o DFC do cenário "{cen}" em {ano:d} informa o ano-base {base:d} da versão'))
def dfc_ano_base(contexto, cen, ano, base):
    from fluxocaixa.services.relatorio.dfc_projecao import resolver_projecao

    _, origem = resolver_projecao(_cenario(contexto, cen).seq_simulador_cenario, ano)
    assert origem["ano_base"] == base


@then(parsers.parse('o previsão × realizado do cenário "{cen}" lista as publicadas na ordem "{nomes}"'))
def previsao_ordem(contexto, cen, nomes):
    from fluxocaixa.services.previsao_service import publicadas_em_ordem

    _db().session.expire_all()
    interpretaveis, _ = publicadas_em_ordem(_cenario(contexto, cen).seq_simulador_cenario)
    ordem = [v.nom_versao for v in interpretaveis]
    assert ordem == nomes.split(", "), ordem


@given(parsers.parse('a cópia "{copia}" do cenário "{nome}" com a versão "{versao}" publicada'))
def copia(contexto, copia, nome, versao):
    from fluxocaixa.services.simulador_cenario_service import duplicar_cenario

    c = duplicar_cenario(_cenario(contexto, nome).seq_simulador_cenario, copia, user_id=1)
    contexto["cenarios"][copia] = c
    _salvar(contexto, versao, copia, publicar=True)


@then(parsers.parse('pela URL da cópia comparar "{a}" com "{b}" abre a comparação'))
def comparar_copia(contexto, client, a, b):
    c = contexto["cenarios"]["MET34 COPIA"].seq_simulador_cenario
    r = client.get(f"/simulador/{c}/historico/comparar?v1={_versao(a).seq_projecao_versao}"
                   f"&v2={_versao(b).seq_projecao_versao}", follow_redirects=False)
    assert r.status_code == 200, r.text[:300]
