"""Steps BDD — carga dos pagamentos da origem (extracao R42, desembolso R61;
CH-46b2). Banco SQL externo em SQLite. Ilha: ano 2110, órgão 975011, rubricas
"AL46F …", fontes "PGB-…". Dados fictícios."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../extracao-configuravel/carga_pagamentos.feature")

ANO = 2110
ORGAO = 975011
QUERY = "SELECT orgao, numero, data, valor, origem FROM pagamentos_ext"
CAMPOS = [{"caminho": "orgao", "destino": "cod_orgao"}, {"caminho": "numero", "destino": "cod_documento"},
          {"caminho": "data", "destino": "dat_pagamento"}, {"caminho": "valor", "destino": "val_pagamento"},
          {"caminho": "origem", "destino": "cod_documento_origem"}]


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (AnulacaoDocumento, DocumentoPagar, FonteExtracao, FonteRecurso, AutorizacaoDesembolso,
                                   LiberacaoEvento, LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento,
                                   PagamentoLiberacao, PosicaoDocumento, Qualificador)
    from fluxocaixa.models.extracao import ExecucaoExtracao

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
    for f in FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("PGB-%")):
        AnulacaoDocumento.query.filter_by(seq_fonte_extracao=f.seq_fonte_extracao).delete()
        ExecucaoExtracao.query.filter_by(seq_fonte_extracao=f.seq_fonte_extracao).delete()
        f.ind_status = "I"
        f.nom_fonte = f"{f.nom_fonte}#{f.seq_fonte_extracao}"
    Orgao.query.filter(Orgao.cod_orgao == ORGAO).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO,
                                      Qualificador.dsc_qualificador.like("AL46F%")).all()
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
def contexto(app, _admin_pronto, monkeypatch, tmp_path):
    import sqlalchemy as sa

    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import (classificacao_obrigacao_service, documento_pagar_service, qualificador_service,
                                     trava_lote_service)

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    monkeypatch.setattr(trava_lote_service, 'trava_ligada', lambda: False)
    url = f"sqlite:///{tmp_path / 'pagamentos_bdd.db'}"
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE pagamentos_ext (orgao TEXT, numero TEXT, data TEXT, valor TEXT, origem TEXT)"))
    eng.dispose()
    yield {'url': url}
    _limpar()


@given(parsers.parse('hoje é {data} com o documento "{documento}" de {valor} liberado para a carga de pagamentos'))
def documento(contexto, relogio_fixo, data, documento, valor):
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import natureza_rubrica_service as n
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia, mes, ano = (int(p) for p in data.split("/"))
    relogio_fixo(datetime(ano, mes, dia, 12, tzinfo=timezone.utc))
    sessao = _db().session
    raiz = Qualificador(num_qualificador="2.957", dsc_qualificador="AL46F despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(raiz)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador="2.957.1", dsc_qualificador="AL46F folha", num_ano_exercicio=ANO,
                                 ind_status='A', cod_qualificador_pai=raiz.seq_qualificador),
                    Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD carga", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.957.1', 'num_ordem_avaliacao': '10'})
    posicao = date(ano, mes, 10)
    importar_posicao(posicao, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=documento, cod_fonte="500",
                                              cod_natureza="33903900", dat_emissao=posicao.replace(day=1),
                                              dat_programacao=posicao, val_documento=valor)])
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': documento}]), "BDD")
    s.aprovar(lote.seq_lote_documento)


@given(parsers.parse('a origem devolve o pagamento "{numero}" em duas linhas de {a} e {b} com documento de origem '
                     '"{origem}"'))
def origem(contexto, numero, a, b, origem):
    import sqlalchemy as sa

    eng = sa.create_engine(contexto['url'])
    with eng.begin() as conn:
        for valor in (a, b):
            conn.execute(sa.text("INSERT INTO pagamentos_ext VALUES (:o, :n, '2110-03-15', :v, :g)"),
                         {'o': str(ORGAO), 'n': numero, 'v': valor, 'g': origem})
    eng.dispose()


@given("a carga de pagamentos roda")
@when("a carga de pagamentos roda")
def carga(contexto):
    from fluxocaixa.services.extracao_service import criar_fonte, executar_fonte
    from tests.features.conftest_extracao import garantir_sistema_origem

    if "fonte" not in contexto:
        garantir_sistema_origem("SIS_PAGB")
        contexto["fonte"] = criar_fonte(nom_fonte="PGB-Pagamentos", cod_tipo_conector="BANCO_SQL",
                                        sigla_sistema="SIS_PAGB",
                                        json_config={"url_conexao": contexto['url'], "query": QUERY, "cod_banco": "001"},
                                        json_layout={"campos": CAMPOS}, cod_destino="PAGAMENTO")
    execucao = executar_fonte(contexto["fonte"].seq_fonte_extracao, disparo="MANUAL")
    assert execucao.cod_status == 'SUCESSO', execucao.txt_detalhe_erros


@when(parsers.parse('chega a anulação do pagamento "{numero}"'))
def anulacao(contexto, numero):
    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.services.anulacao_service import registrar_anulacoes

    registrar_anulacoes(contexto["fonte"], [LinhaExtraida(
        cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=Decimal(0),
        cod_documento=numero, cod_documento_anulacao="AN1", dat_cancelamento=date(2110, 3, 19),
        num_ano_exercicio=2110)])
    _db().session.commit()


def _pago(documento):
    from fluxocaixa.services.liberacao_service import consumo_por_liberacao
    from fluxocaixa.services.pagamento_service import liberacoes_do_documento

    _db().session.expire_all()
    libs = liberacoes_do_documento(ORGAO, documento)
    consumos = consumo_por_liberacao(l.seq_liberacao for l in libs)
    return sum((consumos.get(l.seq_liberacao, Decimal(0)) for l in libs), Decimal("0.00"))


@then(parsers.parse('há um pagamento "{numero}" de {valor} e o documento "{documento}" tem {pago} pagos'))
def pagamento(contexto, numero, valor, documento, pago):
    from fluxocaixa.models import Pagamento

    pag = Pagamento.query.filter_by(cod_orgao=ORGAO, cod_documento=numero, ind_status='A').one()
    assert (pag.val_pagamento, _pago(documento)) == (Decimal(valor), Decimal(pago))


@then(parsers.parse('o pagamento "{numero}" fica cancelado e o documento "{documento}" tem {pago} pagos'))
def cancelado(contexto, numero, documento, pago):
    from fluxocaixa.models import Pagamento

    pag = Pagamento.query.filter_by(cod_orgao=ORGAO, cod_documento=numero, ind_status='A').one()
    assert pag.dat_cancelamento == date(2110, 3, 19) and _pago(documento) == Decimal(pago)
