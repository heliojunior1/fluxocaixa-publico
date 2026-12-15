"""Unitários — aprovação e anulação do lote de documentos (desembolso
R49–R53, controle-acesso R23; CH-45d).

Ilha: ano 2109 (relógio em 20/03/2109, plano próprio por monkeypatch),
órgão 974701, rubricas "AL45E …" (2.949.x). Dados fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
DIA = date(2109, 3, 10)
ORGAO = 974701
_HTML = {'accept': 'text/html'}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento, LoteDocumento,
                                   LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento, PagamentoLiberacao,
                                   ParametroDesembolso, PosicaoDocumento, Qualificador)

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
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service, qualificador_service
    from fluxocaixa.services import natureza_rubrica_service as n

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    # a trava pelo caixa (CH-46a) tem testes próprios; aqui o caixa vazio recusaria tudo
    from fluxocaixa.services import trava_lote_service as _trava
    monkeypatch.setattr(_trava, 'trava_ligada', lambda: False)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.949", dsc_qualificador="AL45E despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    rubricas = {}
    for numero in ("2.949.1", "2.949.2"):
        q = Qualificador(num_qualificador=numero, dsc_qualificador=f"AL45E {numero}", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=desp.seq_qualificador)
        sessao.add(q)
        sessao.flush()
        rubricas[numero] = q.seq_qualificador
    sessao.add(Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Aprovação", ind_status='A'))
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3190', 'num_rubrica': '2.949.1', 'num_ordem_avaliacao': '10'})
    n.criar({'txt_mascara_natureza': '3390', 'num_rubrica': '2.949.2', 'num_ordem_avaliacao': '10'})
    yield rubricas
    _limpar()


def _importar(itens, dia=DIA):
    """itens: (documento, fonte, natureza, valor[, tipo/classe via prioridade])."""
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    importar_posicao(dia, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=d, cod_fonte=f, cod_natureza=n,
                                          dat_emissao="2109-03-01", dat_programacao="2109-03-25",
                                          val_documento=v) for d, f, n, v in itens])


def _registrar(*documentos):
    from fluxocaixa.services import lote_documento_service as s

    return s.registrar(json.dumps([{'orgao': ORGAO, 'documento': d} for d in documentos]), "Pagamento")


def _liberacoes(lote_seq):
    from fluxocaixa.models import AutorizacaoDesembolso, LoteDocumentoItem

    _db().session.expire_all()
    return (AutorizacaoDesembolso.query.join(LoteDocumentoItem, LoteDocumentoItem.seq_lote_documento_item
                                 == AutorizacaoDesembolso.seq_lote_documento_item)
            .filter(LoteDocumentoItem.seq_lote_documento == lote_seq)
            .order_by(AutorizacaoDesembolso.dsc_liberacao, AutorizacaoDesembolso.seq_fonte_recurso).all())


def _lote(seq):
    from fluxocaixa.models import LoteDocumento

    _db().session.expire_all()
    return _db().session.get(LoteDocumento, seq)


def _conferir_vivo():
    from fluxocaixa.models import LoteDocumentoItem

    _db().session.expire_all()
    for item in LoteDocumentoItem.query.all():
        esperado = item.lote.cod_situacao in ('P', 'L') and item.ind_status == 'A' and item.cod_situacao != 'A'
        assert (item.ind_vivo == 'S') is esperado, (item.seq_lote_documento, item.cod_documento)


def _pagar(liberacao, valor="1"):
    from fluxocaixa.models import Pagamento, PagamentoLiberacao

    pagamento = Pagamento(dat_pagamento=date(2109, 3, 20), cod_orgao=ORGAO, seq_qualificador=liberacao.seq_qualificador,
                          seq_fonte_recurso=liberacao.seq_fonte_recurso, val_pagamento=Decimal(valor), ind_status='A')
    _db().session.add(pagamento)
    _db().session.flush()
    _db().session.add(PagamentoLiberacao(seq_pagamento=pagamento.seq_pagamento, seq_liberacao=liberacao.seq_liberacao,
                                         cod_tipo_evento='A', val_apropriado=Decimal(valor)))
    _db().session.commit()


# ---------------------------------------------------------------- aprovação

def test_aprovar_gera_liberacoes_por_fonte_e_rubrica(ilha):
    from fluxocaixa.models import LiberacaoEvento
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "100"), ("NE1", "500", "31901300", "20"), ("NE1", "501", "33903900", "30"),
               ("NE2", "500", "33903900", "7.5")])
    lote = _registrar("NE1", "NE2")
    s.aprovar(lote.seq_lote_documento)
    aprovado = _lote(lote.seq_lote_documento)
    assert (aprovado.cod_situacao, aprovado.cod_pessoa_aprovacao) == ('L', 1)
    assert aprovado.dat_aprovacao == datetime(2109, 3, 20, 9, 0)   # hora de parede do fuso da aplicação
    libs = _liberacoes(lote.seq_lote_documento)
    resumo = sorted((l.dsc_liberacao.split()[-1], l.fonte_recurso.cod_fonte_stn, l.seq_qualificador, l.val_liberacao,
                     l.cod_situacao, l.cod_natureza_obrigacao, l.dat_prevista_desembolso, l.dat_liberacao)
                    for l in libs)
    assert resumo == [
        (f"{ORGAO}/NE1", "500", ilha["2.949.1"], Decimal("120.00"), 'C', 'O', date(2109, 3, 25), date(2109, 3, 20)),
        (f"{ORGAO}/NE1", "501", ilha["2.949.2"], Decimal("30.00"), 'C', 'O', date(2109, 3, 25), date(2109, 3, 20)),
        (f"{ORGAO}/NE2", "500", ilha["2.949.2"], Decimal("7.50"), 'C', 'O', date(2109, 3, 25), date(2109, 3, 20))]
    for lib in libs:
        eventos = sorted((e.cod_tipo_evento, e.dsc_referencia_snapshot) for e in
                         LiberacaoEvento.query.filter_by(seq_liberacao=lib.seq_liberacao))
        assert eventos == [('CONFIRMACAO', f"LOTE-{lote.seq_lote_documento}"), ('CRIACAO', None)]
    assert {i.cod_situacao for i in aprovado.itens} == {'L'}
    assert {l.fonte_recurso.ind_pendente_revisao for l in libs} == {'S'}   # fonte nova nasce pendente de revisão
    _conferir_vivo()


def test_discricionario_gera_natureza_d(ilha, monkeypatch):
    from fluxocaixa.services import classificacao_obrigacao_service as c
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.classificacao_obrigacao_service import ResultadoClassificacao

    monkeypatch.setattr(c, 'classificar', lambda *a, **k: ResultadoClassificacao(None, 'D', 'INVESTIMENTO'))
    _importar([("NE1", "500", "31901100", "10")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    assert [l.cod_natureza_obrigacao for l in _liberacoes(lote.seq_lote_documento)] == ['D']


def test_grupo_nao_positivo_nao_gera_liberacao(ilha):
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "10"), ("NE1", "501", "33903900", "5"), ("NE1", "501", "33903901", "-5")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    assert [(l.fonte_recurso.cod_fonte_stn, l.val_liberacao) for l in _liberacoes(lote.seq_lote_documento)] == [
        ("500", Decimal("10.00"))]


@pytest.mark.parametrize("mudanca, trecho", [
    ([("NE1", "500", "31901100", "11")], "valor R$ 10,00 -> R$ 11,00, fonte 500 -> 500"),
    ([("NE1", "502", "31901100", "10")], "valor R$ 10,00 -> R$ 10,00, fonte 500 -> 502"),
])
def test_documento_que_mudou_recusa(ilha, relogio_fixo, mudanca, trecho):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import ConflitoError

    _importar([("NE1", "500", "31901100", "10")])
    lote = _registrar("NE1")
    _importar(mudanca, date(2109, 3, 20))
    with pytest.raises(ConflitoError) as exc:
        s.aprovar(lote.seq_lote_documento)
    assert exc.value.mensagem == (
        f"O documento {ORGAO}/NE1 mudou na fila de 20/03/2109 desde o registro ({trecho}). Retire o documento do "
        "lote e inclua-o de novo, ou recuse o lote e registre-o com a posição atual.")
    assert _lote(lote.seq_lote_documento).cod_situacao == 'P' and _liberacoes(lote.seq_lote_documento) == []


def test_ausentes_na_posicao_sao_listados_juntos(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import ConflitoError

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "10"), ("NE3", "500", "31901100", "10")])
    lote = _registrar("NE1", "NE2", "NE3")
    _importar([("NE2", "500", "31901100", "10")], date(2109, 3, 20))
    with pytest.raises(ConflitoError) as exc:
        s.aprovar(lote.seq_lote_documento)
    assert exc.value.mensagem == (f"Documentos já liberados ou pagos na origem (fora da fila de 20/03/2109): "
                                  f"{ORGAO}/NE1, {ORGAO}/NE3. Retire-os do lote antes de aprovar.")


def test_natureza_sem_rubrica_recusa(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "500", "44905200", "10"), ("NE1", "501", "31901100", "1"), ("NE2", "500", "45000000", "1")])
    lote = _registrar("NE1", "NE2")
    with pytest.raises(RegraNegocioError) as exc:
        s.aprovar(lote.seq_lote_documento)
    assert exc.value.mensagem == ("Naturezas sem rubrica correspondente em 2109: 4.4.90.52.00, 4.5.00.00.00. "
                                  "Cadastre a correspondência antes de aprovar.")


def test_fonte_invalida_recusa_sem_cadastrar_nada(ilha):
    from fluxocaixa.models import FonteRecurso
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "5X", "31901100", "10")])
    lote = _registrar("NE1")
    with pytest.raises(RegraNegocioError) as exc:
        s.aprovar(lote.seq_lote_documento)
    assert exc.value.mensagem == f"A fonte 5X do documento {ORGAO}/NE1 não é um código de fonte válido."
    assert FonteRecurso.query.filter_by(num_exercicio_vigencia=ANO).count() == 0


def test_so_pendente_e_segregacao(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "10")])
    lote = _registrar("NE1")
    assert s.exige_segregacao() is False
    s.definir_segregacao(True)
    assert s.exige_segregacao() is True
    with pytest.raises(RegraNegocioError, match="O aprovador deve ser diferente de quem registrou ou alterou o lote."):
        s.aprovar(lote.seq_lote_documento)
    s.recusar(lote.seq_lote_documento, "recusa não é segregada")
    outro = _registrar("NE2")
    definir_usuario_corrente(2)
    try:
        s.aprovar(outro.seq_lote_documento)
    finally:
        definir_usuario_corrente(1)
    assert (_lote(outro.seq_lote_documento).cod_pessoa_inclusao, _lote(outro.seq_lote_documento).cod_pessoa_aprovacao) == (1, 2)
    s.definir_segregacao(False)
    assert s.exige_segregacao() is False
    with pytest.raises(RegraNegocioError, match="Só um lote pendente pode ser aprovado ou recusado."):
        s.aprovar(outro.seq_lote_documento)
    with pytest.raises(RegraNegocioError, match="Só um lote pendente pode ser aprovado ou recusado."):
        s.aprovar(lote.seq_lote_documento)


def _como(pessoa, funcao, *args):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(pessoa)
    try:
        return funcao(*args)
    finally:
        definir_usuario_corrente(1)


def test_sem_parametro_a_segregacao_vale(ilha):
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.services import lote_documento_service as s

    ParametroDesembolso.query.filter_by(cod_parametro='EXIGIR_SEGREGACAO_LOTE').delete()
    _db().session.commit()
    assert s.exige_segregacao() is True
    situacao = s.situacao_segregacao()
    assert (situacao.ligada, situacao.texto) == (True, "padrão, sem decisão gravada")
    _importar([("NE1", "500", "31901100", "10")])
    lote = _registrar("NE1")
    with pytest.raises(Exception, match="registrou ou alterou o lote"):
        s.aprovar(lote.seq_lote_documento)


def test_corrida_antiga_com_duas_ativas_e_saneada(ilha):
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.services import lote_documento_service as s

    _db().session.add(ParametroDesembolso(cod_parametro='EXIGIR_SEGREGACAO_LOTE', val_parametro=1, ind_status='A'))
    _db().session.commit()
    s.definir_segregacao(False)
    ativas = ParametroDesembolso.query.filter_by(cod_parametro='EXIGIR_SEGREGACAO_LOTE', ind_status='A').all()
    assert [int(a.val_parametro) for a in ativas] == [0]


def test_gestor_recebe_403_e_nao_ve_o_botao(ilha, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.services import lote_documento_service as s
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    login, senha, _ = criar_usuario_com_perfil("GESTOR_FINANCEIRO")
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    lista = tc.get('/programacao-financeira/lotes').text
    assert 'data-testid="segregacao-situacao"' in lista and 'alternar-segregacao' not in lista
    r = tc.post('/programacao-financeira/lotes/segregacao', data={'exigir': 'N'})
    assert r.status_code == 403
    assert s.exige_segregacao() is False  # nada mudou (a ilha grava desligada)


def test_quem_incluiu_documento_nao_aprova(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "3")])
    lote = _registrar("NE1")
    seq = lote.seq_lote_documento
    _como(2, s.incluir, seq, json.dumps([{'orgao': ORGAO, 'documento': 'NE2'}]))
    s.definir_segregacao(True)
    with pytest.raises(RegraNegocioError, match="^O aprovador deve ser diferente de quem registrou ou alterou o lote.$"):
        _como(2, s.aprovar, seq)
    _como(3, s.aprovar, seq)
    assert _lote(seq).cod_pessoa_aprovacao == 3


def test_quem_retirou_documento_nao_aprova(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "3")])
    lote = _registrar("NE1", "NE2")
    seq = lote.seq_lote_documento
    _como(2, s.retirar, seq, ORGAO, "NE2")
    s.definir_segregacao(True)
    with pytest.raises(RegraNegocioError, match="^O aprovador deve ser diferente"):
        _como(2, s.aprovar, seq)


def test_acao_sobrescrita_nao_conta_mas_a_vigente_conta(ilha):
    """B retira e C reinclui o mesmo documento: vale a ação de C (design D1)."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "3")])
    lote = _registrar("NE1", "NE2")
    seq = lote.seq_lote_documento
    _como(2, s.retirar, seq, ORGAO, "NE2")
    _como(3, s.incluir, seq, json.dumps([{'orgao': ORGAO, 'documento': 'NE2'}]))
    s.definir_segregacao(True)
    with pytest.raises(RegraNegocioError, match="^O aprovador deve ser diferente"):
        _como(3, s.aprovar, seq)
    _como(2, s.aprovar, seq)


