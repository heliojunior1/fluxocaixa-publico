"""Steps BDD — filtros reutilizáveis de regra (automacao-lancamentos R23–R28).

Change: criar-filtros-reutilizaveis-de-regra. Mapeamento-ilha 2206, sistema
SIS15, filtros "BDD15 …". Nos cenários a marcação cita o filtro pela
DESCRIÇÃO (`<F>BDD15 A</F>`) para ficar legível; o step troca pelo id.
"""
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pytest_bdd import given, parsers, scenarios, then, when

from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

scenarios("../automacao-lancamentos/filtro_regra.feature")

ANO = 2206
SIGLA = "SIS15"


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import FiltroRegra, RegraClassificacao, Classificacao, Qualificador

    sessao = _db().session
    sessao.rollback()
    for m in Classificacao.query.filter_by(num_ano_exercicio=ANO).all():
        RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        sessao.delete(m)
    sessao.flush()
    FiltroRegra.query.filter(FiltroRegra.dsc_filtro.ilike("bdd15%")).delete(synchronize_session=False)
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico, RecuperacaoExercicio

    RecuperacaoExercicio.query.filter_by(num_ano_exercicio=ANO).delete()
    ExercicioHistorico.query.filter_by(num_ano_exercicio=ANO).delete()
    Exercicio.query.filter_by(num_ano_exercicio=ANO).delete()
    for q in sorted(Qualificador.query.filter_by(num_ano_exercicio=ANO).all(),
                    key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    from . import apoio_exercicio as apoio

    definir_usuario_corrente(1)
    _limpar()
    yield
    apoio.limpar()  # o cenário de processamento usa a ilha do apoio (2141/SIS84)
    _limpar()


def _filtro(dsc):
    from fluxocaixa.models import FiltroRegra

    _db().session.expire_all()
    return FiltroRegra.query.filter(FiltroRegra.dsc_filtro == dsc).one()


def _marcas(txt: str) -> str:
    return re.sub(r"<F>(BDD15[^<]*)</F>", lambda m: f"<F>{_filtro(m.group(1)).seq_filtro_regra}</F>", txt)


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


def _item(contexto, txt_regra, executado=True):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    folha = Qualificador.query.filter_by(num_qualificador="1.206.1", num_ano_exercicio=ANO).one()
    m = criar_mapeamento(num_ano_exercicio=ANO, seq_sistema_origem=sistema_por_sigla(SIGLA).seq_sistema_origem,
                         dsc_mapeamento="BDD15", itens=[{"seq_qualificador": folha.seq_qualificador,
                                                         "txt_regra": txt_regra}])
    item = m.itens[0]
    if executado:
        item.dat_ultima_execucao = date(ANO, 1, 31)
        _db().session.commit()
    contexto["item"] = item.seq_item_mapeamento


# --- Dado ----------------------------------------------------------------------

@given(parsers.parse('os termos padrão de regra e a folha "{codigo}" de 2206'))
def termos_e_folha(codigo):
    from fluxocaixa.models import Qualificador

    garantir_termos_padrao()
    pai = Qualificador(num_qualificador="1.206", dsc_qualificador="BDD15 bloco",
                       num_ano_exercicio=ANO, ind_status='A')
    _db().session.add(pai)
    _db().session.flush()
    _db().session.add(Qualificador(num_qualificador=codigo, dsc_qualificador="BDD15 folha",
                                   num_ano_exercicio=ANO, ind_status='A',
                                   cod_qualificador_pai=pai.seq_qualificador))
    _db().session.commit()


@given(parsers.re(r'o filtro "(?P<dsc>[^"]+)" com a regra "(?P<txt>.*)"$'))
def filtro(dsc, txt):
    from fluxocaixa.services import filtro_regra_service

    filtro_regra_service.criar(dsc, _marcas(txt))


@given(parsers.parse('o filtro "{dsc}" inativado'))
def filtro_inativado(dsc):
    from fluxocaixa.services import filtro_regra_service

    filtro_regra_service.inativar(_filtro(dsc).seq_filtro_regra)


@given(parsers.re(r'um mapeamento de 2206 com um item já executado com a regra "(?P<txt>.*)"$'))
def mapeamento_item(contexto, txt):
    _item(contexto, _marcas(txt))


@given(parsers.parse('um mapeamento de 2206 com um item já executado que cita o filtro "{dsc}" {n:d} vezes'))
def mapeamento_item_repetido(contexto, dsc, n):
    marca = f"<F>{_filtro(dsc).seq_filtro_regra}</F>"
    _item(contexto, " ou ".join([marca] * n))


# --- Quando --------------------------------------------------------------------

@when(parsers.re(r'cadastro o filtro "(?P<dsc>[^"]*)" com a regra "(?P<txt>.*)"$'))
def cadastro(contexto, dsc, txt):
    from fluxocaixa.services import filtro_regra_service

    _capturar(contexto, filtro_regra_service.criar, dsc, txt)


@when(parsers.re(r'traduzo a regra "(?P<txt>.*)"$'))
def traduzo(contexto, txt):
    from fluxocaixa.services.regra.parser import parsear

    contexto["arvore"] = parsear(_marcas(txt))


@when(parsers.re(r'altero a regra do filtro "(?P<dsc>[^"]+)" para "(?P<txt>.*)" (?P<modo>confirmando|sem confirmar)$'))
def altero(contexto, dsc, txt, modo):
    from fluxocaixa.services import filtro_regra_service

    f = _filtro(dsc)
    _capturar(contexto, filtro_regra_service.alterar, f.seq_filtro_regra, f.dsc_filtro,
              _marcas(txt), f.num_versao_regra, confirmado=(modo == "confirmando"))


@when(parsers.parse('altero a regra do filtro "{dsc}" para uma natureza de 1900 caracteres confirmando'))
def altero_longo(contexto, dsc):
    altero(contexto, dsc, "Natureza = '" + "x" * 1900 + "'", "confirmando")


@when(parsers.parse('altero a regra do filtro "{dsc}" para "{txt}" lendo a versão {versao:d}'))
def altero_versao(contexto, dsc, txt, versao):
    from fluxocaixa.services import filtro_regra_service

    f = _filtro(dsc)
    _capturar(contexto, filtro_regra_service.alterar, f.seq_filtro_regra, f.dsc_filtro, txt, versao,
              confirmado=True)


@when(parsers.re(r'valido a regra "(?P<txt>.*)"$'))
def valido(contexto, txt):
    from fluxocaixa.services.regra import validar_regra

    contexto["validacao"] = validar_regra(_marcas(txt))


@when(parsers.parse('valido uma regra que cita o filtro "{dsc}" {n:d} vezes'))
def valido_repetida(contexto, dsc, n):
    from fluxocaixa.services.regra import validar_regra

    marca = f"<F>{_filtro(dsc).seq_filtro_regra}</F>"
    contexto["validacao"] = validar_regra(" ou ".join([marca] * n))


@when(parsers.parse('o item é executado de novo e altero só a descrição do filtro "{dsc}" para "{nova}"'))
def so_descricao(contexto, dsc, nova):
    from fluxocaixa.models import RegraClassificacao
    from fluxocaixa.services import filtro_regra_service

    item = _db().session.get(RegraClassificacao, contexto["item"])
    item.dat_ultima_execucao = date(ANO, 2, 28)
    _db().session.commit()
    f = _filtro(dsc)
    _capturar(contexto, filtro_regra_service.alterar, f.seq_filtro_regra, nova, None,
              f.num_versao_regra)


@when(parsers.parse('inativo o filtro "{dsc}"'))
def inativo(contexto, dsc):
    from fluxocaixa.services import filtro_regra_service

    _capturar(contexto, filtro_regra_service.inativar, _filtro(dsc).seq_filtro_regra)


@when(parsers.parse('reativo o filtro "{dsc}"'))
def reativo(contexto, dsc):
    from fluxocaixa.services import filtro_regra_service

    _capturar(contexto, filtro_regra_service.reativar, _filtro(dsc).seq_filtro_regra)


@when(parsers.re(r'cadastro um mapeamento de 2206 com um item com a regra "(?P<txt>.*)"$'))
def cadastro_item(contexto, txt):
    _capturar(contexto, _item, contexto, _marcas(txt), False)


def _cliente(app, senha):
    cliente = TestClient(app, follow_redirects=False, headers={"Accept": "text/html"})
    cliente.post("/login", data={"usuario": "admin", "senha": senha})
    return cliente


@when("abro a tela de filtros")
def abro_tela(contexto, app, _admin_pronto):
    contexto["cliente"] = _cliente(app, _admin_pronto)
    contexto["html"] = contexto["cliente"].get("/filtros-regra").text


@when(parsers.parse('altero pela tela a regra do filtro "{dsc}" para "{txt}"'))
def altero_tela(contexto, dsc, txt):
    f = _filtro(dsc)
    resp = contexto["cliente"].post(f"/filtros-regra/{f.seq_filtro_regra}/edit", data={
        "dsc_filtro": f.dsc_filtro, "txt_filtro": txt, "num_versao_regra": str(f.num_versao_regra)})
    assert resp.status_code == 303, resp.text[:200]
    contexto["html"] = contexto["cliente"].get(resp.headers["location"]).text


@when("confirmo pela tela")
def confirmo_tela(contexto):
    import html as _html

    pagina = contexto["html"]
    acao = re.search(r'action="[^"]*?(/filtros-regra/\d+/edit)"', pagina).group(1)
    campo = lambda nome: _html.unescape(  # noqa: E731
        re.search(rf'name="{nome}" value="([^"]*)"', pagina).group(1))
    resp = contexto["cliente"].post(acao, data={
        "dsc_filtro": campo("dsc_filtro"), "txt_filtro": campo("txt_filtro"),
        "num_versao_regra": campo("num_versao_regra"), "confirmado": "true"})
    assert resp.status_code == 303


# --- Então ---------------------------------------------------------------------

@then(parsers.re(r'recebo a mensagem "(?P<mensagem>.*)"$'))
def mensagem(contexto, mensagem):
    assert contexto["erro"] is not None and mensagem in str(contexto["erro"]), contexto.get("erro")


@then(parsers.re(r'a validação diz "(?P<mensagem>.*)"$'))
def validacao_diz(contexto, mensagem):
    ok, erro = contexto["validacao"]
    assert not ok and erro == mensagem, erro


@then('a árvore é um "e" entre a natureza e um "ou" das duas unidades')
def arvore_atomica(contexto):
    from fluxocaixa.services.regra.ast import Comparacao, E, Ou

    a = contexto["arvore"]
    assert isinstance(a, E) and isinstance(a.esquerda, Comparacao) and isinstance(a.direita, Ou), a


@then('a árvore é um "e" entre a natureza e a unidade "C"')
def arvore_vigente(contexto):
    from fluxocaixa.services.regra.ast import Comparacao, E

    a = contexto["arvore"]
    assert isinstance(a, E) and isinstance(a.direita, Comparacao) and a.direita.valor == "C", a


@then(parsers.parse('recebo um pedido de confirmação dizendo "{mensagem}"'))
def pedido(contexto, mensagem):
    from fluxocaixa.services.validacao import ConfirmacaoNecessariaError

    assert isinstance(contexto["erro"], ConfirmacaoNecessariaError) and str(contexto["erro"]) == mensagem


@then(parsers.parse('o item fica sujo e a versão do filtro "{dsc}" é {versao:d}'))
def item_sujo(contexto, dsc, versao):
    from fluxocaixa.models import RegraClassificacao

    assert contexto["erro"] is None, contexto["erro"]
    _db().session.expire_all()
    assert _db().session.get(RegraClassificacao, contexto["item"]).dat_ultima_execucao is None
    assert _filtro(dsc).num_versao_regra == versao


@then(parsers.parse('o item continua executado e a versão do filtro "{dsc}" é {versao:d}'))
def item_executado(contexto, dsc, versao):
    from fluxocaixa.models import RegraClassificacao

    assert contexto["erro"] is None, contexto["erro"]
    _db().session.expire_all()
    assert _db().session.get(RegraClassificacao, contexto["item"]).dat_ultima_execucao == date(ANO, 2, 28)
    assert _filtro(dsc).num_versao_regra == versao


@then(parsers.parse('a regra do filtro "{dsc}" continua "{txt}"'))
@then(parsers.parse('o filtro "{dsc}" tem a regra "{txt}"'))
def regra_continua(dsc, txt):
    assert _filtro(dsc).txt_filtro == txt


@then(parsers.parse('o filtro "{dsc}" está ativo'))
def ativo(contexto, dsc):
    assert contexto["erro"] is None, contexto["erro"]
    assert _filtro(dsc).ind_status == 'A'


@then(parsers.parse('a lista mostra "{texto}"'))
def lista_mostra(contexto, texto):
    import html as _html

    assert texto in _html.unescape(contexto["html"])


@then("a tela mostra a faixa de confirmação com o impacto")
def faixa(contexto):
    assert 'data-testid="banner-confirmar-filtro"' in contexto["html"]
    assert "A alteração da regra afeta 1 item de mapeamento do exercício 2206." in contexto["html"]


@given(parsers.parse("o exercício {ano:d} fechado"))
def exercicio_fechado(ano):
    from fluxocaixa.services.exercicio_service import fechar_exercicio

    fechar_exercicio(ano, "Encerramento BDD15", confirmado=True, user_id=1)


@when(parsers.parse("peço a prévia de reabertura de {ano:d}"))
def previa_reabertura(contexto, ano):
    from fluxocaixa.services.exercicio_service import previa_reabertura as previa

    contexto["previa"] = previa(ano)


@then(parsers.parse('a prévia lista o filtro "{dsc}" alterado usado por {n:d} item'))
def previa_lista(contexto, dsc, n):
    assert contexto["erro"] is None, contexto["erro"]
    assert {(f["filtro"], f["itens"]) for f in contexto["previa"]["filtros_alterados"]} == {(dsc, n)}


# --- cenários da revisão ----------------------------------------------------------

@given(parsers.parse('um mapeamento de 2141 do SIS84 com um item que cita o filtro "{dsc}" e uma linha de natureza "{nat}"'))
def mapeamento_sis84(contexto, dsc, nat):
    from . import apoio_exercicio as apoio

    apoio.limpar()
    contexto["usou_apoio"] = True
    contexto["mapeamento"] = apoio.mapeamento(2141, "SIS84", f"<F>{_filtro(dsc).seq_filtro_regra}</F>",
                                              "1.84.1").seq_mapeamento
    apoio.linha_pendente(2141, nat)


@when("processo o mapeamento de 2141")
def processo(contexto):
    from fluxocaixa.services.processamento_service import processar_mapeamento

    processar_mapeamento(contexto["mapeamento"])


@then(parsers.parse("há {n:d} lançamento automático ativo do mapeamento de 2141"))
def lancamentos_automaticos(contexto, n):
    from fluxocaixa.models import RegraClassificacao, Movimento

    _db().session.expire_all()
    item = RegraClassificacao.query.filter_by(seq_mapeamento=contexto["mapeamento"]).one()
    assert Movimento.query.filter_by(seq_qualificador=item.seq_qualificador,
                                      ind_status='A').count() == n


@then("a alteração é aceita sem confirmação e o item fica sujo")
def aceita_sem_confirmacao(contexto):
    from fluxocaixa.models import RegraClassificacao

    assert contexto["erro"] is None, contexto["erro"]
    _db().session.expire_all()
    assert _db().session.get(RegraClassificacao, contexto["item"]).dat_ultima_execucao is None


@then(parsers.parse('o aviso de exercícios fechados do filtro "{dsc}" diz "{texto}"'))
def aviso_fechados(dsc, texto):
    from fluxocaixa.services import filtro_regra_service as servico

    aviso = servico.mensagem_anos_fechados(servico.anos_fechados(_filtro(dsc).seq_filtro_regra))
    assert aviso and aviso.startswith(texto), aviso


@given(parsers.parse('a regra do item passa a citar o filtro "{dsc}" diretamente no banco'))
def item_cita_no_banco(contexto, dsc):
    from fluxocaixa.models import RegraClassificacao

    item = _db().session.get(RegraClassificacao, contexto["item"])
    item.txt_regra = f"<F>{_filtro(dsc).seq_filtro_regra}</F>"
    item.dat_ultima_execucao = date(ANO, 1, 31)
    _db().session.commit()


@then("o item fica sujo")
def so_sujo(contexto):
    from fluxocaixa.models import RegraClassificacao

    _db().session.expire_all()
    assert _db().session.get(RegraClassificacao, contexto["item"]).dat_ultima_execucao is None


@when(parsers.parse('altero o termo "{nome}" e peço a prévia de reabertura de {ano:d}'))
def altera_termo_e_previa(contexto, nome, ano):
    from fluxocaixa.models import TermoRegra
    from fluxocaixa.services.exercicio_service import previa_reabertura as previa
    from fluxocaixa.utils import relogio

    termo = TermoRegra.query.filter_by(nom_termo=nome).one()
    termo.dat_alteracao = relogio.hoje()
    _db().session.commit()
    contexto["erro"] = None
    contexto["previa"] = previa(ano)


@then(parsers.parse('a prévia lista o termo "{nome}" usado por {n:d} item'))
def previa_termo(contexto, nome, n):
    assert (nome, n) in {(t["termo"], t["itens"]) for t in contexto["previa"]["termos_alterados"]}


@when("cadastro um filtro com descrição de 256 caracteres")
def descricao_longa(contexto):
    from fluxocaixa.services import filtro_regra_service

    _capturar(contexto, filtro_regra_service.criar, "BDD15 " + "x" * 250, "Natureza = '1'")


@when("cadastro um filtro com regra de 2001 caracteres")
def regra_longa(contexto):
    from fluxocaixa.services import filtro_regra_service

    _capturar(contexto, filtro_regra_service.criar, "BDD15 longo", "Natureza = '" + "x" * 1988 + "'")


@given("uma cadeia de 51 filtros, cada um citando o anterior")
def cadeia(contexto):
    from fluxocaixa.models import FiltroRegra

    anterior = None
    for i in range(51):
        txt = "Natureza = '1'" if anterior is None else f"<F>{anterior}</F>"
        f = FiltroRegra(dsc_filtro=f"BDD15 cadeia {i}", txt_filtro=txt, ind_status='A',
                        num_versao_regra=1, dat_alteracao_regra=date(ANO, 1, 1))
        _db().session.add(f)
        _db().session.flush()
        anterior = f.seq_filtro_regra
    _db().session.commit()
    contexto["ultimo"] = anterior


@when("valido a regra que cita o último da cadeia")
def valido_cadeia(contexto):
    from fluxocaixa.services.regra import validar_regra

    contexto["validacao"] = validar_regra(f"<F>{contexto['ultimo']}</F>")
