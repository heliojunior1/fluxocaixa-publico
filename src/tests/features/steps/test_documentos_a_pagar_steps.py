"""Steps BDD — documentos a pagar pela extração (desembolso R27–R29, extracao R40).

Change importar-posicao-de-documentos-a-pagar (CH-44a). Banco SQL externo em
SQLite (tmp_path), órgão 974411, ano 2102, fontes "DP-…".
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import fonte_por_nome, garantir_sistema_origem

scenarios("../desembolso/documentos_a_pagar.feature")

QUERY = "SELECT orgao, documento, natureza, emissao, programacao, valor FROM documentos_ext"
CAMPOS = [
    {"caminho": "orgao", "destino": "cod_orgao"},
    {"caminho": "documento", "destino": "cod_documento"},
    {"caminho": "natureza", "destino": "cod_natureza"},
    {"caminho": "emissao", "destino": "dat_emissao"},
    {"caminho": "programacao", "destino": "dat_programacao"},
    {"caminho": "valor", "destino": "val_documento"},
]


def _db():
    from fluxocaixa.models.base import db

    return db


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.models import DocumentoPagar, FonteExtracao, Orgao, PosicaoDocumento
    from fluxocaixa.models.extracao import ExecucaoExtracao

    def limpar():
        _db().session.rollback()
        DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == 2102).delete(synchronize_session=False)
        PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == 2102).delete(synchronize_session=False)
        for f in FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("DP-%")):
            ExecucaoExtracao.query.filter_by(seq_fonte_extracao=f.seq_fonte_extracao).delete()
            f.ind_status = "I"
            f.nom_fonte = f"{f.nom_fonte}#{f.seq_fonte_extracao}"
        Orgao.query.filter(Orgao.cod_orgao == 974411).delete()
        _db().session.commit()

    limpar()
    yield
    limpar()


@given(parsers.parse("hoje é {data} para os documentos a pagar"))
def hoje(relogio_fixo, data):
    d = date(*reversed([int(p) for p in data.split("/")]))
    relogio_fixo(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))


@given(parsers.parse("o órgão {codigo:d} cadastrado"))
def orgao(codigo):
    from fluxocaixa.models import Orgao

    _db().session.add(Orgao(cod_orgao=codigo, nom_orgao=f"Órgão {codigo}", ind_status='A'))
    _db().session.commit()


@given("o banco SQL externo de documentos a pagar")
def banco_ext(contexto, tmp_path):
    import sqlalchemy as sa

    url = f"sqlite:///{tmp_path / 'documentos_ext.db'}"
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE documentos_ext (orgao TEXT, documento TEXT, natureza TEXT, "
                             "emissao TEXT, programacao TEXT, valor TEXT)"))
    eng.dispose()
    contexto["url"] = url


def _sql(contexto, comando, params=None):
    import sqlalchemy as sa

    eng = sa.create_engine(contexto["url"])
    with eng.begin() as conn:
        conn.execute(sa.text(comando), params or {})
    eng.dispose()


@given("os documentos externos")
def documentos(contexto, datatable):
    cab = datatable[0]
    for row in datatable[1:]:
        c = dict(zip(cab, row))
        c["programacao"] = c["programacao"] or None
        _sql(contexto, "INSERT INTO documentos_ext VALUES (:orgao, :documento, :natureza, :emissao, "
                       ":programacao, :valor)", c)


@given("os documentos externos foram retirados")
def retira(contexto):
    _sql(contexto, "DELETE FROM documentos_ext")


def _criar(contexto, nome, campos=None, **kw):
    from fluxocaixa.services.extracao_service import criar_fonte

    garantir_sistema_origem("SIS_DOCX")
    return criar_fonte(nom_fonte=nome, cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_DOCX",
                       json_config={"url_conexao": contexto["url"], "query": QUERY, "cod_banco": "001"},
                       json_layout={"campos": campos if campos is not None else CAMPOS},
                       cod_destino="DOCUMENTO_PAGAR", **kw)


def _recusa(fn):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        fn()
    except RegraNegocioError as exc:
        _db().session.rollback()
        return str(exc)
    return None


@given(parsers.parse('a fonte de documentos "{nome}" com defasagem de {dias:d} dia'))
def fonte_defasada(contexto, nome, dias):
    _criar(contexto, nome, num_defasagem_dias=dias)


@when(parsers.parse('executo a fonte de documentos "{nome}" sem datas'))
def executar_sem_datas(contexto, nome):
    from fluxocaixa.services.extracao_service import executar_fonte

    contexto["execucao"] = executar_fonte(fonte_por_nome(nome).seq_fonte_extracao, disparo="MANUAL")


@then(parsers.parse('executar a fonte de documentos "{nome}" em {data} é recusado com "{mensagem}"'))
def data_antiga(contexto, nome, data, mensagem):
    assert _recusa(lambda: executar(contexto, nome, data)) == mensagem


@given(parsers.parse('a consulta da fonte "{nome}" perdeu a coluna da programação'))
def sem_coluna(contexto, nome):
    fonte_ = fonte_por_nome(nome)
    config = dict(fonte_.json_config)
    config["query"] = QUERY.replace(", programacao", "")
    fonte_.json_config = config
    _db().session.commit()


@then(parsers.parse('criar outra fonte de documentos é recusado com "{mensagem}"'))
def outra_fonte(contexto, mensagem):
    assert _recusa(lambda: _criar(contexto, "DP-SQL-2")) == mensagem


@then(parsers.parse('criar a fonte de documentos sem mapear a programação é recusado com "{mensagem}"'))
def sem_programacao(contexto, mensagem):
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        _criar(contexto, "DP-SEM", [c for c in CAMPOS if c["destino"] != "dat_programacao"])
    _db().session.rollback()
    assert str(exc.value) == mensagem


@given(parsers.parse('a fonte de documentos "{nome}"'))
def fonte(contexto, nome):
    _criar(contexto, nome)


@given(parsers.parse('executei a fonte de documentos "{nome}" em {data}'))
@when(parsers.parse('executo a fonte de documentos "{nome}" em {data}'))
def executar(contexto, nome, data):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.services.extracao_service import executar_fonte

    dia = date.fromisoformat(data)
    contexto["execucao"] = executar_fonte(fonte_por_nome(nome).seq_fonte_extracao, janela=Janela(dia, dia),
                                          disparo="MANUAL")


@then(parsers.parse('a execução de documentos termina em "{status}"'))
def status(contexto, status):
    assert contexto["execucao"].cod_status == status, contexto["execucao"].txt_detalhe_erros


@then(parsers.parse('a execução de documentos termina em "{status}" citando "{trecho}"'))
def status_citando(contexto, status, trecho):
    e = contexto["execucao"]
    assert e.cod_status == status and trecho in (e.txt_detalhe_erros or ""), e.txt_detalhe_erros


@then(parsers.parse("a posição de {data} tem {qtd:d} documento ativo de {valor} e {sem:d} sem programação"))
def posicao(data, qtd, valor, sem):
    from fluxocaixa.models import PosicaoDocumento

    _db().session.expire_all()
    c = PosicaoDocumento.query.filter_by(dat_posicao=date.fromisoformat(data)).one()
    assert (c.qtd_ativa, c.val_ativa, c.qtd_sem_programacao) == \
        (qtd, Decimal(valor.replace(".", "").replace(",", ".")), sem)


@then(parsers.parse("não há posição de {data}"))
def sem_posicao(data):
    from fluxocaixa.models import DocumentoPagar, PosicaoDocumento

    dia = date.fromisoformat(data)
    assert PosicaoDocumento.query.filter_by(dat_posicao=dia).count() == 0
    assert DocumentoPagar.query.filter_by(dat_posicao=dia).count() == 0


@then(parsers.parse('a saúde da fonte "{nome}" mostra a última data {data}'))
def saude(nome, data):
    from fluxocaixa.services.saude_cargas_service import avaliar

    assert avaliar(fonte_por_nome(nome))["ultima_data"] == data