def test_trilha_do_parametro_com_hora(ilha):
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.services import lote_documento_service as s

    s.definir_segregacao(True)
    s.definir_segregacao(False)
    linhas = (ParametroDesembolso.query.filter_by(cod_parametro='EXIGIR_SEGREGACAO_LOTE')
              .order_by(ParametroDesembolso.seq_parametro_desembolso).all())
    assert [l.ind_status for l in linhas][-3:] == ['I', 'I', 'A']
    vigente = linhas[-1]
    assert vigente.dat_registro == datetime(2109, 3, 20, 9, 0)  # 12h UTC = 9h no fuso da aplicação
    situacao = s.situacao_segregacao()
    assert situacao.ligada is False
    assert situacao.texto.startswith("desligada por ") and situacao.texto.endswith(" em 20/03/2109 09:00")


def test_gestor_nao_altera_a_segregacao():
    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS

    assert "segregacao_lote.manter" in MATRIZ_PERFIS["ADMINISTRADOR"]
    assert "segregacao_lote.manter" not in MATRIZ_PERFIS["GESTOR_FINANCEIRO"]
    assert "lote_documento.aprovar" in MATRIZ_PERFIS["GESTOR_FINANCEIRO"]


def test_documentos_retirados_nao_geram_liberacao(ilha):
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "4")])
    lote = _registrar("NE1", "NE2")
    s.retirar(lote.seq_lote_documento, ORGAO, "NE2")
    s.aprovar(lote.seq_lote_documento)
    assert [l.dsc_liberacao.split()[-1] for l in _liberacoes(lote.seq_lote_documento)] == [f"{ORGAO}/NE1"]


