"""Steps BDD — posição contábil pela extração (extracao R36).

Change extrair-posicao-contabil-por-conta. Banco SQL externo em SQLite
(tmp_path), banco fictício 966, datas de 2169.
"""
import json
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import fonte_por_nome, garantir_sistema_origem

scenarios("../extracao-configuravel/posicao_contabil_extracao.feature")

QUERY = ("SELECT '0001' AS agencia, conta, fonte, ug, cc, apl, data, ano FROM posicao_ext "
         "WHERE data BETWEEN :data_inicio AND :data_fim")
CAMPOS = [
    {"caminho": "agencia", "destino": "num_agencia"},
    {"caminho": "conta", "destino": "num_conta"},
    {"caminho": "fonte", "destino": "cod_fonte"},
    {"caminho": "ug", "destino": "cod_unidade_gestora"},
    {"caminho": "cc", "destino": "val_conta_corrente"},
    {"caminho": "apl", "destino": "val_aplicacao"},
    {"caminho": "data", "destino": "dat_saldo"},
]


def _db():
    from fluxocaixa.models.base import db

    return db


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.models import FonteExtracao, PosicaoContabilConta

    def limpar():
        _db().session.rollback()
        PosicaoContabilConta.query.filter_by(cod_banco="966").delete(synchronize_session=False)
        for f in FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("POS-%")):
            f.ind_status = "I"
            f.nom_fonte = f"{f.nom_fonte}#{f.seq_fonte_extracao}"
        _db().session.commit()

    limpar()
    yield
    limpar()


@given("o banco SQL externo de posições contábeis")
def banco_ext(contexto, tmp_path):
    import sqlalchemy as sa

    url = f"sqlite:///{tmp_path / 'posicao_ext.db'}"
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE posicao_ext (conta TEXT, fonte TEXT, ug TEXT, "
                             "cc TEXT, apl TEXT, data TEXT, ano TEXT)"))
    eng.dispose()
    contexto["url"] = url


def _sql(contexto, comando, params=None):
    import sqlalchemy as sa

    eng = sa.create_engine(contexto["url"])
    with eng.begin() as conn:
        conn.execute(sa.text(comando), params or {})
    eng.dispose()


@given("as posições externas")
def posicoes_externas(contexto, datatable):
    cab = datatable[0]
    for row in datatable[1:]:
        c = dict(zip(cab, row))
        _sql(contexto, "INSERT INTO posicao_ext VALUES (:conta, :fonte, :ug, :cc, :apl, :data, :ano)",
             {**c, "ano": c.get("ano")})


def _criar(contexto, nome, *, campos=None, tipo="BANCO_SQL", **kw):
    from fluxocaixa.services.extracao_service import criar_fonte

    garantir_sistema_origem("SIS_POSX")
    config = ({"url_conexao": contexto["url"], "query": QUERY, "cod_banco": "966"}
              if tipo == "BANCO_SQL" else
              {"protocolo": "PASTA_LOCAL", "diretorio": ".", "padrao_nome": "p_{:%Y%m%d}.csv"})
    layout = {"campos": campos if campos is not None else CAMPOS}
    if tipo != "BANCO_SQL":
        layout = {"colunas": [{"origem": 0, "destino": "num_conta"}]}
    return criar_fonte(nom_fonte=nome, cod_tipo_conector=tipo, sigla_sistema="SIS_POSX",
                       json_config=config, json_layout=layout, cod_destino="POSICAO_CONTABIL", **kw)


def _recusa(fn):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        fn()
    except RegraNegocioError as exc:
        _db().session.rollback()
        return str(exc)
    return None


@then(parsers.parse('criar uma fonte de posição com o conector de arquivo é recusado com "{msg}"'))
def com_arquivo(contexto, msg):
    assert _recusa(lambda: _criar(contexto, "POS-SQL-A", tipo="FTP_ARQUIVO")) == msg


@then(parsers.parse('criar uma fonte de posição sem mapear a fonte é recusado com "{msg}"'))
def sem_fonte(contexto, msg):
    campos = [c for c in CAMPOS if c["destino"] != "cod_fonte"]
    assert _recusa(lambda: _criar(contexto, "POS-SQL-B", campos=campos)) == msg


