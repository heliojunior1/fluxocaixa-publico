"""Steps BDD — trava do lote pelo caixa (desembolso R54–R57; CH-46a).
Ilha: ano 2110, órgão 974811, conta 974811/1. Dados fictícios."""
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/trava_lote.feature")

ANO = 2110
ORGAO = 974811


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    dia, mes, ano = (int(p) for p in texto.split("/"))
    return date(ano, mes, dia)


def _limpar():
    from fluxocaixa.models import (DomicilioBancario, DocumentoPagar, LoteDocumento, LoteDocumentoItem, NaturezaRubrica,
                                   Orgao, ParametroDesembolso, PosicaoDocumento, Qualificador, PosicaoFundo)

    sessao = _db().session
    sessao.rollback()
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(LoteDocumento.num_ano_exercicio == ANO)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    ParametroDesembolso.query.filter_by(cod_parametro='TRAVAR_LOTE_PELO_CAIXA').delete(synchronize_session=False)
    conta = DomicilioBancario.query.filter_by(cod_banco='974', num_agencia='974811', num_conta='1').first()
    if conta is not None:
        PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta).delete(synchronize_session=False)
        sessao.delete(conta)
    Orgao.query.filter(Orgao.cod_orgao == ORGAO).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO,
                                      Qualificador.dsc_qualificador.like("AL46B%")).all()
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
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    yield {'monkeypatch': monkeypatch}
    _limpar()


@given(parsers.parse("hoje é {data} com caixa de {valor} na véspera"))
def hoje(contexto, relogio_fixo, data, valor):
    from fluxocaixa.models import DomicilioBancario, Orgao
    from fluxocaixa.services import classificacao_conta_service
    from fluxocaixa.services.fundo_service import garantir_fundo_geral
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    d = _data(data)
    relogio_fixo(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))
    conta = DomicilioBancario(cod_banco='974', num_agencia='974811', num_conta='1', dsc_conta="Conta BDD trava",
                          ind_status='A')
    _db().session.add_all([conta, Orgao(cod_orgao=ORGAO, nom_orgao="Órgão trava BDD", ind_status='A')])
    _db().session.commit()
    seq = conta.seq_conta
    contexto['monkeypatch'].setattr(classificacao_conta_service, 'contas_do_filtro_de_saldo', lambda g, c: (None, {seq}))
    contexto['monkeypatch'].setattr(classificacao_conta_service, 'contas_ativas_do_tipo', lambda sigla: [])
    from fluxocaixa.services import liberacao_service
    _pendente = liberacao_service.saldo_liberado_pendente
    contexto['monkeypatch'].setattr(liberacao_service, 'saldo_liberado_pendente',
                                    lambda **kw: _pendente(**{'cod_orgao': ORGAO, **kw}))   # isola da suíte
    gravar_saldo(seq, garantir_fundo_geral().seq_fundo, d - timedelta(days=1), Decimal(valor))


@given(parsers.parse("a posição de {data} da trava tem os documentos:"))
def posicao(contexto, data, datatable):
    from fluxocaixa.models import DocumentoPagar
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia = _data(data)
    cabecalho, *linhas = datatable
    itens = [dict(zip(cabecalho, linha)) for linha in linhas]
    importar_posicao(dia, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=i["documento"], cod_fonte="500",
                                          cod_natureza="33903900", dat_emissao=dia.replace(day=1),
                                          dat_programacao=dia, val_documento=i["valor"]) for i in itens])
    for i in itens:   # o tipo vem da tabela (a classificação tem cenários próprios)
        DocumentoPagar.query.filter_by(dat_posicao=dia, cod_documento=i["documento"]).update(
            {'cod_tipo_obrigacao': i["tipo"]})
    _db().session.commit()


def _sel(texto):
    return json.dumps([{'orgao': ORGAO, 'documento': d.strip()} for d in texto.split(",")])


@given(parsers.parse('o lote da trava registrado com "{documentos}"'))
@when(parsers.parse('registro o lote da trava com "{documentos}"'))
def registrar(contexto, documentos):
    from fluxocaixa.services import lote_documento_service as s

    contexto["lote"] = s.registrar(_sel(documentos), "Lote da trava").seq_lote_documento


@when(parsers.parse('tento registrar o lote da trava com "{documentos}"'))
def tentar(contexto, documentos):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        s.registrar(_sel(documentos), "Outro")
    except RegraNegocioError as exc:
        contexto["erro"] = exc.mensagem


@then(parsers.parse("o lote da trava guarda o caixa {caixa} e o limite {limite}"))
def retrato(contexto, caixa, limite):
    from fluxocaixa.models import LoteDocumento

    lote = _db().session.get(LoteDocumento, contexto["lote"])
    assert (lote.val_caixa_registro, lote.val_limite_registro) == (Decimal(caixa), Decimal(limite))


@then(parsers.parse('a trava recusa com "{trecho}"'))
def recusa(contexto, trecho):
    assert trecho in (contexto.get("erro") or ""), contexto.get("erro")


@when(parsers.parse('tento incluir "{documentos}" no lote da trava'))
def tentar_incluir(contexto, documentos):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        s.incluir(contexto["lote"], _sel(documentos))
    except RegraNegocioError as exc:
        contexto["erro"] = exc.mensagem


@given(parsers.parse('outro lote pendente da trava com "{documentos}" registrado com a trava desligada'))
def outro_lote(contexto, documentos):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import trava_lote_service as t

    t.definir_trava(False)
    s.registrar(_sel(documentos), "Outro")
    t.definir_trava(True)
    # a aprovação confere a rubrica antes da trava: plano e correspondência da ilha
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services import natureza_rubrica_service as n
    from fluxocaixa.services import qualificador_service

    contexto['monkeypatch'].setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    raiz = Qualificador(num_qualificador="2.953", dsc_qualificador="AL46B despesa", num_ano_exercicio=ANO, ind_status='A')
    _db().session.add(raiz)
    _db().session.flush()
    _db().session.add(Qualificador(num_qualificador="2.953.1", dsc_qualificador="AL46B folha", num_ano_exercicio=ANO,
                                   ind_status='A', cod_qualificador_pai=raiz.seq_qualificador))
    _db().session.commit()
    n.criar({'txt_mascara_natureza': '3390', 'num_rubrica': '2.953.1', 'num_ordem_avaliacao': '10'})


@when("tento aprovar o lote da trava")
def tentar_aprovar(contexto):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        s.aprovar(contexto["lote"])
    except RegraNegocioError as exc:
        contexto["erro"] = exc.mensagem


@given("a trava pelo caixa desligada")
def desligada(contexto):
    from fluxocaixa.services import trava_lote_service as t

    t.definir_trava(False)
