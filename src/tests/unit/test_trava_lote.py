"""Unitários — trava do lote pelo caixa (desembolso R54–R57; CH-46a).

Ilha: ano 2109 (relógio em 20/03/2109, plano próprio por monkeypatch),
órgão 974801, rubricas "AL46A …" (2.952.x), conta bancária 974801/1.
Dados fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
DIA = date(2109, 3, 10)
VESPERA = date(2109, 3, 19)
ORGAO = 974801
_HTML = {'accept': 'text/html'}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DomicilioBancario, DocumentoPagar, FonteRecurso, AutorizacaoDesembolso, LiberacaoEvento,
                                   LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento,
                                   PagamentoLiberacao, ParametroDesembolso, PosicaoContabilConta, PosicaoDocumento,
                                   Qualificador, PosicaoFundo)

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
    ParametroDesembolso.query.filter(ParametroDesembolso.cod_parametro.in_(
        ['EXIGIR_SEGREGACAO_LOTE', 'TRAVAR_LOTE_PELO_CAIXA'])).delete(synchronize_session=False)
    # CH-59: sem parâmetro a segregação VALE — a limpeza regrava desligada, senão
    # os testes seguintes (que aprovam com o mesmo usuário) herdariam ligada
    sessao.add(ParametroDesembolso(cod_parametro='EXIGIR_SEGREGACAO_LOTE', val_parametro=0, ind_status='A'))
    PosicaoContabilConta.query.filter(PosicaoContabilConta.cod_banco == '974').delete(synchronize_session=False)
    conta = DomicilioBancario.query.filter_by(cod_banco='974', num_agencia='974801', num_conta='1').first()
    if conta is not None:
        PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta).delete(synchronize_session=False)
        sessao.delete(conta)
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
    from fluxocaixa.models import DomicilioBancario, Orgao, Qualificador
    from fluxocaixa.services import (classificacao_conta_service, classificacao_obrigacao_service,
                                     documento_pagar_service, qualificador_service)
    from fluxocaixa.services import natureza_rubrica_service as n

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.952", dsc_qualificador="AL46A despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    folha = Qualificador(num_qualificador="2.952.1", dsc_qualificador="AL46A folha", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=desp.seq_qualificador)
    sessao.add(folha)
    conta = DomicilioBancario(cod_banco='974', num_agencia='974801', num_conta='1', dsc_conta="Conta AL46A",
                          ind_status='A')
    sessao.add_all([conta, Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Trava", ind_status='A')])
    sessao.commit()
    # o caixa é só o da conta da ilha (o grupo padrão do DFC pode ter outras)
    seq_conta = conta.seq_conta
    monkeypatch.setattr(classificacao_conta_service, 'contas_do_filtro_de_saldo', lambda g, c: (None, {seq_conta}))
    monkeypatch.setattr(classificacao_conta_service, 'contas_ativas_do_tipo', lambda sigla: [])
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.952.1', 'num_ordem_avaliacao': '10'})
    # o "liberado em aberto" é global: na suíte inteira, outras ilhas deixam
    # liberações confirmadas — aqui só contam as do órgão da ilha
    from fluxocaixa.services import liberacao_service
    _pendente = liberacao_service.saldo_liberado_pendente
    monkeypatch.setattr(liberacao_service, 'saldo_liberado_pendente',
                        lambda **kw: _pendente(**{'cod_orgao': ORGAO, **kw}))
    yield {'conta': seq_conta, 'folha': folha.seq_qualificador}
    _limpar()


def _saldo(ilha, valor, dia=VESPERA):
    from fluxocaixa.services.fundo_service import garantir_fundo_geral
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    gravar_saldo(ilha['conta'], garantir_fundo_geral().seq_fundo, dia, Decimal(valor))


def _importar(itens, dia=DIA):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    importar_posicao(dia, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=d, cod_fonte="500", cod_natureza="33903900",
                                          dat_emissao="2109-03-01", dat_programacao="2109-03-25",
                                          val_documento=v) for d, v in itens])


def _sel(*documentos):
    return json.dumps([{'orgao': ORGAO, 'documento': d} for d in documentos])


def _lote(seq):
    from fluxocaixa.models import LoteDocumento

    _db().session.expire_all()
    return _db().session.get(LoteDocumento, seq)


# ---------------------------------------------------------------- fórmula

@pytest.mark.parametrize("caixa, aberto, pendentes, obrig, teto, desconta, esperado", [
    ("1000", "200", "100", "300", None, True, "400.00"),
    ("1000", "200", "100", "300", None, False, "700.00"),
    ("1000", "200", "100", "300", "350", True, "350.00"),     # teto abaixo do limite
    ("1000", "200", "100", "300", "900", False, "700.00"),    # teto acima: não muda
    ("100", "200", "0", "0", None, False, "-100.00"),
])
def test_calcular_limite(caixa, aberto, pendentes, obrig, teto, desconta, esperado):
    from fluxocaixa.services.trava_lote_service import Componentes, calcular_limite

    c = Componentes(VESPERA, 'POSICAO', Decimal(caixa), Decimal(teto) if teto else None, Decimal(aberto),
                    Decimal(pendentes), Decimal(obrig))
    assert calcular_limite(c, desconta) == Decimal(esperado)


def test_mensagem_da_recusa():
    from fluxocaixa.services.trava_lote_service import Componentes, msg_excede

    c = Componentes(VESPERA, 'POSICAO', Decimal("1000"), None, Decimal("200"), Decimal("100"), Decimal("300"))
    assert msg_excede(Decimal("500"), Decimal("400"), c, True) == (
        "Lote de R$ 500,00 excede o limite de R$ 400,00 (caixa do banco R$ 1.000,00 - liberado em aberto "
        "R$ 200,00 - lotes pendentes R$ 100,00 - obrigatórias pendentes fora do lote R$ 300,00) na posição "
        "de 19/03/2109.")
    c.teto = Decimal("50")
    assert msg_excede(Decimal("60"), Decimal("50"), c, False) == (
        "Lote de R$ 60,00 excede o limite de R$ 50,00 (caixa do banco R$ 1.000,00 - liberado em aberto "
        "R$ 200,00 - lotes pendentes R$ 100,00, teto da conta única R$ 50,00) na posição de 19/03/2109.")


def test_data_de_referencia(ilha):
    from fluxocaixa.services.trava_lote_service import data_de_referencia

    assert data_de_referencia() == VESPERA
    assert data_de_referencia(date(2109, 2, 10)) == date(2109, 2, 28)   # mês encerrado: último dia
    assert data_de_referencia(date(2109, 3, 5)) == VESPERA                 # mês corrente: a véspera
    assert data_de_referencia(date(2108, 12, 1)) == date(2108, 12, 31)


# ---------------------------------------------------------------- componentes

def test_caixa_da_vespera_e_avisos(ilha):
    from fluxocaixa.services import trava_lote_service as t

    c = t.componentes()
    assert (c.caixa, c.data_referencia) == (Decimal("0.00"), VESPERA)
    assert c.avisos == ["Sem posição bancária em 19/03/2109: o caixa foi considerado zero."]
    _saldo(ilha, "1234.56")
    c = t.componentes()
    assert (c.caixa, c.avisos) == (Decimal("1234.56"), [])


def test_caixa_de_sexta_vale_no_fim_de_semana(ilha, relogio_fixo):
    """D-1 de calendário: segunda-feira olha domingo, que herda a posição de sexta."""
    from fluxocaixa.services import trava_lote_service as t

    _saldo(ilha, "500", dia=date(2109, 3, 15))   # sexta-feira
    relogio_fixo(datetime(2109, 3, 18, 12, tzinfo=timezone.utc))   # segunda-feira
    c = t.componentes()
    assert (c.data_referencia, c.caixa) == (date(2109, 3, 17), Decimal("500.00"))


def test_mes_encerrado_usa_o_ultimo_dia(ilha):
    from fluxocaixa.services import trava_lote_service as t

    _saldo(ilha, "300", dia=date(2109, 2, 28))
    _saldo(ilha, "900")
    assert t.componentes(corte=date(2109, 2, 1)).caixa == Decimal("300.00")
    assert t.componentes().caixa == Decimal("900.00")


def test_teto_da_conta_unica(ilha, monkeypatch):
    from fluxocaixa.models import DomicilioBancario, PosicaoContabilConta
    from fluxocaixa.services import classificacao_conta_service
    from fluxocaixa.services import trava_lote_service as t

    conta = _db().session.get(DomicilioBancario, ilha['conta'])
    monkeypatch.setattr(classificacao_conta_service, 'contas_ativas_do_tipo', lambda sigla: [conta])
    assert t.componentes().teto is None
    for dia, fonte, total in ((date(2109, 3, 18), "500", "70"), (date(2109, 3, 18), "501", "30"),
                              (date(2109, 3, 10), "500", "999"), (date(2109, 3, 20), "500", "1")):
        _db().session.add(PosicaoContabilConta(dat_posicao=dia, cod_banco='974', num_agencia='974801', num_conta='1',
                                               cod_fonte=fonte, val_conta_corrente=Decimal(total),
                                               val_aplicacao=Decimal(0), val_total=Decimal(total), ind_status='A',
                                               dat_inclusao=dia))
    _db().session.commit()
    assert t.componentes().teto == Decimal("100.00")   # a última data ATÉ a véspera, somando as fontes
    monkeypatch.setattr(classificacao_conta_service, 'contas_ativas_do_tipo', lambda sigla: [conta, conta])
    assert t.componentes().teto is None   # mais de uma conta única: sem teto


def test_liberado_em_aberto_ate_a_vespera(ilha):
    """Consumo pela data do PAGAMENTO até a véspera (revisão M2): o pago em
    D-3 e apropriado hoje já saiu do caixa da véspera."""
    from fluxocaixa.models import AutorizacaoDesembolso, Pagamento, PagamentoLiberacao
    from fluxocaixa.services import fonte_recurso_service
    from fluxocaixa.services import trava_lote_service as t
    from fluxocaixa.services.liberacao_service import saldo_liberado_pendente

    fonte = fonte_recurso_service.obter_ou_criar_pendente("500", ANO)
    libs = []
    for valor, situacao in (("100", 'C'), ("40", 'C'), ("7", 'R'), ("9", 'X')):
        lib = AutorizacaoDesembolso(dat_liberacao=DIA, dat_prevista_desembolso=DIA, cod_orgao=ORGAO, seq_qualificador=ilha['folha'],
                        seq_fonte_recurso=fonte.seq_fonte_recurso, val_liberacao=Decimal(valor),
                        cod_natureza_obrigacao='D', cod_situacao=situacao, ind_status='A')
        _db().session.add(lib)
        libs.append(lib)
    _db().session.flush()

    def pagar(lib, valor, data_pagamento, tipo='A', dat_evento=date(2109, 3, 20)):
        pag = Pagamento(dat_pagamento=data_pagamento, cod_orgao=ORGAO, seq_qualificador=ilha['folha'],
                        seq_fonte_recurso=fonte.seq_fonte_recurso, val_pagamento=Decimal(valor), ind_status='A')
        _db().session.add(pag)
        _db().session.flush()
        _db().session.add(PagamentoLiberacao(seq_pagamento=pag.seq_pagamento, seq_liberacao=lib.seq_liberacao,
                                             cod_tipo_evento=tipo, val_apropriado=Decimal(valor), dat_evento=dat_evento))
        return pag

    pagar(libs[0], "30", date(2109, 3, 17))   # pago antes da véspera, apropriado hoje: conta
    pagar(libs[0], "50", date(2109, 3, 20))   # pago hoje: não conta
    pagar(libs[1], "60", DIA)                  # mais que a liberação: o aberto dela é zero, não negativo
    _db().session.commit()
    assert saldo_liberado_pendente(cod_orgao=ORGAO, ate=VESPERA) == Decimal("70.00")   # (100 − 30) + 0
    assert t.componentes().liberado_aberto == Decimal("70.00")
    assert saldo_liberado_pendente(cod_orgao=ORGAO) == Decimal("0.00")   # sem `ate`: como antes (20 − 20)


def _tipo(documento, tipo, dia=DIA):
    """Tipo do documento direto na posição (a classificação tem testes próprios)."""
    from fluxocaixa.models import DocumentoPagar

    DocumentoPagar.query.filter_by(dat_posicao=dia, cod_documento=documento).update({'cod_tipo_obrigacao': tipo})
    _db().session.commit()


def test_lotes_pendentes_e_obrigatorias_fora(ilha, monkeypatch):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import trava_lote_service as t

    monkeypatch.setattr(t, 'trava_ligada', lambda: False)
    _importar([("NE1", "10"), ("NE2", "20"), ("NE3", "5"), ("NED", "8")])
    _tipo("NED", 'D')
    lote = s.registrar(_sel("NE1"), "Pendente")
    componentes = t.componentes()
    assert componentes.lotes_pendentes == Decimal("10.00")
    assert t.componentes(excluir_lote=lote.seq_lote_documento).lotes_pendentes == Decimal("0.00")
    # obrigatórias fora: NE2 + NE3 (NE1 em lote vivo; NED discricionária)
    assert componentes.obrigatorias_fora == Decimal("25.00")
    assert t.componentes(excluir_chaves=[(ORGAO, "NE2")]).obrigatorias_fora == Decimal("5.00")
    s.recusar(lote.seq_lote_documento, "x")
    assert t.componentes().obrigatorias_fora == Decimal("35.00")   # recusado: NE1 volta a contar


def test_obrigatorias_fora_ignoram_outra_conta(ilha, monkeypatch):
    from fluxocaixa.services import documento_pagar_service
    from fluxocaixa.services import trava_lote_service as t
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, _norm_conta, importar_posicao

    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: (_norm_conta('1'), _norm_conta('2')))
    importar_posicao(DIA, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=d, cod_fonte="500",
                                          cod_natureza="33903900", dat_emissao="2109-03-01", dat_programacao="2109-03-25",
                                          val_documento=v, num_agencia="1", num_conta=conta)
                           for d, v, conta in (("NEO", "10", "2"), ("NEOUTRA", "50", "777"))])
    assert t.componentes().obrigatorias_fora == Decimal("10.00")


# ---------------------------------------------------------------- recusa e retrato

def test_registro_acima_do_limite_recusa_e_nao_grava(ilha):
    from fluxocaixa.models import LoteDocumento
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _saldo(ilha, "50")
    _importar([("NE1", "60"), ("NE2", "40")])
    with pytest.raises(RegraNegocioError) as exc:
        s.registrar(_sel("NE1"), "F")
    # lote só de obrigatórias: não desconta as obrigatórias fora
    assert exc.value.mensagem == ("Lote de R$ 60,00 excede o limite de R$ 50,00 (caixa do banco R$ 50,00 - "
                                  "liberado em aberto R$ 0,00 - lotes pendentes R$ 0,00) na posição de 19/03/2109.")
    assert LoteDocumento.query.filter_by(num_ano_exercicio=ANO).count() == 0
    lote = s.registrar(_sel("NE2"), "F")
    gravado = _lote(lote.seq_lote_documento)
    assert (gravado.dat_referencia_caixa_registro, gravado.val_caixa_registro, gravado.val_limite_registro,
            gravado.val_lotes_pendentes_registro, gravado.cod_tipo_posicao_registro is not None) == (
        VESPERA, Decimal("50.00"), Decimal("50.00"), Decimal("0.00"), True)
    assert gravado.val_limite_aprovacao is None


def test_discricionaria_desconta_as_obrigatorias(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _saldo(ilha, "100")
    _importar([("NEO", "70"), ("NED", "40")])
    _tipo("NED", 'D')
    with pytest.raises(RegraNegocioError) as exc:
        s.registrar(_sel("NED"), "F")   # 100 − 70 obrigatórias = 30 < 40
    assert "obrigatórias pendentes fora do lote R$ 70,00" in exc.value.mensagem
    with pytest.raises(RegraNegocioError, match="Lote de R\\$ 110,00 excede o limite de R\\$ 100,00"):
        s.registrar(_sel("NED", "NEO"), "F")   # NEO no pedido: não desconta; 110 > 100
    assert s.registrar(_sel("NEO"), "F").cod_situacao == 'P'   # só obrigatória: não desconta


def test_trava_desligada_calcula_e_nao_recusa(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import trava_lote_service as t

    _importar([("NE1", "60")])
    assert t.trava_ligada() is True
    t.definir_trava(False)
    assert t.trava_ligada() is False
    lote = s.registrar(_sel("NE1"), "F")
    assert _lote(lote.seq_lote_documento).val_limite_registro == Decimal("0.00")
    t.definir_trava(True)
    from fluxocaixa.models import ParametroDesembolso

    assert [p.ind_status for p in ParametroDesembolso.query.filter_by(cod_parametro='TRAVAR_LOTE_PELO_CAIXA')
            .order_by(ParametroDesembolso.seq_parametro_desembolso)] == ['I', 'A']


def test_inclusao_retirada_e_aprovacao(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    _saldo(ilha, "100")
    _importar([("NE1", "40"), ("NE2", "50"), ("NE3", "30")])
    lote = s.registrar(_sel("NE1"), "F")
    seq = lote.seq_lote_documento
    with pytest.raises(RegraNegocioError, match="Lote de R\\$ 120,00 excede o limite de R\\$ 100,00"):
        s.incluir(seq, _sel("NE2", "NE3"))
    s.incluir(seq, _sel("NE2"))
    assert _lote(seq).val_limite_registro == Decimal("100.00")
    s.retirar(seq, ORGAO, "NE2")   # retirada só regrava
    assert _lote(seq).val_limite_registro == Decimal("100.00")
    # outro lote pendente (registrado com a trava desligada) toma o caixa:
    # a aprovação recalcula sem o próprio lote e recusa (100 − 80 = 20 < 40)
    from fluxocaixa.services import trava_lote_service as t

    t.definir_trava(False)
    outro = s.registrar(_sel("NE2", "NE3"), "Outro")
    t.definir_trava(True)
    with pytest.raises(RegraNegocioError, match="lotes pendentes R\\$ 80,00"):
        s.aprovar(seq)
    assert _lote(seq).val_limite_aprovacao is None
    s.recusar(outro.seq_lote_documento, "x")
    s.aprovar(seq)
    aprovado = _lote(seq)
    assert (aprovado.cod_situacao, aprovado.val_limite_aprovacao, aprovado.val_caixa_aprovacao) == (
        'L', Decimal("100.00"), Decimal("100.00"))


# ---------------------------------------------------------------- telas

def test_telas_da_trava(ilha, client):
    from fluxocaixa.services import lote_documento_service as s

    _saldo(ilha, "100")
    _importar([("NE1", "40"), ("NE2", "80")])
    conferencia = client.post('/programacao-financeira/lotes/conferir', data={'selecao': _sel("NE2")}).text
    assert 'data-testid="trava-conferencia"' in conferencia and 'data-testid="trava-cabe"' in conferencia
    acima = client.post('/programacao-financeira/lotes/conferir', data={'selecao': _sel("NE1", "NE2")}).text
    assert 'O total passa do limite da trava. Tire documentos para continuar.' in acima
    lote = s.registrar(_sel("NE1"), "F")
    dados = client.get('/programacao-financeira/trava-lote').json()
    assert (dados['caixa'], dados['lotes_pendentes'], dados['trava_ligada'], dados['valor_lote']) == (
        "100.00", "40.00", True, "0.00")
    modo = client.get('/programacao-financeira/trava-lote', params={'lote': lote.seq_lote_documento}).json()
    assert (modo['lotes_pendentes'], modo['valor_lote']) == ("0.00", "40.00")
    lista = client.get('/programacao-financeira/lotes').text
    assert f'data-testid="trava-registro-{lote.seq_lote_documento}">caixa R$ 100,00 · limite R$ 100,00' in lista
    assert 'data-testid="trava-situacao">ligada' in lista
    detalhe = client.get(f'/programacao-financeira/lotes/{lote.seq_lote_documento}').text
    assert 'data-testid="trava-registro"' in detalhe and 'data-testid="trava-aprovacao"' in detalhe
    fila = client.get('/programacao-financeira/fila', params={'situacao': ''}).text
    assert 'data-trava="/programacao-financeira/trava-lote"' in fila and 'data-tipo="O"' in fila
    r = client.post('/programacao-financeira/lotes/trava-parametro', data={'ligada': 'N'}, follow_redirects=False)
    assert r.status_code == 303
    assert 'desligada (só mostra o limite)' in client.get('/programacao-financeira/lotes').text


def test_rota_da_trava_exige_registrar_ou_editar(ilha, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL46A_CONS"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL46A", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        for codigo in ("dashboard.exibir", "lote_documento.consultar"):
            p = Permissao.query.filter_by(cod_permissao=codigo).one()
            _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        assert tc.get('/programacao-financeira/trava-lote').status_code == 403
        assert tc.post('/programacao-financeira/lotes/trava-parametro', data={'ligada': 'N'}).status_code == 403
        assert 'alternar-trava' not in tc.get('/programacao-financeira/lotes').text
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


# ---------------------------------------------------------------- revisão (M1–M5)

def test_obrigatoria_negativa_nao_sobe_o_limite(ilha):
    """M1: documento obrigatório de valor negativo não reduz o compromisso."""
    from fluxocaixa.services import trava_lote_service as t

    _importar([("NEO", "30"), ("NENEG", "-50")])
    assert t.componentes().obrigatorias_fora == Decimal("30.00")


def test_chaves_trazem_o_tipo_do_primeiro_item(ilha, client):
    """M3: "selecionar todas" usa o tipo do primeiro item, como a página."""
    from fluxocaixa.models import DocumentoPagar
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    importar_posicao(DIA, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento="NEMIX", cod_fonte=f,
                                          cod_natureza="33903900", dat_emissao="2109-03-01",
                                          dat_programacao="2109-03-25", val_documento="10") for f in ("500", "501")])
    DocumentoPagar.query.filter_by(dat_posicao=DIA, cod_documento="NEMIX", cod_fonte="501").update(
        {'cod_tipo_obrigacao': 'D'})
    _db().session.commit()
    chaves = client.get('/programacao-financeira/fila/chaves', params={'situacao': ''}).json()['documentos']
    assert [(d['documento'], d['tipo']) for d in chaves if d['documento'] == "NEMIX"] == [("NEMIX", "O")]
    assert 'data-documento="NEMIX" data-valor="20.00" data-tipo="O"' in client.get(
        '/programacao-financeira/fila', params={'situacao': ''}).text


def test_parametros_aceitam_so_s_ou_n(ilha, client):
    """M5: corpo vazio ou outro valor não desliga a trava nem a segregação."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import trava_lote_service as t

    for dados in ({}, {'ligada': 'sim'}, {'ligada': ''}):
        r = client.post('/programacao-financeira/lotes/trava-parametro', data=dados, headers=_HTML,
                        follow_redirects=False)
        assert r.status_code == 303 and t.trava_ligada() is True, dados
    assert "Informe S para ligar ou N para desligar a trava." in client.get('/programacao-financeira/lotes').text
    client.post('/programacao-financeira/lotes/segregacao', data={'exigir': 'x'}, headers=_HTML)
    assert s.exige_segregacao() is False
    # partindo de LIGADA: valor inválido também não desliga
    s.definir_segregacao(True)
    client.post('/programacao-financeira/lotes/segregacao', data={'exigir': 'x'}, headers=_HTML)
    assert s.exige_segregacao() is True