# ---------------------------------------------------------------- anulação

def test_anular_documento_e_depois_o_ultimo_anula_o_lote(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "500", "31901100", "10"), ("NE1", "501", "31901100", "2"), ("NE2", "500", "31901100", "3")])
    lote = _registrar("NE1", "NE2")
    with pytest.raises(RegraNegocioError, match="Só um lote liberado pode ser anulado."):
        s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "x")
    s.aprovar(lote.seq_lote_documento)
    with pytest.raises(RegraNegocioError, match="A justificativa é obrigatória."):
        s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", " ")
    with pytest.raises(RegraNegocioError, match="O documento informado não pertence ao lote."):
        s.anular_documento(lote.seq_lote_documento, ORGAO, "NE9", "x")
    s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "documento errado")
    libs = {(l.dsc_liberacao.split()[-1], l.fonte_recurso.cod_fonte_stn): l.cod_situacao
            for l in _liberacoes(lote.seq_lote_documento)}
    assert libs == {(f"{ORGAO}/NE1", "500"): 'X', (f"{ORGAO}/NE1", "501"): 'X', (f"{ORGAO}/NE2", "500"): 'C'}
    assert _lote(lote.seq_lote_documento).cod_situacao == 'L'
    with pytest.raises(RegraNegocioError, match=f"O documento {ORGAO}/NE1 já está anulado."):
        s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "x")
    assert _registrar("NE1").cod_situacao == 'P'   # anulado volta a ser selecionável
    s.anular_documento(lote.seq_lote_documento, ORGAO, "NE2", "fim")
    anulado = _lote(lote.seq_lote_documento)
    assert (anulado.cod_situacao, anulado.dsc_justificativa_encerramento) == ('A', "fim")
    _conferir_vivo()


