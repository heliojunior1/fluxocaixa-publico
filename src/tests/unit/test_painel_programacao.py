"""Unitários — painel da programação financeira (desembolso R78–R82; CH-48a).

Ilha: ano 2109 (relógio em 20/03/2109; plano próprio por monkeypatch),
órgão 975501, rubricas "AL48A …" (2.949.x). Caixa da trava por monkeypatch.
Trava pelo caixa desligada. Dados fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
DIA = date(2109, 3, 10)
ORGAO = 975501


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DevolucaoPagamento, DocumentoPagar, FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento,
                                   LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento,
                                   PagamentoLiberacao, ParametroDesembolso, PosicaoDocumento,
                                   ProgramacaoDesembolso, Qualificador)

    from fluxocaixa.models import ExecucaoEvento, ExecucaoOrcamentaria

    sessao = _db().session
    sessao.rollback()
    execs = [e for (e,) in sessao.query(ExecucaoOrcamentaria.seq_execucao).filter_by(cod_orgao=ORGAO)]
    if execs:
        ExecucaoEvento.query.filter(ExecucaoEvento.seq_execucao.in_(execs)).delete(synchronize_session=False)
        ExecucaoOrcamentaria.query.filter(ExecucaoOrcamentaria.seq_documento_pai.in_(execs)).delete(
            synchronize_session=False)
        ExecucaoOrcamentaria.query.filter(ExecucaoOrcamentaria.seq_execucao.in_(execs)).delete(
            synchronize_session=False)
    DevolucaoPagamento.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
    pags = [p for (p,) in sessao.query(Pagamento.seq_pagamento).filter(Pagamento.cod_orgao == ORGAO)]
    if pags:
        PagamentoLiberacao.query.filter(PagamentoLiberacao.seq_pagamento.in_(pags)).delete(synchronize_session=False)
    libs = [l for (l,) in sessao.query(AutorizacaoDesembolso.seq_liberacao).filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
    if libs:
        PagamentoLiberacao.query.filter(PagamentoLiberacao.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(libs)).delete(synchronize_session=False)
    Pagamento.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(LoteDocumento.num_ano_exercicio == ANO)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    ProgramacaoDesembolso.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
    ParametroDesembolso.query.filter(ParametroDesembolso.cod_parametro.in_(
        ('DIA_PAGAMENTO', 'TOLERANCIA_CONCILIACAO_FILA'))).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.num_exercicio_vigencia == ANO).delete(synchronize_session=False)
    Orgao.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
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
    from fluxocaixa.services import (classificacao_obrigacao_service, documento_pagar_service, qualificador_service,
                                     trava_lote_service)
    from fluxocaixa.services import natureza_rubrica_service as n

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    monkeypatch.setattr(trava_lote_service, 'trava_ligada', lambda: False)
    monkeypatch.setattr(trava_lote_service, '_caixa', lambda dia: (Decimal("500.00"), "TESTE", []))
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.949", dsc_qualificador="AL48A despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    folha = Qualificador(num_qualificador="2.949.1", dsc_qualificador="AL48A folha", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=desp.seq_qualificador)
    sessao.add_all([folha, Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Painel", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.949.1', 'num_ordem_avaliacao': '10'})
    yield {'folha': folha.seq_qualificador, 'relogio': relogio_fixo}
    _limpar()


def _linha(documento="NE1", valor="100", programacao="2109-03-25", natureza="33903900", cod_fonte="500", **extra):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    return LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=documento, cod_fonte=cod_fonte, cod_natureza=natureza,
                          dat_emissao="2109-02-01", dat_programacao=programacao, val_documento=valor, **extra)


def _posicao(*linhas, dia=DIA):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(dia, list(linhas))


def _painel(mes="2109-03"):
    from fluxocaixa.services.painel_programacao_service import painel

    return painel(mes)


# ------------------------------------------------------------------ funções puras


def test_cobertura():
    from fluxocaixa.services.painel_programacao_service import cobertura

    assert cobertura(Decimal("500"), Decimal("2000")) == Decimal("25.0")
    assert cobertura(Decimal("1"), Decimal("3")) == Decimal("33.3")
    assert cobertura(Decimal("1"), Decimal("8")) == Decimal("12.5")
    assert cobertura(Decimal("1"), Decimal("16")) == Decimal("6.3")   # meio para cima
    assert cobertura(Decimal("-5"), Decimal("10")) == Decimal("0.0")
    assert cobertura(Decimal("5"), Decimal("0")) is None
    assert cobertura(Decimal("5"), Decimal("-1")) is None
    assert cobertura(Decimal("5"), None) is None
    assert str(cobertura(Decimal("-0.01"), Decimal("100"))) == "0.0"


def test_cobertura_texto():
    from fluxocaixa.services.painel_programacao_service import cobertura_texto

    assert cobertura_texto(None) == "—"
    assert cobertura_texto(Decimal("25.0")) == "25,0%"
    assert cobertura_texto(Decimal("1234.5")) == "1.234,5%"


@pytest.mark.parametrize("caixa, previsto, pago, atrasadas, esperado", [
    ("1000", "800", "300", "100", (Decimal("500"), Decimal("400"))),
    ("1000", "300", "800", "100", (Decimal("0.00"), Decimal("900.00"))),
    ("100", "300", "300", "500", (Decimal("0.00"), Decimal("-400.00"))),
])
def test_calcular_projecao(caixa, previsto, pago, atrasadas, esperado):
    from fluxocaixa.services.painel_programacao_service import calcular_projecao

    assert calcular_projecao(Decimal(caixa), Decimal(previsto), Decimal(pago), Decimal(atrasadas)) == esperado


def test_faixa_de():
    from fluxocaixa.services.painel_programacao_service import faixa_de

    posicao = date(2109, 3, 10)
    assert faixa_de(date(2109, 3, 9), posicao, 2109, 3, [14]) == 'ATRASADAS'
    assert faixa_de(date(2109, 3, 10), posicao, 2109, 3, [10]) == 'DIA_10'
    assert faixa_de(date(2109, 3, 14), posicao, 2109, 3, [14, 21]) == 'DIA_14'
    assert faixa_de(date(2109, 3, 21), posicao, 2109, 3, [14, 21]) == 'DIA_21'
    assert faixa_de(date(2109, 3, 15), posicao, 2109, 3, [14, 21]) == 'OUTRAS'
    assert faixa_de(date(2109, 4, 14), posicao, 2109, 3, [14]) == 'OUTRAS'
    assert faixa_de(date(2110, 3, 14), posicao, 2109, 3, [14]) == 'OUTRAS'
    # fevereiro sem 29: o dia 30 vale o último dia do mês
    assert faixa_de(date(2109, 2, 28), date(2109, 2, 1), 2109, 2, [30]) == 'DIA_30'
    assert faixa_de(date(2109, 2, 27), date(2109, 2, 1), 2109, 2, [30]) == 'OUTRAS'
    assert faixa_de(date(2109, 3, 31), posicao, 2109, 3, [31]) == 'DIA_31'


def test_grupo_de():
    from fluxocaixa.services.painel_programacao_service import grupo_de

    assert grupo_de('O', 'S') == 'O' and grupo_de('O', 'N') == 'O'
    assert grupo_de('D', 'S') == 'RP' and grupo_de('D', 'N') == 'D'


@pytest.mark.parametrize("texto, esperado", [
    ("", []), (None, []), ("  ", []), ("14", [14]), ("28, 14,21", [14, 21, 28]), ("1,31", [1, 31]),
    ("1,2,3,4,5,6", [1, 2, 3, 4, 5, 6]),
])
def test_ler_dias(texto, esperado):
    from fluxocaixa.services.painel_programacao_service import ler_dias

    assert ler_dias(texto) == esperado


@pytest.mark.parametrize("texto", ["0", "32", "14,14", "a", "1.5", "1,2,3,4,5,6,7", "14,", "-1", "100", "１"])
def test_ler_dias_recusa(texto):
    from fluxocaixa.services.painel_programacao_service import ler_dias
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        ler_dias(texto)
    assert exc.value.mensagem == ("Informe os dias de pagamento como números de 1 a 31, separados por vírgula, sem "
                                  "repetir (no máximo 6). Vazio = sem dias de pagamento.")


# ------------------------------------------------------------------ painel


def test_sem_posicao_mostra_traco(ilha):
    p = _painel("2109-01")
    assert p.posicao is None and p.total is None and p.pendente is None and p.cobertura is None
    assert p.encerrado and p.aviso_encerrado == ("lotes pendentes e documentos em lote: posição de hoje, não do "
                                                 "mês consultado")
    assert p.projecao is None
    assert p.aviso_projecao == "Sem posição da fila de documentos: a projeção não foi calculada."


def test_cartoes_faixas_grupos_e_projecao(ilha):
    from fluxocaixa.models import DevolucaoPagamento, LoteDocumentoItem, Pagamento, ProgramacaoDesembolso
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.painel_programacao_service import definir_dias

    definir_dias("14, 25")
    _posicao(_linha("NE1", "100", "2109-03-25"),
             _linha("NE2", "300", "2109-03-05", natureza="33903000"),
             _linha("NE2", "50", "2109-03-14", natureza="33903600"),
             _linha("NE3", "1550", "2109-04-02", ind_restos_a_pagar='S'),
             _linha("NE4", "999", "2109-03-25", cod_banco="999", num_agencia="1", num_conta="2"))
    # NE3 é discricionário de restos a pagar; NE1 vai a lote (fica fora do pendente)
    from fluxocaixa.models import DocumentoPagar

    DocumentoPagar.query.filter_by(cod_documento="NE3").update({'cod_tipo_obrigacao': 'D',
                                                                'dsc_classe_obrigacao': 'RP'})
    DocumentoPagar.query.filter_by(cod_documento="NE4").update({'ind_outra_conta': 'S'})
    _db().session.commit()
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': 'NE1'}]), "Painel")
    assert LoteDocumentoItem.query.filter_by(seq_lote_documento=lote.seq_lote_documento).one().ind_vivo == 'S'
    _db().session.add_all([
        ProgramacaoDesembolso(num_ano=ANO, num_mes=3, cod_orgao=ORGAO, val_cota=Decimal("800"),
                              dsc_referencia_ato="Ato de teste", ind_status='A'),
        Pagamento(dat_pagamento=date(2109, 3, 5), cod_orgao=ORGAO, val_pagamento=Decimal("250"), cod_documento="OP1",
                  cod_origem='M', ind_status='A'),
        Pagamento(dat_pagamento=date(2109, 3, 6), cod_orgao=ORGAO, val_pagamento=Decimal("90"), cod_documento="OP2",
                  cod_origem='M', ind_status='A', dat_cancelamento=date(2109, 3, 7)),
        Pagamento(dat_pagamento=date(2109, 3, 20), cod_orgao=ORGAO, val_pagamento=Decimal("70"), cod_documento="OP3",
                  cod_origem='M', ind_status='A'),
        Pagamento(dat_pagamento=date(2109, 2, 28), cod_orgao=ORGAO, val_pagamento=Decimal("40"), cod_documento="OP4",
                  cod_origem='M', ind_status='A'),
        Pagamento(dat_pagamento=date(2109, 3, 8), cod_orgao=ORGAO, val_pagamento=Decimal("33"), cod_documento="OP5",
                  cod_origem='M', ind_status='I'),
        DevolucaoPagamento(cod_orgao=ORGAO, cod_documento="DV1", cod_documento_pagamento="OP1",
                           dat_devolucao=date(2109, 3, 9), val_devolucao=Decimal("20"), ind_status='A',
                           dat_inclusao=date(2109, 3, 9)),
        DevolucaoPagamento(cod_orgao=ORGAO, cod_documento="DV2", cod_documento_pagamento="OP1",
                           dat_devolucao=date(2109, 3, 19), val_devolucao=Decimal("1"), ind_status='I',
                           dat_inclusao=date(2109, 3, 19))])
    _db().session.commit()
    p = _painel()
    assert (p.corte, p.posicao, p.encerrado) == (date(2109, 3, 19), DIA, False)
    assert (p.total, p.quantidade) == (Decimal("2000.00"), 3)
    assert (p.pendente, p.quantidade_pendente) == (Decimal("1900.00"), 2)
    assert p.cobertura == Decimal("25.0") and p.componentes.caixa == Decimal("500.00")
    assert [(f.chave, f.quantidade, f.valor) for f in p.faixas] == [
        ('ATRASADAS', 1, Decimal("300.00")), ('DIA_14', 1, Decimal("50.00")), ('DIA_25', 1, Decimal("100.00")),
        ('OUTRAS', 1, Decimal("1550.00"))]
    assert [(f.rotulo, f.quantidade, f.valor) for f in p.proximos] == [
        ("25/03/2109", 1, Decimal("100.00")), ("02/04/2109", 1, Decimal("1550.00"))]
    assert [(g.chave, g.quantidade, g.valor, [c.chave for c in g.classes]) for g in p.grupos] == [
        ('O', 2, Decimal("450.00"), ['NAO_CLASSIFICADA']), ('RP', 1, Decimal("1550.00"), ['RP']),
        ('D', 0, Decimal("0"), [])]
    # pago = 250 − 20 (OP2 cancelada, OP3 depois do corte, OP4 de fevereiro, OP5 inativo)
    assert (p.projecao.previsto, p.projecao.pago, p.projecao.atrasadas) == (Decimal("800.00"), Decimal("230.00"),
                                                                             Decimal("300.00"))
    assert (p.projecao.restante, p.projecao.valor) == (Decimal("570.00"), Decimal("-370.00"))
    assert p.liberado_mes == Decimal("0.00") and p.aviso_projecao is None


def test_cancelamento_depois_do_corte_conta_como_pago(ilha):
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services.painel_programacao_service import pago_no_mes

    _db().session.add(Pagamento(dat_pagamento=date(2109, 3, 5), cod_orgao=ORGAO, val_pagamento=Decimal("10"),
                                cod_documento="OPX", cod_origem='M', ind_status='A', dat_cancelamento=date(2109, 3, 25)))
    _db().session.commit()
    assert pago_no_mes(date(2109, 3, 1), date(2109, 3, 19)) == Decimal("10.00")
    assert pago_no_mes(date(2109, 3, 1), date(2109, 3, 25)) == Decimal("0.00")
    assert pago_no_mes(date(2109, 3, 1), date(2109, 2, 28)) == Decimal("0.00")


def test_ordem_das_classes_pela_prioridade(ilha):
    from fluxocaixa.models import DocumentoPagar, RegraClasseObrigacao

    _posicao(_linha("NE1", "10"), _linha("NE2", "20"), _linha("NE3", "30"))
    for doc, classe in (("NE1", "ZZ_PRIMEIRA"), ("NE2", "AA_SEGUNDA"), ("NE3", "SEM_REGRA")):
        DocumentoPagar.query.filter_by(cod_documento=doc).update({'dsc_classe_obrigacao': classe})
    regras = [RegraClasseObrigacao(dsc_regra="AL48A r1", cod_tipo_obrigacao='O', dsc_classe_obrigacao="ZZ_PRIMEIRA",
                                   num_prioridade=1, num_ordem_avaliacao=9001, dat_inicio_vigencia=date(2100, 1, 1),
                                   ind_status='A'),
              RegraClasseObrigacao(dsc_regra="AL48A r2", cod_tipo_obrigacao='O', dsc_classe_obrigacao="AA_SEGUNDA",
                                   num_prioridade=2, num_ordem_avaliacao=9002, dat_inicio_vigencia=date(2100, 1, 1),
                                   ind_status='A'),
              RegraClasseObrigacao(dsc_regra="AL48A r3", cod_tipo_obrigacao='O', dsc_classe_obrigacao="AA_SEGUNDA",
                                   num_prioridade=7, num_ordem_avaliacao=9003, dat_inicio_vigencia=date(2100, 1, 1),
                                   ind_status='A')]
    _db().session.add_all(regras)
    _db().session.commit()
    try:
        p = _painel()
        assert [c.chave for c in p.grupos[0].classes] == ["ZZ_PRIMEIRA", "AA_SEGUNDA", "SEM_REGRA"]
    finally:
        for r in regras:
            _db().session.delete(r)
        _db().session.commit()


def test_dias_pagamento_trilha(ilha):
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.services.painel_programacao_service import definir_dias, dias_pagamento

    assert dias_pagamento() == []
    assert definir_dias("21, 14") == [14, 21] and dias_pagamento() == [14, 21]
    assert definir_dias("") == [] and dias_pagamento() == []
    linhas = ParametroDesembolso.query.filter_by(cod_parametro='DIA_PAGAMENTO').all()
    assert sorted(l.ind_status for l in linhas) == ['I', 'I']


def test_devolucoes_fora_do_corte_e_orgaos_com_mesmo_numero(ilha):
    """R82 (revisão M3): devolução depois do corte não abate; mesmo número em
    outro órgão não cruza; devolução de pagamento de outro mês não abate."""
    from fluxocaixa.models import DevolucaoPagamento, Orgao, Pagamento
    from fluxocaixa.services.painel_programacao_service import pago_no_mes

    _db().session.add(Orgao(cod_orgao=975502, nom_orgao="Órgão Painel Dois", ind_status='A'))
    _db().session.add_all([
        Pagamento(dat_pagamento=date(2109, 3, 5), cod_orgao=ORGAO, val_pagamento=Decimal("100"), cod_documento="OP1",
                  cod_origem='M', ind_status='A'),
        Pagamento(dat_pagamento=date(2109, 2, 5), cod_orgao=ORGAO, val_pagamento=Decimal("50"), cod_documento="OP2",
                  cod_origem='M', ind_status='A'),
        DevolucaoPagamento(cod_orgao=ORGAO, cod_documento="DV1", cod_documento_pagamento="OP1",
                           dat_devolucao=date(2109, 3, 25), val_devolucao=Decimal("10"), ind_status='A',
                           dat_inclusao=date(2109, 3, 25)),
        DevolucaoPagamento(cod_orgao=975502, cod_documento="DV2", cod_documento_pagamento="OP1",
                           dat_devolucao=date(2109, 3, 6), val_devolucao=Decimal("7"), ind_status='A',
                           dat_inclusao=date(2109, 3, 6)),
        DevolucaoPagamento(cod_orgao=ORGAO, cod_documento="DV3", cod_documento_pagamento="OP2",
                           dat_devolucao=date(2109, 3, 6), val_devolucao=Decimal("5"), ind_status='A',
                           dat_inclusao=date(2109, 3, 6))])
    _db().session.commit()
    try:
        assert pago_no_mes(date(2109, 3, 1), date(2109, 3, 19)) == Decimal("100.00")
        assert pago_no_mes(date(2109, 3, 1), date(2109, 3, 31)) == Decimal("90.00")
    finally:
        DevolucaoPagamento.query.filter_by(cod_orgao=975502).delete()
        Orgao.query.filter_by(cod_orgao=975502).delete()
        _db().session.commit()


def test_mes_encerrado_com_dados_e_proximos_dias(ilha):
    """R78/R80 (revisão M3): mês encerrado corta no último dia; "próximos
    dias" começa hoje (o programado para a véspera fica fora)."""
    from fluxocaixa.models import Pagamento, ProgramacaoDesembolso

    _posicao(_linha("NE1", "10", "2109-02-27"), dia=date(2109, 2, 20))
    _posicao(_linha("NE1", "10", "2109-03-19"), _linha("NE2", "20", "2109-03-20"), dia=DIA)
    _db().session.add_all([
        ProgramacaoDesembolso(num_ano=ANO, num_mes=2, cod_orgao=ORGAO, val_cota=Decimal("100"),
                              dsc_referencia_ato="Ato", ind_status='A'),
        Pagamento(dat_pagamento=date(2109, 2, 28), cod_orgao=ORGAO, val_pagamento=Decimal("30"), cod_documento="OPF",
                  cod_origem='M', ind_status='A')])
    _db().session.commit()
    p = _painel("2109-02")
    assert (p.corte, p.posicao, p.encerrado) == (date(2109, 2, 28), date(2109, 2, 20), True)
    assert p.projecao.pago == Decimal("30.00") and p.projecao.restante == Decimal("70.00")
    assert p.proximos == []
    p = _painel()
    assert [f.rotulo for f in p.proximos] == ["20/03/2109"]


