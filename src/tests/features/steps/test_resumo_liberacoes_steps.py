"""Steps BDD — relatório de resumo das liberações (desembolso R67–R68; CH-47a).
Ilha: ano 2110, órgão 975211, rubricas "AL47B …" (2.956.x). Dados fictícios."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/resumo_liberacoes.feature")

ANO = 2110
ORGAO = 975211


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento, LoteDocumento,
                                   LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento, PagamentoLiberacao,
                                   PosicaoDocumento, Qualificador)

    sessao = _db().session
    sessao.rollback()
    libs = [l for (l,) in sessao.query(AutorizacaoDesembolso.seq_liberacao).filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
    if libs:
        PagamentoLiberacao.query.filter(PagamentoLiberacao.seq_liberacao.in_(libs)).delete(synchronize_session=False)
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
                                      Qualificador.dsc_qualificador.like("AL47B%")).all()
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


def _linha(documento, valor, natureza, credor=""):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    return LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=documento, cod_fonte="500", cod_natureza=natureza,
                          dat_emissao="2110-03-01", dat_programacao="2110-03-25", val_documento=valor,
                          nom_credor=credor)


@given(parsers.parse('hoje é {data} com um lote liberado do documento "{documento}" com linhas de {v1} e {v2} '
                     'e o credor "{credor}"'))
def preparar(contexto, relogio_fixo, data, documento, v1, v2, credor):
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import natureza_rubrica_service as n
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    dia, mes, ano = (int(p) for p in data.split("/"))
    relogio_fixo(datetime(ano, mes, dia, 12, tzinfo=timezone.utc))
    sessao = _db().session
    raiz = Qualificador(num_qualificador="2.956", dsc_qualificador="AL47B despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(raiz)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador="2.956.1", dsc_qualificador="AL47B folha", num_ano_exercicio=ANO,
                                 ind_status='A', cod_qualificador_pai=raiz.seq_qualificador),
                    Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD resumo", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.956.1', 'num_ordem_avaliacao': '10'})
    importar_posicao(date(ano, mes, 10), [_linha(documento, v1, "33903000", credor),
                                          _linha(documento, v2, "33903900", credor),
                                          _linha("NE9", "7", "33903900")])
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': documento}]), "BDD")
    s.aprovar(lote.seq_lote_documento)
    contexto["liberado"] = lote.seq_lote_documento


@given(parsers.parse('o pagamento "{numero}" de {valor} do documento "{documento}"'))
def pagar(contexto, numero, valor, documento):
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services import pagamento_service

    pag = Pagamento(dat_pagamento=date(ANO, 3, 15), cod_orgao=ORGAO, val_pagamento=Decimal(valor),
                    cod_documento=numero, cod_documento_origem=documento, cod_origem='A', ind_status='A')
    _db().session.add(pag)
    _db().session.commit()
    pagamento_service.sincronizar_pagamento(pag.seq_pagamento)


@given(parsers.parse('um lote pendente do documento "{documento}"'))
def pendente(contexto, documento):
    from fluxocaixa.services import lote_documento_service as s

    contexto["pendente"] = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': documento}]),
                                       "BDD pendente").seq_lote_documento


def _gerar(contexto, *chaves):
    from fluxocaixa.services.relatorio.liberacoes_planilha import planilha_liberacoes
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        _nome, conteudo = planilha_liberacoes([str(contexto[c]) for c in chaves])
        contexto["planilha"] = load_workbook(BytesIO(conteudo))
    except RegraNegocioError as exc:
        contexto["erro"] = exc.mensagem


@when("gero o relatório do lote liberado")
def gerar_liberado(contexto):
    _gerar(contexto, "liberado")


@when("gero o relatório do lote liberado e do lote pendente")
def gerar_os_dois(contexto):
    _gerar(contexto, "liberado", "pendente")


@when("gero o relatório só do lote pendente")
def gerar_pendente(contexto):
    _gerar(contexto, "pendente")


def _linhas(contexto, aba):
    return [[c.value for c in linha] for linha in contexto["planilha"][aba].iter_rows(min_row=2)]


@then(parsers.parse('a aba "dados" traz pago {p1} e {p2} e a pagar {a1} e {a2}'))
def conferir_dados(contexto, p1, p2, a1, a2):
    assert [(Decimal(str(l[19])), Decimal(str(l[20]))) for l in _linhas(contexto, "dados")] == [
        (Decimal(p1), Decimal(a1)), (Decimal(p2), Decimal(a2))]


@then(parsers.parse('a aba "A pagar - Total por Órgão" traz {valor} para o órgão'))
def conferir_orgao(contexto, valor):
    linha = _linhas(contexto, "A pagar - Total por Órgão")[0]
    assert linha[0] == f"{ORGAO} Órgão BDD resumo" and Decimal(str(linha[-1])) == Decimal(valor)


@then('só o lote liberado aparece na aba "dados"')
def so_liberado(contexto):
    assert {l[0] for l in _linhas(contexto, "dados")} == {str(contexto["liberado"])}


@then(parsers.parse('vejo a recusa "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto.get("erro") == mensagem


@then(parsers.parse('o credor "{credor}" fica como texto com quotePrefix'))
def credor_texto(contexto, credor):
    celula = contexto["planilha"]["dados"].cell(2, 10)
    assert (celula.value, celula.data_type, celula.quotePrefix) == (credor, "s", True)
