"""Lote de documentos em PostgreSQL real (desembolso R38–R46, CH-45a/45b).

- Dois registros com o mesmo documento ao mesmo tempo: o segundo espera a
  trava e, liberado, é recusado com o número do lote do primeiro.
- O índice único parcial (`ind_vivo = 'S'`) é a última linha: recusa o
  segundo lote vivo e deixa passar o documento de lote recusado.

Ano 2210, órgão 974521 — dados fictícios.
"""
import json
import threading
import time
from datetime import date, datetime, timezone

import pytest

DIA = date(2210, 3, 10)
ORGAO = 974521


def _sel(*documentos):
    return json.dumps([{'orgao': ORGAO, 'documento': d} for d in documentos])


@pytest.fixture()
def ilha(app, monkeypatch, relogio_fixo):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import LoteDocumento, LoteDocumentoItem, Orgao
    from fluxocaixa.models.base import db
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    definir_usuario_corrente(1)
    relogio_fixo(datetime(2210, 3, 20, 12, tzinfo=timezone.utc))
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    # a trava pelo caixa (CH-46a) tem testes próprios; aqui o caixa vazio recusaria tudo
    from fluxocaixa.services import trava_lote_service as _trava
    monkeypatch.setattr(_trava, 'trava_ligada', lambda: False)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    from fluxocaixa.models import AutorizacaoDesembolso, LiberacaoEvento

    seqs = [l.seq_liberacao for l in AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
    if seqs:   # rodada anterior interrompida
        LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
        AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
    lotes = [l for (l,) in db.session.query(LoteDocumento.seq_lote_documento).filter_by(num_ano_exercicio=2210)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    if db.session.get(Orgao, ORGAO) is None:
        db.session.add(Orgao(cod_orgao=ORGAO, nom_orgao="Órgão PG lote", ind_status='A'))
    db.session.commit()
    importar_posicao(DIA, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=d, cod_fonte="500",
                                          cod_natureza="339039", dat_emissao="2210-03-01",
                                          dat_programacao="2210-03-12", val_documento="10")
                           for d in ("NE1", "NE2")])


