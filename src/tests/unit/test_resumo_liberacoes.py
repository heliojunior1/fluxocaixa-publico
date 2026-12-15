"""Unitários — relatório de resumo das liberações em XLSX (desembolso R67–R68; CH-47a).

Ilha: ano 2109 (relógio em 20/03/2109; plano próprio por monkeypatch),
órgãos 975201/975202, rubricas "AL47A …" (2.957.x). Trava pelo caixa
desligada. Dados fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook

ANO = 2109
DIA = date(2109, 3, 10)
ORGAO = 975201
ORGAO2 = 975202
_HTML = {'accept': 'text/html'}
ABAS = ["dados", "Relatório Completo", "Total por Classe", "Total por Órgão", "A pagar - Relatório Completo",
        "A pagar - Total por Classe", "A pagar - Total por Órgão"]


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento, LoteDocumento,
                                   LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento, PagamentoLiberacao,
                                   PosicaoDocumento, Qualificador)

    sessao = _db().session
    sessao.rollback()
    orgaos = (ORGAO, ORGAO2)
    pags = [p for (p,) in sessao.query(Pagamento.seq_pagamento).filter(Pagamento.cod_orgao.in_(orgaos))]
    if pags:
        PagamentoLiberacao.query.filter(PagamentoLiberacao.seq_pagamento.in_(pags)).delete(synchronize_session=False)
    libs = [l for (l,) in sessao.query(AutorizacaoDesembolso.seq_liberacao).filter(AutorizacaoDesembolso.cod_orgao.in_(orgaos))]
    if libs:
        PagamentoLiberacao.query.filter(PagamentoLiberacao.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(libs)).delete(synchronize_session=False)
        AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(libs)).delete(synchronize_session=False)
    Pagamento.query.filter(Pagamento.cod_orgao.in_(orgaos)).delete(synchronize_session=False)
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(LoteDocumento.num_ano_exercicio == ANO)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.num_exercicio_vigencia == ANO).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao.in_(orgaos)).delete(synchronize_session=False)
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
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.957", dsc_qualificador="AL47A despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador="2.957.1", dsc_qualificador="AL47A folha", num_ano_exercicio=ANO,
                                 ind_status='A', cod_qualificador_pai=desp.seq_qualificador),
                    Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Resumo", ind_status='A'),
                    Orgao(cod_orgao=ORGAO2, nom_orgao="=Órgão Dois", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.957.1', 'num_ordem_avaliacao': '10'})
    yield
    _limpar()


def _linha(orgao=ORGAO, documento="NE1", valor="100", natureza="33903900", programacao="2109-03-25", **extra):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    return LinhaDocumento(cod_orgao=str(orgao), cod_documento=documento, cod_fonte="1.500.0001",
                          cod_natureza=natureza, dat_emissao="2109-03-01", dat_programacao=programacao,
                          val_documento=valor, **extra)


def _posicao(*linhas, dia=DIA):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(dia, list(linhas))


def _lote(*chaves, aprovar=True):
    from fluxocaixa.services import lote_documento_service as s

    lote = s.registrar(json.dumps([{'orgao': o, 'documento': d} for o, d in chaves]), "Resumo")
    if aprovar:
        s.aprovar(lote.seq_lote_documento)
    return lote.seq_lote_documento


def _pagar(numero, valor, origem="NE1", orgao=ORGAO):
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services import pagamento_service

    pag = Pagamento(dat_pagamento=date(2109, 3, 15), cod_orgao=orgao, val_pagamento=Decimal(valor),
                    cod_documento=numero, cod_documento_origem=origem, cod_origem='A', ind_status='A')
    _db().session.add(pag)
    _db().session.commit()
    pagamento_service.sincronizar_pagamento(pag.seq_pagamento)
    return pag


def _planilha(*seqs):
    from fluxocaixa.services.relatorio.liberacoes_planilha import planilha_liberacoes

    nome, conteudo = planilha_liberacoes([str(s) for s in seqs])
    assert nome == "resumo-liberacoes.xlsx"
    return load_workbook(BytesIO(conteudo))


def _tabela(ws):
    return [["" if c.value is None else c.value for c in linha] for linha in ws.iter_rows()]


# ------------------------------------------------------------------ seleção


@pytest.mark.parametrize("valores, mensagem", [
    ([], "Selecione ao menos um lote para o relatório."),
    (["", "  "], "Selecione ao menos um lote para o relatório."),
    (["x"], "Lote de liberação x não encontrado."),
    (["0"], "Lote de liberação 0 não encontrado."),
    (["-1"], "Lote de liberação -1 não encontrado."),
    (["1234567890"], "Lote de liberação 1234567890 não encontrado."),
    ([str(n) for n in range(1, 202)], "O relatório aceita no máximo 200 lotes por vez."),
])
def test_ler_lotes_recusa(app, valores, mensagem):
    from fluxocaixa.services.relatorio.liberacoes_planilha import ler_lotes
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        ler_lotes(valores)
    assert exc.value.mensagem == mensagem


def test_ler_lotes_ordem_sem_repetir_e_limite(app):
    from fluxocaixa.services.relatorio.liberacoes_planilha import ler_lotes

    assert ler_lotes([" 3", "1", "3", "", "2"]) == [3, 1, 2]
    assert len(ler_lotes([str(n) for n in range(1, 201)])) == 200
    assert ler_lotes(["123456789"]) == [123456789]


# ------------------------------------------------------------------ montagem e abas


def test_lote_parcialmente_pago_distribui_o_pago_na_ordem(ilha):
    """R67: pago 70 sobre linhas 60 e 40 → pago 60 e 10; a pagar 0 e 30."""
    _posicao(_linha(valor="60", natureza="33903000", nom_credor="Credor A", cod_credor="111",
                    num_ano_competencia="2109", num_mes_competencia="2", cod_classe_prioridade="P1",
                    cod_tipo_documento="PD", dsc_item="Item um"),
             _linha(valor="40", natureza="33903900", nom_credor="Credor A", cod_credor="111"))
    seq = _lote((ORGAO, "NE1"))
    _pagar("OP1", "70")
    from fluxocaixa.services.pagamento_service import cancelar_pagamento

    cancelar_pagamento(_pagar("OP2", "5").seq_pagamento, date(2109, 3, 16))
    wb = _planilha(seq)
    assert wb.sheetnames == ABAS
    dados = _tabela(wb["dados"])
    assert dados[0] == ["Lote", "Órgão", "Nome do órgão", "Documento", "Emissão", "Programação", "Competência",
                        "Tipo do documento", "Credor", "Nome do credor", "Pagamentos", "Fonte", "Fonte detalhada",
                        "Natureza", "Item", "Classe de prioridade", "Classe", "Tipo", "Valor", "Pago", "A pagar"]
    assert dados[1] == [str(seq), str(ORGAO), "Órgão Resumo", "NE1", "01/03/2109", "25/03/2109", "02/2109", "PD",
                        "111", "Credor A", "OP1", "500", "1.500.0001", "3.3.90.30.00", "Item um", "P1",
                        "NAO_CLASSIFICADA", "Obrigatória", 60, 60, 0]
    assert dados[2][13:] == ["3.3.90.39.00", "", "", "NAO_CLASSIFICADA", "Obrigatória", 40, 10, 30]
    assert dados[2][6] == "" and dados[2][7] == ""
    assert wb["dados"].cell(2, 19).number_format == "#,##0.00"
    assert wb["dados"].cell(2, 1).data_type == "s"
    por_orgao = _tabela(wb["A pagar - Total por Órgão"])
    assert por_orgao == [["Órgão", "25/03/2109", "Total"], [f"{ORGAO} Órgão Resumo", 30, 30], ["Total", 30, 30]]
    assert _tabela(wb["Total por Órgão"])[1] == [f"{ORGAO} Órgão Resumo", 100, 100]
    assert _tabela(wb["Relatório Completo"])[1] == [f"{ORGAO} Órgão Resumo › NAO_CLASSIFICADA", 100, 100]
    assert _tabela(wb["Total por Classe"])[0][0] == "Classe"


def test_abas_cruzadas_por_data_classe_e_orgao(ilha):
    """R67: datas crescentes; chaves por código; célula vazia sai 0; total na linha e na coluna."""
    from fluxocaixa.models import LoteDocumentoItem

    _posicao(_linha(documento="NE1", valor="10", programacao="2109-03-27"),
             _linha(documento="NE2", valor="20", programacao="2109-03-25"),
             _linha(orgao=ORGAO2, documento="NE3", valor="5", programacao="2109-03-27"))
    seq = _lote((ORGAO, "NE1"), (ORGAO, "NE2"), (ORGAO2, "NE3"))
    item = LoteDocumentoItem.query.filter_by(seq_lote_documento=seq, cod_documento="NE2").one()
    item.dsc_classe_obrigacao = "AA_CLASSE"
    _db().session.commit()
    wb = _planilha(seq)
    assert _tabela(wb["Relatório Completo"]) == [
        ["Órgão › Classe", "25/03/2109", "27/03/2109", "Total"],
        [f"{ORGAO} Órgão Resumo › AA_CLASSE", 20, 0, 20],
        [f"{ORGAO} Órgão Resumo › NAO_CLASSIFICADA", 0, 10, 10],
        [f"{ORGAO2} =Órgão Dois › NAO_CLASSIFICADA", 0, 5, 5],
        ["Total", 20, 15, 35]]
    assert _tabela(wb["Total por Classe"]) == [
        ["Classe", "25/03/2109", "27/03/2109", "Total"], ["AA_CLASSE", 20, 0, 20],
        ["NAO_CLASSIFICADA", 0, 15, 15], ["Total", 20, 15, 35]]
    assert _tabela(wb["A pagar - Total por Órgão"])[-1] == ["Total", 20, 15, 35]
    assert [linha[3] for linha in _tabela(wb["dados"])[1:]] == ["NE2", "NE1", "NE3"]
    total = wb["Total por Órgão"]
    assert total.cell(4, 1).font.bold and total.cell(4, 4).font.bold and not total.cell(2, 1).font.bold
    assert total.cell(1, 1).font.bold and total.cell(2, 2).number_format == "#,##0.00"


def test_so_lotes_liberados_e_documentos_nao_anulados(ilha):
    """R67: pendente ignorado em silêncio; documento anulado fica fora."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.relatorio.liberacoes_planilha import planilha_liberacoes
    from fluxocaixa.services.validacao import RegraNegocioError

    _posicao(_linha(documento="NE1"), _linha(documento="NE2", valor="30"), _linha(documento="NE9", valor="7"))
    liberado = _lote((ORGAO, "NE1"), (ORGAO, "NE2"))
    pendente = _lote((ORGAO, "NE9"), aprovar=False)
    s.anular_documento(liberado, ORGAO, "NE2", "Anulação de teste do resumo")
    dados = _tabela(_planilha(liberado, pendente)["dados"])
    assert [l[3] for l in dados[1:]] == ["NE1"]
    with pytest.raises(RegraNegocioError) as exc:
        planilha_liberacoes([str(pendente)])
    assert exc.value.mensagem == "O relatório só traz lotes liberados: nenhum dos lotes selecionados está liberado."
    with pytest.raises(RegraNegocioError) as exc:
        planilha_liberacoes(["999999999"])
    assert exc.value.mensagem.startswith("O relatório só traz lotes liberados")
    s.anular(liberado, "Anulação do lote de teste do resumo")
    with pytest.raises(RegraNegocioError):
        planilha_liberacoes([str(liberado)])


