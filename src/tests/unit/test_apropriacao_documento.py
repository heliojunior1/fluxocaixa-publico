"""Unitários — apropriação do pagamento pelo documento de origem (desembolso
R58–R60; CH-46b1).

Ilha: ano 2109 (relógio em 20/03/2109, plano próprio por monkeypatch),
órgão 974901, rubricas "AL46C …" (2.954.x). Trava pelo caixa desligada (tem
testes próprios). Dados fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
DIA = date(2109, 3, 10)
ORGAO = 974901
_HTML = {'accept': 'text/html'}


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
    from fluxocaixa.services import trava_lote_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    monkeypatch.setattr(trava_lote_service, 'trava_ligada', lambda: False)
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.954", dsc_qualificador="AL46C despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    folha = Qualificador(num_qualificador="2.954.1", dsc_qualificador="AL46C folha", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=desp.seq_qualificador)
    sessao.add_all([folha, Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Apropriação", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.954.1', 'num_ordem_avaliacao': '10'})
    yield {'folha': folha.seq_qualificador}
    _limpar()


def _importar(itens, dia=DIA):
    """itens: (documento, fonte, valor)."""
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    importar_posicao(dia, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=d, cod_fonte=f, cod_natureza="33903900",
                                          dat_emissao="2109-03-01", dat_programacao="2109-03-25", val_documento=v)
                           for d, f, v in itens])


def _aprovar(*documentos):
    from fluxocaixa.services import lote_documento_service as s

    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': d} for d in documentos]), "F")
    s.aprovar(lote.seq_lote_documento)
    return lote.seq_lote_documento


def _pagar(valor, origem=None, dia=date(2109, 3, 15), folha=None):
    from fluxocaixa.domain import PagamentoCreate
    from fluxocaixa.services import pagamento_service

    return pagamento_service.create_pagamento(PagamentoCreate(
        dat_pagamento=dia, cod_orgao=ORGAO, seq_qualificador=folha, val_pagamento=Decimal(valor),
        cod_documento_origem=origem)).seq_pagamento


def _consumo(documento):
    from fluxocaixa.services.liberacao_service import consumo_por_liberacao
    from fluxocaixa.services.pagamento_service import liberacoes_do_documento

    _db().session.expire_all()
    libs = liberacoes_do_documento(ORGAO, documento)
    consumos = consumo_por_liberacao(l.seq_liberacao for l in libs)
    return [consumos.get(l.seq_liberacao, Decimal("0.00")) for l in libs]


def _linhas(seq_pagamento):
    from fluxocaixa.models import PagamentoLiberacao

    _db().session.expire_all()
    return [(l.cod_tipo_evento, l.val_apropriado, l.cod_origem_evento, l.dat_evento)
            for l in PagamentoLiberacao.query.filter_by(seq_pagamento=seq_pagamento)
            .order_by(PagamentoLiberacao.seq_pagamento_liberacao)]


# ---------------------------------------------------------------- automática

def test_pagamento_com_documento_e_apropriado_sozinho(ilha):
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "100")])
    _aprovar("NE1")
    seq = _pagar("30", origem="NE1", folha=ilha['folha'])
    assert _consumo("NE1") == [Decimal("30.00")]
    # data do pagamento, mas nunca antes da liberação (aprovada hoje, 20/03) — revisão M3
    assert _linhas(seq) == [('A', Decimal("30.00"), 'D', date(2109, 3, 20))]
    pagamento_service.sincronizar_pagamento(seq)   # idempotente
    assert len(_linhas(seq)) == 1
    pag = _db().session.get(Pagamento, seq)
    assert pag.seq_fonte_recurso is not None and pag.cod_documento_origem == "NE1"


def test_sem_rubrica_herda_rubrica_e_fonte(ilha):
    from fluxocaixa.models import Pagamento

    _importar([("NE1", "500", "100")])
    _aprovar("NE1")
    from fluxocaixa.domain import PagamentoCreate  # noqa: F401
    from fluxocaixa.models.base import db

    pag = Pagamento(dat_pagamento=date(2109, 3, 15), cod_orgao=ORGAO, val_pagamento=Decimal("10"),
                    cod_documento_origem="NE1", ind_status='A')
    db.session.add(pag)
    db.session.commit()
    from fluxocaixa.services import pagamento_service

    pagamento_service.sincronizar_pagamento(pag.seq_pagamento)
    pag = db.session.get(Pagamento, pag.seq_pagamento)
    assert pag.seq_qualificador == ilha['folha'] and pag.seq_fonte_recurso is not None


def test_pagamento_maior_que_a_liberacao_fica_com_o_resto_sem_apropriar(ilha):
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "100")])
    _aprovar("NE1")
    seq = _pagar("150", origem="NE1", folha=ilha['folha'])
    assert _consumo("NE1") == [Decimal("100.00")]
    assert pagamento_service.consumo_do_pagamento(seq, origem='D') == Decimal("100.00")


def test_documento_com_duas_liberacoes_na_ordem(ilha):
    _importar([("NE1", "500", "60"), ("NE1", "501", "40")])
    _aprovar("NE1")
    _pagar("70", origem="NE1", folha=ilha['folha'])
    assert _consumo("NE1") == [Decimal("60.00"), Decimal("10.00")]


def test_cancelar_reabre_e_e_idempotente(ilha):
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "60"), ("NE1", "501", "40")])
    _aprovar("NE1")
    seq = _pagar("70", origem="NE1", folha=ilha['folha'])
    pagamento_service.cancelar_pagamento(seq, date(2109, 3, 18))
    assert _consumo("NE1") == [Decimal("0.00"), Decimal("0.00")]
    estornos = [l for l in _linhas(seq) if l[0] == 'E']
    assert [(v, d) for _t, v, _o, d in estornos] == [(Decimal("10.00"), date(2109, 3, 18)),
                                                     (Decimal("60.00"), date(2109, 3, 18))]   # mais recente primeiro
    pagamento_service.sincronizar_pagamento(seq)
    assert len(_linhas(seq)) == 4   # nada novo


def test_alterar_valor_ajusta(ilha):
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "100")])
    _aprovar("NE1")
    seq = _pagar("30", origem="NE1", folha=ilha['folha'])
    pagamento_service.alterar_pagamento(seq, val_pagamento=Decimal("10"))
    assert _consumo("NE1") == [Decimal("10.00")]
    pagamento_service.alterar_pagamento(seq, val_pagamento=Decimal("45"))
    assert _consumo("NE1") == [Decimal("45.00")]


def test_excluir_pagamento_ligado_reabre(ilha):
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "100")])
    _aprovar("NE1")
    seq = _pagar("30", origem="NE1", folha=ilha['folha'])
    pagamento_service.excluir_pagamento(seq, confirmado=True)
    assert _consumo("NE1") == [Decimal("0.00")]


def test_pagamento_antes_da_aprovacao_e_sincronizado_na_aprovacao(ilha):
    _importar([("NE1", "500", "100")])
    seq = _pagar("25", origem="NE1", folha=ilha['folha'])
    assert _linhas(seq) == []   # sem liberação ainda: nada
    _aprovar("NE1")
    assert _consumo("NE1") == [Decimal("25.00")]


def test_documento_de_origem_longo_recusa(ilha):
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="O documento de origem tem no máximo 60 caracteres."):
        _pagar("1", origem="x" * 61, folha=ilha['folha'])


def test_anulacao_do_lote_vetada_com_pagamento_pelo_documento(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "500", "100")])
    lote = _aprovar("NE1")
    _pagar("30", origem="NE1", folha=ilha['folha'])
    with pytest.raises(RegraNegocioError, match="Lote com documento já pago"):
        s.anular(lote, "x")


# ---------------------------------------------------------------- proteções

def _manual(ilha, valor="50"):
    """Liberação manual confirmada + pagamento manual apropriado nela."""
    from fluxocaixa.models import AutorizacaoDesembolso
    from fluxocaixa.services import fonte_recurso_service, pagamento_service

    fonte = fonte_recurso_service.obter_ou_criar_pendente("500", ANO)
    lib = AutorizacaoDesembolso(dat_liberacao=DIA, dat_prevista_desembolso=DIA, cod_orgao=ORGAO, seq_qualificador=ilha['folha'],
                    seq_fonte_recurso=fonte.seq_fonte_recurso, val_liberacao=Decimal("100"),
                    cod_natureza_obrigacao='D', cod_situacao='C', ind_status='A')
    _db().session.add(lib)
    _db().session.commit()
    seq = _pagar(valor, folha=ilha['folha'])
    pagamento_service.apropriar_pagamento(seq, [(lib.seq_liberacao, Decimal(valor))])
    return seq, lib.seq_liberacao


def test_estorno_duplo_recusa(ilha):
    from fluxocaixa.models import PagamentoLiberacao
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.services.liberacao_service import consumo_da_liberacao
    from fluxocaixa.services.validacao import RegraNegocioError

    seq, lib = _manual(ilha)
    linha = PagamentoLiberacao.query.filter_by(seq_pagamento=seq, cod_tipo_evento='A').one()
    pagamento_service.estornar_apropriacao(linha.seq_pagamento_liberacao)
    with pytest.raises(RegraNegocioError, match="Esta apropriação já foi estornada."):
        pagamento_service.estornar_apropriacao(linha.seq_pagamento_liberacao)
    assert consumo_da_liberacao(lib) == Decimal("0.00")


def test_linha_pelo_documento_nao_e_estornada_a_mao_e_nao_aceita_manual(ilha):
    from fluxocaixa.models import PagamentoLiberacao
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([("NE1", "500", "100")])
    _aprovar("NE1")
    seq = _pagar("30", origem="NE1", folha=ilha['folha'])
    linha = PagamentoLiberacao.query.filter_by(seq_pagamento=seq).one()
    with pytest.raises(RegraNegocioError, match="acompanha o pagamento e não é estornada manualmente"):
        pagamento_service.estornar_apropriacao(linha.seq_pagamento_liberacao)
    with pytest.raises(RegraNegocioError, match=f"Pagamento ligado ao documento {ORGAO}/NE1: a apropriação é automática."):
        pagamento_service.apropriar_pagamento(seq, [(linha.seq_liberacao, Decimal("1"))])


def test_pagamento_da_carga_nao_se_altera_pela_tela(ilha):
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.services.validacao import RegraNegocioError

    pag = Pagamento(dat_pagamento=DIA, cod_orgao=ORGAO, seq_qualificador=ilha['folha'], val_pagamento=Decimal("5"),
                    cod_origem='A', cod_documento="OP1", ind_status='A')
    _db().session.add(pag)
    _db().session.commit()
    for funcao in (lambda: pagamento_service.alterar_pagamento(pag.seq_pagamento, val_pagamento=Decimal("6")),
                   lambda: pagamento_service.excluir_pagamento(pag.seq_pagamento, confirmado=True)):
        with pytest.raises(RegraNegocioError, match="Pagamento vindo da carga não é alterado nem excluído pela tela."):
            funcao()


def test_numero_do_pagamento_unico_no_orgao(ilha):
    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models import Pagamento

    for _ in range(2):
        _db().session.add(Pagamento(dat_pagamento=DIA, cod_orgao=ORGAO, val_pagamento=Decimal("1"), cod_origem='A',
                                    cod_documento="OP9", ind_status='A'))
    with pytest.raises(IntegrityError):
        _db().session.commit()
    _db().session.rollback()


def test_tela_de_pagamentos_grava_o_documento_de_origem(ilha, client):
    from fluxocaixa.models import Pagamento

    _importar([("NE1", "500", "100")])
    _aprovar("NE1")
    assert 'data-testid="pagamento-documento-origem"' in client.get('/pagamentos').text
    r = client.post('/pagamentos/add', data={'dat_pagamento': '2109-03-15', 'cod_orgao': ORGAO,
                                             'seq_qualificador': ilha['folha'], 'val_pagamento': '12.00',
                                             'dsc_pagamento': 'tela', 'cod_documento_origem': ' NE1 '},
                    follow_redirects=False)
    assert r.status_code == 303
    pag = Pagamento.query.filter_by(cod_orgao=ORGAO, dsc_pagamento='tela').one()
    assert pag.cod_documento_origem == "NE1" and _consumo("NE1") == [Decimal("12.00")]



# ---------------------------------------------------------------- revisão (A1, M1–M6, R4)

def test_manual_e_documento_nunca_passam_do_valor(ilha):
    """A1: o apropriado à mão entra no desejado do documento."""
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "100")])
    seq, lib_manual = _manual(ilha, valor="50")   # pagamento manual de 50, todo apropriado à mão
    from fluxocaixa.models import Pagamento

    _db().session.get(Pagamento, seq).cod_documento_origem = "NE1"
    _db().session.commit()
    _aprovar("NE1")
    assert _consumo("NE1") == [Decimal("0.00")]
    assert pagamento_service.consumo_do_pagamento(seq) == Decimal("50.00")


def test_saldo_reaberto_vai_para_o_outro_pagamento(ilha):
    """M1: cancelar um pagamento re-sincroniza os outros do mesmo documento."""
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "100")])
    _aprovar("NE1")
    a = _pagar("80", origem="NE1", folha=ilha['folha'])
    b = _pagar("50", origem="NE1", folha=ilha['folha'])
    assert pagamento_service.consumo_do_pagamento(b, origem='D') == Decimal("20.00")
    pagamento_service.cancelar_pagamento(a)
    assert pagamento_service.consumo_do_pagamento(b, origem='D') == Decimal("50.00")
    assert _consumo("NE1") == [Decimal("50.00")]


def test_falha_na_sincronizacao_nao_derruba_a_aprovacao(ilha, monkeypatch):
    """M2: o lote fica aprovado e a falha é devolvida/registrada."""
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "100")])
    seq = _pagar("25", origem="NE1", folha=ilha['folha'])

    def quebra(*a, **k):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(pagamento_service, '_sincronizar_documento', quebra)
    _aprovar("NE1")   # não levanta
    assert _consumo("NE1") == [Decimal("0.00")]
    monkeypatch.undo()
    pagamento_service.sincronizar_pagamento(seq)   # o próximo fato acerta
    assert _consumo("NE1") == [Decimal("25.00")]


def test_controle_de_liberacoes_nao_fica_negativo_com_pagamento_anterior(ilha):
    """M3: pagamento de 15/03 citando documento aprovado em 20/03."""
    from fluxocaixa.services import conferencia_desembolso_service as c

    _importar([("NE1", "500", "100")])
    antes = {l['dia']: l['pendente_final'] for l in c.visao_controle(date(2109, 3, 14), date(2109, 3, 20))}
    _pagar("25", origem="NE1", folha=ilha['folha'], dia=date(2109, 3, 15))
    _aprovar("NE1")
    depois = {l['dia']: l['pendente_final'] for l in c.visao_controle(date(2109, 3, 14), date(2109, 3, 20))}
    for dia in (date(2109, 3, 15), date(2109, 3, 19)):
        assert depois[dia] == antes[dia]
    assert depois[date(2109, 3, 20)] - antes[date(2109, 3, 20)] == Decimal("75.00")


def test_trava_ve_o_cancelamento_so_a_partir_da_data_dele(ilha):
    """M4: cancelado em 19/03, o aberto até 17/03 continua sem o valor pago."""
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.services.liberacao_service import saldo_liberado_pendente

    _importar([("NE1", "500", "100")])
    _aprovar("NE1")
    seq = _pagar("30", origem="NE1", folha=ilha['folha'], dia=date(2109, 3, 15))
    pagamento_service.cancelar_pagamento(seq, date(2109, 3, 19))
    assert saldo_liberado_pendente(cod_orgao=ORGAO, ate=date(2109, 3, 17)) == Decimal("70.00")
    assert saldo_liberado_pendente(cod_orgao=ORGAO, ate=date(2109, 3, 19)) == Decimal("100.00")
    assert saldo_liberado_pendente(cod_orgao=ORGAO) == Decimal("100.00")


def test_cancelado_nao_recebe_manual_e_cancelar_de_novo_mantem_a_data(ilha):
    """M5."""
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.services.validacao import RegraNegocioError

    seq, lib = _manual(ilha, valor="10")
    pagamento_service.cancelar_pagamento(seq, date(2109, 3, 16))
    pagamento_service.cancelar_pagamento(seq, date(2109, 3, 18))
    assert _db().session.get(Pagamento, seq).dat_cancelamento == date(2109, 3, 16)
    with pytest.raises(RegraNegocioError, match="Pagamento cancelado não recebe apropriação."):
        pagamento_service.apropriar_pagamento(seq, [(lib, Decimal("1"))])


def test_fonte_herdada_acompanha_o_consumo(ilha):
    """M6: com duas fontes consumidas, sem fonte; cancelado, sem fonte."""
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services import pagamento_service

    _importar([("NE1", "500", "60"), ("NE1", "501", "40")])
    _aprovar("NE1")
    seq = _pagar("30", origem="NE1", folha=ilha['folha'])
    _db().session.expire_all()
    assert _db().session.get(Pagamento, seq).seq_fonte_recurso is not None
    pagamento_service.alterar_pagamento(seq, val_pagamento=Decimal("90"))
    _db().session.expire_all()
    assert _db().session.get(Pagamento, seq).seq_fonte_recurso is None
    pagamento_service.cancelar_pagamento(seq)
    _db().session.expire_all()
    assert _db().session.get(Pagamento, seq).seq_fonte_recurso is None


@pytest.mark.parametrize("valor", ["NaN", "Infinity", "1e400", "10000000000000000"])
def test_valor_fora_do_permitido(ilha, valor):
    """R4: não finito é recusado já no domínio; acima de 16 dígitos, pelo serviço."""
    from pydantic import ValidationError

    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises((RegraNegocioError, ValidationError)):
        _pagar(valor, folha=ilha['folha'])