def test_dia_30_em_fevereiro_no_painel(ilha):
    from fluxocaixa.services.painel_programacao_service import definir_dias

    definir_dias("30")
    _posicao(_linha("NE1", "10", "2109-02-28"), dia=date(2109, 2, 20))
    p = _painel("2109-02")
    assert [(f.chave, f.quantidade) for f in p.faixas] == [('ATRASADAS', 0), ('DIA_30', 1), ('OUTRAS', 0)]


def test_em_lote_so_da_posicao(ilha):
    """Revisão M1: o conjunto em lote vivo é restrito aos documentos da posição."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.painel_programacao_service import _documentos_em_lote_vivo

    _posicao(_linha("NE1", "10"), _linha("NE2", "20"))
    s.registrar(json.dumps([{'orgao': ORGAO, 'documento': 'NE1'}]), "Painel")
    assert _documentos_em_lote_vivo(DIA) == {(ORGAO, "NE1")}
    assert _documentos_em_lote_vivo(date(2109, 3, 9)) == set()


# ------------------------------------------------------------------ 48b: dívida, detalhe, credores, atalhos


def _execucao(ilha, estagio, numero, ano, eventos, pai=None, fonte=None):
    from fluxocaixa.models import ExecucaoEvento, ExecucaoOrcamentaria

    doc = ExecucaoOrcamentaria(cod_estagio=estagio, num_documento=numero, num_ano=ano, cod_orgao=ORGAO,
                               seq_qualificador=ilha['folha'], seq_fonte_recurso=fonte,
                               seq_documento_pai=pai, dat_documento=date(ano, 1, 10), ind_status='A')
    _db().session.add(doc)
    _db().session.flush()
    for tipo, valor, dia in eventos:
        _db().session.add(ExecucaoEvento(seq_execucao=doc.seq_execucao, cod_tipo_evento=tipo, val_evento=Decimal(valor),
                                         dat_evento=dia, ind_status='A'))
    _db().session.commit()
    return doc.seq_execucao


def test_divida_total_por_exercicio_e_corte(ilha):
    """R83: restos = liquidações anteriores − pagamentos filhos; eventos até o corte."""
    from fluxocaixa.services.execucao_orcamentaria_service import divida_por_orgao_e_fonte

    # a dívida é global: outros testes podem deixar execução — confere pela diferença
    def base(corte):
        d = divida_por_orgao_e_fonte(2109, corte)
        return (d.exercicio, d.restos) if d else (Decimal(0), Decimal(0))

    antes19, antes31 = base(date(2109, 3, 19)), base(date(2109, 3, 31))
    l_antiga = _execucao(ilha, 'L', "LQ-A", 2108, [('I', "100", date(2108, 5, 1))])
    _execucao(ilha, 'P', "PG-A", 2108, [('I', "40", date(2108, 6, 1)), ('A', "10", date(2108, 6, 2))], pai=l_antiga)
    l_nova = _execucao(ilha, 'L', "LQ-N", 2109, [('I', "50", date(2109, 3, 1)), ('R', "10", date(2109, 3, 25))])
    _execucao(ilha, 'P', "PG-N", 2109, [('I', "5", date(2109, 3, 26))], pai=l_nova)
    _execucao(ilha, 'L', "LQ-F", 2110, [('I', "999", date(2109, 3, 2))])
    d = divida_por_orgao_e_fonte(2109, date(2109, 3, 19))
    assert (d.exercicio - antes19[0], d.restos - antes19[1]) == (Decimal("50.00"), Decimal("70.00"))
    assert d.total == d.exercicio + d.restos and d.data >= date(2109, 3, 1)
    assert d.por_chave[(ORGAO, None)] == Decimal("120.00")
    d = divida_por_orgao_e_fonte(2109, date(2109, 3, 31))
    assert (d.exercicio - antes31[0], d.restos - antes31[1]) == (Decimal("55.00"), Decimal("70.00"))
    assert divida_por_orgao_e_fonte(1900, date(1900, 1, 31)) is None
    p = _painel()
    assert p.divida.por_chave[(ORGAO, None)] == Decimal("120.00")


def test_sem_execucao_mostra_traco(ilha, client):
    from fluxocaixa.services.painel_programacao_service import painel

    p = painel("1950-01")
    assert p.divida is None and p.msg_sem_execucao == "Sem execução orçamentária importada."
    pagina = client.get('/programacao-financeira/analise', params={'mes': '1950-01'}).text
    assert 'data-testid="valor-divida">—' in pagina and "Sem execução orçamentária importada." in pagina


def test_detalhe_por_orgao_e_fonte(ilha, client):
    """R84/R86: fila, previsto, pago, liberado em aberto e dívida por órgão × fonte; Liberar (n)."""
    from fluxocaixa.models import DocumentoPagar, FonteRecurso, Pagamento, ProgramacaoDesembolso
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.fonte_recurso_service import obter_ou_criar_pendente

    _posicao(_linha("NE1", "100"), _linha("NE2", "40"), _linha("NE3", "30", cod_fonte="1.501.0001"),
             _linha("NE4", "-5"))
    DocumentoPagar.query.filter_by(cod_documento="NE3").update({'cod_situacao': 'E'})
    _db().session.commit()
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': 'NE1'}]), "Painel")
    s.aprovar(lote.seq_lote_documento)
    fonte500 = obter_ou_criar_pendente("500", ANO).seq_fonte_recurso
    _db().session.add_all([
        ProgramacaoDesembolso(num_ano=ANO, num_mes=3, cod_orgao=ORGAO, val_cota=Decimal("70"),
                              seq_fonte_recurso=fonte500, dsc_referencia_ato="Ato", ind_status='A'),
        ProgramacaoDesembolso(num_ano=ANO, num_mes=3, cod_orgao=ORGAO, val_cota=Decimal("9"), dsc_referencia_ato="Ato",
                              ind_status='A'),
        Pagamento(dat_pagamento=date(2109, 3, 5), cod_orgao=ORGAO, val_pagamento=Decimal("25"), cod_documento="OP1",
                  seq_fonte_recurso=fonte500, cod_origem='M', ind_status='A')])
    _db().session.commit()
    _execucao(ilha, 'L', "LQ-D", 2109, [('I', "60", date(2109, 3, 1))], fonte=fonte500)
    p = _painel()
    linhas = {(l.cod_orgao, l.fonte): l for l in p.detalhe}
    l500 = linhas[(ORGAO, "500")]
    assert (l500.quantidade, l500.fila, l500.previsto, l500.pago, l500.aberto, l500.divida, l500.selecionaveis) == (
        3, Decimal("135.00"), Decimal("70.00"), Decimal("25.00"), Decimal("100.00"), Decimal("60.00"), 1)
    assert l500.textos_fonte == {"500"}
    l501 = linhas[(ORGAO, "501")]
    assert (l501.quantidade, l501.selecionaveis, l501.textos_fonte) == (1, 0, {"1.501.0001"})
    sem = linhas[(ORGAO, None)]
    assert (sem.quantidade, sem.previsto, sem.rotulo_fonte) == (0, Decimal("9.00"), "sem fonte")
    assert [l.fonte for l in p.detalhe if l.cod_orgao == ORGAO] == ["500", "501", None]
    por_fonte = {l.fonte: l for l in p.detalhe_fonte}
    assert por_fonte["500"].divida is not None and por_fonte["500"].documentos >= l500.documentos
    pagina = client.get('/programacao-financeira/analise', params={'mes': '2109-03'}).text
    assert (f'href="/programacao-financeira/fila?posicao=2109-03-10&amp;orgao={ORGAO}&amp;fonte=500&amp;situacao=D">'
            'Liberar (1)</a>') in pagina
    assert f'data-testid="liberar-{ORGAO}-501"' not in pagina
    # a linha só com previsto está no conjunto "todas", não no "só com fila"
    assert f'data-testid="detalhe-orgao-todas-{ORGAO}-sem fonte"' in pagina
    assert f'data-testid="detalhe-orgao-fila-{ORGAO}-sem fonte"' not in pagina
    assert 'data-conjunto="todas" hidden' in pagina and 'data-visao-bloco="fonte" hidden' in pagina
    assert 'js/painel_programacao.js' in pagina and 'classe=NAO_CLASSIFICADA' in pagina
    # totais (revisão M3): só com fila × todas
    assert (p.total_detalhe_fila.fila, p.total_detalhe.previsto - p.total_detalhe_fila.previsto) == (
        sum((l.fila for l in p.detalhe), Decimal(0)), Decimal("9.00"))
    assert {l.fonte for l in p.detalhe_fonte_fila} <= {l.fonte for l in p.detalhe_fonte}
    _ = FonteRecurso


def test_liberar_some_sem_permissao_de_lote(ilha, app):
    """R86: "Liberar" só com lote_documento.incluir."""
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    _posicao(_linha("NE1", "100"))
    cod = "AL48B_CONS"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL48B", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        p = Permissao.query.filter_by(cod_permissao="documento_pagar.consultar").one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        pagina = tc.get('/programacao-financeira/analise', params={'mes': '2109-03'}).text
        assert 'data-testid="detalhe-painel"' in pagina and 'Liberar (' not in pagina
    finally:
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


def test_dez_maiores_credores(ilha):
    """R85: dez maiores por valor; outra conta fica fora."""
    from fluxocaixa.models import DocumentoPagar

    linhas = [_linha(f"NE{n:02d}", str(n * 10), cod_credor=f"C{n:02d}", nom_credor=f"Credor {n}") for n in range(1, 12)]
    linhas.append(_linha("NEX", "5000", cod_credor="CX", nom_credor="Outra conta"))
    linhas.append(_linha("NE12", "1", cod_credor="C11", nom_credor="Credor 11", natureza="33903000"))
    _posicao(*linhas)
    DocumentoPagar.query.filter_by(cod_documento="NEX").update({'ind_outra_conta': 'S'})
    _db().session.commit()
    credores = _painel().credores
    assert [c.credor for c in credores] == [f"C{n:02d}" for n in range(11, 1, -1)]
    assert (credores[0].nome, credores[0].valor, credores[0].quantidade) == ("Credor 11", Decimal("111.00"), 2)


def test_links_das_faixas(ilha, client):
    from fluxocaixa.services.painel_programacao_service import definir_dias

    definir_dias("14")
    _posicao(_linha("NE1", "100", "2109-03-05"))
    pagina = client.get('/programacao-financeira/analise', params={'mes': '2109-03'}).text
    assert 'fila?posicao=2109-03-10&amp;programacao_ate=2109-03-09"' in pagina
    assert 'fila?posicao=2109-03-10&amp;programacao_de=2109-03-14&amp;programacao_ate=2109-03-14"' in pagina
    assert 'data-testid="link-faixa-OUTRAS"' not in pagina


def test_revisao_48b_links_fontes_e_consistencia(ilha, relogio_fixo):
    """Revisão 48b: M1 sem "Liberar" na linha sem fonte; M2 dia antes da posição
    sem link; B7 fonte ilegível vira sem fonte; M4/M5 Σ aberto = cartão e Σ pago
    = pago do mês; B2 dívida "—" sem evento até o corte; dívida com anulação na
    liquidação."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.execucao_orcamentaria_service import divida_por_orgao_e_fonte
    from fluxocaixa.services.painel_programacao_service import definir_dias, fonte_stn, pago_no_mes

    assert [fonte_stn(c) for c in ("500", "1.500.0001", "1.50", "1.ABC", "", None, "xyz")] == [
        "500", "500", None, None, None, None, None]
    definir_dias("5, 31")
    _posicao(_linha("NE1", "10", cod_fonte="xyz"), _linha("NE2", "20", cod_fonte="500"))
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': 'NE2'}]), "Painel")
    s.aprovar(lote.seq_lote_documento)
    p = _painel()
    sem = next(l for l in p.detalhe if l.cod_orgao == ORGAO and l.fonte is None)
    assert sem.selecionaveis == 1 and not sem.liberavel and sem.textos_fonte == {"xyz"}
    faixas = {f.chave: f for f in p.faixas}
    assert (faixas['DIA_5'].de, faixas['DIA_5'].ate) == (None, None)
    assert faixas['DIA_31'].ate == date(2109, 3, 31)
    assert p.componentes.liberado_aberto == sum((l.aberto for l in p.detalhe), Decimal(0))
    assert sum((l.pago for l in p.detalhe), Decimal(0)) == pago_no_mes(date(2109, 3, 1), p.corte)
    _execucao(ilha, 'L', "LQ-X", 2109, [('I', "80", date(2109, 3, 25))])
    assert divida_por_orgao_e_fonte(2109, date(2109, 3, 19)) is None or \
        (ORGAO, None) not in divida_por_orgao_e_fonte(2109, date(2109, 3, 19)).por_chave
    _execucao(ilha, 'L', "LQ-Y", 2109, [('I', "80", date(2109, 3, 1)), ('A', "30", date(2109, 3, 2))])
    assert divida_por_orgao_e_fonte(2109, date(2109, 3, 19)).por_chave[(ORGAO, None)] == Decimal("50.00")


