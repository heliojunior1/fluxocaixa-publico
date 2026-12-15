"""Steps BDD — confirmação e expiração da remessa (desembolso R74–R77; CH-47c).
Ilha: ano 2110, órgão 975411, rubricas "AL47T …" (2.951.x). Dados fictícios."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/confirmacao_remessa.feature")

ANO = 2110
ORGAO = 975411
COLUNAS = [{'titulo': 'Doc', 'tipo': 'T', 'conteudo': '{documento}', 'conteudo_agrupado': '{documentos}'},
           {'titulo': 'Valor', 'tipo': 'N', 'conteudo': '{valor}'}]


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, FonteRecurso, LayoutRemessa, AutorizacaoDesembolso, LiberacaoEvento,
                                   LiberacaoOrigem, LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao,
                                   ParametroDesembolso, PosicaoDocumento, Qualificador, RemessaLote, RemessaLoteLinha,
                                   RemessaLoteLinhaItem)

    sessao = _db().session
    sessao.rollback()
    LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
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
    LayoutRemessa.query.filter(LayoutRemessa.nom_layout.like("AL47T%")).delete(synchronize_session=False)
    ParametroDesembolso.query.filter_by(cod_parametro='PRAZO_REMESSA_DIAS').delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.num_exercicio_vigencia == ANO).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao == ORGAO).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO,
                                      Qualificador.dsc_qualificador.like("AL47T%")).all()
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


def _linha(documento, valor):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    return LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=documento, cod_fonte="500", cod_natureza="33903900",
                          dat_emissao="2110-03-01", dat_programacao="2110-03-25", val_documento=valor)


@given(parsers.parse('hoje é {data} com um layout de remessa e o prazo de {dias:d} dias'))
def preparar(contexto, relogio_fixo, data, dias):
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import liberacao_origem_service, remessa_service
    from fluxocaixa.services import natureza_rubrica_service as n
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    dia, mes, ano = (int(p) for p in data.split("/"))
    relogio_fixo(datetime(ano, mes, dia, 12, tzinfo=timezone.utc))
    contexto['relogio'] = relogio_fixo
    sessao = _db().session
    raiz = Qualificador(num_qualificador="2.951", dsc_qualificador="AL47T despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(raiz)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador="2.951.1", dsc_qualificador="AL47T folha", num_ano_exercicio=ANO,
                                 ind_status='A', cod_qualificador_pai=raiz.seq_qualificador),
                    Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD confirmação", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.951.1', 'num_ordem_avaliacao': '10'})
    remessa_service.gravar_layout({'nom_layout': "AL47T layout", 'nom_aba': "Remessa", 'agrupamento': "orgao, fonte",
                                   'colunas': json.dumps(COLUNAS)})
    liberacao_origem_service.definir_prazo(str(dias))
    importar_posicao(date(ANO, 3, 10), [_linha("NE1", "10"), _linha("NE2", "20"), _linha("NE3", "5")])


def _lote(*documentos, aprovar=True):
    from fluxocaixa.services import lote_documento_service as s

    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': d} for d in documentos]), "BDD confirmação")
    if aprovar:
        s.aprovar(lote.seq_lote_documento)
    return lote.seq_lote_documento


@given(parsers.parse('um lote aprovado com os documentos "{d1}" de {v1} e "{d2}" de {v2} baixado no modo agrupado'))
def lote_agrupado(contexto, d1, v1, d2, v2):
    from fluxocaixa.services import remessa_service

    contexto['lote'] = _lote(d1, d2)
    remessa_service.baixar(contexto['lote'], 'A')


def _carregar(*linhas):
    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.services.liberacao_origem_service import importar_liberacoes_origem

    importar_liberacoes_origem(SimpleNamespace(seq_fonte_extracao=None), [LinhaExtraida(
        cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=Decimal(0),
        cod_documento=documento, documento={'cod_orgao': str(ORGAO), 'num_registro_liberacao': registro,
                                            'dat_registro_liberacao': "2110-03-19", 'val_registro_liberacao': valor})
        for registro, documento, valor in linhas])
    _db().session.commit()


@when(parsers.parse('a origem informa o registro "{registro}" de {valor} para "{d1}" e para "{d2}"'))
def informar(contexto, registro, valor, d1, d2):
    _carregar((registro, d1, valor), (registro, d2, valor))


@when(parsers.parse('a carga de liberações da origem roda em {data} sem registros'))
def carga_vazia(contexto, data):
    dia, mes, ano = (int(p) for p in data.split("/"))
    contexto['relogio'](datetime(ano, mes, dia, 12, tzinfo=timezone.utc))
    _carregar()


def _linha_ativa(contexto):
    from fluxocaixa.models import RemessaLote

    _db().session.expire_all()
    return RemessaLote.query.filter_by(seq_lote_documento=contexto['lote'], ind_status='A').one().linhas[0]


@then(parsers.parse('a linha agrupada fica confirmada com o registro "{registro}"'))
def confirmada(contexto, registro):
    linha = _linha_ativa(contexto)
    assert (linha.cod_situacao, linha.cod_registro_origem) == ('C', registro)


@then("a linha agrupada fica expirada")
def expirada(contexto):
    assert _linha_ativa(contexto).cod_situacao == 'E'


@then("o lote continua liberado")
def liberado(contexto):
    from fluxocaixa.models import LoteDocumento

    assert _db().session.get(LoteDocumento, contexto['lote']).cod_situacao == 'L'


@given(parsers.parse('a origem informou o registro "{registro}" de {valor} para o documento "{documento}", sem remessa'))
def por_fora(contexto, registro, valor, documento):
    _carregar((registro, documento, valor))


@when(parsers.parse('aprovo um lote com o documento "{documento}"'))
def aprovar(contexto, documento):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    seq = _lote(documento, aprovar=False)
    try:
        s.aprovar(seq)
    except RegraNegocioError as exc:
        contexto['erro'] = exc.mensagem


@then(parsers.parse('vejo a recusa "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto.get('erro') == mensagem


@then(parsers.parse('a fila mostra "{texto}" para "{d1}" e "{d2}"'))
def aviso_fila(contexto, client, texto, d1, d2):
    pagina = client.get('/programacao-financeira/fila', params={'posicao': '2110-03-10', 'orgao': ORGAO}).text
    assert 'NE1' in pagina
    assert pagina.count('data-testid="remessa-expirada"') == 2
    assert f"{texto} {contexto['lote']}" in pagina


@when(parsers.parse('desconsidero o registro "{registro}" com a justificativa "{justificativa}"'))
def desconsiderar(contexto, registro, justificativa):
    from fluxocaixa.models import LiberacaoOrigem
    from fluxocaixa.services.liberacao_origem_service import desconsiderar as acao

    o = LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO, cod_registro=registro).one()
    acao(o.seq_liberacao_origem, justificativa)


@then('o lote é aprovado')
def aprovado(contexto):
    assert 'erro' not in contexto
