"""Steps BDD — correspondência natureza → rubrica (desembolso R47–R48; CH-45c).
Ilha: ano 2110, órgão 974611, rubricas "AL45D …". Dados fictícios."""
import json
from datetime import date, datetime, timezone

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/natureza_rubrica.feature")

ANO = 2110
ORGAO = 974611


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    dia, mes, ano = (int(p) for p in texto.split("/"))
    return date(ano, mes, dia)


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao,
                                   PosicaoDocumento, Qualificador)

    sessao = _db().session
    sessao.rollback()
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(LoteDocumento.num_ano_exercicio == ANO)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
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
    # SQLite reaproveita o rowid depois do DELETE em massa: o objeto antigo não
    # pode ficar no identity map com o mesmo id da linha nova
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


@given(parsers.parse("hoje é {data} com o plano de rubricas da correspondência"))
def hoje(contexto, relogio_fixo, data):
    from fluxocaixa.models import Qualificador

    d = _data(data)
    relogio_fixo(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))
    sessao = _db().session
    raiz = Qualificador(num_qualificador="2.948", dsc_qualificador="AL45D despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(raiz)
    sessao.flush()
    for numero in ("2.948.1", "2.948.2"):
        sessao.add(Qualificador(num_qualificador=numero, dsc_qualificador=f"AL45D {numero}", num_ano_exercicio=ANO,
                                ind_status='A', cod_qualificador_pai=raiz.seq_qualificador))
    sessao.commit()


@given(parsers.parse("o órgão {codigo:d} para a correspondência"))
def orgao(contexto, codigo):
    from fluxocaixa.models import Orgao

    _db().session.add(Orgao(cod_orgao=codigo, nom_orgao=f"Órgão {codigo}", ind_status='A'))
    _db().session.commit()


def _cadastrar(mascara, rubrica, ordem):
    from fluxocaixa.services import natureza_rubrica_service as s

    return s.criar({'txt_mascara_natureza': mascara, 'num_rubrica': rubrica, 'num_ordem_avaliacao': str(ordem)})


@given(parsers.parse('a correspondência "{mascara}" para a rubrica "{rubrica}" com ordem {ordem:d}'))
def correspondencia(contexto, mascara, rubrica, ordem):
    _cadastrar(mascara, rubrica, ordem)


@when(parsers.parse('cadastro a correspondência "{mascara}" para a rubrica "{rubrica}"'))
def cadastrar(contexto, mascara, rubrica):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        _cadastrar(mascara, rubrica, 10)
    except RegraNegocioError as exc:
        contexto["erro"] = exc.mensagem


@then(parsers.parse('o cadastro é recusado com "{mensagem}"'))
def recusado(contexto, mensagem):
    assert contexto.get("erro") == mensagem


@when(parsers.parse('resolvo a natureza "{natureza}"'))
def resolver(contexto, natureza):
    from fluxocaixa.services import natureza_rubrica_service as s

    contexto["resolucao"] = s.resolver(natureza, ANO)


@then(parsers.parse('a rubrica resolvida é "{rubrica}"'))
def resolvida(contexto, rubrica):
    assert contexto["resolucao"].rubrica.num_qualificador == rubrica


@given(parsers.parse("a posição de {data} traz os documentos com natureza:"))
def posicao(contexto, data, datatable):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia = _data(data)
    cabecalho, *linhas = datatable
    itens = [dict(zip(cabecalho, linha)) for linha in linhas]
    importar_posicao(dia, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=i["documento"], cod_fonte="500",
                                          cod_natureza=i["natureza"], dat_emissao=dia.replace(day=1),
                                          dat_programacao=dia, val_documento="10") for i in itens])


@when(parsers.parse('registro um lote com os documentos "{documentos}"'))
def registrar(contexto, documentos):
    from fluxocaixa.services import lote_documento_service as lotes

    selecao = json.dumps([{'orgao': ORGAO, 'documento': d.strip()} for d in documentos.split(",")])
    contexto["lote"] = lotes.registrar(selecao, "Lote da correspondência")


@then(parsers.parse('o detalhe do lote marca sem rubrica só o documento "{documento}"'))
def sem_rubrica(contexto, documento):
    from fluxocaixa.services import natureza_rubrica_service as s

    assert list(s.pendencias_do_lote(contexto["lote"])) == [(ORGAO, documento)]
