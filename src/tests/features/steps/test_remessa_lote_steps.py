"""Steps BDD — arquivo de remessa do lote liberado (desembolso R69–R73; CH-47b).
Ilha: ano 2110, órgão 975311, rubricas "AL47S …" (2.953.x). Dados fictícios."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/remessa_lote.feature")

ANO = 2110
ORGAO = 975311
COLUNAS = [{'titulo': 'Doc', 'tipo': 'T', 'conteudo': '{documento}', 'conteudo_agrupado': '{documentos}'},
           {'titulo': 'Valor', 'tipo': 'N', 'conteudo': '{valor}'}]


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, FonteRecurso, LayoutRemessa, AutorizacaoDesembolso, LiberacaoEvento,
                                   LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao, PosicaoDocumento,
                                   Qualificador, RemessaLote, RemessaLoteLinha, RemessaLoteLinhaItem)

    sessao = _db().session
    sessao.rollback()
    libs = [l for (l,) in sessao.query(AutorizacaoDesembolso.seq_liberacao).filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
    if libs:
        LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(libs)).delete(synchronize_session=False)
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(LoteDocumento.num_ano_exercicio == ANO)]
    if lotes:
        linhas = [l for (l,) in sessao.query(RemessaLoteLinha.seq_remessa_lote_linha)
                  .filter(RemessaLoteLinha.seq_lote_documento.in_(lotes))]
        if linhas:
            RemessaLoteLinhaItem.query.filter(RemessaLoteLinhaItem.seq_remessa_lote_linha.in_(linhas)).delete(
                synchronize_session=False)
            RemessaLoteLinha.query.filter(RemessaLoteLinha.seq_remessa_lote_linha.in_(linhas)).delete(
                synchronize_session=False)
        RemessaLote.query.filter(RemessaLote.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    LayoutRemessa.query.filter(LayoutRemessa.nom_layout.like("AL47S%")).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.num_exercicio_vigencia == ANO).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao == ORGAO).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO,
                                      Qualificador.dsc_qualificador.like("AL47S%")).all()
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
    from fluxocaixa.models import LayoutRemessa
    from fluxocaixa.services import (classificacao_obrigacao_service, documento_pagar_service, qualificador_service,
                                     trava_lote_service)

    definir_usuario_corrente(1)
    _limpar()
    outros = [l.seq_layout_remessa for l in LayoutRemessa.query.filter_by(ind_status='A')]
    LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'I'})
    _db().session.commit()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    monkeypatch.setattr(trava_lote_service, 'trava_ligada', lambda: False)
    yield {}
    _limpar()
    LayoutRemessa.query.filter(LayoutRemessa.ind_status == 'A').update({'ind_status': 'I'})
    LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'A'})
    _db().session.commit()


def _layout(colunas):
    from fluxocaixa.services import remessa_service

    return remessa_service.gravar_layout({'nom_layout': "AL47S layout", 'nom_aba': "Remessa", 'ind_cabecalho': 'S',
                                          'cod_modo_padrao': 'I', 'agrupamento': "orgao, fonte",
                                          'colunas': json.dumps(colunas)})


@given(parsers.parse('hoje é {data} com um layout de remessa que agrupa por órgão e fonte'))
def preparar(contexto, relogio_fixo, data):
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import natureza_rubrica_service as n

    dia, mes, ano = (int(p) for p in data.split("/"))
    relogio_fixo(datetime(ano, mes, dia, 12, tzinfo=timezone.utc))
    contexto['relogio'] = relogio_fixo
    sessao = _db().session
    raiz = Qualificador(num_qualificador="2.953", dsc_qualificador="AL47S despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(raiz)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador="2.953.1", dsc_qualificador="AL47S folha", num_ano_exercicio=ANO,
                                 ind_status='A', cod_qualificador_pai=raiz.seq_qualificador),
                    Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD remessa", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.953.1', 'num_ordem_avaliacao': '10'})
    _layout(COLUNAS)


def _linha(documento, valor, fonte):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    return LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=documento, cod_fonte=fonte, cod_natureza="33903900",
                          dat_emissao="2110-03-01", dat_programacao="2110-03-25", val_documento=valor)


@given(parsers.parse('um lote aprovado com o documento "{d1}" de {v1} na fonte {f1} e {v2} na fonte {f2} e o '
                     'documento "{d2}" de {v3} na fonte {f3}'))
def lote_aprovado(contexto, d1, v1, f1, v2, f2, d2, v3, f3):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(date(ANO, 3, 10), [_linha(d1, v1, f1), _linha(d1, v2, f2), _linha(d2, v3, f3)])
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': d} for d in (d1, d2)]), "BDD remessa")
    s.aprovar(lote.seq_lote_documento)
    contexto['lote'] = lote.seq_lote_documento


def _linhas_ativas(contexto):
    from fluxocaixa.models import RemessaLote

    _db().session.expire_all()
    ativa = RemessaLote.query.filter_by(seq_lote_documento=contexto['lote'], ind_status='A').one()
    return ativa.linhas


@then(parsers.parse('a remessa tem as linhas de "{d1}" de {v1} e {v2} e de "{d2}" de {v3}, todas geradas'))
def conferir_linhas(contexto, d1, v1, v2, d2, v3):
    assert [(json.loads(l.json_campos)['documento'], l.val_linha, l.cod_situacao) for l in _linhas_ativas(contexto)] == [
        (d1, Decimal(v1), 'G'), (d1, Decimal(v2), 'G'), (d2, Decimal(v3), 'G')]


@given(parsers.parse('o documento "{documento}" mudou de valor na fila'))
def mudou(contexto, documento):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    contexto['relogio'](datetime(ANO, 3, 26, 12, tzinfo=timezone.utc))
    importar_posicao(date(ANO, 3, 26), [_linha(documento, "999", "500")])


def _baixar(contexto, modo):
    from fluxocaixa.services import remessa_service

    arquivo = remessa_service.baixar(contexto['lote'], modo)
    contexto['planilha'] = [[c.value for c in linha] for linha in
                            load_workbook(BytesIO(arquivo.conteudo)).active.iter_rows(min_row=2)]


@given("baixei o arquivo no modo agrupado")
@when("baixo o arquivo no modo agrupado")
def baixar_agrupado(contexto):
    _baixar(contexto, 'A')


@when("baixo o arquivo no modo individual")
def baixar_individual(contexto):
    _baixar(contexto, 'I')


@then(parsers.parse('o arquivo traz {v1} e {v2} para "{documento}"'))
def conferir_arquivo(contexto, v1, v2, documento):
    assert [Decimal(str(l[1])) for l in contexto['planilha'] if l[0] == documento] == [Decimal(v1), Decimal(v2)]


@then("as linhas ficam como arquivo baixado")
def baixadas(contexto):
    assert {l.cod_situacao for l in _linhas_ativas(contexto)} == {'X'}


@then(parsers.parse('a linha da fonte 500 tem {valor} com os documentos "{documentos}"'))
def linha_da_fonte(contexto, valor, documentos):
    # a fonte 501 só tem NE1 (40,00): é a segunda linha
    assert [(l[0], Decimal(str(l[1]))) for l in contexto['planilha']] == [(documentos, Decimal(valor)),
                                                                          ("NE1", Decimal("40"))]


@when(parsers.parse('anulo o documento "{documento}"'))
def anular(contexto, documento):
    from fluxocaixa.services import lote_documento_service as s

    s.anular_documento(contexto['lote'], ORGAO, documento, "Anulação BDD da remessa")


@when(parsers.parse('gravo um layout com o conteúdo "{conteudo}"'))
def gravar_invalido(contexto, conteudo):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        _layout([{'titulo': 'Doc', 'tipo': 'T', 'conteudo': conteudo}])
    except RegraNegocioError as exc:
        contexto['erro'] = exc.mensagem


@then(parsers.parse("vejo a recusa '{mensagem}'"))
def recusa(contexto, mensagem):
    assert contexto.get('erro') == mensagem