@then(parsers.parse('criar uma fonte de posição com só dias sem saldo é recusado com "{trecho}"'))
def com_recuperacao(contexto, trecho):
    msg = _recusa(lambda: _criar(contexto, "POS-SQL-C", ind_somente_dias_sem_saldo=True))
    assert msg and trecho in msg.lower(), msg


@given(parsers.parse('a fonte de posição "{nome}"'))
def fonte(contexto, nome):
    _criar(contexto, nome)


@given(parsers.parse('a fonte de posição "{nome}" com o exercício mapeado'))
def fonte_com_ano(contexto, nome):
    _criar(contexto, nome, campos=CAMPOS + [{"caminho": "ano", "destino": "num_ano_exercicio"}])


def _executar(contexto, nome, inicio, fim):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.services.extracao_service import executar_fonte

    contexto["execucao"] = executar_fonte(
        fonte_por_nome(nome).seq_fonte_extracao,
        janela=Janela(date.fromisoformat(inicio), date.fromisoformat(fim)), disparo="MANUAL")


@given(parsers.parse('executei a fonte "{nome}" de {inicio} a {fim}'))
@when(parsers.parse('executo a fonte "{nome}" de {inicio} a {fim}'))
def executa(contexto, nome, inicio, fim):
    _executar(contexto, nome, inicio, fim)


@given(parsers.parse('a posição externa da conta "{conta}" fonte "{fonte_cod}" em {data} foi retirada'))
def retira(contexto, conta, fonte_cod, data):
    _sql(contexto, "DELETE FROM posicao_ext WHERE conta=:c AND fonte=:f AND data=:d",
         {"c": conta, "f": fonte_cod, "d": data})


@given(parsers.parse("as posições externas de {data} foram retiradas"))
def retira_dia(contexto, data):
    _sql(contexto, "DELETE FROM posicao_ext WHERE data=:d", {"d": data})


@given(parsers.re(r'a posição externa da conta "(?P<conta>[^"]+)" fonte "(?P<fonte_cod>[^"]+)" em '
                  r'(?P<data>\S+) passou a ter conta corrente "(?P<cc>[^"]*)"$'))
def altera_cc(contexto, conta, fonte_cod, data, cc):
    _sql(contexto, "UPDATE posicao_ext SET cc=:cc WHERE conta=:c AND fonte=:f AND data=:d",
         {"cc": cc, "c": conta, "f": fonte_cod, "d": data})


def _gravar_posicao(chave, data, origem):
    from fluxocaixa.services.posicao_contabil_service import LinhaPosicao, importar_dia

    banco, agencia, conta, fonte_cod, ug = chave.split("/")
    dia = date.fromisoformat(data)
    importar_dia(dia, dia.year, [LinhaPosicao(
        cod_banco=banco, num_agencia=agencia, num_conta=conta, cod_fonte=fonte_cod,
        cod_unidade_gestora=ug, val_conta_corrente=Decimal("1"), val_aplicacao=Decimal("0"),
        numero=1)], seq_fonte_extracao=origem)


@given(parsers.parse('a posição "{chave}" de {data} carregada pela planilha'))
def pela_planilha(chave, data):
    _gravar_posicao(chave, data, None)


@given(parsers.parse('a posição "{chave}" de {data} carregada pela fonte "{nome}"'))
def pela_fonte(chave, data, nome):
    _gravar_posicao(chave, data, fonte_por_nome(nome).seq_fonte_extracao)


@then(parsers.parse('a execução termina "{status}" com {n:d} linhas gravadas'))
def termina(contexto, status, n):
    e = contexto["execucao"]
    assert (e.cod_status, e.qtd_linhas_inseridas) == (status, n), e.txt_detalhe_erros


@then(parsers.parse('o detalhe da execução cita "{texto}"'))
def cita(contexto, texto):
    bruto = contexto["execucao"].txt_detalhe_erros or ""
    try:
        itens = json.loads(bruto or "[]")
    except ValueError:  # detalhe longo é cortado em 4000 caracteres
        assert texto in bruto, bruto[:300]
        return
    assert any(texto in i.get("mensagem", "") for i in itens), itens


