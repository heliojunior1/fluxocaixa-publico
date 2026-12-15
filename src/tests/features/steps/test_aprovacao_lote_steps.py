"""Steps BDD — aprovação e anulação do lote (desembolso R49–R53; CH-45d).
Ilha: ano 2110, órgão 974711, rubricas "AL45F …" (2.950.x). Dados fictícios."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/aprovacao_lote.feature")

ANO = 2110
ORGAO = 974711


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    dia, mes, ano = (int(p) for p in texto.split("/"))
    return date(ano, mes, dia)


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento, LoteDocumento,
                                   LoteDocumentoItem, NaturezaRubrica, Orgao, ParametroDesembolso,
                                   PosicaoDocumento, Qualificador)

    sessao = _db().session
    sessao.rollback()
    libs = [l for (l,) in sessao.query(AutorizacaoDesembolso.seq_liberacao).filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
    if libs:
        LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(libs)).delete(synchronize_session=False)
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(LoteDocumento.num_ano_exercicio == ANO)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.num_exercicio_vigencia == ANO).delete(synchronize_session=False)
    ParametroDesembolso.query.filter_by(cod_parametro='EXIGIR_SEGREGACAO_LOTE').delete(synchronize_session=False)
    # CH-59: sem parâmetro a segregação VALE — a limpeza regrava desligada, senão
    # os testes seguintes (que aprovam com o mesmo usuário) herdariam ligada
    sessao.add(ParametroDesembolso(cod_parametro='EXIGIR_SEGREGACAO_LOTE', val_parametro=0, ind_status='A'))
    Orgao.query.filter(Orgao.cod_orgao == ORGAO).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    raizes = {q.cod_rubrica_raiz or q.seq_qualificador for q in quals}
    if raizes:
        NaturezaRubrica.query.filter(NaturezaRubrica.cod_rubrica_raiz.in_(raizes)).delete(synchronize_session=False)
    for q in quals:
        q.cod_qualificador_pai = None
    sessao.flush()
    for q in quals:
        sessao.delete(q)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto(app, _admin_pronto, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service, qualificador_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    # a trava pelo caixa (CH-46a) tem testes próprios; aqui o caixa vazio recusaria tudo
    from fluxocaixa.services import trava_lote_service as _trava
    monkeypatch.setattr(_trava, 'trava_ligada', lambda: False)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    yield {}
    _limpar()


@given(parsers.parse("hoje é {data} com rubricas para aprovar"))
def hoje(contexto, relogio_fixo, data):
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import natureza_rubrica_service as n

    d = _data(data)
    relogio_fixo(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))
    sessao = _db().session
    raiz = Qualificador(num_qualificador="2.950", dsc_qualificador="AL45F despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(raiz)
    sessao.flush()
    sessao.add(Qualificador(num_qualificador="2.950.1", dsc_qualificador="AL45F pessoal", num_ano_exercicio=ANO,
                            ind_status='A', cod_qualificador_pai=raiz.seq_qualificador))
    sessao.add(Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Aprovação BDD", ind_status='A'))
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3190', 'num_rubrica': '2.950.1', 'num_ordem_avaliacao': '10'})


@given(parsers.parse("a posição de {data} do órgão {orgao:d} tem:"))
def posicao(contexto, data, orgao, datatable):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia = _data(data)
    cabecalho, *linhas = datatable
    itens = [dict(zip(cabecalho, linha)) for linha in linhas]
    importar_posicao(dia, [LinhaDocumento(cod_orgao=str(orgao), cod_documento=i["documento"], cod_fonte=i["fonte"],
                                          cod_natureza=i["natureza"], dat_emissao=dia.replace(day=1),
                                          dat_programacao=dia, val_documento=i["valor"]) for i in itens])


@given("a segregação entre registrar e aprovar ligada")
def segregacao(contexto):
    from fluxocaixa.services import lote_documento_service as s

    s.definir_segregacao(True)


def _como(pessoa, funcao):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(pessoa)
    try:
        return funcao()
    finally:
        definir_usuario_corrente(1)


@given("nenhum parâmetro de segregação gravado")
def sem_parametro(contexto):
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.models.base import db

    ParametroDesembolso.query.filter_by(cod_parametro='EXIGIR_SEGREGACAO_LOTE').delete()
    db.session.commit()


@given(parsers.parse('o documento "{documento}" incluído no lote pela pessoa {pessoa:d}'))
def incluido_por(contexto, documento, pessoa):
    from fluxocaixa.services import lote_documento_service as s

    selecao = json.dumps([{'orgao': ORGAO, 'documento': documento}])
    _como(pessoa, lambda: s.incluir(contexto["lote"], selecao))


@given(parsers.parse('o documento "{documento}" retirado do lote pela pessoa {pessoa:d}'))
def retirado_por(contexto, documento, pessoa):
    from fluxocaixa.services import lote_documento_service as s

    _como(pessoa, lambda: s.retirar(contexto["lote"], ORGAO, documento))


@when(parsers.parse("a pessoa {pessoa:d} aprova o lote"))
def pessoa_aprova(contexto, pessoa):
    from fluxocaixa.services import lote_documento_service as s

    _como(pessoa, lambda: _tentar(contexto, lambda: s.aprovar(contexto["lote"])))


@given(parsers.parse('que estou autenticado na programação financeira com o perfil "{perfil}"'))
def autenticado_perfil(app, contexto, perfil):
    from fastapi.testclient import TestClient

    from ..conftest_permissoes import criar_usuario_com_perfil

    login, senha, _ = criar_usuario_com_perfil(perfil)
    cliente = TestClient(app, follow_redirects=False)
    assert cliente.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["cliente"] = cliente


@when("tento ligar a segregação pela tela")
def tenta_ligar(contexto):
    cliente = contexto["cliente"]
    token = cliente.get("/programacao-financeira/lotes").text.split('name="csrf-token" content="')[1].split('"')[0]
    contexto["resposta"] = cliente.post("/programacao-financeira/lotes/segregacao", data={"exigir": "S"},
                                        headers={"X-CSRF-Token": token})


@then(parsers.parse("a resposta da segregação é {codigo:d}"))
def resposta_segregacao(contexto, codigo):
    assert contexto["resposta"].status_code == codigo


@given(parsers.parse('um lote pendente com "{documentos}"'))
def lote(contexto, documentos):
    from fluxocaixa.services import lote_documento_service as s

    selecao = json.dumps([{'orgao': ORGAO, 'documento': d.strip()} for d in documentos.split(",")])
    contexto["lote"] = s.registrar(selecao, "Lote BDD").seq_lote_documento


def _tentar(contexto, funcao):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        funcao()
    except RegraNegocioError as exc:
        contexto["erro"] = exc.mensagem


@given("o lote aprovado")
def aprovado(contexto):
    from fluxocaixa.services import lote_documento_service as s

    s.aprovar(contexto["lote"])


@when("aprovo o lote")
def aprovar(contexto):
    from fluxocaixa.services import lote_documento_service as s

    _tentar(contexto, lambda: s.aprovar(contexto["lote"]))


@when(parsers.parse('anulo o documento "{documento}" com a justificativa "{justificativa}"'))
def anular_documento(contexto, documento, justificativa):
    from fluxocaixa.services import lote_documento_service as s

    s.anular_documento(contexto["lote"], ORGAO, documento, justificativa)


@when("cancelo a liberação pela tela de liberações")
def cancelar(contexto):
    from fluxocaixa.models import AutorizacaoDesembolso
    from fluxocaixa.services import liberacao_service

    lib = AutorizacaoDesembolso.query.filter_by(cod_orgao=ORGAO).first()
    _tentar(contexto, lambda: liberacao_service.cancelar_liberacao(lib.seq_liberacao, "x", confirmado=True))


def _liberacoes(contexto, situacao):
    from fluxocaixa.models import AutorizacaoDesembolso, LoteDocumentoItem

    _db().session.expire_all()
    return (AutorizacaoDesembolso.query.join(LoteDocumentoItem, LoteDocumentoItem.seq_lote_documento_item
                                 == AutorizacaoDesembolso.seq_lote_documento_item)
            .filter(LoteDocumentoItem.seq_lote_documento == contexto["lote"], AutorizacaoDesembolso.cod_situacao == situacao).all())


@then(parsers.parse("o lote fica liberado com {quantidade:d} liberações confirmadas somando {valor}"))
def liberado(contexto, quantidade, valor):
    from fluxocaixa.models import LoteDocumento

    libs = _liberacoes(contexto, 'C')
    assert _db().session.get(LoteDocumento, contexto["lote"]).cod_situacao == 'L'
    assert (len(libs), sum((l.val_liberacao for l in libs), Decimal(0))) == (quantidade, Decimal(valor))


@then(parsers.parse("o lote continua liberado com {quantidade:d} liberação confirmada"))
def continua(contexto, quantidade):
    from fluxocaixa.models import LoteDocumento

    assert len(_liberacoes(contexto, 'C')) == quantidade
    assert _db().session.get(LoteDocumento, contexto["lote"]).cod_situacao == 'L'


@then(parsers.parse('a aprovação é recusada com "{mensagem}"'))
def recusada(contexto, mensagem):
    assert mensagem in (contexto.get("erro") or ""), contexto.get("erro")