def test_dia_repetido_no_fim_do_mes_liga_so_a_primeira(ilha):
    from fluxocaixa.services.painel_programacao_service import definir_dias

    definir_dias("30, 31")
    _posicao(_linha("NE1", "10", "2109-02-28"), dia=date(2109, 2, 20))
    faixas = {f.chave: f for f in _painel("2109-02").faixas}
    assert faixas['DIA_30'].ate == date(2109, 2, 28) and faixas['DIA_31'].ate is None


# ------------------------------------------------------------------ 48c: conciliação


@pytest.mark.parametrize("qi, qa, dif, tol, esperado", [
    (3, 3, "0.00", "0", False), (3, 2, "0.00", "100", True), (3, 3, "0.01", "0", True),
    (3, 3, "-0.01", "0", True), (3, 3, "1.00", "1.00", False), (3, 3, "-1.01", "1.00", True),
])
def test_divergente(qi, qa, dif, tol, esperado):
    from fluxocaixa.services.painel_programacao_service import divergente

    assert divergente(qi, qa, Decimal(dif), Decimal(tol)) is esperado


@pytest.mark.parametrize("texto, esperado", [("0", "0.00"), ("1,50", "1.50"), ("1.234,56", "1234.56"),
                                             (" 2.5 ", "2.50"), ("10", "10.00"), ("1.000", "1000.00"),
                                             ("1.000.000", "1000000.00"), ("9999999999999", "9999999999999.00"),
                                             ("0,5", "0.50")])