def _posicao(chave, data):
    from fluxocaixa.models import PosicaoContabilConta

    banco, agencia, conta, fonte_cod, ug = chave.split("/")
    _db().session.expire_all()
    return PosicaoContabilConta.query.filter_by(
        dat_posicao=date.fromisoformat(data), cod_banco=banco, num_agencia=agencia,
        num_conta=conta, cod_fonte=fonte_cod, cod_unidade_gestora=ug).one()


@then(parsers.parse('a posição "{chave}" de {data} está ativa com total "{total}" pela fonte "{nome}"'))
def ativa_pela_fonte(chave, data, total, nome):
    p = _posicao(chave, data)
    assert (p.ind_status, p.val_total, p.seq_fonte_extracao) == (
        "A", Decimal(total), fonte_por_nome(nome).seq_fonte_extracao)


@then(parsers.parse('a posição "{chave}" de {data} está ativa'))
def ativa(chave, data):
    assert _posicao(chave, data).ind_status == "A"


@then(parsers.parse('a posição "{chave}" de {data} está inativa'))
def inativa(chave, data):
    assert _posicao(chave, data).ind_status == "I"


@then(parsers.parse('a tela de nova fonte oferece "{texto}"'))
def tela_nova(client, texto):
    html = client.get("/extracao/fontes/nova?tipo=BANCO_SQL").text
    assert 'data-testid="fonte-destino"' in html and texto in html
    assert 'value="POSICAO_CONTABIL"' in html


# --- revisão -----------------------------------------------------------------

@then(parsers.parse('criar uma fonte de posição sem mapear "{destino}" é recusado'))
def sem_campo(contexto, destino):
    campos = [c for c in CAMPOS if c["destino"] != destino]
    msg = _recusa(lambda: _criar(contexto, f"POS-SQL-X{destino}", campos=campos))
    assert msg and destino in msg, msg


@then(parsers.parse('alterar o layout da fonte "{nome}" sem "{destino}" é recusado'))
def alterar_sem(contexto, nome, destino):
    from fluxocaixa.services.extracao_service import alterar_fonte

    campos = [c for c in CAMPOS if c["destino"] != destino]
    msg = _recusa(lambda: alterar_fonte(fonte_por_nome(nome).seq_fonte_extracao,
                                        json_layout={"campos": campos}))
    assert msg and destino in msg, msg


@then(parsers.parse('criar uma fonte de posição com o conector "{tipo}" é recusado com "{msg}"'))
def com_conector(contexto, tipo, msg):
    from fluxocaixa.services.extracao_service import criar_fonte

    from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake

    garantir_conector_fake()
    garantir_sistema_origem("SIS_POSX")
    assert _recusa(lambda: criar_fonte(
        nom_fonte="POS-SQL-F", cod_tipo_conector=tipo, sigla_sistema="SIS_POSX",
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout={"campos": CAMPOS},
        cod_destino="POSICAO_CONTABIL")) == msg


@then(parsers.parse('criar uma fonte de posição com :ano na consulta é recusado com "{msg}"'))
def com_ano(contexto, msg):
    from fluxocaixa.services.extracao_service import criar_fonte

    garantir_sistema_origem("SIS_POSX")
    config = {"url_conexao": contexto["url"], "query": QUERY + " AND ano = :ano", "cod_banco": "966"}
    assert _recusa(lambda: criar_fonte(
        nom_fonte="POS-SQL-G", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_POSX",
        json_config=config, json_layout={"campos": CAMPOS},
        cod_destino="POSICAO_CONTABIL")) == msg


@given("o exercício vazio das posições externas é nulo")
def ano_nulo(contexto):
    _sql(contexto, "UPDATE posicao_ext SET ano = NULL WHERE ano = ''")


@given("a carga do segundo dia falha no banco")
def falha_segundo_dia(monkeypatch):
    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.services import posicao_contabil_service

    original = posicao_contabil_service.importar_dia
    chamadas = []

    def falha(dia, *args, **kw):
        chamadas.append(dia)
        if len(chamadas) == 2:
            raise IntegrityError("INSERT ...", {}, Exception("ux_fluxo_posicao_contabil_chave"))
        return original(dia, *args, **kw)

    monkeypatch.setattr(posicao_contabil_service, "importar_dia", falha)


