"""Steps BDD — apropriação pelo documento de origem (desembolso R58–R60;
CH-46b1). Ilha: ano 2110, órgão 974911, rubricas "AL46D …". Dados fictícios."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/apropriacao_documento.feature")

ANO = 2110
ORGAO = 974911


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento, LoteDocumento,
                                   LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento, PagamentoLiberacao,
                                   PosicaoDocumento, Qualificador)

    sessao = _db().session
    sessao.rollback()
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
                                      Qualificador.dsc_qualificador.like("AL46D%")).all()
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


@given(parsers.parse('hoje é {data} com o documento "{documento}" de {valor} liberado em lote'))
def documento_liberado(contexto, relogio_fixo, data, documento, valor):
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import natureza_rubrica_service as n
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia, mes, ano = (int(p) for p in data.split("/"))
    relogio_fixo(datetime(ano, mes, dia, 12, tzinfo=timezone.utc))
    sessao = _db().session
    raiz = Qualificador(num_qualificador="2.955", dsc_qualificador="AL46D despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(raiz)
    sessao.flush()
    folha = Qualificador(num_qualificador="2.955.1", dsc_qualificador="AL46D folha", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=raiz.seq_qualificador)
    sessao.add_all([folha, Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD apropriação", ind_status='A')])
    sessao.commit()
    contexto["folha"] = folha.seq_qualificador
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.955.1', 'num_ordem_avaliacao': '10'})
    posicao = date(ano, mes, 10)
    importar_posicao(posicao, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=documento, cod_fonte="500",
                                              cod_natureza="33903900", dat_emissao=posicao.replace(day=1),
                                              dat_programacao=posicao, val_documento=valor)])
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': documento}]), "BDD")
    s.aprovar(lote.seq_lote_documento)
    contexto["lote"] = lote.seq_lote_documento


def _pagar(contexto, valor, origem=None):
    from fluxocaixa.domain import PagamentoCreate
    from fluxocaixa.services import pagamento_service

    contexto["pagamento"] = pagamento_service.create_pagamento(PagamentoCreate(
        dat_pagamento=date(2110, 3, 15), cod_orgao=ORGAO, seq_qualificador=contexto["folha"],
        val_pagamento=Decimal(valor), cod_documento_origem=origem)).seq_pagamento


@given(parsers.parse('um pagamento de {valor} com documento de origem "{documento}"'))
@when(parsers.parse('chega um pagamento de {valor} com documento de origem "{documento}"'))
def pagamento(contexto, valor, documento):
    _pagar(contexto, valor, documento)


@when("o pagamento é cancelado")
def cancelar(contexto):
    from fluxocaixa.services import pagamento_service

    pagamento_service.cancelar_pagamento(contexto["pagamento"])


@then(parsers.parse('o documento "{documento}" tem {pago} pagos e {aberto} em aberto'))
def situacao(contexto, documento, pago, aberto):
    from fluxocaixa.services.liberacao_service import consumo_por_liberacao
    from fluxocaixa.services.pagamento_service import liberacoes_do_documento

    _db().session.expire_all()
    libs = liberacoes_do_documento(ORGAO, documento)
    consumos = consumo_por_liberacao(l.seq_liberacao for l in libs)
    pagos = sum((consumos.get(l.seq_liberacao, Decimal(0)) for l in libs), Decimal(0))
    total = sum((Decimal(l.val_liberacao) for l in libs), Decimal(0))
    assert (pagos, total - pagos) == (Decimal(pago), Decimal(aberto))


@given(parsers.parse("um pagamento manual de {valor} apropriado numa liberação manual"))
def manual(contexto, valor):
    from fluxocaixa.models import AutorizacaoDesembolso
    from fluxocaixa.services import fonte_recurso_service, pagamento_service

    fonte = fonte_recurso_service.obter_ou_criar_pendente("500", ANO)
    lib = AutorizacaoDesembolso(dat_liberacao=date(2110, 3, 10), dat_prevista_desembolso=date(2110, 3, 10), cod_orgao=ORGAO,
                    seq_qualificador=contexto["folha"], seq_fonte_recurso=fonte.seq_fonte_recurso,
                    val_liberacao=Decimal("100"), cod_natureza_obrigacao='D', cod_situacao='C', ind_status='A')
    _db().session.add(lib)
    _db().session.commit()
    _pagar(contexto, valor)
    pagamento_service.apropriar_pagamento(contexto["pagamento"], [(lib.seq_liberacao, Decimal(valor))])


@when("estorno a apropriação duas vezes")
def estornar(contexto):
    from fluxocaixa.models import PagamentoLiberacao
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.services.validacao import RegraNegocioError

    linha = PagamentoLiberacao.query.filter_by(seq_pagamento=contexto["pagamento"], cod_tipo_evento='A').one()
    pagamento_service.estornar_apropriacao(linha.seq_pagamento_liberacao)
    try:
        pagamento_service.estornar_apropriacao(linha.seq_pagamento_liberacao)
    except RegraNegocioError as exc:
        contexto["erro"] = exc.mensagem


@then(parsers.parse('o segundo estorno é recusado com "{mensagem}"'))
def recusado(contexto, mensagem):
    from fluxocaixa.services import pagamento_service

    assert contexto.get("erro") == mensagem
    assert pagamento_service.consumo_do_pagamento(contexto["pagamento"]) == Decimal("0.00")   # o consumo não muda


@when(parsers.parse('anulo o documento "{documento}" do lote com a justificativa "{justificativa}"'))
def anular_documento(contexto, documento, justificativa):
    from fluxocaixa.services import lote_documento_service as s

    s.anular_documento(contexto["lote"], ORGAO, documento, justificativa)