def test_anular_lote_inteiro_e_veto_por_pagamento(ilha):
    from fluxocaixa.models import LiberacaoEvento
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "3")])
    lote = _registrar("NE1", "NE2")
    with pytest.raises(RegraNegocioError, match="Só um lote liberado pode ser anulado."):
        s.anular(lote.seq_lote_documento, "x")
    s.aprovar(lote.seq_lote_documento)
    ne2 = [l for l in _liberacoes(lote.seq_lote_documento) if l.dsc_liberacao.endswith("NE2")][0]
    _pagar(ne2, "3")   # pago inteiro: sem parcela em aberto (CH-46d)
    with pytest.raises(RegraNegocioError, match="Lote com documento já pago não pode ser anulado por inteiro."):
        s.anular(lote.seq_lote_documento, "x")
    with pytest.raises(RegraNegocioError, match=f"O documento {ORGAO}/NE2 já foi pago e não pode ser anulado."):
        s.anular_documento(lote.seq_lote_documento, ORGAO, "NE2", "x")
    s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "parcial")
    assert _lote(lote.seq_lote_documento).cod_situacao == 'L'
    # sem pagamento, o lote inteiro anula
    _importar([("NE1", "500", "31901100", "10"), ("NE3", "500", "31901100", "1")], date(2109, 3, 20))
    outro = _registrar("NE1", "NE3")
    s.aprovar(outro.seq_lote_documento)
    with pytest.raises(RegraNegocioError, match="A justificativa é obrigatória."):
        s.anular(outro.seq_lote_documento, "")
    s.anular(outro.seq_lote_documento, "lote errado")
    anulado = _lote(outro.seq_lote_documento)
    assert (anulado.cod_situacao, anulado.dsc_justificativa_encerramento) == ('A', "lote errado")
    libs = _liberacoes(outro.seq_lote_documento)
    assert {l.cod_situacao for l in libs} == {'X'}
    for lib in libs:
        assert LiberacaoEvento.query.filter_by(seq_liberacao=lib.seq_liberacao, cod_tipo_evento='CANCELAMENTO',
                                               dsc_justificativa="lote errado").count() == 1
    _conferir_vivo()


def test_cancelar_liberacao_de_lote_por_fora_recusa(ilha):
    from fluxocaixa.services import liberacao_service, lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "500", "31901100", "10")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    lib = _liberacoes(lote.seq_lote_documento)[0]
    with pytest.raises(RegraNegocioError) as exc:
        liberacao_service.cancelar_liberacao(lib.seq_liberacao, "x", confirmado=True)
    assert exc.value.mensagem == f"Liberação gerada pelo lote {lote.seq_lote_documento}: anule o documento pelo lote."