def test_ler_tolerancia(texto, esperado):
    from fluxocaixa.services.painel_programacao_service import ler_tolerancia

    assert ler_tolerancia(texto) == Decimal(esperado)


@pytest.mark.parametrize("texto", ["", None, "-1", "abc", "1,555", "NaN", "Infinity", "1e20", "1e30", "9" * 30,
                                   "1_000", "1e2", "１２", "+5", "-0", "1 000,50", "10000000000000", "1.00.0",
                                   "1,", ",5", "1.5,0"])
def test_ler_tolerancia_recusa(texto):
    from fluxocaixa.services.painel_programacao_service import ler_tolerancia
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        ler_tolerancia(texto)
    assert exc.value.mensagem == "A tolerância da conciliação deve ser um valor em reais maior ou igual a zero."


def test_conciliacao_do_dia_e_do_mes(ilha):
    """R87/R88: divergente pela quantidade ou pelo valor acima da tolerância."""
    from fluxocaixa.models.documento_pagar import PosicaoDocumento
    from fluxocaixa.services.painel_programacao_service import definir_tolerancia, tolerancia

    _posicao(_linha("NE1", "10"), dia=date(2109, 3, 5))
    _posicao(_linha("NE1", "10"), _linha("NE2", "20"), dia=DIA)
    PosicaoDocumento.query.filter_by(dat_posicao=DIA).update({'val_importada': Decimal("30.50"),
                                                              'qtd_sem_programacao': 2})
    _db().session.commit()
    assert tolerancia() == Decimal("0.00")
    p = _painel()
    from fluxocaixa.services.painel_programacao_service import conciliacoes

    assert conciliacoes(DIA, date(2109, 3, 1), date(2109, 3, 31), Decimal("100"))[0].divergente is False
    c = p.conciliacao
    assert (c.data, c.qtd_importada, c.qtd_ativa, c.val_ativa, c.diferenca, c.sem_programacao, c.divergente) == (
        DIA, 2, 2, Decimal("30.00"), Decimal("0.50"), 2, True)
    assert [(x.data, x.divergente) for x in p.conciliacoes_mes] == [(DIA, True), (date(2109, 3, 5), False)]
    assert definir_tolerancia("1,00") == Decimal("1.00") and tolerancia() == Decimal("1.00")
    assert _painel().conciliacao.divergente is False
    PosicaoDocumento.query.filter_by(dat_posicao=DIA).update({'qtd_importada': 3})
    _db().session.commit()
    assert _painel().conciliacao.divergente is True
    definir_tolerancia("0")
    from fluxocaixa.models import ParametroDesembolso

    assert sorted(l.ind_status for l in ParametroDesembolso.query.filter_by(
        cod_parametro='TOLERANCIA_CONCILIACAO_FILA')) == ['A', 'I']


