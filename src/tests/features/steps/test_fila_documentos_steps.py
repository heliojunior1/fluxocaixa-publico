"""Steps BDD — fila de documentos a pagar (desembolso R32–R37, controle-acesso
R19; CH-44c). Ilha: ano 2106, órgão 974451. Dados fictícios."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/fila_documentos.feature")

PERFIL = "AL44E_CONS"


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    dia, mes, ano = (int(p) for p in texto.split("/"))
    return date(ano, mes, dia)


def _limpar():
    from fluxocaixa.models import DocumentoPagar, Orgao, PosicaoDocumento

    sessao = _db().session
    sessao.rollback()
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == 2106).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == 2106).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao == 974451).delete(synchronize_session=False)
    sessao.commit()


def _remover_perfil(cod):
    """A matriz de perfis do boot é conferida por outro cenário: o perfil de
    teste sai no fim."""
    from fluxocaixa.models import Perfil, PerfilPermissao, Usuario, UsuarioPerfil

    sessao = _db().session
    sessao.rollback()
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is not None:
        UsuarioPerfil.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
        PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
        sessao.delete(perfil)
    usuario = Usuario.query.filter_by(nom_usuario=f"teste_{cod.lower()}").first()
    if usuario is not None:
        UsuarioPerfil.query.filter_by(seq_usuario=usuario.seq_usuario).delete()
        sessao.delete(usuario)
    sessao.commit()


@pytest.fixture()
def contexto(app, _admin_pronto, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import classificacao_obrigacao_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    yield {}
    _limpar()
    _remover_perfil(PERFIL)


@given(parsers.parse("hoje é {data} para a fila"))
def hoje(relogio_fixo, data):
    d = _data(data)
    relogio_fixo(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))


@given(parsers.parse("o órgão {codigo:d} para a fila"))
def orgao(contexto, codigo):
    from fluxocaixa.models import Orgao

    _db().session.add(Orgao(cod_orgao=codigo, nom_orgao=f"Órgão {codigo}", ind_status='A'))
    _db().session.commit()


@given(parsers.parse('a Conta Única fictícia é a agência "{agencia}" conta "{conta}"'))
def conta_unica(contexto, monkeypatch, agencia, conta):
    from fluxocaixa.services import documento_pagar_service
    from fluxocaixa.services.documento_pagar_service import _norm_conta

    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: (_norm_conta(agencia), _norm_conta(conta)))


@given(parsers.parse("a posição de {data} tem os itens:"))
def posicao(contexto, data, datatable):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia = _data(data)
    cabecalho, *linhas = datatable
    itens = [dict(zip(cabecalho, linha)) for linha in linhas]
    resultado = importar_posicao(dia, [LinhaDocumento(
        cod_orgao="974451", cod_documento=i["documento"], cod_fonte=i["fonte"], cod_natureza=i["natureza"],
        dat_emissao=dia.replace(day=1), dat_programacao=dia, val_documento=i["valor"],
        num_agencia="0001", num_conta=i["conta"]) for i in itens])
    assert resultado.com_erro == 0, resultado.detalhe_erros
    contexto["dia"] = dia


def _consultar(contexto, **filtro):
    from fluxocaixa.services import fila_documentos_service as fila
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["pagina"] = fila.consultar(fila.Filtro(**filtro))
    except RegraNegocioError as exc:
        contexto["erro"] = exc.mensagem


@when(parsers.parse('consulto a fila filtrando a fonte "{fonte}"'))
def filtrar_fonte(contexto, fonte):
    _consultar(contexto, fontes=[fonte])


@when("consulto a fila sem filtro")
def sem_filtro(contexto):
    _consultar(contexto)


@when(parsers.parse("consulto a fila com a programação de {inicio} a {fim}"))
def periodo(contexto, inicio, fim):
    _consultar(contexto, programacao_de=_data(inicio), programacao_ate=_data(fim))


@then(parsers.parse('a fila mostra só os documentos "{documentos}"'))
def documentos(contexto, documentos):
    pagina = contexto["pagina"]
    assert pagina.posicao == contexto["dia"]
    assert [d.cod_documento for d in pagina.documentos] == [x.strip() for x in documentos.split(",")]


@then(parsers.parse('o documento "{documento}" da fila vale {valor} com {itens:d} itens'))
def valor(contexto, documento, valor, itens):
    d = next(d for d in contexto["pagina"].documentos if d.cod_documento == documento)
    assert (d.valor, d.itens) == (Decimal(valor), itens)


@then(parsers.parse('a lista de outra conta mostra a conta "{conta}" com {quantidade:d} documento de {valor}'))
def outra_conta(contexto, conta, quantidade, valor):
    from fluxocaixa.services import fila_documentos_service as fila

    dia, linhas = fila.outra_conta()
    assert dia == contexto["dia"]
    assert [(n, q, v) for _o, _b, _a, n, q, v in linhas] == [(conta, quantidade, Decimal(valor))]


@then(parsers.parse('a consulta é recusada com "{mensagem}"'))
def recusada(contexto, mensagem):
    assert contexto.get("erro") == mensagem


@when(parsers.parse('um usuário sem "{permissao}" abre a fila'))
def sem_permissao(contexto, app, permissao):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    perfil = Perfil(cod_perfil=PERFIL, dsc_perfil="Perfil AL44E", ind_status="A")
    _db().session.add(perfil)
    _db().session.flush()
    for codigo in ("dashboard.exibir", "regra_obrigacao.consultar"):
        assert codigo != permissao
        p = Permissao.query.filter_by(cod_permissao=codigo).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(PERFIL)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["resposta"] = tc.get('/programacao-financeira/fila', headers={'accept': 'text/html'})


@then(parsers.parse("a resposta da fila é {codigo:d}"))
def resposta(contexto, codigo):
    assert contexto["resposta"].status_code == codigo