@then(parsers.parse('não há posição da conta "{conta}"'))
def sem_posicao(conta):
    from fluxocaixa.models import PosicaoContabilConta

    _db().session.expire_all()
    assert PosicaoContabilConta.query.filter_by(cod_banco="966", num_conta=conta).count() == 0


@given(parsers.parse("uma fonte de posição pela API REST com posições de {d1} e {d2}"))
def fonte_api(contexto, d1, d2, monkeypatch):
    import httpx

    from fluxocaixa.extracao.conectores import api_rest
    from fluxocaixa.services.extracao_service import criar_fonte

    def handler(request):
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "tok"})
        return httpx.Response(200, json={"posicoes": [
            {"fonte": "500", "cc": "10.00", "apl": "0", "data": d1},
            {"fonte": "500", "cc": "20.00", "apl": "0", "data": d2},
        ]})

    monkeypatch.setattr(api_rest, "_TRANSPORT_TESTE", httpx.MockTransport(handler))
    garantir_sistema_origem("SIS_POSX")
    criar_fonte(
        nom_fonte="POS-API-1", cod_tipo_conector="API_REST", sigla_sistema="SIS_POSX",
        json_config={"url_base": "https://api.mock/pos", "path_template": "/posicao/{agencia}/{conta}",
                     "cod_banco": "966", "autenticacao": "OAUTH2",
                     "token_url": "https://api.mock/pos/oauth/token", "client_id": "cid",
                     "client_secret": "csecret", "scope": "x",
                     "contas": [{"agencia": "0001", "conta": "201"}]},
        json_layout={"lista_path": "posicoes", "campos": [
            {"caminho": "fonte", "destino": "cod_fonte"},
            {"caminho": "cc", "destino": "val_conta_corrente"},
            {"caminho": "apl", "destino": "val_aplicacao"},
            {"caminho": "data", "destino": "dat_saldo"}]},
        cod_destino="POSICAO_CONTABIL")


@then(parsers.parse('criar pela tela uma fonte com o destino "{destino}" informa "{texto}"'))
def tela_forjada(client, destino, texto):
    resp = client.post("/extracao/fontes", data={
        "nom_fonte": "POS-FORJADA", "cod_tipo_conector": "BANCO_SQL", "sigla_sistema": "SIS_POSX",
        "cod_destino": destino}, headers={"Accept": "application/json"})
    assert texto in resp.text, resp.text[:300]


# --- 26c ---------------------------------------------------------------------

def _criar_com_periodo(contexto, nome, consulta):
    from fluxocaixa.services.extracao_service import criar_fonte

    garantir_sistema_origem("SIS_POSX")
    criar_fonte(nom_fonte=nome, cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_POSX",
                json_config={"url_conexao": contexto["url"], "query": QUERY, "cod_banco": "966",
                             "query_periodo_aberto": consulta},
                json_layout={"campos": CAMPOS}, cod_destino="POSICAO_CONTABIL")


@given(parsers.parse('a fonte de posição "{nome}" com o período aberto desde "{data}"'))
def fonte_periodo(contexto, nome, data):
    _criar_com_periodo(contexto, nome, f"SELECT '{data}' AS inicio")


@given(parsers.parse('a fonte de posição "{nome}" com o período aberto pela consulta "{consulta}"'))
def fonte_periodo_consulta(contexto, nome, consulta):
    _criar_com_periodo(contexto, nome, consulta)


@given(parsers.parse("hoje é {data}"))
def hoje_e(relogio_fixo, data):
    from datetime import datetime, timezone

    d = date.fromisoformat(data)
    relogio_fixo(datetime(d.year, d.month, d.day, 15, 0, tzinfo=timezone.utc))


@when(parsers.parse('executo a fonte "{nome}" pela agenda'))
def executa_agenda(contexto, nome):
    from fluxocaixa.services.extracao_service import executar_fonte

    contexto["execucao"] = executar_fonte(fonte_por_nome(nome).seq_fonte_extracao)


@then(parsers.parse("a janela da execução começa em {data}"))
def janela_inicio(contexto, data):
    assert contexto["execucao"].dat_janela_inicio == date.fromisoformat(data), \
        contexto["execucao"].txt_detalhe_erros