# ---------------------------------------------------------------- consumo agrupado e telas de liberação

def test_consumo_por_liberacao(ilha):
    from fluxocaixa.models import PagamentoLiberacao
    from fluxocaixa.services import liberacao_service, lote_documento_service as s

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "8")])
    lote = _registrar("NE1", "NE2")
    s.aprovar(lote.seq_lote_documento)
    ne1, ne2 = _liberacoes(lote.seq_lote_documento)
    _pagar(ne1, "4")
    _pagar(ne1, "1")
    estorno = PagamentoLiberacao.query.filter_by(seq_liberacao=ne1.seq_liberacao).first()
    _db().session.add(PagamentoLiberacao(seq_pagamento=estorno.seq_pagamento, seq_liberacao=ne1.seq_liberacao,
                                         cod_tipo_evento='E', val_apropriado=Decimal("2")))
    _db().session.commit()
    consumos = liberacao_service.consumo_por_liberacao([ne1.seq_liberacao, ne2.seq_liberacao])
    assert consumos == {ne1.seq_liberacao: Decimal("3.00")}
    assert liberacao_service.consumo_da_liberacao(ne1.seq_liberacao) == Decimal("3.00")
    assert liberacao_service.consumo_por_liberacao([]) == {}
    assert liberacao_service.consumo_por_liberacao()[ne1.seq_liberacao] == Decimal("3.00")
    assert liberacao_service.saldo_liberado_pendente(cod_orgao=ORGAO) == Decimal("15.00")


def test_visao_semanal_agrupa_o_lote(ilha, client):
    from fluxocaixa.services import liberacao_service, lote_documento_service as s

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "501", "33903900", "5")])
    lote = _registrar("NE1", "NE2")
    s.aprovar(lote.seq_lote_documento)
    visao = liberacao_service.visao_semanal(date(2109, 3, 20))
    linhas = [l for grupo in visao['grupos'].values() for libs in grupo.values() for l in libs
              if getattr(l, 'seq_lote', None) == lote.seq_lote_documento]
    assert [(l.cod_orgao, l.val_liberacao, len(l.documentos)) for l in linhas] == [(ORGAO, Decimal("15.00"), 2)]
    assert visao['totais_dia'][date(2109, 3, 20)] >= Decimal("15.00")
    pagina = client.get('/liberacoes', params={'ref': '2109-03-20'})
    assert pagina.status_code == 200
    assert f'data-testid="liberacao-lote-{lote.seq_lote_documento}-{ORGAO}"' in pagina.text


# ---------------------------------------------------------------- telas e permissões

def test_telas_aprovar_anular_e_segregacao(ilha, client):
    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "3")])
    lote = _registrar("NE1", "NE2")
    seq = lote.seq_lote_documento
    detalhe = client.get(f'/programacao-financeira/lotes/{seq}').text
    assert 'data-testid="form-aprovar-lote"' in detalhe and 'form-anular-lote' not in detalhe
    r = client.post(f'/programacao-financeira/lotes/{seq}/aprovar', follow_redirects=False)
    assert r.status_code == 303
    detalhe = client.get(f'/programacao-financeira/lotes/{seq}').text
    assert f'Lote {seq} aprovado' in detalhe and 'data-testid="form-anular-lote"' in detalhe
    assert 'data-testid="aprovacao-lote"' in detalhe and detalhe.count('data-testid="anular-documento"') == 2
    r = client.post(f'/programacao-financeira/lotes/{seq}/anular-documento',
                    data={'orgao': ORGAO, 'documento': 'NE1', 'justificativa': 'J'}, follow_redirects=False)
    assert r.status_code == 303
    r = client.post(f'/programacao-financeira/lotes/{seq}/anular', data={'justificativa': ''}, headers=_HTML,
                    follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, f'/programacao-financeira/lotes/{seq}')
    r = client.post(f'/programacao-financeira/lotes/{seq}/anular', data={'justificativa': 'J'}, follow_redirects=False)
    assert r.status_code == 303
    assert 'Anulado' in client.get(f'/programacao-financeira/lotes/{seq}').text
    for url, dados in ((f'/programacao-financeira/lotes/{seq}/aprovar', {}),
                       (f'/programacao-financeira/lotes/{seq}/anular-documento',
                        {'orgao': 'x', 'documento': 'NE1', 'justificativa': 'J'}),
                       ('/programacao-financeira/lotes/abc/aprovar', {})):
        r = client.post(url, data=dados, headers=_HTML, follow_redirects=False)
        assert r.status_code == 303, url
    lista = client.get('/programacao-financeira/lotes').text
    assert 'data-testid="segregacao-situacao">desligada' in lista
    r = client.post('/programacao-financeira/lotes/segregacao', data={'exigir': 'S'}, follow_redirects=False)
    assert r.status_code == 303
    lista = client.get('/programacao-financeira/lotes').text
    assert 'data-testid="segregacao-situacao">ligada' in lista
    assert 'data-testid="segregacao-trilha"' in lista and 'ligada por ' in lista


def _remover_perfil(cod):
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


