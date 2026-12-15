"""Unitários — devoluções, pago por lote e fim de semana na visão semanal
(desembolso R62–R65, extracao R43; CH-46c).

Ilha: ano 2109 (relógio em 20/03/2109, quarta-feira; plano próprio por
monkeypatch), órgão 975101, rubricas "AL46G …" (2.958.x), fontes "DV-…".
Trava pelo caixa desligada. Dados fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
DIA = date(2109, 3, 10)
ORGAO = 975101
_HTML = {'accept': 'text/html'}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DevolucaoPagamento, DocumentoPagar, FonteExtracao, FonteRecurso, AutorizacaoDesembolso,
                                   LiberacaoEvento, LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao,
                                   Pagamento, PagamentoLiberacao, PosicaoDocumento, Qualificador)
    from fluxocaixa.models.extracao import ExecucaoExtracao

    sessao = _db().session
    sessao.rollback()
    DevolucaoPagamento.query.filter(DevolucaoPagamento.cod_orgao == ORGAO).delete(synchronize_session=False)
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
    for f in FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("DV-%")):
        ExecucaoExtracao.query.filter_by(seq_fonte_extracao=f.seq_fonte_extracao).delete()
        f.ind_status = "I"
        f.nom_fonte = f"{f.nom_fonte}#{f.seq_fonte_extracao}"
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
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch, tmp_path):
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
    desp = Qualificador(num_qualificador="2.958", dsc_qualificador="AL46G despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    folha = Qualificador(num_qualificador="2.958.1", dsc_qualificador="AL46G folha", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=desp.seq_qualificador)
    sessao.add_all([folha, Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Devoluções", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.958.1', 'num_ordem_avaliacao': '10'})
    yield {'folha': folha.seq_qualificador, 'tmp': tmp_path}
    _limpar()


def _aprovar(documento="NE1", valor="100"):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    importar_posicao(DIA, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=documento, cod_fonte="500",
                                          cod_natureza="33903900", dat_emissao="2109-03-01",
                                          dat_programacao="2109-03-25", val_documento=valor)])
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': documento}]), "F")
    s.aprovar(lote.seq_lote_documento)
    return lote.seq_lote_documento


def _pagar(numero, valor, origem="NE1", dia=date(2109, 3, 15)):
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services import pagamento_service

    pag = Pagamento(dat_pagamento=dia, cod_orgao=ORGAO, val_pagamento=Decimal(valor), cod_documento=numero,
                    cod_documento_origem=origem, cod_origem='A', ind_status='A')
    _db().session.add(pag)
    _db().session.commit()
    pagamento_service.sincronizar_pagamento(pag.seq_pagamento)
    return pag.seq_pagamento


def _linha(numero="DV1", valor="10", pagamento="OP1", data="2109-03-18", tipo=None, descricao=None):
    from fluxocaixa.extracao.conector import LinhaExtraida

    return LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=Decimal(0),
                         cod_documento=numero, documento={'cod_orgao': str(ORGAO), 'dat_devolucao': data,
                                                          'val_devolucao': valor, 'cod_documento_pagamento': pagamento,
                                                          'cod_tipo_devolucao': tipo, 'dsc_tipo_devolucao': descricao})


def _fonte_fake():
    from types import SimpleNamespace

    return SimpleNamespace(seq_fonte_extracao=None, seq_sistema_origem=None)


def _devolver(*linhas):
    from fluxocaixa.services.devolucao_service import importar_devolucoes

    resultado = importar_devolucoes(_fonte_fake(), list(linhas))
    _db().session.commit()
    return resultado


def _pago(documento="NE1"):
    from fluxocaixa.services.liberacao_service import consumo_por_liberacao
    from fluxocaixa.services.pagamento_service import liberacoes_do_documento

    _db().session.expire_all()
    libs = liberacoes_do_documento(ORGAO, documento)
    consumos = consumo_por_liberacao(l.seq_liberacao for l in libs)
    return sum((consumos.get(l.seq_liberacao, Decimal(0)) for l in libs), Decimal("0.00"))


# ---------------------------------------------------------------- R62

def test_devolucao_parcial_reabre_uma_vez(ilha):
    _aprovar()
    _pagar("OP1", "30")
    _devolver(_linha(valor="10"))
    assert _pago() == Decimal("20.00")
    _devolver(_linha(valor="10"))   # recarga da mesma devolução
    assert _pago() == Decimal("20.00")


def test_devolucao_maior_que_o_pagamento_nunca_negativa(ilha):
    _aprovar()
    _pagar("OP1", "30")
    _devolver(_linha(valor="50"))
    assert _pago() == Decimal("0.00")


def test_devolucao_de_pagamento_cancelado_nao_muda_nada(ilha):
    from fluxocaixa.services import pagamento_service

    _aprovar()
    seq = _pagar("OP1", "30")
    pagamento_service.cancelar_pagamento(seq, date(2109, 3, 16))
    _devolver(_linha(valor="10"))
    assert _pago() == Decimal("0.00")


def test_devolucao_antes_do_pagamento_ja_e_considerada(ilha):
    _aprovar()
    _devolver(_linha(valor="10"))   # pagamento ainda desconhecido: gravada
    _pagar("OP1", "30")
    assert _pago() == Decimal("20.00")


def test_trocar_o_pagamento_citado_reajusta(ilha):
    _aprovar()
    _pagar("OP1", "30")
    _pagar("OP2", "40")
    _devolver(_linha(valor="10", pagamento="OP1"))
    assert _pago() == Decimal("60.00")
    _devolver(_linha(valor="10", pagamento="OP2"))
    assert _pago() == Decimal("60.00")
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.models import Pagamento

    pags = {p.cod_documento: p.seq_pagamento for p in Pagamento.query.filter_by(cod_orgao=ORGAO)}
    assert pagamento_service.consumo_do_pagamento(pags["OP1"], origem='D') == Decimal("30.00")
    assert pagamento_service.consumo_do_pagamento(pags["OP2"], origem='D') == Decimal("30.00")


def test_trava_ve_a_devolucao_a_partir_da_data_dela(ilha):
    from fluxocaixa.services.liberacao_service import saldo_liberado_pendente

    _aprovar()
    _pagar("OP1", "30")
    _devolver(_linha(valor="10", data="2109-03-19"))
    assert saldo_liberado_pendente(cod_orgao=ORGAO, ate=date(2109, 3, 18)) == Decimal("70.00")
    assert saldo_liberado_pendente(cod_orgao=ORGAO, ate=date(2109, 3, 19)) == Decimal("80.00")


@pytest.mark.parametrize("linha, trecho", [
    ({'numero': ""}, "informe o número da devolução"),
    ({'numero': "X" * 61}, "mais de 60 caracteres"),
    ({'data': "ontem"}, "data inválida"),
    ({'data': None}, "informe a data da devolução"),
    ({'valor': "abc"}, "valor inválido"),
    ({'valor': "0"}, "deve ser positivo"),
    ({'pagamento': "P" * 61}, "pagamento devolvido com mais de 60"),
])
def test_linha_invalida(ilha, linha, trecho):
    gravadas, erros, _avisos = _devolver(_linha(**linha))
    assert gravadas == 0 and trecho in erros[0].mensagem


def test_orgao_inexistente_e_repetida(ilha):
    from fluxocaixa.extracao.conector import LinhaExtraida

    outro = LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=Decimal(0),
                          cod_documento="DV9", documento={'cod_orgao': "999999", 'dat_devolucao': "2109-03-18",
                                                          'val_devolucao': "1"})
    gravadas, erros, avisos = _devolver(outro, _linha(), _linha(valor="99"))
    assert gravadas == 1
    assert [e.mensagem for e in erros] == ["órgão 999999 não cadastrado"]
    assert "repetida: valeu a primeira linha" in avisos[0].mensagem


# ---------------------------------------------------------------- fonte (R43)

def test_fonte_de_devolucoes_pela_extracao(ilha):
    import sqlalchemy as sa

    from fluxocaixa.services import saude_cargas_service
    from fluxocaixa.services.extracao_service import criar_fonte, executar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError
    from tests.features.conftest_extracao import garantir_sistema_origem

    _aprovar()
    _pagar("OP1", "30")
    url = f"sqlite:///{ilha['tmp'] / 'devolucoes_ext.db'}"
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE devolucoes_ext (orgao TEXT, numero TEXT, data TEXT, valor TEXT, pag TEXT)"))
        conn.execute(sa.text(f"INSERT INTO devolucoes_ext VALUES ('{ORGAO}', 'DV1', '2109-03-18', '12', 'OP1')"))
    eng.dispose()
    garantir_sistema_origem("SIS_DEVX")
    campos = [{"caminho": "orgao", "destino": "cod_orgao"}, {"caminho": "numero", "destino": "cod_documento"},
              {"caminho": "data", "destino": "dat_devolucao"}, {"caminho": "valor", "destino": "val_devolucao"},
              {"caminho": "pag", "destino": "cod_documento_pagamento"}]
    config = {"url_conexao": url, "query": "SELECT orgao, numero, data, valor, pag FROM devolucoes_ext",
              "cod_banco": "001"}
    with pytest.raises(RegraNegocioError, match="Fonte de devoluções exige o layout mapeando data, valor."):
        criar_fonte(nom_fonte="DV-Falta", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_DEVX", json_config=config,
                    json_layout={"campos": campos[:2] + campos[4:]}, cod_destino="DEVOLUCAO")
    _db().session.rollback()
    fonte = criar_fonte(nom_fonte="DV-Devolucoes", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_DEVX",
                        json_config=config, json_layout={"campos": campos}, cod_destino="DEVOLUCAO")
    execucao = executar_fonte(fonte.seq_fonte_extracao, disparo="MANUAL")
    assert execucao.cod_status == 'SUCESSO', execucao.txt_detalhe_erros
    assert _pago() == Decimal("18.00")
    from fluxocaixa.models import FonteExtracao

    assert saude_cargas_service.ultima_data(_db().session.get(FonteExtracao, fonte.seq_fonte_extracao),
                                            date(2109, 3, 20)) == date(2109, 3, 18)


# ---------------------------------------------------------------- R63

def test_pago_e_a_pagar_na_lista_no_detalhe_e_totais(ilha, client):
    from fluxocaixa.services import lote_documento_service as s

    seq = _aprovar()
    _pagar("OP1", "30")
    _devolver(_linha(valor="5"))
    lista = s.listar("2109-03")
    linha = next(l for l in lista.lotes if l.seq == seq)
    assert (linha.liberado, linha.pago, linha.a_pagar) == (Decimal("100.00"), Decimal("25.00"), Decimal("75.00"))
    totais = s.totais_do_mes("2109-03")
    assert totais.liberado_mes >= Decimal("100.00") and totais.nao_pago >= Decimal("75.00")
    d = s.detalhe(seq)
    item = d.lote.itens[0]
    assert (item.pago, item.a_pagar) == (Decimal("25.00"), Decimal("75.00"))
    assert [(p.numero, p.valor, [dv.cod_documento for dv in p.devolucoes]) for p in item.pagamentos] == [
        ("OP1", Decimal("30.00"), ["DV1"])]
    pagina = client.get(f'/programacao-financeira/lotes/{seq}').text
    assert 'data-testid="pagamentos-975101-NE1"' in pagina and 'devolução DV1' in pagina
    tela = client.get('/programacao-financeira/lotes', params={'mes': '2109-03'}).text
    assert f'data-testid="pago-{seq}">R$ 25,00' in tela and f'data-testid="a-pagar-{seq}">R$ 75,00' in tela
    assert 'data-testid="totais-lotes"' in tela


def test_totais_pendentes(ilha):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    importar_posicao(DIA, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento="NEP", cod_fonte="500",
                                          cod_natureza="33903900", dat_emissao="2109-03-01",
                                          dat_programacao="2109-03-25", val_documento="12")])
    antes = s.totais_do_mes("2109-03")
    s.registrar(json.dumps([{'orgao': ORGAO, 'documento': "NEP"}]), "Pendente")
    depois = s.totais_do_mes("2109-03")
    assert depois.pendentes_quantidade - antes.pendentes_quantidade == 1
    assert depois.pendentes_valor - antes.pendentes_valor == Decimal("12.00")


# ---------------------------------------------------------------- R64

def test_aba_de_devolucoes(ilha, client):
    _aprovar()
    _pagar("OP1", "30")
    _devolver(_linha(numero="DV1", valor="5", tipo="T1", descricao="Saldo não utilizado"),
              _linha(numero="DV2", valor="3", pagamento="OPX", tipo=None),
              _linha(numero="DV3", valor="1", data="2109-02-10"))
    from fluxocaixa.services import devolucao_service as d

    mes = d.listar_do_mes("2109-03", orgao=str(ORGAO))
    assert (mes.quantidade, mes.total) == (2, Decimal("8.00"))
    por_numero = {x.documento: x for x in mes.devolucoes}
    assert (por_numero["DV1"].pagamento, por_numero["DV1"].tipo) == ("OP1", "Saldo não utilizado")
    assert (por_numero["DV2"].pagamento, por_numero["DV2"].tipo) == (None, "Não identificada")
    assert [x.documento for x in d.listar_do_mes("2109-03", orgao=str(ORGAO), tipo="T1").devolucoes] == ["DV1"]
    assert [x.documento for x in d.listar_do_mes("2109-03", orgao=str(ORGAO), documento="v_").devolucoes] == []
    assert d.listar_do_mes("2109-03", orgao=str(ORGAO), documento="dv2").quantidade == 1
    tela = client.get('/programacao-financeira/devolucoes', params={'mes': '2109-03', 'orgao': ORGAO}).text
    assert '2 devolução(ões) · R$ 8,00' in tela and 'data-testid="devolucao-975101-DV2"' in tela
    vazio = client.get('/programacao-financeira/devolucoes', params={'mes': '2109-01', 'orgao': ORGAO}).text
    assert 'Nenhuma devolução no mês.' in vazio
    for params in ({'mes': '2109-13'}, {'orgao': 'x'}):
        r = client.get('/programacao-financeira/devolucoes', params=params, headers=_HTML, follow_redirects=False)
        assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/devolucoes')


def test_paginacao_das_devolucoes(ilha):
    from fluxocaixa.services import devolucao_service as d

    _devolver(*[_linha(numero=f"DV{n:03d}", valor="1", pagamento=None) for n in range(51)])
    primeira = d.listar_do_mes("2109-03", orgao=str(ORGAO))
    assert (len(primeira.devolucoes), primeira.paginas, primeira.quantidade) == (50, 2, 51)
    assert len(d.listar_do_mes("2109-03", orgao=str(ORGAO), pagina=2).devolucoes) == 1


# ---------------------------------------------------------------- R65

def test_aprovacao_no_sabado_aparece_na_visao_semanal(ilha, relogio_fixo, client):
    from fluxocaixa.services import liberacao_service

    relogio_fixo(datetime(2109, 3, 23, 12, tzinfo=timezone.utc))   # sábado
    _aprovar("NES", "40")
    visao = liberacao_service.visao_semanal(date(2109, 3, 23))
    assert date(2109, 3, 23) in visao['dias'] and date(2109, 3, 24) not in visao['dias']
    assert visao['totais_dia'][date(2109, 3, 23)] >= Decimal("40.00")
    semana_sem = liberacao_service.visao_semanal(date(2109, 3, 4))
    assert len(semana_sem['dias']) == 5
    tela = client.get('/liberacoes', params={'ref': '2109-03-23'}).text
    assert 'Sáb 23/03' in tela


# ---------------------------------------------------------------- revisão (M1–M4, R1, R3, R5)

def test_detalhe_nao_consulta_por_documento(ilha):
    """M1: o detalhe não cresce em consultas com o número de documentos."""
    from sqlalchemy import event

    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    def contar(seq):
        contagem = []
        motor = _db().session.get_bind()
        ouvinte = lambda *a, **k: contagem.append(1)   # noqa: E731
        event.listen(motor, 'before_cursor_execute', ouvinte)
        try:
            _db().session.expire_all()
            s.detalhe(seq)
        finally:
            event.remove(motor, 'before_cursor_execute', ouvinte)
        return len(contagem)

    def lote(n, prefixo):
        importar_posicao(DIA, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=f"{prefixo}{i}", cod_fonte="500",
                                              cod_natureza="33903900", dat_emissao="2109-03-01",
                                              dat_programacao="2109-03-25", val_documento="10") for i in range(n)])
        seq = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': f"{prefixo}{i}"} for i in range(n)]), "F")
        s.aprovar(seq.seq_lote_documento)
        for i in range(n):
            _pagar(f"OP{prefixo}{i}", "1", origem=f"{prefixo}{i}")
            _devolver(_linha(numero=f"DV{prefixo}{i}", valor="0.5", pagamento=f"OP{prefixo}{i}"))
        return seq.seq_lote_documento

    poucos = contar(lote(2, "A"))
    muitos = contar(lote(12, "B"))
    assert muitos <= poucos + 3, (poucos, muitos)


def test_data_do_estorno_pela_causa(ilha):
    """M2: devolução datada antes do pagamento não estorna antes dele; redução
    de valor estorna hoje."""
    from fluxocaixa.models import PagamentoLiberacao
    from fluxocaixa.services import pagamento_service
    from fluxocaixa.services.liberacao_service import saldo_liberado_pendente

    _aprovar()
    seq = _pagar("OP1", "30", dia=date(2109, 3, 15))
    _devolver(_linha(valor="10", data="2109-03-12"))
    estorno = PagamentoLiberacao.query.filter_by(seq_pagamento=seq, cod_tipo_evento='E').one()
    assert estorno.dat_evento == date(2109, 3, 15)   # nunca antes do pagamento
    assert saldo_liberado_pendente(cod_orgao=ORGAO, ate=date(2109, 3, 13)) == Decimal("100.00")
    from fluxocaixa.models import Pagamento

    _db().session.get(Pagamento, seq).val_pagamento = Decimal("25")
    _db().session.commit()
    pagamento_service.sincronizar_pagamento(seq)
    ultimo = (PagamentoLiberacao.query.filter_by(seq_pagamento=seq, cod_tipo_evento='E')
              .order_by(PagamentoLiberacao.seq_pagamento_liberacao.desc()).first())
    assert (ultimo.val_apropriado, ultimo.dat_evento) == (Decimal("5.00"), date(2109, 3, 20))   # hoje


def test_devolucao_de_pagamento_sem_documento_avisa(ilha):
    """M3."""
    from fluxocaixa.models import Pagamento

    _db().session.add(Pagamento(dat_pagamento=DIA, cod_orgao=ORGAO, val_pagamento=Decimal("30"), cod_documento="OPM",
                                cod_origem='A', ind_status='A'))
    _db().session.commit()
    _g, _e, avisos = _devolver(_linha(numero="DVM", valor="10", pagamento="OPM"))
    assert any("não é ligado a documento" in a.mensagem for a in avisos)


def test_totais_por_delta_exato(ilha):
    """M4/R5: liberado no mês e não pago conferidos pela diferença."""
    from fluxocaixa.services import lote_documento_service as s

    antes = s.totais_do_mes("2109-03")
    _aprovar()
    _pagar("OP1", "30")
    _devolver(_linha(valor="10"))
    depois = s.totais_do_mes("2109-03")
    assert depois.liberado_mes - antes.liberado_mes == Decimal("100.00")
    assert depois.nao_pago - antes.nao_pago == Decimal("80.00")


def test_tipo_e_pagamento_desconhecido_na_aba(ilha, client):
    """R1/R3."""
    from fluxocaixa.services import devolucao_service as d

    _devolver(_linha(numero="DVT", valor="1", pagamento="OPX", tipo="T9"))
    x = d.listar_do_mes("2109-03", orgao=str(ORGAO)).devolucoes[0]
    assert x.tipo == "Não identificada (T9)"
    tela = client.get('/programacao-financeira/devolucoes', params={'mes': '2109-03', 'orgao': ORGAO}).text
    assert '— (OPX)' in tela


def test_semana_com_domingo_e_total_da_semana(ilha, relogio_fixo):
    """R5: domingo isolado entra e o total da semana conta."""
    from fluxocaixa.services import liberacao_service

    relogio_fixo(datetime(2109, 3, 24, 12, tzinfo=timezone.utc))   # domingo
    antes = liberacao_service.visao_semanal(date(2109, 3, 24))['total_semana']
    _aprovar("NED", "40")
    visao = liberacao_service.visao_semanal(date(2109, 3, 24))
    assert date(2109, 3, 24) in visao['dias'] and date(2109, 3, 23) not in visao['dias']
    assert visao['total_semana'] - antes == Decimal("40.00")


def test_rota_de_devolucoes_exige_consulta_de_lote(ilha, app):
    """R5: 403 sem lote_documento.consultar."""
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL46G_SEM"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL46G", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        p = Permissao.query.filter_by(cod_permissao="dashboard.exibir").one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        assert tc.get('/programacao-financeira/devolucoes').status_code == 403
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