def test_lote_liberado_sem_documento_valendo_gera_planilha_vazia(ilha):
    from fluxocaixa.models import LoteDocumentoItem

    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    LoteDocumentoItem.query.filter_by(seq_lote_documento=seq).update({'ind_status': 'I'})
    _db().session.commit()
    wb = _planilha(seq)
    assert len(_tabela(wb["dados"])) == 1
    assert _tabela(wb["Total por Órgão"]) == [["Órgão", "Total"], ["Total", 0]]


def test_sem_posicao_ate_a_aprovacao_usa_o_retrato_do_item(ilha):
    """R67: sem linhas até o dia da aprovação → uma linha com o retrato do item."""
    from fluxocaixa.models import DocumentoPagar

    _posicao(_linha(valor="80"))
    seq = _lote((ORGAO, "NE1"))
    _pagar("OP1", "100")
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    _db().session.commit()
    dados = _tabela(_planilha(seq)["dados"])
    assert dados[1] == [str(seq), str(ORGAO), "Órgão Resumo", "NE1", "", "25/03/2109", "", "", "", "", "OP1",
                        "500", "1.500.0001", "", "", "", "NAO_CLASSIFICADA", "Obrigatória", 80, 80, 0]


def test_usa_a_ultima_posicao_ate_o_dia_da_aprovacao(ilha, relogio_fixo):
    """R67: posição posterior à aprovação não entra; anterior mais nova vence."""
    _posicao(_linha(valor="50", dsc_item="antigo"), dia=date(2109, 3, 5))
    _posicao(_linha(valor="50", dsc_item="na aprovação"), dia=DIA)
    seq = _lote((ORGAO, "NE1"))
    relogio_fixo(datetime(2109, 3, 26, 12, tzinfo=timezone.utc))
    _posicao(_linha(valor="50", dsc_item="depois"), dia=date(2109, 3, 25))
    dados = _tabela(_planilha(seq)["dados"])
    assert [l[14] for l in dados[1:]] == ["na aprovação"]