def test_dois_registros_do_mesmo_documento_se_serializam(ilha, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models.base import db
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import ConflitoError

    validou, liberar, resultado = threading.Event(), threading.Event(), {}
    original = s.validar_documentos

    def validar_e_esperar(*args, **kwargs):
        retratos = original(*args, **kwargs)
        if threading.current_thread().name == "A":
            validou.set()
            liberar.wait(15)   # parado dentro da trava, antes de gravar
        return retratos

    monkeypatch.setattr(s, "validar_documentos", validar_e_esperar)

    def registra(nome):
        try:
            definir_usuario_corrente(1)
            resultado[nome] = s.registrar(_sel("NE1"), f"Lote {nome}").seq_lote_documento
        except ConflitoError as exc:
            resultado[nome] = exc.mensagem
        finally:
            db.session.remove()

    a = threading.Thread(target=registra, args=("A",), name="A", daemon=True)
    a.start()
    assert validou.wait(10)
    b = threading.Thread(target=registra, args=("B",), name="B", daemon=True)
    b.start()
    time.sleep(1.0)
    assert "B" not in resultado, "o segundo registro não esperou o primeiro"
    liberar.set()
    a.join(15)
    b.join(15)
    assert isinstance(resultado["A"], int)
    assert resultado["B"] == f"O documento {ORGAO}/NE1 já está no lote {resultado['A']}."


def test_indice_parcial_no_postgresql(ilha, monkeypatch):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import ConflitoError

    primeiro = s.registrar(_sel("NE1"), "Primeiro")
    monkeypatch.setattr(s, "lotes_vivos", lambda chaves: {})   # validação cega: só o índice decide
    with pytest.raises(ConflitoError) as exc:
        s.registrar(_sel("NE2", "NE1"), "Segundo")
    assert exc.value.mensagem == s.MSG_CORRIDA
    s.recusar(primeiro.seq_lote_documento, "Recusa")
    assert s.registrar(_sel("NE1"), "Terceiro").cod_situacao == 'P'   # item não vivo não bloqueia


def test_pendencias_de_rubrica_no_postgresql(ilha, monkeypatch):
    """desembolso R48: a consulta das naturezas do lote (tupla com data no IN)."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import natureza_rubrica_service as n

    monkeypatch.setattr(n, 'regras_em_ordem', lambda: [])
    lote = s.registrar(_sel("NE1", "NE2"), "Pendências")
    assert n.pendencias_do_lote(lote) == {(ORGAO, "NE1"): ["3.3.90.39"], (ORGAO, "NE2"): ["3.3.90.39"]}


def test_aprovar_e_anular_no_postgresql(ilha, monkeypatch):
    """desembolso R49–R52 no PostgreSQL: liberações geradas numa transação,
    consumo agrupado (CASE/SUM) e anulação pelo livro."""
    from fluxocaixa.models import FonteRecurso, AutorizacaoDesembolso, NaturezaRubrica, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services import liberacao_service, qualificador_service
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import natureza_rubrica_service as n

    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: 2210)
    for q in Qualificador.query.filter(Qualificador.num_ano_exercicio == 2210,
                                       Qualificador.dsc_qualificador.like("PG45D%")).all():
        NaturezaRubrica.query.filter_by(cod_rubrica_raiz=q.cod_rubrica_raiz or q.seq_qualificador).delete()
    db.session.commit()
    raiz = Qualificador.query.filter_by(num_ano_exercicio=2210, num_qualificador="2.951").first()
    if raiz is None:
        raiz = Qualificador(num_qualificador="2.951", dsc_qualificador="PG45D despesa", num_ano_exercicio=2210,
                            ind_status='A')
        db.session.add(raiz)
        db.session.flush()
        db.session.add(Qualificador(num_qualificador="2.951.1", dsc_qualificador="PG45D folha",
                                    num_ano_exercicio=2210, ind_status='A', cod_qualificador_pai=raiz.seq_qualificador))
        db.session.commit()
    n.criar({'txt_mascara_natureza': '3390', 'num_rubrica': '2.951.1', 'num_ordem_avaliacao': '10'})
    try:
        lote = s.registrar(_sel("NE1", "NE2"), "PG aprovação")
        s.aprovar(lote.seq_lote_documento)
        db.session.expire_all()
        libs = AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.cod_orgao == ORGAO, AutorizacaoDesembolso.cod_situacao == 'C').all()
        assert len(libs) == 2 and {l.seq_lote_documento_item is not None for l in libs} == {True}
        assert liberacao_service.consumo_por_liberacao(l.seq_liberacao for l in libs) == {}
        s.anular(lote.seq_lote_documento, "PG")
        db.session.expire_all()
        assert {l.cod_situacao for l in AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.cod_orgao == ORGAO)} == {'X'}
    finally:
        from fluxocaixa.models import LiberacaoEvento

        db.session.rollback()
        seqs = [l.seq_liberacao for l in AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
        if seqs:
            LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
            AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
        NaturezaRubrica.query.filter_by(txt_mascara_natureza='3390').delete()
        FonteRecurso.query.filter_by(num_exercicio_vigencia=2210).delete()
        db.session.commit()


def test_componentes_da_trava_no_postgresql(ilha):
    """desembolso R54 no PostgreSQL: as consultas dos componentes (soma com
    coalesce, consumo até a data, posição contábil) rodam e somam o lote."""
    from decimal import Decimal

    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import trava_lote_service as t

    lote = s.registrar(_sel("NE1"), "PG trava")
    c = t.componentes()
    sem = t.componentes(excluir_lote=lote.seq_lote_documento)
    assert c.lotes_pendentes - sem.lotes_pendentes == Decimal("10.00")
    assert isinstance(c.caixa, Decimal) and isinstance(c.liberado_aberto, Decimal)
    assert t.calcular_limite(c, False) == (c.caixa - c.liberado_aberto - c.lotes_pendentes if c.teto is None
                                           else min(c.caixa - c.liberado_aberto - c.lotes_pendentes, c.teto))


def test_apropriacao_pelo_documento_no_postgresql(ilha, monkeypatch):
    """desembolso R59 no PostgreSQL: sincronização (IN de tuplas, trava
    reentrante) e o índice único parcial do número do pagamento."""
    from datetime import date
    from decimal import Decimal

    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models import Pagamento, PagamentoLiberacao
    from fluxocaixa.models.base import db
    from fluxocaixa.services import pagamento_service

    for _ in range(2):
        db.session.add(Pagamento(dat_pagamento=date(2210, 3, 15), cod_orgao=ORGAO, val_pagamento=Decimal("1"),
                                 cod_origem='A', cod_documento="PGOP1", ind_status='A'))
    try:
        db.session.commit()
        raise AssertionError("o índice único parcial não recusou o número repetido")
    except IntegrityError:
        db.session.rollback()
    pag = Pagamento(dat_pagamento=date(2210, 3, 15), cod_orgao=ORGAO, val_pagamento=Decimal("3"),
                    cod_documento_origem="NE1", ind_status='A')
    db.session.add(pag)
    db.session.commit()
    pagamento_service.sincronizar_documentos([(ORGAO, "NE1")])   # sem liberação: nada
    assert PagamentoLiberacao.query.filter_by(seq_pagamento=pag.seq_pagamento).count() == 0
    # com liberação do lote: linhas D gravadas sob a trava (advisory lock) e o
    # cancelamento as estorna
    from fluxocaixa.models import FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento, LoteDocumentoItem, Qualificador
    from fluxocaixa.services import fonte_recurso_service
    from fluxocaixa.services import lote_documento_service as s

    lote = s.registrar(_sel("NE1"), "PG apropriação")
    item = LoteDocumentoItem.query.filter_by(seq_lote_documento=lote.seq_lote_documento).one()
    qual = Qualificador.query.filter(Qualificador.ind_status == 'A').first()
    fonte = fonte_recurso_service.obter_ou_criar_pendente("500", 2210)
    lib = AutorizacaoDesembolso(dat_liberacao=date(2210, 3, 10), dat_prevista_desembolso=date(2210, 3, 10), cod_orgao=ORGAO,
                    seq_qualificador=qual.seq_qualificador, seq_fonte_recurso=fonte.seq_fonte_recurso,
                    val_liberacao=Decimal("10"), cod_natureza_obrigacao='O', cod_situacao='C', ind_status='A',
                    seq_lote_documento_item=item.seq_lote_documento_item)
    db.session.add(lib)
    db.session.commit()
    try:
        pagamento_service.sincronizar_pagamento(pag.seq_pagamento)
        assert pagamento_service.consumo_do_pagamento(pag.seq_pagamento, origem='D') == Decimal("3.00")
        pagamento_service.cancelar_pagamento(pag.seq_pagamento, date(2210, 3, 18))
        assert pagamento_service.consumo_do_pagamento(pag.seq_pagamento, origem='D') == Decimal("0.00")
    finally:
        db.session.rollback()
        PagamentoLiberacao.query.filter_by(seq_pagamento=pag.seq_pagamento).delete()
        LiberacaoEvento.query.filter_by(seq_liberacao=lib.seq_liberacao).delete()
        AutorizacaoDesembolso.query.filter_by(seq_liberacao=lib.seq_liberacao).delete()
        Pagamento.query.filter(Pagamento.cod_orgao == ORGAO).delete()
        FonteRecurso.query.filter_by(num_exercicio_vigencia=2210).delete()
        db.session.commit()


def test_devolucao_no_postgresql(ilha):
    """desembolso R62 no PostgreSQL: soma das devoluções (coalesce) e índice
    único parcial da devolução."""
    from datetime import date
    from decimal import Decimal

    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models import DevolucaoPagamento, Pagamento
    from fluxocaixa.models.base import db
    from fluxocaixa.services.pagamento_service import devolucoes_do_pagamento

    pag = Pagamento(dat_pagamento=date(2210, 3, 15), cod_orgao=ORGAO, val_pagamento=Decimal("30"),
                    cod_documento="PGOPD", cod_origem='A', ind_status='A')
    db.session.add(pag)
    for numero, valor in (("PGDV1", "10"), ("PGDV2", "2.5")):
        db.session.add(DevolucaoPagamento(cod_orgao=ORGAO, cod_documento=numero, cod_documento_pagamento="PGOPD",
                                          dat_devolucao=date(2210, 3, 18), val_devolucao=Decimal(valor), ind_status='A',
                                          dat_inclusao=date(2210, 3, 18)))
    db.session.commit()
    try:
        assert devolucoes_do_pagamento(pag) == (Decimal("12.50"), date(2210, 3, 18))
        db.session.add(DevolucaoPagamento(cod_orgao=ORGAO, cod_documento="PGDV1", dat_devolucao=date(2210, 3, 18),
                                          val_devolucao=Decimal("1"), ind_status='A', dat_inclusao=date(2210, 3, 18)))
        try:
            db.session.commit()
            raise AssertionError("o índice parcial não recusou a devolução repetida")
        except IntegrityError:
            db.session.rollback()
    finally:
        DevolucaoPagamento.query.filter_by(cod_orgao=ORGAO).delete()
        Pagamento.query.filter_by(cod_orgao=ORGAO).delete()
        db.session.commit()


def test_resumo_das_liberacoes_no_postgresql(ilha, monkeypatch):
    """desembolso R67 no PostgreSQL: última posição até a aprovação (subconsulta
    com max e tupla IN) e o pago por item do lote."""
    from io import BytesIO

    from openpyxl import load_workbook

    from fluxocaixa.models import FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento, NaturezaRubrica, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import natureza_rubrica_service as n
    from fluxocaixa.services import qualificador_service
    from fluxocaixa.services.relatorio.liberacoes_planilha import planilha_liberacoes

    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: 2210)
    raiz = Qualificador.query.filter_by(num_ano_exercicio=2210, num_qualificador="2.951").first()
    if raiz is None:
        raiz = Qualificador(num_qualificador="2.951", dsc_qualificador="PG45D despesa", num_ano_exercicio=2210,
                            ind_status='A')
        db.session.add(raiz)
        db.session.flush()
        db.session.add(Qualificador(num_qualificador="2.951.1", dsc_qualificador="PG45D folha",
                                    num_ano_exercicio=2210, ind_status='A', cod_qualificador_pai=raiz.seq_qualificador))
        db.session.commit()
    NaturezaRubrica.query.filter_by(txt_mascara_natureza='3390').delete()
    db.session.commit()
    n.criar({'txt_mascara_natureza': '3390', 'num_rubrica': '2.951.1', 'num_ordem_avaliacao': '10'})
    try:
        lote = s.registrar(_sel("NE1", "NE2"), "PG resumo")
        s.aprovar(lote.seq_lote_documento)
        _nome, conteudo = planilha_liberacoes([str(lote.seq_lote_documento)])
        wb = load_workbook(BytesIO(conteudo))
        dados = [[c.value for c in linha] for linha in wb["dados"].iter_rows(min_row=2)]
        assert [(l[3], l[18], l[20]) for l in dados] == [("NE1", 10, 10), ("NE2", 10, 10)]
        assert [c.value for c in wb["Total por Órgão"][2]] == [f"{ORGAO} Órgão PG lote", 20, 20]
    finally:
        db.session.rollback()
        seqs = [l.seq_liberacao for l in AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
        if seqs:
            LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
            AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
        NaturezaRubrica.query.filter_by(txt_mascara_natureza='3390').delete()
        FonteRecurso.query.filter_by(num_exercicio_vigencia=2210).delete()
        db.session.commit()


def test_remessa_no_postgresql(ilha, monkeypatch):
    """desembolso R70–R73 no PostgreSQL: remessa na transação da aprovação,
    índices únicos parciais (layout ativo, remessa ativa), troca de modo e
    anulação."""
    import json as _json

    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models import (FonteRecurso, LayoutRemessa, AutorizacaoDesembolso, LiberacaoEvento, NaturezaRubrica,
                                   Qualificador, RemessaLote, RemessaLoteLinha, RemessaLoteLinhaItem)
    from fluxocaixa.models.base import db
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import natureza_rubrica_service as n
    from fluxocaixa.services import qualificador_service, remessa_service

    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: 2210)
    raiz = Qualificador.query.filter_by(num_ano_exercicio=2210, num_qualificador="2.951").first()
    if raiz is None:
        raiz = Qualificador(num_qualificador="2.951", dsc_qualificador="PG45D despesa", num_ano_exercicio=2210,
                            ind_status='A')
        db.session.add(raiz)
        db.session.flush()
        db.session.add(Qualificador(num_qualificador="2.951.1", dsc_qualificador="PG45D folha",
                                    num_ano_exercicio=2210, ind_status='A', cod_qualificador_pai=raiz.seq_qualificador))
        db.session.commit()
    NaturezaRubrica.query.filter_by(txt_mascara_natureza='3390').delete()
    outros = [l.seq_layout_remessa for l in LayoutRemessa.query.filter_by(ind_status='A')]
    LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'I'})
    db.session.commit()
    n.criar({'txt_mascara_natureza': '3390', 'num_rubrica': '2.951.1', 'num_ordem_avaliacao': '10'})
    lote = None
    try:
        remessa_service.gravar_layout({'nom_layout': 'PG47B', 'nom_aba': 'Remessa', 'agrupamento': 'orgao',
                                       'colunas': _json.dumps([{'titulo': 'Doc', 'conteudo': '{documento}',
                                                                'conteudo_agrupado': '{documentos}'},
                                                               {'titulo': 'Valor', 'tipo': 'N',
                                                                'conteudo': '{valor}'}])})
        db.session.add(LayoutRemessa(nom_layout='PG47B dup', nom_aba='R', json_colunas='[]', json_agrupamento='[]',
                                     ind_status='A'))
        try:
            db.session.commit()
            raise AssertionError("o índice parcial aceitou dois layouts ativos")
        except IntegrityError:
            db.session.rollback()
        lote = s.registrar(_sel("NE1", "NE2"), "PG remessa")
        s.aprovar(lote.seq_lote_documento)
        assert remessa_service.baixar(lote.seq_lote_documento, 'I').aviso is None
        assert remessa_service.baixar(lote.seq_lote_documento, 'A').aviso is not None
        s.anular_documento(lote.seq_lote_documento, ORGAO, "NE2", "PG anulação")
        db.session.expire_all()
        ativa = RemessaLote.query.filter_by(seq_lote_documento=lote.seq_lote_documento, ind_status='A').one()
        assert (ativa.num_versao, ativa.cod_modo) == (3, 'A')
        assert [_json.loads(l.json_campos)['documentos'] for l in ativa.linhas] == ["NE1"]
    finally:
        db.session.rollback()
        if lote is not None:
            linhas = [l for (l,) in db.session.query(RemessaLoteLinha.seq_remessa_lote_linha)
                      .filter_by(seq_lote_documento=lote.seq_lote_documento)]
            if linhas:
                RemessaLoteLinhaItem.query.filter(RemessaLoteLinhaItem.seq_remessa_lote_linha.in_(linhas)).delete(
                    synchronize_session=False)
            RemessaLoteLinha.query.filter_by(seq_lote_documento=lote.seq_lote_documento).delete()
            RemessaLote.query.filter_by(seq_lote_documento=lote.seq_lote_documento).delete()
        LayoutRemessa.query.filter(LayoutRemessa.nom_layout.like('PG47B%')).delete(synchronize_session=False)
        LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'A'})
        seqs = [l.seq_liberacao for l in AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
        if seqs:
            LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
            AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
        NaturezaRubrica.query.filter_by(txt_mascara_natureza='3390').delete()
        FonteRecurso.query.filter_by(num_exercicio_vigencia=2210).delete()
        db.session.commit()


def test_confirmacao_e_expiracao_no_postgresql(ilha, monkeypatch, relogio_fixo):
    """desembolso R74–R76 no PostgreSQL: casamento (joins da remessa ativa),
    expiração (data e hora da aprovação contra o corte), índice parcial da
    liberação da origem e a recusa na aprovação."""
    import json as _json
    from decimal import Decimal
    from types import SimpleNamespace

    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.models import (FonteRecurso, LayoutRemessa, AutorizacaoDesembolso, LiberacaoEvento, LiberacaoOrigem,
                                   NaturezaRubrica, ParametroDesembolso, Qualificador, RemessaLote, RemessaLoteLinha,
                                   RemessaLoteLinhaItem)
    from fluxocaixa.models.base import db
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import natureza_rubrica_service as n
    from fluxocaixa.services import qualificador_service, remessa_service
    from fluxocaixa.services.liberacao_origem_service import importar_liberacoes_origem
    from fluxocaixa.services.validacao import ConflitoError

    def carregar(*linhas):
        importar_liberacoes_origem(SimpleNamespace(seq_fonte_extracao=None), [LinhaExtraida(
            cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=Decimal(0),
            cod_documento=d, documento={'cod_orgao': str(ORGAO), 'num_registro_liberacao': r, 'dat_registro_liberacao': "2210-03-19",
                                        'val_registro_liberacao': v}) for r, d, v in linhas])
        db.session.commit()

    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: 2210)
    raiz = Qualificador.query.filter_by(num_ano_exercicio=2210, num_qualificador="2.951").first()
    if raiz is None:
        raiz = Qualificador(num_qualificador="2.951", dsc_qualificador="PG45D despesa", num_ano_exercicio=2210,
                            ind_status='A')
        db.session.add(raiz)
        db.session.flush()
        db.session.add(Qualificador(num_qualificador="2.951.1", dsc_qualificador="PG45D folha",
                                    num_ano_exercicio=2210, ind_status='A', cod_qualificador_pai=raiz.seq_qualificador))
        db.session.commit()
    NaturezaRubrica.query.filter_by(txt_mascara_natureza='3390').delete()
    LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO).delete()
    outros = [l.seq_layout_remessa for l in LayoutRemessa.query.filter_by(ind_status='A')]
    LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'I'})
    db.session.commit()
    n.criar({'txt_mascara_natureza': '3390', 'num_rubrica': '2.951.1', 'num_ordem_avaliacao': '10'})
    lotes = []
    try:
        remessa_service.gravar_layout({'nom_layout': 'PG47C', 'nom_aba': 'Remessa', 'agrupamento': 'orgao',
                                       'colunas': _json.dumps([{'titulo': 'Doc', 'conteudo': '{documento}',
                                                                'conteudo_agrupado': '{documentos}'}])})
        lote = s.registrar(_sel("NE1"), "PG confirmação")
        lotes.append(lote.seq_lote_documento)
        s.aprovar(lote.seq_lote_documento)
        carregar(("R1", "NE1", "10"))
        db.session.expire_all()
        linha = RemessaLote.query.filter_by(seq_lote_documento=lote.seq_lote_documento, ind_status='A').one().linhas[0]
        assert (linha.cod_situacao, linha.cod_registro_origem) == ('C', "R1")
        db.session.add(LiberacaoOrigem(num_ano_exercicio=2210, cod_orgao=ORGAO, cod_registro="R1", cod_documento="NE1",
                                       dat_registro=DIA, val_registro=Decimal("1"), ind_status='A', dat_inclusao=DIA))
        try:
            db.session.commit()
            raise AssertionError("o índice parcial aceitou o registro repetido")
        except IntegrityError:
            db.session.rollback()
        carregar(("R9", "NE2", "10"))
        outro = s.registrar(_sel("NE2"), "PG por fora")
        lotes.append(outro.seq_lote_documento)
        try:
            s.aprovar(outro.seq_lote_documento)
            raise AssertionError("aprovou documento liberado por fora")
        except ConflitoError as exc:
            assert "registro R9" in exc.mensagem
        LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO, cod_registro="R9").delete()
        db.session.commit()
        s.aprovar(outro.seq_lote_documento)
        relogio_fixo(datetime(2210, 3, 30, 12, tzinfo=timezone.utc))
        carregar()
        db.session.expire_all()
        linha = RemessaLote.query.filter_by(seq_lote_documento=outro.seq_lote_documento, ind_status='A').one().linhas[0]
        assert (linha.cod_situacao, linha.dat_expiracao) == ('E', date(2210, 3, 30))
    finally:
        db.session.rollback()
        LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO).delete()
        for seq in lotes:
            linhas = [l for (l,) in db.session.query(RemessaLoteLinha.seq_remessa_lote_linha)
                      .filter_by(seq_lote_documento=seq)]
            if linhas:
                RemessaLoteLinhaItem.query.filter(RemessaLoteLinhaItem.seq_remessa_lote_linha.in_(linhas)).delete(
                    synchronize_session=False)
            RemessaLoteLinha.query.filter_by(seq_lote_documento=seq).delete()
            RemessaLote.query.filter_by(seq_lote_documento=seq).delete()
        LayoutRemessa.query.filter(LayoutRemessa.nom_layout.like('PG47C%')).delete(synchronize_session=False)
        LayoutRemessa.query.filter(LayoutRemessa.seq_layout_remessa.in_(outros or [-1])).update({'ind_status': 'A'})
        ParametroDesembolso.query.filter_by(cod_parametro='PRAZO_REMESSA_DIAS').delete()
        seqs = [l.seq_liberacao for l in AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.cod_orgao == ORGAO)]
        if seqs:
            LiberacaoEvento.query.filter(LiberacaoEvento.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
            AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_liberacao.in_(seqs)).delete(synchronize_session=False)
        NaturezaRubrica.query.filter_by(txt_mascara_natureza='3390').delete()
        FonteRecurso.query.filter_by(num_exercicio_vigencia=2210).delete()
        db.session.commit()


def test_painel_da_programacao_no_postgresql(ilha, monkeypatch):
    """desembolso R78–R82 no PostgreSQL: fila sem outra conta (tupla NOT IN +
    GROUP BY), em lote vivo da posição e o pago menos as devoluções (junção +
    coalesce)."""
    from decimal import Decimal

    from fluxocaixa.models import DevolucaoPagamento, DocumentoPagar, Pagamento
    from fluxocaixa.models.base import db
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import trava_lote_service
    from fluxocaixa.services.painel_programacao_service import painel

    monkeypatch.setattr(trava_lote_service, '_caixa', lambda dia: (Decimal("40.00"), "PG", []))
    DocumentoPagar.query.filter_by(cod_orgao=ORGAO, cod_documento="NE2").update({'ind_outra_conta': 'S'})
    db.session.add_all([
        Pagamento(dat_pagamento=date(2210, 3, 5), cod_orgao=ORGAO, val_pagamento=Decimal("30"), cod_documento="PGP1",
                  cod_origem='M', ind_status='A'),
        DevolucaoPagamento(cod_orgao=ORGAO, cod_documento="PGD1", cod_documento_pagamento="PGP1",
                           dat_devolucao=date(2210, 3, 6), val_devolucao=Decimal("4.5"), ind_status='A',
                           dat_inclusao=date(2210, 3, 6))])
    db.session.commit()
    try:
        s.registrar(_sel("NE1"), "PG painel")
        p = painel("2210-03")
        assert (p.total, p.quantidade, p.pendente, p.quantidade_pendente) == (Decimal("10.00"), 1, Decimal("0"), 0)
        assert p.cobertura == Decimal("400.0")
        from fluxocaixa.services.painel_programacao_service import pago_no_mes

        assert pago_no_mes(date(2210, 3, 1), date(2210, 3, 19)) == Decimal("25.50")
    finally:
        db.session.rollback()
        DevolucaoPagamento.query.filter_by(cod_orgao=ORGAO).delete()
        Pagamento.query.filter_by(cod_orgao=ORGAO).delete()
        db.session.commit()


def test_divida_e_credores_no_postgresql(ilha, monkeypatch):
    """desembolso R83/R85 no PostgreSQL: dívida agregada (CASE com sinal,
    agrupamento por expressão booleana do exercício) e credores (contagem
    distinta de órgão/documento por cast e concatenação)."""
    from decimal import Decimal

    from fluxocaixa.models import ExecucaoEvento, ExecucaoOrcamentaria, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.execucao_orcamentaria_service import divida_por_orgao_e_fonte
    from fluxocaixa.services.painel_programacao_service import maiores_credores

    folha = Qualificador.query.filter_by(num_ano_exercicio=2210).first()
    if folha is None:
        folha = Qualificador(num_qualificador="2.948", dsc_qualificador="PG48B folha", num_ano_exercicio=2210,
                             ind_status='A')
        db.session.add(folha)
        db.session.flush()
    criados = []
    try:
        for numero, ano, valor, pai in (("PGL1", 2209, "100", None), ("PGL2", 2210, "50", None)):
            doc = ExecucaoOrcamentaria(cod_estagio='L', num_documento=numero, num_ano=ano, cod_orgao=ORGAO,
                                       seq_qualificador=folha.seq_qualificador, dat_documento=date(ano, 1, 10),
                                       ind_status='A')
            db.session.add(doc)
            db.session.flush()
            criados.append(doc.seq_execucao)
            db.session.add(ExecucaoEvento(seq_execucao=doc.seq_execucao, cod_tipo_evento='I', val_evento=Decimal(valor),
                                          dat_evento=date(ano, 2, 1), ind_status='A'))
        pg = ExecucaoOrcamentaria(cod_estagio='P', num_documento="PGP1", num_ano=2209, cod_orgao=ORGAO,
                                  seq_qualificador=folha.seq_qualificador, seq_documento_pai=criados[0],
                                  dat_documento=date(2209, 3, 1), ind_status='A')
        db.session.add(pg)
        db.session.flush()
        criados.append(pg.seq_execucao)
        db.session.add_all([ExecucaoEvento(seq_execucao=pg.seq_execucao, cod_tipo_evento='I', val_evento=Decimal("40"),
                                           dat_evento=date(2209, 3, 1), ind_status='A'),
                            ExecucaoEvento(seq_execucao=pg.seq_execucao, cod_tipo_evento='A', val_evento=Decimal("10"),
                                           dat_evento=date(2209, 3, 2), ind_status='A')])
        db.session.commit()
        d = divida_por_orgao_e_fonte(2210, date(2210, 3, 19))
        assert (d.por_chave[(ORGAO, None)], d.exercicio >= Decimal("50.00")) == (Decimal("120.00"), True)
        credores = maiores_credores(DIA)
        assert credores and credores[0].quantidade >= 1
    finally:
        db.session.rollback()
        ExecucaoEvento.query.filter(ExecucaoEvento.seq_execucao.in_(criados or [-1])).delete(synchronize_session=False)
        for seq in reversed(criados):
            ExecucaoOrcamentaria.query.filter_by(seq_execucao=seq).delete()
        db.session.commit()


def test_desconsiderar_registro_no_postgresql(ilha):
    """desembolso R90 no PostgreSQL: FOR UPDATE do registro sob a trava e o
    CHECK da marca (migração 0083)."""
    from decimal import Decimal

    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models import LiberacaoOrigem
    from fluxocaixa.models.base import db
    from fluxocaixa.services import liberacao_origem_service as lo

    o = LiberacaoOrigem(num_ano_exercicio=2210, cod_orgao=ORGAO, cod_registro="PGR9", cod_documento="NE2",
                        dat_registro=DIA, val_registro=Decimal("1"), ind_status='A', dat_inclusao=DIA)
    db.session.add(o)
    db.session.commit()
    try:
        assert lo.registros_por_fora([(ORGAO, "NE2")], 2210) == {(ORGAO, "NE2"): "PGR9"}
        lo.desconsiderar(o.seq_liberacao_origem, "Estornado")
        assert lo.registros_por_fora([(ORGAO, "NE2")], 2210) == {}
        o = db.session.get(LiberacaoOrigem, o.seq_liberacao_origem)
        o.ind_desconsiderado = 'X'
        try:
            db.session.commit()
            raise AssertionError("o CHECK aceitou a marca inválida")
        except IntegrityError:
            db.session.rollback()
    finally:
        db.session.rollback()
        LiberacaoOrigem.query.filter_by(cod_orgao=ORGAO).delete()
        db.session.commit()


def test_beneficiario_repasse_no_postgresql(ilha):
    """desembolso R92 no PostgreSQL: índices únicos parciais por órgão e por
    rubrica (migração 0084) e os CHECKs de grupo e referência."""
    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models import BeneficiarioRepasse
    from fluxocaixa.models.base import db

    def novo(raiz, grupo='P', referencia='S', status='A'):
        return BeneficiarioRepasse(nom_beneficiario="PG49A", cod_orgao=ORGAO, cod_rubrica_raiz=raiz,
                                   cod_grupo=grupo, ind_referencia=referencia, ind_status=status, dat_inclusao=DIA)

    try:
        db.session.add(novo(-9101))
        db.session.commit()
        from fluxocaixa.models import Orgao

        if db.session.get(Orgao, ORGAO + 1) is None:
            db.session.add(Orgao(cod_orgao=ORGAO + 1, nom_orgao="Órgão PG dois", ind_status='A'))
            db.session.commit()
        outro_orgao = novo(-9101)   # mesma raiz em OUTRO órgão: só o índice da rubrica barra
        outro_orgao.cod_orgao = ORGAO + 1
        for duplicado in (novo(-9102), outro_orgao):
            db.session.add(duplicado)
            try:
                db.session.commit()
                raise AssertionError("o índice parcial aceitou o beneficiário repetido")
            except IntegrityError:
                db.session.rollback()
        db.session.add(novo(-9101, status='I'))
        db.session.commit()
        for invalido in (novo(-9103, grupo='X', status='I'), novo(-9104, referencia='Z', status='I')):
            db.session.add(invalido)
            try:
                db.session.commit()
                raise AssertionError("o CHECK aceitou valor inválido")
            except IntegrityError:
                db.session.rollback()
    finally:
        db.session.rollback()
        BeneficiarioRepasse.query.filter_by(cod_orgao=ORGAO).delete()
        db.session.commit()


def test_repasse_mensal_no_postgresql(ilha):
    """desembolso R94 no PostgreSQL: gravação idempotente com o índice único
    parcial (ano, mês, beneficiário) e o CHECK do mês (migração 0085)."""
    from decimal import Decimal

    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models import BeneficiarioRepasse, RepasseMensal
    from fluxocaixa.models.base import db
    from fluxocaixa.services.repasse_service import gravar_repasses

    b = BeneficiarioRepasse(nom_beneficiario="PG49B", cod_orgao=ORGAO, cod_rubrica_raiz=-9201, cod_grupo='P',
                            ind_referencia='S', ind_status='A', dat_inclusao=DIA)
    db.session.add(b)
    db.session.commit()
    try:
        chave = (3, b.seq_beneficiario_repasse)
        assert gravar_repasses(2210, {chave: Decimal("10")}, 'M').incluidas == 1
        db.session.commit()
        r = gravar_repasses(2210, {chave: Decimal("12")}, 'M')
        db.session.commit()
        assert (r.alteradas, r.mantidas) == (1, 0)
        assert gravar_repasses(2210, {chave: Decimal("12")}, 'M').mantidas == 1
        db.session.add(RepasseMensal(num_ano=2210, num_mes=13, seq_beneficiario_repasse=b.seq_beneficiario_repasse,
                                     val_repasse=Decimal("1"), cod_origem='M', ind_status='I', dat_inclusao=DIA))
        try:
            db.session.commit()
            raise AssertionError("o CHECK aceitou o mês 13")
        except IntegrityError:
            db.session.rollback()
    finally:
        db.session.rollback()
        RepasseMensal.query.filter_by(seq_beneficiario_repasse=b.seq_beneficiario_repasse).delete()
        BeneficiarioRepasse.query.filter_by(seq_beneficiario_repasse=b.seq_beneficiario_repasse).delete()
        db.session.commit()


def test_dotacao_pela_raiz_no_postgresql(ilha):
    """desembolso R99 no PostgreSQL: agregação pela raiz (coalesce no GROUP BY)
    e CASE da redução."""
    from decimal import Decimal

    from fluxocaixa.models import CreditoAdicional, Dotacao, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.dotacao_service import atualizada_por_raiz

    q = Qualificador(num_qualificador="2.942.9", dsc_qualificador="PG49C folha", num_ano_exercicio=2210,
                     ind_status='A')
    db.session.add(q)
    db.session.flush()
    d = Dotacao(num_ano=2210, seq_qualificador=q.seq_qualificador, val_dotacao_inicial=Decimal("1200"), ind_status='A')
    db.session.add(d)
    db.session.flush()
    db.session.add_all([CreditoAdicional(seq_dotacao=d.seq_dotacao, cod_tipo_credito=t, val_credito=Decimal(v),
                                         dat_credito=DIA, dsc_referencia_ato="PG", ind_status='A')
                        for t, v in (('S', "600"), ('R', "100"))])
    db.session.commit()
    try:
        item = atualizada_por_raiz(2210, {q.seq_qualificador})[q.seq_qualificador]
        assert (item.creditos, item.reducoes, item.atualizada) == (Decimal("600"), Decimal("100"), Decimal("1700.00"))
    finally:
        db.session.rollback()
        CreditoAdicional.query.filter_by(seq_dotacao=d.seq_dotacao).delete()
        Dotacao.query.filter_by(seq_dotacao=d.seq_dotacao).delete()
        Qualificador.query.filter_by(seq_qualificador=q.seq_qualificador).delete()
        db.session.commit()


def test_repasse_fora_do_pago_no_postgresql(ilha):
    """desembolso R102 no PostgreSQL: subconsulta pela raiz (coalesce IN) e
    pagamento sem rubrica mantido."""
    from decimal import Decimal

    from fluxocaixa.models import Pagamento, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.painel_programacao_service import pago_no_mes

    q = Qualificador(num_qualificador="2.939.9", dsc_qualificador="PG49E folha", num_ano_exercicio=2210,
                     ind_status='A')
    db.session.add(q)
    db.session.flush()
    db.session.add_all([Pagamento(dat_pagamento=date(2210, 3, 5), cod_orgao=ORGAO, val_pagamento=Decimal(v),
                                  cod_documento=n, seq_qualificador=s, cod_origem='M', ind_status='A')
                        for n, v, s in (("PGR1", "100", q.seq_qualificador), ("PGR2", "30", None))])
    db.session.commit()
    try:
        total = pago_no_mes(date(2210, 3, 1), date(2210, 3, 19))
        assert total - pago_no_mes(date(2210, 3, 1), date(2210, 3, 19), {q.seq_qualificador}) == Decimal("100.00")
    finally:
        db.session.rollback()
        Pagamento.query.filter_by(cod_orgao=ORGAO).delete()
        Qualificador.query.filter_by(seq_qualificador=q.seq_qualificador).delete()
        db.session.commit()


def test_segregacao_por_participante_no_postgresql(ilha):
    """desembolso R50/R103 (CH-59): quem incluiu documento não aprova; a
    trilha do parâmetro guarda a HORA (coluna DateTime da 0086)."""
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.models.base import db
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        s.definir_segregacao(True)
        lote = s.registrar(_sel("NE1"), "PG segregação")
        definir_usuario_corrente(2)
        s.incluir(lote.seq_lote_documento, _sel("NE2"))
        with pytest.raises(RegraNegocioError, match="registrou ou alterou o lote"):
            s.aprovar(lote.seq_lote_documento)
        definir_usuario_corrente(1)
        ativas = ParametroDesembolso.query.filter_by(cod_parametro='EXIGIR_SEGREGACAO_LOTE', ind_status='A').all()
        assert len(ativas) == 1
        vigente = ativas[0]
        assert vigente.dat_registro == datetime(2210, 3, 20, 9, 0)
        assert s.situacao_segregacao().texto.endswith(" em 20/03/2210 09:00")
    finally:
        db.session.rollback()
        definir_usuario_corrente(1)
        s.definir_segregacao(False)