def test_recusa_pela_tela_com_a_trava_ligada(ilha, client):
    """M4: registro, inclusão e aprovação recusam pela rota, com a mensagem."""
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services import trava_lote_service as t

    _saldo(ilha, "100")
    _importar([("NE1", "60"), ("NE2", "50"), ("NE3", "30")])
    r = client.post('/programacao-financeira/lotes', data={'selecao': _sel("NE1", "NE2"), 'finalidade': 'F'},
                    headers=_HTML, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/fila')
    assert "Lote de R$ 110,00 excede o limite de R$ 100,00" in client.get('/programacao-financeira/fila').text
    lote = s.registrar(_sel("NE1"), "F")
    seq = lote.seq_lote_documento
    r = client.post(f'/programacao-financeira/lotes/{seq}/incluir', data={'selecao': _sel("NE2")}, headers=_HTML,
                    follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, f'/programacao-financeira/fila?lote={seq}')
    t.definir_trava(False)
    s.registrar(_sel("NE2"), "Outro")
    t.definir_trava(True)
    r = client.post(f'/programacao-financeira/lotes/{seq}/aprovar', headers=_HTML, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, f'/programacao-financeira/lotes/{seq}')
    assert "excede o limite de R$ 50,00" in client.get(f'/programacao-financeira/lotes/{seq}').text
    assert _lote(seq).cod_situacao == 'P'


def test_conferencia_com_a_trava_desligada_avisa_sem_impedir(ilha, client):
    """R4."""
    from fluxocaixa.services import trava_lote_service as t

    _importar([("NE1", "60")])
    t.definir_trava(False)
    pagina = client.post('/programacao-financeira/lotes/conferir', data={'selecao': _sel("NE1")}).text
    assert "a trava está desligada: o lote não é recusado" in pagina


def test_posicao_incompleta_avisa_a_quantidade(ilha, monkeypatch):
    """Conta sem posição num dia útil fica fora e o aviso diz quantas."""
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.services import classificacao_conta_service
    from fluxocaixa.services import trava_lote_service as t

    outra = DomicilioBancario(cod_banco='974', num_agencia='974801', num_conta='2', dsc_conta="Conta AL46A 2",
                          ind_status='A')
    _db().session.add(outra)
    _db().session.commit()
    try:
        monkeypatch.setattr(classificacao_conta_service, 'contas_do_filtro_de_saldo',
                            lambda g, c: (None, {ilha['conta'], outra.seq_conta}))
        _saldo(ilha, "80")
        from fluxocaixa.services.fundo_service import garantir_fundo_geral
        from fluxocaixa.services.saldo_fundo_service import gravar_saldo

        gravar_saldo(outra.seq_conta, garantir_fundo_geral().seq_fundo, date(2109, 3, 4), Decimal("5"))
        c = t.componentes()
        assert (c.caixa, c.avisos) == (Decimal("80.00"), [
            "Posição bancária incompleta em 19/03/2109: 1 conta(s) sem posição ficaram fora do caixa."])
    finally:
        from fluxocaixa.models import PosicaoFundo

        _db().session.rollback()
        PosicaoFundo.query.filter_by(seq_conta=outra.seq_conta).delete()
        _db().session.delete(_db().session.get(DomicilioBancario, outra.seq_conta))
        _db().session.commit()


def test_teto_confere_o_banco(ilha, monkeypatch):
    """R2: mesma agência e conta em outro banco não entram no teto."""
    from fluxocaixa.models import DomicilioBancario, PosicaoContabilConta
    from fluxocaixa.services import classificacao_conta_service
    from fluxocaixa.services import trava_lote_service as t

    conta = _db().session.get(DomicilioBancario, ilha['conta'])
    monkeypatch.setattr(classificacao_conta_service, 'contas_ativas_do_tipo', lambda sigla: [conta])
    for banco, total in (('974', "70"), ('9741', "1000")):
        _db().session.add(PosicaoContabilConta(dat_posicao=VESPERA, cod_banco=banco, num_agencia='974801',
                                               num_conta='1', cod_fonte="500", val_conta_corrente=Decimal(total),
                                               val_aplicacao=Decimal(0), val_total=Decimal(total), ind_status='A',
                                               dat_inclusao=VESPERA))
    _db().session.commit()
    try:
        assert t.componentes().teto == Decimal("70.00")
    finally:
        PosicaoContabilConta.query.filter_by(cod_banco='9741').delete()
        _db().session.commit()