def test_posicao_carregada_depois_da_aprovacao_nao_muda_o_relatorio(ilha, relogio_fixo):
    """R67 (revisão 47a, achado 1): vale a posição que a aprovação conferiu,
    mesmo que depois entre uma posição de data anterior à aprovação."""
    _posicao(_linha(valor="100"))
    seq = _lote((ORGAO, "NE1"))
    _pagar("OP1", "100")
    relogio_fixo(datetime(2109, 3, 26, 12, tzinfo=timezone.utc))
    _posicao(_linha(valor="70"), dia=date(2109, 3, 15))
    dados = _tabela(_planilha(seq)["dados"])
    assert [(l[18], l[19], l[20]) for l in dados[1:]] == [(100, 100, 0)]


def test_dois_lotes_na_mesma_planilha(ilha):
    """R67: lotes em ordem, pago de cada item separado, datas dos dois lotes."""
    _posicao(_linha(documento="NE1", valor="10", programacao="2109-03-27"),
             _linha(documento="NE2", valor="20", programacao="2109-03-25"))
    primeiro = _lote((ORGAO, "NE1"))
    segundo = _lote((ORGAO, "NE2"))
    _pagar("OP2", "5", origem="NE2")
    wb = _planilha(segundo, primeiro)
    dados = _tabela(wb["dados"])
    assert [(l[0], l[3], l[19], l[20]) for l in dados[1:]] == [(str(primeiro), "NE1", 0, 10),
                                                                (str(segundo), "NE2", 5, 15)]
    assert _tabela(wb["A pagar - Total por Órgão"])[0] == ["Órgão", "25/03/2109", "27/03/2109", "Total"]