@then(parsers.parse('o detalhe da execução não cita "{texto}"'))
def nao_cita(contexto, texto):
    assert texto not in (contexto["execucao"].txt_detalhe_erros or "")


@then(parsers.parse('criar uma fonte de saldo com a consulta do período aberto é recusado com "{msg}"'))
def saldo_com_periodo(contexto, msg):
    from fluxocaixa.services.extracao_service import criar_fonte

    garantir_sistema_origem("SIS_POSX")
    assert _recusa(lambda: criar_fonte(
        nom_fonte="POS-SQL-S", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_POSX",
        json_config={"url_conexao": contexto["url"], "query": QUERY, "cod_banco": "966",
                     "query_periodo_aberto": "SELECT '2169-01-01'"},
        json_layout={"campos": [{"caminho": "conta", "destino": "num_conta"},
                                {"caminho": "data", "destino": "dat_saldo"},
                                {"caminho": "cc", "destino": "val_saldo"}]})) == msg


# --- revisão da 26c ----------------------------------------------------------

@given(parsers.parse('a fonte de posição "{nome}" com o período aberto desde "{data}" e {dias:d} dias retroativos'))
def fonte_periodo_dias(contexto, nome, data, dias):
    from fluxocaixa.services.extracao_service import criar_fonte

    garantir_sistema_origem("SIS_POSX")
    criar_fonte(nom_fonte=nome, cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_POSX",
                json_config={"url_conexao": contexto["url"], "query": QUERY, "cod_banco": "966",
                             "query_periodo_aberto": f"SELECT '{data}'"},
                json_layout={"campos": CAMPOS}, cod_destino="POSICAO_CONTABIL",
                num_dias_retroativos=dias)


@given(parsers.parse("{n:d} posições externas inválidas em {data}"))
def invalidas(contexto, n, data):
    for i in range(n):
        _sql(contexto, "INSERT INTO posicao_ext VALUES ('INV' || :i, '500', '', 'x', '0', :d, NULL)",
             {"i": i, "d": data})


@then(parsers.parse('o detalhe da execução começa com "{texto}"'))
def comeca_com(contexto, texto):
    bruto = contexto["execucao"].txt_detalhe_erros
    # o detalhe longo é cortado (JSON incompleto): o aviso tem de estar no começo
    assert bruto.startswith('[{"mensagem": "' + texto), bruto[:200]


@then(parsers.parse('criar uma fonte de posição com a consulta do período "{consulta}" é recusado'))
def periodo_nao_select(contexto, consulta):
    from fluxocaixa.services.extracao_service import criar_fonte

    garantir_sistema_origem("SIS_POSX")
    msg = _recusa(lambda: criar_fonte(
        nom_fonte="POS-SQL-D", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_POSX",
        json_config={"url_conexao": contexto["url"], "query": QUERY, "cod_banco": "966",
                     "query_periodo_aberto": consulta},
        json_layout={"campos": CAMPOS}, cod_destino="POSICAO_CONTABIL"))
    assert msg and "somente leitura" in msg, msg


@then(parsers.parse('alterar uma fonte de saldo para ter a consulta do período é recusado com "{msg}"'))
def alterar_saldo(contexto, msg):
    from fluxocaixa.services.extracao_service import alterar_fonte, criar_fonte

    garantir_sistema_origem("SIS_POSX")
    config = {"url_conexao": contexto["url"], "query": QUERY, "cod_banco": "966"}
    layout = {"campos": [{"caminho": "conta", "destino": "num_conta"},
                         {"caminho": "data", "destino": "dat_saldo"},
                         {"caminho": "cc", "destino": "val_saldo"}]}
    fonte = criar_fonte(nom_fonte="POS-SQL-E", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_POSX",
                        json_config=config, json_layout=layout)
    assert _recusa(lambda: alterar_fonte(fonte.seq_fonte_extracao, json_config={
        **config, "query_periodo_aberto": "SELECT '2169-01-01'"})) == msg


@then(parsers.parse('a repescagem da fonte "{nome}" não é dispensada'))
def repescagem(nome):
    from fluxocaixa.services.extracao_service import motivo_para_nao_repescar

    assert motivo_para_nao_repescar(fonte_por_nome(nome)) is None