def test_conciliacao_com_carga_real_e_linha_em_erro(ilha):
    """R87 (revisão B2): a carga real com linha recusada deixa a posição divergente.
    Limitação registrada (M1): numa REIMPORTAÇÃO, a linha em erro protege a
    antiga, que segue ativa, e a quantidade fecha."""
    _posicao(_linha("NE1", "10"), _linha("NE2", "20", cod_situacao="Z"))
    c = _painel().conciliacao
    assert (c.qtd_importada, c.qtd_ativa, c.divergente) == (2, 1, True)
    assert c.val_importada - c.val_ativa == c.diferenca


def test_conciliacao_sem_posicao(ilha, client):
    p = _painel("2109-01")
    assert p.conciliacao is None and p.conciliacoes_mes == []
    pagina = client.get('/programacao-financeira/analise', params={'mes': '2109-01'}).text
    assert 'data-testid="conciliacao-sem-posicao">sem posição importada no período' in pagina


def test_tolerancia_pela_tela(ilha, client):
    _posicao(_linha("NE1", "10"))
    r = client.post('/programacao-financeira/analise/tolerancia', data={'tolerancia': '2,5', 'mes': '2109-03'},
                    follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/analise?mes=2109-03')
    pagina = client.get('/programacao-financeira/analise', params={'mes': '2109-03'}).text
    assert 'value="2,50"' in pagina and 'data-testid="conciliacao-dia"' in pagina
    r = client.post('/programacao-financeira/analise/tolerancia', data={'tolerancia': '1e30'},
                    headers={'accept': 'text/html'}, follow_redirects=False)
    assert r.status_code == 303
    r = client.post('/programacao-financeira/analise/tolerancia', data={'tolerancia': '-1'},
                    headers={'accept': 'text/html'}, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/analise')


# ------------------------------------------------------------------ tela


def test_tela_do_painel(ilha, client):
    _posicao(_linha("NE1", "100", "2109-03-05"))
    pagina = client.get('/programacao-financeira/analise', params={'mes': '2109-03'}).text
    assert 'data-testid="aba-analise"' in pagina and 'data-testid="tela-painel-programacao"' in pagina
    assert 'posição da fila de 10/03/2109' in pagina and 'dias de pagamento não definidos' in pagina
    assert "Sem programação de desembolso cadastrada para 03/2109" in pagina
    assert 'data-testid="valor-cobertura">500,0%' in pagina
    r = client.post('/programacao-financeira/analise/dias-pagamento', data={'dias': '5', 'mes': '2109-03'},
                    follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/analise?mes=2109-03')
    pagina = client.get('/programacao-financeira/analise', params={'mes': '2109-03'}).text
    assert 'dias de pagamento 5;' in pagina and 'data-testid="faixa-DIA_5"' in pagina
    r = client.post('/programacao-financeira/analise/dias-pagamento', data={'dias': '40', 'mes': 'xx'},
                    headers={'accept': 'text/html'}, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/analise')
    r = client.get('/programacao-financeira/analise', params={'mes': '2109-13'}, headers={'accept': 'text/html'},
                   follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/analise')
    vazio = client.get('/programacao-financeira/analise', params={'mes': '2109-01'}).text
    assert 'data-testid="painel-sem-posicao"' in vazio and 'Fila vazia na posição selecionada.' not in vazio
    assert 'data-testid="link-analitico"' in vazio


@pytest.mark.parametrize("metodo, rota, permissao", [
    ("get", "/programacao-financeira/analise", "dashboard.exibir"),
    ("post", "/programacao-financeira/analise/dias-pagamento", "documento_pagar.consultar"),
    ("post", "/programacao-financeira/analise/tolerancia", "documento_pagar.consultar"),
])
def test_rotas_exigem_permissao(ilha, app, metodo, rota, permissao):
    """R78/R80: 403 sem documento_pagar.consultar (tela) e param_desembolso.manter (dias)."""
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL48A_SEM"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL48A", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        p = Permissao.query.filter_by(cod_permissao=permissao).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        assert getattr(tc, metodo)(rota).status_code == 403
    finally:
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