def test_linha_negativa_nao_recebe_pago_e_fonte_invalida_sai_vazia(ilha):
    """R67: linha ≤ 0 não recebe pago; a pagar nunca negativo."""
    from fluxocaixa.services.relatorio.liberacoes_planilha import LinhaResumo, _distribuir, _fonte_stn

    base = dict(lote=1, cod_orgao=1, nom_orgao="", documento="D", emissao=None, programacao=DIA, competencia="",
                tipo_documento="", credor="", nome_credor="", pagamentos="", fonte="", fonte_detalhada="",
                natureza="", item="", classe_prioridade="", classe="C", tipo="")
    linhas = [LinhaResumo(**base, valor=Decimal("-5")), LinhaResumo(**base, valor=Decimal("30")),
              LinhaResumo(**base, valor=Decimal("20"))]
    _distribuir(linhas, Decimal("40"))
    assert [(l.pago, l.a_pagar) for l in linhas] == [(0, 0), (30, 0), (10, 10)]
    assert _fonte_stn("lixo") == "" and _fonte_stn("500") == "500"


def test_texto_que_parece_formula_fica_texto(ilha):
    """R68: credor "=1+1" e órgão "=Órgão Dois" ficam texto com quotePrefix."""
    _posicao(_linha(orgao=ORGAO2, documento="NE5", nom_credor="=1+1", dsc_item="@soma\x07"))
    seq = _lote((ORGAO2, "NE5"))
    wb = _planilha(seq)
    celula = wb["dados"].cell(2, 10)
    assert (celula.value, celula.data_type, celula.quotePrefix) == ("=1+1", "s", True)
    assert wb["dados"].cell(2, 15).value == "@soma" and wb["dados"].cell(2, 15).quotePrefix
    assert wb["dados"].cell(2, 3).quotePrefix and not wb["dados"].cell(2, 4).quotePrefix
    rotulo = wb["Total por Órgão"].cell(2, 1)
    assert rotulo.value == f"{ORGAO2} =Órgão Dois" and rotulo.data_type == "s"