def test_permissoes(ilha, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS
    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from fluxocaixa.services import lote_documento_service as s
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    assert "lote_documento.anular" not in MATRIZ_PERFIS["OPERADOR"]
    assert "lote_documento.anular" in MATRIZ_PERFIS["GESTOR_FINANCEIRO"]
    _importar([("NE1", "500", "31901100", "10")])
    lote = _registrar("NE1")
    seq = lote.seq_lote_documento
    cod = "AL45E_OPER"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL45E", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        for codigo in ("dashboard.exibir", "lote_documento.consultar", "lote_documento.incluir", "lote_documento.alterar"):
            p = Permissao.query.filter_by(cod_permissao=codigo).one()
            _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        assert 'form-aprovar-lote' not in tc.get(f'/programacao-financeira/lotes/{seq}').text
        assert tc.post(f'/programacao-financeira/lotes/{seq}/aprovar').status_code == 403
        assert 'alternar-segregacao' not in tc.get('/programacao-financeira/lotes').text
        assert tc.post('/programacao-financeira/lotes/segregacao', data={'exigir': 'S'}).status_code == 403
        s.aprovar(seq)
        assert 'form-anular-lote' not in tc.get(f'/programacao-financeira/lotes/{seq}').text
        assert tc.post(f'/programacao-financeira/lotes/{seq}/anular', data={'justificativa': 'x'}).status_code == 403
        assert tc.post(f'/programacao-financeira/lotes/{seq}/anular-documento',
                       data={'orgao': ORGAO, 'documento': 'NE1', 'justificativa': 'x'}).status_code == 403
    finally:
        _remover_perfil(cod)


# ---------------------------------------------------------------- revisão (M1–M5, R3, R4, R6, R8)

def test_negativo_de_outra_fonte_e_abatido(ilha):
    """M1: a soma das liberações é o valor do documento."""
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "200"), ("NE1", "501", "33903900", "-50"), ("NE1", "502", "33903900", "30")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    libs = _liberacoes(lote.seq_lote_documento)
    assert sorted((l.fonte_recurso.cod_fonte_stn, l.val_liberacao) for l in libs) == [
        ("500", Decimal("150.00")), ("502", Decimal("30.00"))]
    assert sum(l.val_liberacao for l in libs) == Decimal("180.00")


@pytest.mark.parametrize("grupos, esperado", [
    ({"a": Decimal(10), "b": Decimal(-3)}, {"a": Decimal(7)}),
    ({"a": Decimal(10), "b": Decimal(5), "c": Decimal(-12)}, {"b": Decimal(3)}),
    ({"a": Decimal(5), "b": Decimal(5), "c": Decimal(-5)}, {"b": Decimal(5)}),   # empate: pela chave
    ({"a": Decimal(4), "b": Decimal(0)}, {"a": Decimal(4)}),
    ({"a": Decimal(4)}, {"a": Decimal(4)}),
])
def test_abater_negativos(grupos, esperado):
    from fluxocaixa.services.lote_documento_service import _abater_negativos

    assert _abater_negativos(grupos) == esperado


def test_mensagens_de_lista_sao_curtas(ilha):
    """M2: a mensagem vai ao cookie — lista longa é cortada."""
    from fluxocaixa.services.lote_documento_service import msg_fora_na_aprovacao, msg_sem_rubrica

    texto = msg_fora_na_aprovacao(DIA, [(ORGAO, f"NE{n:03d}") for n in range(300)])
    assert f"{ORGAO}/NE009 e mais 290." in texto and "NE010" not in texto
    assert msg_sem_rubrica(2109, [f"3.{n}" for n in range(12)]).count(",") == 9
    assert msg_sem_rubrica(2109, ["3.1", "3.2"]) == ("Naturezas sem rubrica correspondente em 2109: 3.1, 3.2. "
                                                     "Cadastre a correspondência antes de aprovar.")


def test_subtotais_sem_anulados(ilha):
    """M3: o documento anulado aparece, mas não soma no órgão nem na fonte."""
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "500", "31901100", "3")])
    lote = _registrar("NE1", "NE2")
    s.aprovar(lote.seq_lote_documento)
    s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "x")
    _db().session.expire_all()
    d = s.detalhe(lote.seq_lote_documento)
    (_orgao, _nome, subtotal, fontes), = d.grupos
    assert (d.total, subtotal, fontes[0][1], len(fontes[0][2])) == (Decimal("3"), Decimal("3"), Decimal("3"), 2)


def test_segregacao_tem_trilha(ilha):
    """M4: cada mudança inativa a linha vigente e grava uma nova."""
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.services import lote_documento_service as s

    s.definir_segregacao(True)
    s.definir_segregacao(False)
    s.definir_segregacao(True)
    linhas = ParametroDesembolso.query.filter_by(cod_parametro='EXIGIR_SEGREGACAO_LOTE').order_by(
        ParametroDesembolso.seq_parametro_desembolso).all()
    # a primeira (desligada) é a da ilha
    assert [(l.ind_status, int(l.val_parametro)) for l in linhas] == [('I', 0), ('I', 1), ('I', 0), ('A', 1)]
    assert s.exige_segregacao() is True


