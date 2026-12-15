"""Steps BDD — lote de documentos a pagar (desembolso R38–R46, controle-acesso
R20–R21; CH-45a/45b). Ilha: ano 2108, órgão 974511. Dados fictícios."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/lote_documentos.feature")

ORGAO = 974511
PERFIL = "AL45B_CONS"


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    dia, mes, ano = (int(p) for p in texto.split("/"))
    return date(ano, mes, dia)


def _limpar():
    from fluxocaixa.models import DocumentoPagar, LoteDocumento, LoteDocumentoItem, Orgao, PosicaoDocumento

    sessao = _db().session
    sessao.rollback()
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(
        LoteDocumento.num_ano_exercicio == 2108)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == 2108).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == 2108).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao == ORGAO).delete(synchronize_session=False)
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
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    # a trava pelo caixa (CH-46a) tem testes próprios; aqui o caixa vazio recusaria tudo
    from fluxocaixa.services import trava_lote_service as _trava
    monkeypatch.setattr(_trava, 'trava_ligada', lambda: False)
    yield {}
    _limpar()
    _remover_perfil(PERFIL)


def _sel(texto):
    return json.dumps([{'orgao': ORGAO, 'documento': d.strip()} for d in texto.split(",")])


@given(parsers.parse("hoje é {data} para o lote"))
def hoje(relogio_fixo, data):
    d = _data(data)
    relogio_fixo(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))


@given(parsers.parse("o órgão {codigo:d} para o lote"))
def orgao(contexto, codigo):
    from fluxocaixa.models import Orgao

    _db().session.add(Orgao(cod_orgao=codigo, nom_orgao=f"Órgão {codigo}", ind_status='A'))
    _db().session.commit()


@given(parsers.parse("a posição de {data} tem os documentos do lote:"))
def posicao(contexto, data, datatable):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia = _data(data)
    cabecalho, *linhas = datatable
    itens = [dict(zip(cabecalho, linha)) for linha in linhas]
    resultado = importar_posicao(dia, [LinhaDocumento(
        cod_orgao=str(ORGAO), cod_documento=i["documento"], cod_fonte=i["fonte"], cod_natureza="339039",
        dat_emissao=dia.replace(day=1), dat_programacao=dia, val_documento=i["valor"]) for i in itens])
    assert resultado.com_erro == 0, resultado.detalhe_erros


def _registrar(contexto, documentos, finalidade="Lote de teste"):
    from fluxocaixa.services import lote_documento_service as s

    contexto["lote"] = s.registrar(_sel(documentos), finalidade).seq_lote_documento


@given(parsers.parse('um lote registrado com "{documentos}"'))
def lote_registrado(contexto, documentos):
    _registrar(contexto, documentos)


@when(parsers.parse('registro um lote com "{documentos}" e a finalidade "{finalidade}"'))
def registrar(contexto, documentos, finalidade):
    _registrar(contexto, documentos, finalidade)


def _tentar(contexto, funcao):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        funcao()
    except RegraNegocioError as exc:
        contexto["erro"] = exc.mensagem


@when(parsers.parse('tento registrar um lote com "{documentos}"'))
def tentar_registrar(contexto, documentos):
    from fluxocaixa.services import lote_documento_service as s

    _tentar(contexto, lambda: s.registrar(_sel(documentos), "Outro"))


@when(parsers.parse('o lote é recusado com a justificativa "{justificativa}"'))
def recusar(contexto, justificativa):
    from fluxocaixa.services import lote_documento_service as s

    s.recusar(contexto["lote"], justificativa)


@when(parsers.parse('tento retirar "{documento}" do lote'))
def tentar_retirar(contexto, documento):
    from fluxocaixa.services import lote_documento_service as s

    _tentar(contexto, lambda: s.retirar(contexto["lote"], ORGAO, documento))


@when(parsers.parse('retiro "{documento}" do lote'))
def retirar(contexto, documento):
    from fluxocaixa.services import lote_documento_service as s

    s.retirar(contexto["lote"], ORGAO, documento)


@when(parsers.parse('incluo "{documentos}" no lote'))
def incluir(contexto, documentos):
    from fluxocaixa.services import lote_documento_service as s

    s.incluir(contexto["lote"], _sel(documentos))


@then(parsers.parse("o lote fica pendente com {quantidade:d} documentos e valor {valor}"))
def pendente(contexto, quantidade, valor):
    from fluxocaixa.services import lote_documento_service as s

    _db().session.expire_all()
    d = s.detalhe(contexto["lote"])
    assert (d.lote.cod_situacao, d.quantidade, d.total) == ('P', quantidade, Decimal(valor))


@then(parsers.parse('o documento "{documento}" do lote guarda o valor {valor} e a fonte "{fonte}"'))
def retrato(contexto, documento, valor, fonte):
    from fluxocaixa.models import LoteDocumentoItem

    item = LoteDocumentoItem.query.filter_by(seq_lote_documento=contexto["lote"], cod_documento=documento).one()
    assert (item.val_documento, item.cod_fonte) == (Decimal(valor), fonte)


@then(parsers.parse('o registro é recusado com "{mensagem}"'))
def recusado(contexto, mensagem):
    assert mensagem in (contexto.get("erro") or ""), contexto.get("erro")


@then(parsers.parse('posso registrar um lote com "{documentos}"'))
def posso(contexto, documentos):
    anterior = contexto["lote"]
    _registrar(contexto, documentos)
    assert contexto["lote"] != anterior


@when(parsers.parse('um usuário sem "{permissao}" recusa o lote'))
def sem_permissao(contexto, app, permissao):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    perfil = Perfil(cod_perfil=PERFIL, dsc_perfil="Perfil AL45B", ind_status="A")
    _db().session.add(perfil)
    _db().session.flush()
    for codigo in ("dashboard.exibir", "lote_documento.consultar", "lote_documento.alterar"):
        assert codigo != permissao
        p = Permissao.query.filter_by(cod_permissao=codigo).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(PERFIL)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["resposta"] = tc.post(f'/programacao-financeira/lotes/{contexto["lote"]}/recusar',
                                   data={'justificativa': 'x'})


@then(parsers.parse("a resposta do lote é {codigo:d}"))
def resposta(contexto, codigo):
    assert contexto["resposta"].status_code == codigo