def test_helper_de_celula(app):
    from openpyxl import Workbook

    from fluxocaixa.utils.planilha import celula_numero, celula_texto

    ws = Workbook().active
    for n, texto in enumerate(["=A1", "+1", "-1", "@x", "a=b", "", None], 1):
        celula_texto(ws, n, 1, texto)
    assert [ws.cell(n, 1).quotePrefix for n in range(1, 8)] == [True, True, True, True, False, False, False]
    assert celula_numero(ws, 9, 1, None) is None and ws.cell(9, 1).value is None
    assert celula_numero(ws, 10, 1, 5, negrito=True).font.bold
    assert ws.cell(10, 1).number_format == "#,##0.00;[Red]-#,##0.00"
    assert celula_texto(ws, 11, 1, "t", negrito=True).font.bold and not ws.cell(1, 1).font.bold


# ------------------------------------------------------------------ rota e telas


def test_rota_baixa_o_xlsx_e_recusa_com_destino(ilha, client):
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"))
    r = client.get('/programacao-financeira/relatorio-liberacoes', params={'lotes': [str(seq), str(seq)]})
    assert r.status_code == 200
    assert r.headers['content-type'].startswith("application/vnd.openxmlformats")
    assert r.headers['content-disposition'] == 'attachment; filename="resumo-liberacoes.xlsx"'
    assert r.headers['cache-control'] == "no-store"
    assert load_workbook(BytesIO(r.content)).sheetnames == ABAS
    r = client.get('/programacao-financeira/relatorio-liberacoes', headers=_HTML, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/lotes')
    lista = client.get('/programacao-financeira/lotes', params={'mes': '2109-03'}).text
    assert f'data-testid="marcar-{seq}"' in lista and 'Relatório dos lotes marcados' in lista
    assert 'js/relatorio_lotes.js' in lista
    detalhe = client.get(f'/programacao-financeira/lotes/{seq}').text
    assert f'relatorio-liberacoes?lotes={seq}' in detalhe


def test_pendente_nao_tem_caixa_nem_botao(ilha, client):
    _posicao(_linha())
    seq = _lote((ORGAO, "NE1"), aprovar=False)
    lista = client.get('/programacao-financeira/lotes', params={'mes': '2109-03'}).text
    assert f'data-testid="marcar-{seq}"' not in lista
    assert 'data-testid="relatorio-lote"' not in client.get(f'/programacao-financeira/lotes/{seq}').text


def test_rota_exige_consulta_de_lote(ilha, app):
    """R67: 403 sem lote_documento.consultar."""
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL47A_SEM"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL47A", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        p = Permissao.query.filter_by(cod_permissao="dashboard.exibir").one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        assert tc.get('/programacao-financeira/relatorio-liberacoes', params={'lotes': '1'}).status_code == 403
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