def test_controle_de_liberacoes_nao_fica_negativo(ilha):
    """M5: aprovar e anular no mesmo dia entra como liberação e como
    cancelamento — o pendente do dia não cai abaixo do anterior."""
    from fluxocaixa.services import conferencia_desembolso_service as c
    from fluxocaixa.services import lote_documento_service as s

    dia = date(2109, 3, 20)
    antes = c.visao_controle(dia, dia)[0]
    _importar([("NE1", "500", "31901100", "10")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    s.anular(lote.seq_lote_documento, "x")
    depois = c.visao_controle(dia, dia)[0]
    assert depois['liberacoes'] - antes['liberacoes'] == Decimal("10.00")
    assert depois['cancelamentos'] - antes['cancelamentos'] == Decimal("10.00")
    assert depois['pendente_final'] == antes['pendente_final']


def test_cancelar_rascunho_nao_mexe_no_controle(ilha):
    """M5: rascunho cancelado nunca entrou — não sai do controle."""
    from fluxocaixa.services import conferencia_desembolso_service as c
    from fluxocaixa.services import liberacao_service, fonte_recurso_service

    dia = date(2109, 3, 20)
    antes = c.visao_controle(dia, dia)[0]
    fonte = fonte_recurso_service.obter_ou_criar_pendente("500", ANO)
    lib = liberacao_service.criar_liberacao(dia, ORGAO, ilha["2.949.1"], fonte.seq_fonte_recurso, Decimal("7"),
                                            cod_natureza_obrigacao='D')
    liberacao_service.cancelar_liberacao(lib.seq_liberacao, "x")
    depois = c.visao_controle(dia, dia)[0]
    assert (depois['liberacoes'], depois['cancelamentos'], depois['pendente_final']) == (
        antes['liberacoes'], antes['cancelamentos'], antes['pendente_final'])


def test_orgao_inativo_e_fonte_fora_do_padrao(ilha):
    """R3/R4: órgão inativo e fonte sem 3 dígitos ASCII recusam na aprovação."""
    from fluxocaixa.models import Orgao
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "1.50", "31901100", "10"), ("NE2", "500", "31901100", "1")])
    lote = _registrar("NE1")
    with pytest.raises(RegraNegocioError) as exc:
        s.aprovar(lote.seq_lote_documento)
    assert exc.value.mensagem == f"A fonte 1.50 do documento {ORGAO}/NE1 não é um código de fonte válido."
    outro = _registrar("NE2")
    _db().session.get(Orgao, ORGAO).ind_status = 'I'
    _db().session.commit()
    with pytest.raises(RegraNegocioError) as exc:
        s.aprovar(outro.seq_lote_documento)
    assert exc.value.mensagem == f"O órgão {ORGAO} está inativo: retire os documentos dele do lote antes de aprovar."


def test_falha_no_meio_da_aprovacao_nao_grava_nada(ilha, monkeypatch):
    """R8: erro depois de criar liberações desfaz tudo."""
    from fluxocaixa.services import liberacao_service
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "10"), ("NE2", "501", "31901100", "4")])
    lote = _registrar("NE1", "NE2")
    original, chamadas = liberacao_service._evento, []

    def quebra(*args, **kwargs):
        chamadas.append(1)
        if len(chamadas) == 3:
            raise RuntimeError("falha simulada")
        return original(*args, **kwargs)

    monkeypatch.setattr(liberacao_service, '_evento', quebra)
    with pytest.raises(RuntimeError):
        s.aprovar(lote.seq_lote_documento)
    assert _lote(lote.seq_lote_documento).cod_situacao == 'P' and _liberacoes(lote.seq_lote_documento) == []
    monkeypatch.setattr(liberacao_service, '_evento', original)
    s.aprovar(lote.seq_lote_documento)
    assert len(_liberacoes(lote.seq_lote_documento)) == 2


def test_linha_do_lote_sem_botoes_e_manual_intacta(ilha, client):
    """R8: na visão semanal, a linha do lote não tem confirmar/cancelar."""
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "10")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    lib = _liberacoes(lote.seq_lote_documento)[0]
    pagina = client.get('/liberacoes', params={'ref': '2109-03-20'}).text
    inicio = pagina.index(f'data-testid="liberacao-lote-{lote.seq_lote_documento}-{ORGAO}"')
    linha = pagina[inicio:pagina.index('</tr>', inicio)]
    assert 'pelo lote' in linha and 'cancelar-' not in linha and 'confirmar-' not in linha
    assert f'data-testid="liberacao-{lib.seq_liberacao}"' not in pagina


# ---------------------------------------------------------------- CH-46d: parcela em aberto (R66)

def test_anular_documento_parcialmente_pago_reduz_ao_pago(ilha):
    from fluxocaixa.models import LiberacaoEvento
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "100"), ("NE1", "501", "31901100", "50")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    libs = _liberacoes(lote.seq_lote_documento)
    paga = next(l for l in libs if l.fonte_recurso.cod_fonte_stn == "500")
    _pagar(paga, "30")
    s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "parcela não será paga")
    libs = {l.fonte_recurso.cod_fonte_stn: l for l in _liberacoes(lote.seq_lote_documento)}
    assert (libs["500"].cod_situacao, libs["500"].val_liberacao) == ('C', Decimal("30.00"))
    assert libs["501"].cod_situacao == 'X'   # sem pagamento: cancelada
    reducao = LiberacaoEvento.query.filter_by(seq_liberacao=libs["500"].seq_liberacao, cod_tipo_evento='REDUCAO').one()
    assert (reducao.val_evento, reducao.dsc_justificativa) == (Decimal("70.00"), "parcela não será paga")
    assert _lote(lote.seq_lote_documento).cod_situacao == 'A'   # o único documento anulado
    assert _registrar("NE1").cod_situacao == 'P'   # volta a ser selecionável
    _conferir_vivo()


