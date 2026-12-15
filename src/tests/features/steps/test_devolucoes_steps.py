"""Steps BDD — devoluções e pago por lote (desembolso R62–R65, extracao R43;
CH-46c). Ilha: ano 2110, órgão 975111, rubricas "AL46H …". Dados fictícios."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/devolucoes.feature")

ANO = 2110
ORGAO = 975111


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DevolucaoPagamento, DocumentoPagar, FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento,
                                   LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento,
                                   PagamentoLiberacao, PosicaoDocumento, Qualificador)

    sessao = _db().session
    sessao.rollback()
    DevolucaoPagamento.query.filter(DevolucaoPagamento.cod_orgao == ORGAO).delete(synchronize_session=False)
    pags = [p for (p,) in sessao.query(Pagamento.seq_pagamento).filter(Pagamento.cod_orgao == ORGAO)]
    if pags:
        PagamentoLiberacao.query.filter(PagamentoLiberacao.seq_pagamento.in_(pags)).delete(synchronize_session=False)
    libs = [l for (l,) in sessao.query(AutorizacaoDesembolso.seq_liberacao).filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
    if libs:
        LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(libs)).delete(synchronize_session=False)
    Pagamento.query.filter(Pagamento.cod_orgao == ORGAO).delete(synchronize_session=False)
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(LoteDocumento.num_ano_exercicio == ANO)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.num_exercicio_vigencia == ANO).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao == ORGAO).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO,
                                      Qualificador.dsc_qualificador.like("AL46H%")).all()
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
    from fluxocaixa.services import (classificacao_obrigacao_service, documento_pagar_service, qualificador_service,
                                     trava_lote_service)

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    monkeypatch.setattr(trava_lote_service, 'trava_ligada', lambda: False)
    yield {}
    _limpar()


@given(parsers.parse('hoje é {data} com o documento "{documento}" de {valor} liberado e o pagamento "{numero}" de '
                     '{pago}'))
def preparar(contexto, relogio_fixo, data, documento, valor, numero, pago):
    from fluxocaixa.models import Orgao, Pagamento, Qualificador
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import natureza_rubrica_service as n
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia, mes, ano = (int(p) for p in data.split("/"))
    relogio_fixo(datetime(ano, mes, dia, 12, tzinfo=timezone.utc))
    sessao = _db().session
    raiz = Qualificador(num_qualificador="2.959", dsc_qualificador="AL46H despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(raiz)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador="2.959.1", dsc_qualificador="AL46H folha", num_ano_exercicio=ANO,
                                 ind_status='A', cod_qualificador_pai=raiz.seq_qualificador),
                    Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD devoluções", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.959.1', 'num_ordem_avaliacao': '10'})
    posicao = date(ano, mes, 10)
    importar_posicao(posicao, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=documento, cod_fonte="500",
                                              cod_natureza="33903900", dat_emissao=posicao.replace(day=1),
                                              dat_programacao=posicao, val_documento=valor)])
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': documento}]), "BDD")
    s.aprovar(lote.seq_lote_documento)
    contexto["lote"] = lote.seq_lote_documento
    pag = Pagamento(dat_pagamento=date(ano, mes, 15), cod_orgao=ORGAO, val_pagamento=Decimal(pago),
                    cod_documento=numero, cod_documento_origem=documento, cod_origem='A', ind_status='A')
    sessao.add(pag)
    sessao.commit()
    pagamento_service.sincronizar_pagamento(pag.seq_pagamento)


def _devolver(numero, valor, pagamento):
    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.services.devolucao_service import importar_devolucoes

    importar_devolucoes(SimpleNamespace(seq_fonte_extracao=None), [LinhaExtraida(
        cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=Decimal(0),
        cod_documento=numero, documento={'cod_orgao': str(ORGAO), 'dat_devolucao': "2110-03-18",
                                         'val_devolucao': valor, 'cod_documento_pagamento': pagamento})])
    _db().session.commit()


@given(parsers.parse('a devolução "{numero}" de {valor} do pagamento "{pagamento}" já carregada'))
@when(parsers.parse('chega a devolução "{numero}" de {valor} do pagamento "{pagamento}"'))
@when(parsers.parse('a devolução "{numero}" de {valor} do pagamento "{pagamento}" chega de novo'))
def devolver(contexto, numero, valor, pagamento):
    _devolver(numero, valor, pagamento)


@then(parsers.parse('o documento "{documento}" fica com {pago} pagos'))
def pago(contexto, documento, pago):
    from fluxocaixa.services.liberacao_service import consumo_por_liberacao
    from fluxocaixa.services.pagamento_service import liberacoes_do_documento

    _db().session.expire_all()
    libs = liberacoes_do_documento(ORGAO, documento)
    consumos = consumo_por_liberacao(l.seq_liberacao for l in libs)
    assert sum((consumos.get(l.seq_liberacao, Decimal(0)) for l in libs), Decimal(0)) == Decimal(pago)


@then(parsers.parse("o lote mostra pago {pago} e a pagar {a_pagar}"))
def lote(contexto, pago, a_pagar):
    from fluxocaixa.services import lote_documento_service as s

    linha = next(l for l in s.listar("2110-03").lotes if l.seq == contexto["lote"])
    assert (linha.pago, linha.a_pagar) == (Decimal(pago), Decimal(a_pagar))
