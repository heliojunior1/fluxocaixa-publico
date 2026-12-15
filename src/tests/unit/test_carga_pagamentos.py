"""Unitários — carga dos pagamentos da origem (extracao R42, desembolso R61;
CH-46b2).

Banco SQL externo em SQLite (tmp_path). Ilha: ano 2109 (relógio em
20/03/2109, plano próprio por monkeypatch), órgão 975001, rubricas
"AL46E …" (2.956.x), fontes "PG-…", sistema SIS_PAGX. Trava pelo caixa
desligada. Dados fictícios.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
DIA = date(2109, 3, 10)
ORGAO = 975001
QUERY = "SELECT orgao, numero, data, valor, origem, descricao, cancelamento FROM pagamentos_ext"
CAMPOS = [
    {"caminho": "orgao", "destino": "cod_orgao"},
    {"caminho": "numero", "destino": "cod_documento"},
    {"caminho": "data", "destino": "dat_pagamento"},
    {"caminho": "valor", "destino": "val_pagamento"},
    {"caminho": "origem", "destino": "cod_documento_origem"},
    {"caminho": "descricao", "destino": "dsc_pagamento"},
    {"caminho": "cancelamento", "destino": "dat_cancelamento"},
]


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (AnulacaoDocumento, DocumentoPagar, FonteExtracao, FonteRecurso, AutorizacaoDesembolso,
                                   LiberacaoEvento, LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao, Pagamento,
                                   PagamentoLiberacao, PosicaoDocumento, Qualificador)
    from fluxocaixa.models.extracao import ExecucaoExtracao

    sessao = _db().session
    sessao.rollback()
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
    for f in FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("PG-%")):
        AnulacaoDocumento.query.filter_by(seq_fonte_extracao=f.seq_fonte_extracao).delete()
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
    import sqlalchemy as sa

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
    desp = Qualificador(num_qualificador="2.956", dsc_qualificador="AL46E despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador="2.956.1", dsc_qualificador="AL46E folha", num_ano_exercicio=ANO,
                                 ind_status='A', cod_qualificador_pai=desp.seq_qualificador),
                    Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Carga Pagamentos", ind_status='A')])
    sessao.commit()
    n.criar({'txt_mascara_natureza': '3', 'num_rubrica': '2.956.1', 'num_ordem_avaliacao': '10'})
    url = f"sqlite:///{tmp_path / 'pagamentos_ext.db'}"
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE pagamentos_ext (orgao TEXT, numero TEXT, data TEXT, valor TEXT, "
                             "origem TEXT, descricao TEXT, cancelamento TEXT)"))
    eng.dispose()
    yield {'url': url}
    _limpar()


def _sql(ilha, comando, params=None):
    import sqlalchemy as sa

    eng = sa.create_engine(ilha['url'])
    with eng.begin() as conn:
        conn.execute(sa.text(comando), params or {})
    eng.dispose()


def _externos(ilha, *linhas):
    _sql(ilha, "DELETE FROM pagamentos_ext")
    for orgao, numero, data, valor, origem, descricao, cancelamento in linhas:
        _sql(ilha, "INSERT INTO pagamentos_ext VALUES (:o, :n, :d, :v, :g, :s, :c)",
             {'o': orgao, 'n': numero, 'd': data, 'v': valor, 'g': origem, 's': descricao, 'c': cancelamento})


def _fonte(ilha, nome="PG-Pagamentos", campos=None, destino="PAGAMENTO", tipo="BANCO_SQL"):
    from fluxocaixa.services.extracao_service import criar_fonte
    from tests.features.conftest_extracao import garantir_sistema_origem

    garantir_sistema_origem("SIS_PAGX")
    return criar_fonte(nom_fonte=nome, cod_tipo_conector=tipo, sigla_sistema="SIS_PAGX",
                       json_config={"url_conexao": ilha['url'], "query": QUERY, "cod_banco": "001"},
                       json_layout={"campos": campos if campos is not None else CAMPOS}, cod_destino=destino)


def _executar(fonte):
    from fluxocaixa.services.extracao_service import executar_fonte

    return executar_fonte(fonte.seq_fonte_extracao, disparo="MANUAL")


def _aprovar_documento(documento, valor="100"):
    from fluxocaixa.services import lote_documento_service as s
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    importar_posicao(DIA, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=documento, cod_fonte="500",
                                          cod_natureza="33903900", dat_emissao="2109-03-01",
                                          dat_programacao="2109-03-25", val_documento=valor)])
    lote = s.registrar(json.dumps([{'orgao': ORGAO, 'documento': documento}]), "F")
    s.aprovar(lote.seq_lote_documento)


def _consumo(documento):
    from fluxocaixa.services.liberacao_service import consumo_por_liberacao
    from fluxocaixa.services.pagamento_service import liberacoes_do_documento

    _db().session.expire_all()
    libs = liberacoes_do_documento(ORGAO, documento)
    return sum((consumo_por_liberacao(l.seq_liberacao for l in libs).get(l.seq_liberacao, Decimal(0)) for l in libs),
               Decimal("0.00"))


def _pagamentos():
    from fluxocaixa.models import Pagamento

    _db().session.expire_all()
    return {p.cod_documento: p for p in Pagamento.query.filter_by(cod_orgao=ORGAO, ind_status='A')}


# ---------------------------------------------------------------- carga

def test_carga_soma_linhas_do_mesmo_pagamento_e_apropria(ilha):
    _aprovar_documento("NE1")
    _externos(ilha, (str(ORGAO), "OP1", "2109-03-15", "10.00", "NE1", "Folha", None),
              (str(ORGAO), "OP1", "2109-03-15", "5.00", "NE1", None, None),
              (str(ORGAO), "OP2", "2109-03-16", "7", None, "Sem documento", None))
    execucao = _executar(_fonte(ilha))
    assert execucao.cod_status == 'SUCESSO', execucao.txt_detalhe_erros
    pagamentos = _pagamentos()
    op1 = pagamentos["OP1"]
    assert (op1.val_pagamento, op1.cod_origem, op1.cod_documento_origem, op1.dsc_pagamento, op1.dat_pagamento) == (
        Decimal("15.00"), 'A', "NE1", "Folha", date(2109, 3, 15))
    assert op1.seq_fonte_extracao is not None and op1.seq_qualificador is not None   # rubrica herdada
    assert pagamentos["OP2"].cod_documento_origem is None
    assert _consumo("NE1") == Decimal("15.00")


def test_recarga_regrava_e_troca_de_documento_reabre_o_antigo(ilha):
    _aprovar_documento("NE1")
    _aprovar_documento("NE2")
    fonte = _fonte(ilha)
    _externos(ilha, (str(ORGAO), "OP1", "2109-03-15", "30", "NE1", None, None))
    _executar(fonte)
    assert _consumo("NE1") == Decimal("30.00")
    _executar(fonte)   # idempotente
    assert _consumo("NE1") == Decimal("30.00") and len(_pagamentos()) == 1
    _externos(ilha, (str(ORGAO), "OP1", "2109-03-15", "40", "NE2", None, None))
    _executar(fonte)
    assert (_consumo("NE1"), _consumo("NE2")) == (Decimal("0.00"), Decimal("40.00"))


@pytest.mark.parametrize("linha, trecho", [
    (("abc", "OP1", "2109-03-15", "1", None, None, None), "órgão inválido"),
    (("999999", "OP1", "2109-03-15", "1", None, None, None), "órgão 999999 não cadastrado"),
    ((str(ORGAO), "", "2109-03-15", "1", None, None, None), "informe o número do pagamento"),
    ((str(ORGAO), "X" * 61, "2109-03-15", "1", None, None, None), "mais de 60 caracteres"),
    ((str(ORGAO), "OP1", "ontem", "1", None, None, None), "data inválida"),
    ((str(ORGAO), "OP1", None, "1", None, None, None), "informe a data do pagamento"),
    ((str(ORGAO), "OP1", "2109-03-15", "abc", None, None, None), "valor inválido"),
    ((str(ORGAO), "OP1", "2109-03-15", "-1", None, None, None), "deve ser positivo"),
    ((str(ORGAO), "OP1", "2109-03-15", "1e17", None, None, None), "acima do permitido"),
    ((str(ORGAO), "OP1", "2109-03-15", "1", "N" * 61, None, None), "documento de origem com mais de 60"),
])
def test_linha_invalida_e_erro_so_dela(ilha, linha, trecho):
    _externos(ilha, linha, (str(ORGAO), "OK1", "2109-03-15", "2", None, None, None))
    execucao = _executar(_fonte(ilha))
    assert execucao.cod_status == 'PARCIAL'
    assert set(_pagamentos()) == {"OK1"}
    assert trecho in (execucao.txt_detalhe_erros or '')


def test_pagamento_da_tela_com_o_mesmo_numero_e_mantido(ilha):
    from fluxocaixa.models import Pagamento

    _db().session.add(Pagamento(dat_pagamento=DIA, cod_orgao=ORGAO, val_pagamento=Decimal("9"),
                                cod_documento="OP1", cod_origem='M', ind_status='A'))
    _db().session.commit()
    _externos(ilha, (str(ORGAO), "OP1", "2109-03-15", "30", None, None, None))
    execucao = _executar(_fonte(ilha))
    assert _pagamentos()["OP1"].val_pagamento == Decimal("9.00")
    assert execucao.cod_status == 'SEM_DADOS'
    assert "já registrado pela tela: mantido" in (execucao.txt_detalhe_erros or '')


def test_cancelamento_vindo_na_linha_reabre(ilha):
    _aprovar_documento("NE1")
    fonte = _fonte(ilha)
    _externos(ilha, (str(ORGAO), "OP1", "2109-03-15", "30", "NE1", None, None))
    _executar(fonte)
    _externos(ilha, (str(ORGAO), "OP1", "2109-03-15", "30", "NE1", None, "2109-03-18"))
    _executar(fonte)
    assert _pagamentos()["OP1"].dat_cancelamento == date(2109, 3, 18)
    assert _consumo("NE1") == Decimal("0.00")


# ---------------------------------------------------------------- anulação (R61)

def test_anulacao_cancela_o_pagamento_e_reabre(ilha):
    from fluxocaixa.services.anulacao_service import registrar_anulacoes
    from fluxocaixa.extracao.conector import LinhaExtraida

    _aprovar_documento("NE1")
    fonte = _fonte(ilha)
    _externos(ilha, (str(ORGAO), "OP1", "2109-03-15", "30", "NE1", None, None))
    _executar(fonte)
    assert _consumo("NE1") == Decimal("30.00")
    linha = LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="",
                          val_saldo=Decimal(0), cod_documento="OP1", cod_documento_anulacao="AN1",
                          dat_cancelamento=date(2109, 3, 19), num_ano_exercicio=2109)
    registrar_anulacoes(fonte, [linha])
    _db().session.commit()
    op1 = _pagamentos()["OP1"]
    assert (op1.dat_cancelamento, op1.cod_documento_anulacao) == (date(2109, 3, 19), "AN1")
    assert _consumo("NE1") == Decimal("0.00")


def test_pagamento_depois_da_anulacao_nasce_cancelado(ilha):
    from fluxocaixa.models import AnulacaoDocumento

    _aprovar_documento("NE1")
    fonte = _fonte(ilha)
    _db().session.add(AnulacaoDocumento(seq_sistema_origem=fonte.seq_sistema_origem, num_ano_exercicio=2109,
                                        cod_documento="OP1", cod_documento_anulacao="AN1",
                                        dat_cancelamento=date(2109, 3, 17), seq_fonte_extracao=fonte.seq_fonte_extracao))
    _db().session.commit()
    _externos(ilha, (str(ORGAO), "OP1", "2109-03-15", "30", "NE1", None, None))
    _executar(fonte)
    op1 = _pagamentos()["OP1"]
    assert (op1.dat_cancelamento, op1.cod_documento_anulacao) == (date(2109, 3, 17), "AN1")
    assert _consumo("NE1") == Decimal("0.00")


# ---------------------------------------------------------------- validação da fonte e saúde

def test_fonte_exige_layout_e_mapeamento(ilha):
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError,
                       match="Fonte de pagamentos exige o layout mapeando número do pagamento, data."):
        _fonte(ilha, nome="PG-Falta", campos=[c for c in CAMPOS if c["destino"] not in ("cod_documento",
                                                                                         "dat_pagamento")])


def test_saude_usa_a_maior_data_de_pagamento(ilha):
    from fluxocaixa.services import saude_cargas_service

    fonte = _fonte(ilha)
    _externos(ilha, (str(ORGAO), "OP1", "2109-03-15", "3", None, None, None),
              (str(ORGAO), "OP2", "2109-03-18", "3", None, None, None))
    _executar(fonte)
    from fluxocaixa.models import FonteExtracao

    fonte = _db().session.get(FonteExtracao, fonte.seq_fonte_extracao)
    assert saude_cargas_service.ultima_data(fonte, date(2109, 3, 20)) == date(2109, 3, 18)


def test_editor_oferece_os_campos_de_pagamento():
    from fluxocaixa.extracao.mapeamento_json import CAMPOS_POR_DESTINO

    assert set(CAMPOS_POR_DESTINO["PAGAMENTO"]) == {"cod_orgao", "cod_documento", "dat_pagamento", "val_pagamento",
                                                    "cod_documento_origem", "dsc_pagamento", "dat_cancelamento"}



# ---------------------------------------------------------------- revisão (A1, M1–M4, R2–R4)

def _linha(numero="OP1", data="2109-03-15", valor="30", origem="NE1", cancelamento=None):
    from fluxocaixa.extracao.conector import LinhaExtraida

    return LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=Decimal(0),
                         cod_documento=numero, documento={'cod_orgao': str(ORGAO), 'dat_pagamento': data,
                                                          'val_pagamento': valor, 'cod_documento_origem': origem,
                                                          'dat_cancelamento': cancelamento})


def test_data_que_chega_como_datetime(ilha):
    """A1: coluna timestamp/DATE do driver SQL vem como datetime."""
    from fluxocaixa.services.pagamento_carga_service import importar_pagamentos

    _aprovar_documento("NE1")
    fonte = _fonte(ilha)
    gravados, erros, _avisos = importar_pagamentos(fonte, [_linha(data=datetime(2109, 3, 15, 0, 0))])
    _db().session.commit()
    assert (gravados, erros) == (1, [])
    assert _pagamentos()["OP1"].dat_pagamento == date(2109, 3, 15) and _consumo("NE1") == Decimal("30.00")


@pytest.mark.parametrize("bruto, esperado", [
    ("2109-03-15", date(2109, 3, 15)), ("15/03/2109", date(2109, 3, 15)),
    (datetime(2109, 3, 15, 10, 30), date(2109, 3, 15)), (date(2109, 3, 15), date(2109, 3, 15)),
    (None, None), ("  ", None),
])
def test_datas_aceitas(bruto, esperado):
    from fluxocaixa.services.pagamento_carga_service import _data

    assert _data(bruto) == esperado


@pytest.mark.parametrize("bruto", ["15/03/09", "31/02/2109", "ontem", "2109/03/15"])
def test_datas_recusadas(bruto):
    """R4: ano com 2 dígitos e data impossível são recusados."""
    from fluxocaixa.services.pagamento_carga_service import _data

    with pytest.raises(ValueError, match="data inválida"):
        _data(bruto)


@pytest.mark.parametrize("bruto, mensagem", [("0.004", "deve ser positivo"), ("1_000", "valor inválido"),
                                             ("-0.001", "deve ser positivo")])
def test_valores_recusados(bruto, mensagem):
    """M3 e R4."""
    from fluxocaixa.services.pagamento_carga_service import _valor

    with pytest.raises(ValueError, match=mensagem):
        _valor(bruto)


def test_codigo_numerico_vira_texto_inteiro(ilha):
    """R4: número do pagamento e documento de origem que o driver devolve como 123.0."""
    from fluxocaixa.services.pagamento_carga_service import importar_pagamentos

    fonte = _fonte(ilha)
    importar_pagamentos(fonte, [_linha(numero=123.0, origem=456.0)])
    _db().session.commit()
    assert _pagamentos()["123"].cod_documento_origem == "456"


def test_cancelamento_opcional_na_api_e_em_branco(ilha):
    """M2: no layout de pagamentos, cancelamento ausente ou em branco = não cancelado."""
    from fluxocaixa.extracao.mapeamento_json import LayoutApiRest, mapear_item

    layout = LayoutApiRest(campos=[{"caminho": "o", "destino": "cod_orgao"}, {"caminho": "n", "destino": "cod_documento"},
                                   {"caminho": "d", "destino": "dat_pagamento"}, {"caminho": "v", "destino": "val_pagamento"},
                                   {"caminho": "c", "destino": "dat_cancelamento"}])
    sem = mapear_item({"o": "1", "n": "OP1", "d": "2109-03-15", "v": "1"}, layout, cod_banco="", agencia="", conta="")
    assert sem.documento.get('dat_cancelamento') is None and not hasattr(sem, 'mensagem')
    branco = mapear_item({"o": "1", "n": "OP1", "d": "2109-03-15", "v": "1", "c": "  "}, layout,
                         cod_banco="", agencia="", conta="")
    assert branco.documento.get('dat_cancelamento') == "  "
    from fluxocaixa.services.pagamento_carga_service import _data

    assert _data(branco.documento['dat_cancelamento']) is None


def test_duas_linhas_divergentes_avisam_e_pagamento_maior_avisa(ilha):
    """R2 e R3."""
    from fluxocaixa.services.pagamento_carga_service import importar_pagamentos

    _aprovar_documento("NE1")
    fonte = _fonte(ilha)
    _g, _e, avisos = importar_pagamentos(fonte, [_linha(valor="100"), _linha(valor="50", data="2109-03-16")])
    textos = [a.mensagem for a in avisos]
    assert any("diferente da primeira linha" in t for t in textos)
    assert any("R$ 50,00 sem apropriar" in t for t in textos)


def test_alterar_fonte_revalida_o_layout(ilha):
    """M1."""
    from fluxocaixa.services.extracao_service import alterar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError

    fonte = _fonte(ilha)
    with pytest.raises(RegraNegocioError, match="Fonte de pagamentos exige o layout mapeando"):
        alterar_fonte(fonte.seq_fonte_extracao, json_layout={"campos": [{"caminho": "x", "destino": "dsc_pagamento"}]})


def test_conector_de_arquivo_e_recusado(ilha):
    """M4."""
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError
    from tests.features.conftest_extracao import garantir_sistema_origem

    garantir_sistema_origem("SIS_PAGX")
    with pytest.raises(RegraNegocioError, match="Fonte de pagamentos exige conector com mapeamento"):
        criar_fonte(nom_fonte="PG-Arquivo", cod_tipo_conector="FTP_ARQUIVO", sigla_sistema="SIS_PAGX",
                    json_config={}, json_layout={"campos": CAMPOS}, cod_destino="PAGAMENTO")


def test_escopo_da_anulacao(ilha):
    """M4: outro sistema, outro ano e pagamento da tela não são cancelados."""
    from fluxocaixa.models import Pagamento
    from fluxocaixa.services.pagamento_carga_service import cancelar_pelos_anulados, importar_pagamentos

    fonte = _fonte(ilha)
    importar_pagamentos(fonte, [_linha(numero="OP1", origem=None), _linha(numero="OP2", data="2108-12-30", origem=None)])
    _db().session.add(Pagamento(dat_pagamento=DIA, cod_orgao=ORGAO, val_pagamento=Decimal("1"), cod_documento="OP3",
                                cod_origem='M', ind_status='A'))
    _db().session.commit()
    assert cancelar_pelos_anulados(fonte.seq_sistema_origem + 999999, 2109, "OP1", "AN", DIA) == 0   # outro sistema
    assert cancelar_pelos_anulados(fonte.seq_sistema_origem, 2109, "OP2", "AN", DIA) == 0            # outro ano
    assert cancelar_pelos_anulados(fonte.seq_sistema_origem, 2109, "OP3", "AN", DIA) == 0            # da tela
    assert cancelar_pelos_anulados(fonte.seq_sistema_origem, 2109, "OP1", "AN", DIA) == 1
    _db().session.commit()
    assert {n: p.dat_cancelamento for n, p in _pagamentos().items()} == {"OP1": DIA, "OP2": None, "OP3": None}


def test_nasce_cancelado_so_no_ano_da_anulacao(ilha):
    """M4."""
    from fluxocaixa.models import AnulacaoDocumento
    from fluxocaixa.services.pagamento_carga_service import importar_pagamentos

    fonte = _fonte(ilha)
    _db().session.add(AnulacaoDocumento(seq_sistema_origem=fonte.seq_sistema_origem, num_ano_exercicio=2108,
                                        cod_documento="OP1", cod_documento_anulacao="AN1", dat_cancelamento=DIA,
                                        seq_fonte_extracao=fonte.seq_fonte_extracao))
    _db().session.commit()
    importar_pagamentos(fonte, [_linha(origem=None)])
    _db().session.commit()
    assert _pagamentos()["OP1"].dat_cancelamento is None


def test_troca_de_origem_devolve_antes_de_tomar(ilha):
    """M4: com dois documentos e dois pagamentos trocando de origem, nada fica preso no antigo."""
    from fluxocaixa.services.pagamento_carga_service import importar_pagamentos

    _aprovar_documento("NE1", "50")
    _aprovar_documento("NE2", "50")
    fonte = _fonte(ilha)
    importar_pagamentos(fonte, [_linha(numero="OP1", valor="50", origem="NE1"),
                                _linha(numero="OP2", valor="50", origem="NE2")])
    _db().session.commit()
    importar_pagamentos(fonte, [_linha(numero="OP1", valor="50", origem="NE2"),
                                _linha(numero="OP2", valor="50", origem="NE1")])
    _db().session.commit()
    assert (_consumo("NE1"), _consumo("NE2")) == (Decimal("50.00"), Decimal("50.00"))
    from fluxocaixa.services import pagamento_service

    pags = _pagamentos()
    assert pagamento_service.consumo_do_pagamento(pags["OP1"].seq_pagamento) == Decimal("50.00")
    assert pagamento_service.consumo_do_pagamento(pags["OP2"].seq_pagamento) == Decimal("50.00")


def test_data_invalida_ecoa_so_30_caracteres():
    from fluxocaixa.services.pagamento_carga_service import _data

    with pytest.raises(ValueError) as exc:
        _data("x" * 40)
    assert str(exc.value) == "data inválida: " + "x" * 30