def test_controle_conta_o_valor_original_e_a_reducao_no_dia(ilha, relogio_fixo):
    from fluxocaixa.services import conferencia_desembolso_service as c
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "100")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    antes = {l['dia']: l for l in c.visao_controle(date(2109, 3, 20), date(2109, 3, 21))}
    _pagar(_liberacoes(lote.seq_lote_documento)[0], "30")
    relogio_fixo(datetime(2109, 3, 21, 12, tzinfo=timezone.utc))
    s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "x")
    depois = {l['dia']: l for l in c.visao_controle(date(2109, 3, 20), date(2109, 3, 21))}
    assert depois[date(2109, 3, 20)]['liberacoes'] == antes[date(2109, 3, 20)]['liberacoes']   # o original fica
    assert depois[date(2109, 3, 21)]['cancelamentos'] - antes[date(2109, 3, 21)]['cancelamentos'] == Decimal("70.00")
    # o lote não deixa pendente nenhum: 30 pagos + 70 reduzidos saem dos 100
    assert antes[date(2109, 3, 21)]['pendente_final'] - depois[date(2109, 3, 21)]['pendente_final'] == Decimal("100.00")


def test_parcela_reaberta_depois_da_anulacao_e_anulada_de_novo(ilha):
    """Revisão M1 (CH-46d): pagamento cancelado depois da anulação não deixa a
    parcela presa no liberado em aberto."""
    from fluxocaixa.models import LiberacaoEvento, Pagamento
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.services.liberacao_service import saldo_liberado_pendente

    _importar([("NE1", "500", "31901100", "100")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    pag = Pagamento(dat_pagamento=date(2109, 3, 15), cod_orgao=ORGAO, val_pagamento=Decimal("30"),
                    cod_documento="OPR", cod_documento_origem="NE1", cod_origem='A', ind_status='A')
    _db().session.add(pag)
    _db().session.commit()
    pagamento_service.sincronizar_pagamento(pag.seq_pagamento)
    s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "x")
    assert saldo_liberado_pendente(cod_orgao=ORGAO) == Decimal("0.00")
    pagamento_service.cancelar_pagamento(pag.seq_pagamento, date(2109, 3, 19))
    lib = _liberacoes(lote.seq_lote_documento)[0]
    assert lib.cod_situacao == 'X' and saldo_liberado_pendente(cod_orgao=ORGAO) == Decimal("0.00")
    assert LiberacaoEvento.query.filter_by(seq_liberacao=lib.seq_liberacao, cod_tipo_evento='CANCELAMENTO',
                                           dsc_justificativa="Parcela reaberta depois da anulação do documento").count() == 1


def test_reducao_parcial_reaberta_reduz_de_novo(ilha):
    """M1: consumo cai de 30 para 10 depois da anulação — reduz a 10."""
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "31901100", "100")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    pag = Pagamento(dat_pagamento=date(2109, 3, 15), cod_orgao=ORGAO, val_pagamento=Decimal("30"),
                    cod_documento="OPR", cod_documento_origem="NE1", cod_origem='M', ind_status='A')
    _db().session.add(pag)
    _db().session.commit()
    pagamento_service.sincronizar_pagamento(pag.seq_pagamento)
    s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "x")
    pagamento_service.alterar_pagamento(pag.seq_pagamento, val_pagamento=Decimal("10"))
    lib = _liberacoes(lote.seq_lote_documento)[0]
    assert (lib.cod_situacao, lib.val_liberacao) == ('C', Decimal("10.00"))


def test_liberacao_paga_inteira_fica_intocada(ilha):
    """R4: com várias liberações, a paga inteira não ganha evento de redução."""
    from fluxocaixa.models import LiberacaoEvento
    from fluxocaixa.services import lote_documento_service as s

    _importar([("NE1", "500", "31901100", "40"), ("NE1", "501", "31901100", "60")])
    lote = _registrar("NE1")
    s.aprovar(lote.seq_lote_documento)
    libs = {l.fonte_recurso.cod_fonte_stn: l for l in _liberacoes(lote.seq_lote_documento)}
    _pagar(libs["500"], "40")
    s.anular_documento(lote.seq_lote_documento, ORGAO, "NE1", "x")
    libs = {l.fonte_recurso.cod_fonte_stn: l for l in _liberacoes(lote.seq_lote_documento)}
    assert (libs["500"].cod_situacao, libs["500"].val_liberacao) == ('C', Decimal("40.00"))
    assert LiberacaoEvento.query.filter_by(seq_liberacao=libs["500"].seq_liberacao,
                                           cod_tipo_evento='REDUCAO').count() == 0
    assert libs["501"].cod_situacao == 'X'
