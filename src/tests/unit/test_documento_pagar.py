"""Unitários — posição diária de documentos a pagar (desembolso R27–R29,
CH-44a). Ilha: ano 2101 (relógio em 20/03/2101), órgãos 974401–974403.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

DIA = date(2101, 3, 10)


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import DocumentoPagar, Orgao, PosicaoDocumento

    sessao = _db().session
    sessao.rollback()
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == 2101).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == 2101).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao.in_([974401, 974402, 974403])).delete(synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def ilha(app, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao
    from fluxocaixa.services import documento_pagar_service

    definir_usuario_corrente(1)
    _limpar()
    _db().session.add_all([Orgao(cod_orgao=974401, nom_orgao="Órgão DP1", ind_status='A'),
                           Orgao(cod_orgao=974402, nom_orgao="Órgão DP2", ind_status='A'),
                           Orgao(cod_orgao=974403, nom_orgao="Órgão DP3 inativo", ind_status='I')])
    _db().session.commit()
    relogio_fixo(datetime(2101, 3, 20, 12, tzinfo=timezone.utc))
    # conta única controlada pelo teste (a do banco compartilhado varia)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: ('1', '1000'))
    yield
    _limpar()


def _linha(documento="DOC1", orgao="974401", **kw):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    base = dict(cod_orgao=orgao, cod_documento=documento, cod_fonte="500", cod_natureza="3.3.90.39",
                cod_credor="C1", dat_emissao="2101-03-01", dat_programacao="2101-03-12", val_documento="100.50")
    base.update(kw)
    return LinhaDocumento(**base)


def _ativos(dia=DIA):
    from fluxocaixa.models import DocumentoPagar

    return {d.cod_documento: d for d in DocumentoPagar.query.filter_by(dat_posicao=dia, ind_status='A')}


def _cabecalho(dia=DIA):
    from fluxocaixa.models import PosicaoDocumento

    _db().session.expire_all()
    return PosicaoDocumento.query.filter_by(dat_posicao=dia).one()


def test_importa_e_grava_cabecalho(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    r = importar_posicao(DIA, [_linha("DOC1", val_retencao="10"), _linha("DOC2", orgao="974402",
                                                                           cod_natureza="339039")])
    assert (r.incluidos, r.atualizados, r.inativados, r.com_erro) == (2, 0, 0, 0)
    docs = _ativos()
    d1 = docs["DOC1"]
    assert (d1.cod_orgao, d1.cod_natureza, d1.val_documento, d1.val_retencao, d1.dat_programacao) == \
        (974401, "339039", Decimal("100.50"), Decimal("10.00"), date(2101, 3, 12))
    assert (d1.cod_situacao, d1.ind_restos_a_pagar, d1.cod_tipo_obrigacao, d1.dsc_classe_obrigacao,
            d1.ind_outra_conta) == ('D', 'N', 'O', 'NAO_CLASSIFICADA', 'N')
    assert docs["DOC2"].val_retencao == Decimal("0.00")
    c = _cabecalho()
    assert (c.num_ano_exercicio, c.qtd_importada, c.val_importada, c.qtd_ativa, c.val_ativa,
            c.qtd_sem_programacao) == (2101, 2, Decimal("201.00"), 2, Decimal("201.00"), 0)


def test_reimportar_atualiza_inativa_e_reativa(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(DIA, [_linha("DOC1"), _linha("DOC2")])
    r = importar_posicao(DIA, [_linha("DOC1", val_documento="200")])
    assert (r.atualizados, r.inativados) == (1, 1)
    assert set(_ativos()) == {"DOC1"} and _ativos()["DOC1"].val_documento == Decimal("200.00")
    assert (_cabecalho().qtd_ativa, _cabecalho().val_ativa) == (1, Decimal("200.00"))
    r = importar_posicao(DIA, [_linha("DOC1", val_documento="200"), _linha("DOC2")])
    assert (r.atualizados, r.reativados, r.inativados) == (1, 1, 0)


def test_posicao_vazia_zera_a_data_sem_mexer_nas_outras(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao, ultima_posicao

    importar_posicao(date(2101, 3, 9), [_linha("ONTEM")])
    importar_posicao(DIA, [_linha("DOC1")])
    r = importar_posicao(DIA, [])
    assert r.inativados == 1 and _ativos() == {}
    c = _cabecalho()
    assert (c.qtd_importada, c.qtd_ativa, c.val_ativa) == (0, 0, Decimal("0.00"))
    assert set(_ativos(date(2101, 3, 9))) == {"ONTEM"}
    assert ultima_posicao(date(2101, 3, 20)) == DIA                 # posição vazia conta como posição
    assert ultima_posicao(date(2101, 3, 9)) == date(2101, 3, 9)


@pytest.mark.parametrize("linhas, mensagem", [
    (lambda L: [L("A"), L("A")], "Linha duplicada no lote: 974401/A/500/339039/C1."),
    (lambda L: [L("A"), L("B", orgao="999999")], "O órgão 999999 não existe no cadastro (linha 999999/B/500/339039/C1)."),
    (lambda L: [L("B", orgao="X9")], "O órgão X9 não existe no cadastro (linha X9/B/500/339039/C1)."),
])
def test_lote_recusado_nao_grava_nada(ilha, linhas, mensagem):
    from fluxocaixa.models import PosicaoDocumento
    from fluxocaixa.services.documento_pagar_service import importar_posicao
    from fluxocaixa.services.validacao import RegraNegocioError

    importar_posicao(DIA, [_linha("ANTES")])
    with pytest.raises(RegraNegocioError, match=f"^{mensagem.replace('(', '[(]').replace(')', '[)]')}$"):
        importar_posicao(DIA, linhas(_linha))
    _db().session.rollback()
    assert set(_ativos()) == {"ANTES"}                             # nada inativado
    assert PosicaoDocumento.query.filter_by(dat_posicao=DIA).count() == 1


def test_orgao_inativo_e_zero_a_esquerda(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    r = importar_posicao(DIA, [_linha("A", orgao="974403"), _linha("B", orgao="00974402"),
                               _linha("C", orgao=974401.0)])
    assert r.incluidos == 3
    assert {d.cod_documento: d.cod_orgao for d in _ativos().values()} == {"A": 974403, "B": 974402, "C": 974401}


def test_sem_programacao_fica_fora_e_nao_protege(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(DIA, [_linha("A"), _linha("B")])
    r = importar_posicao(DIA, [_linha("A"), _linha("B", dat_programacao=None), _linha("C", dat_programacao="  ")])
    assert (r.sem_programacao, r.inativados) == (2, 1)
    assert set(_ativos()) == {"A"}
    c = _cabecalho()
    assert (c.qtd_importada, c.qtd_sem_programacao, c.qtd_ativa) == (1, 2, 1)


@pytest.mark.parametrize("campos, mensagem", [
    ({"cod_orgao": ""}, "O código do órgão é obrigatório."),
    ({"cod_documento": " "}, "O código do documento é obrigatório."),
    ({"dat_emissao": None}, "A data de emissão do documento é obrigatória."),
    ({"dat_emissao": "31/02/2101"}, "Data de emissão inválida: 31/02/2101."),
    ({"dat_programacao": "xx"}, "Data de programação inválida: xx."),
    ({"dat_emissao": "2101-03-11"}, "A data de emissão do documento não pode ser posterior à data da posição."),
    ({"val_documento": None}, "O valor do documento é obrigatório."),
    ({"val_documento": "abc"}, "O valor do documento é inválido."),
    ({"val_documento": "1.234"}, "O valor do documento deve ter no máximo 2 casas decimais."),
    ({"val_documento": "12345678901234567"}, "O valor do documento excede o limite de 16 dígitos inteiros."),
    ({"val_retencao": "NaN"}, "O valor da retenção é inválido."),
    ({"cod_situacao": "X"}, "A situação do documento deve ser D (disponível) ou E (erro)."),
    ({"num_ano_competencia": "2101"}, "A competência do documento deve ter ano e mês (1 a 12)."),
    ({"num_ano_competencia": "2101", "num_mes_competencia": "13"},
     "A competência do documento deve ter ano e mês (1 a 12)."),
    ({"cod_credor": "x" * 21}, "O código do credor excede o tamanho máximo de 20 caracteres."),
])
def test_erro_de_linha_isolado_e_protege_a_chave(ilha, campos, mensagem):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(DIA, [_linha("A"), _linha("B")])
    r = importar_posicao(DIA, [_linha("A"), _linha("B", **campos)])
    assert r.com_erro == 1 and r.detalhe_erros[0]["mensagem"] == mensagem
    if not ({"cod_orgao", "cod_documento", "cod_credor"} & set(campos)):
        assert set(_ativos()) == {"A", "B"}                        # a chave com erro protege o gravado


def test_campos_opcionais_competencia_situacao_e_restos(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(DIA, [_linha("A", num_ano_competencia="2101", num_mes_competencia="2", cod_situacao="e",
                                  ind_restos_a_pagar="S", nom_credor=" Credor ", dsc_item="Item",
                                  cod_classe_prioridade="10", cod_tipo_documento="NP", cod_complemento="X1")])
    a = _ativos()["A"]
    assert (a.num_ano_competencia, a.num_mes_competencia, a.cod_situacao, a.ind_restos_a_pagar, a.nom_credor,
            a.dsc_item, a.cod_classe_prioridade, a.cod_tipo_documento, a.cod_complemento) == \
        (2101, 2, 'E', 'S', "Credor", "Item", "10", "NP", "X1")


def test_outra_conta_pagadora(ilha, monkeypatch):
    from fluxocaixa.services import documento_pagar_service as s

    r = s.importar_posicao(DIA, [_linha("PRINCIPAL", num_agencia="0001", num_conta="1.000"),
                                 _linha("OUTRA", num_agencia="2", num_conta="999"),
                                 _linha("SEM_CONTA")])
    assert r.outra_conta == 1
    assert {k: d.ind_outra_conta for k, d in _ativos().items()} == {"PRINCIPAL": 'N', "OUTRA": 'S', "SEM_CONTA": 'N'}
    monkeypatch.setattr(s, '_conta_unica', lambda: None)
    r = s.importar_posicao(DIA, [_linha("OUTRA", num_agencia="2", num_conta="999")])
    assert r.avisos == [s.AVISO_SEM_CONTA_UNICA] and _ativos()["OUTRA"].ind_outra_conta == 'N'


def test_conta_unica_normalizada_ou_ambigua(monkeypatch):
    from types import SimpleNamespace as NS

    from fluxocaixa.services import classificacao_conta_service as cc
    from fluxocaixa.services.documento_pagar_service import _conta_unica

    monkeypatch.setattr(cc, 'contas_ativas_do_tipo', lambda tipo: [NS(num_agencia="0001", num_conta="00123-4")])
    assert _conta_unica() == ('1', '1234')
    monkeypatch.setattr(cc, 'contas_ativas_do_tipo', lambda tipo: [])
    assert _conta_unica() is None
    monkeypatch.setattr(cc, 'contas_ativas_do_tipo', lambda tipo: [NS(num_agencia="1", num_conta="1")] * 2)
    assert _conta_unica() is None


def test_cabecalho_invalido(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao, validar_cabecalho
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="^A data da posição não pode ser futura.$"):
        importar_posicao(date(2101, 3, 21), [])
    with pytest.raises(RegraNegocioError, match="^A data da posição é obrigatória.$"):
        validar_cabecalho(None, 2101)
    with pytest.raises(RegraNegocioError, match="^O ano de exercício é obrigatório.$"):
        validar_cabecalho(DIA, None)
    with pytest.raises(RegraNegocioError, match="^O ano de exercício deve ser o ano da data da posição.$"):
        validar_cabecalho(DIA, 2100)


# ------------------------------------------------------------------ revisão (44a)

def test_orgao_com_escala_e_digito_unicode(ilha):
    from fluxocaixa.services.documento_pagar_service import _orgao, importar_posicao
    from fluxocaixa.services.validacao import RegraNegocioError

    assert [_orgao(v) for v in (Decimal("974401.00"), "974401,0", " 00974402 ", 974401.0)] == \
        [974401, 974401, 974402, 974401]
    assert [_orgao(v) for v in ("12.5", "abc", "²", "-1", "1e3")] == ["12.5", "abc", "²", "-1", 1000]
    with pytest.raises(RegraNegocioError, match="^O órgão ² não existe no cadastro"):
        importar_posicao(DIA, [_linha("A", orgao="²")])


@pytest.mark.parametrize("campos, mensagem", [
    ({"cod_natureza": "ABC"}, "O código da natureza deve ter dígitos."),
    ({"cod_natureza": "³³"}, "O código da natureza deve ter dígitos."),
    ({"ind_restos_a_pagar": "X"}, "O indicador de restos a pagar deve ser S ou N."),
    ({"num_ano_competencia": "²", "num_mes_competencia": "1"}, "A competência do documento deve ter ano e mês (1 a 12)."),
])
def test_normalizacoes_que_viram_erro(ilha, campos, mensagem):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    r = importar_posicao(DIA, [_linha("A", **campos)])
    assert r.detalhe_erros[0]["mensagem"] == mensagem


def test_documento_com_ponto_zero_nao_e_cortado_e_restos_pelo_identificador(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(DIA, [_linha("10.0", ind_restos_a_pagar="2"), _linha("11", ind_restos_a_pagar="1")])
    assert {d: a.ind_restos_a_pagar for d, a in _ativos().items()} == {"10.0": 'S', "11": 'N'}


def test_outra_conta_sem_agencia_compara_so_a_conta(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(DIA, [_linha("SEM_AGENCIA", num_conta="1000"), _linha("AGENCIA_ERRADA", num_agencia="9",
                                                                          num_conta="1000")])
    assert {d: a.ind_outra_conta for d, a in _ativos().items()} == {"SEM_AGENCIA": 'N', "AGENCIA_ERRADA": 'S'}


def test_reativacao_com_linha_em_erro_continua_inativa(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(DIA, [_linha("A"), _linha("B")])
    importar_posicao(DIA, [_linha("A")])
    r = importar_posicao(DIA, [_linha("A"), _linha("B", val_documento="1.234")])
    assert r.com_erro == 1 and set(_ativos()) == {"A"}


def test_api_sem_a_lista_e_documento_nulo():
    from fluxocaixa.extracao.mapeamento_json import mapear_item, tem_lista

    assert tem_lista({"dados": []}, "dados") and not tem_lista({"outro": 1}, "dados") and tem_lista({}, None)
    layout = {"campos": [{"caminho": "doc", "destino": "cod_documento"}, {"caminho": "org", "destino": "cod_orgao"},
                         {"caminho": "f", "destino": "cod_fonte"}]}
    linha = mapear_item({"doc": None, "org": "1", "f": "500"}, layout, cod_banco="1", agencia="1", conta="1")
    assert linha.cod_documento is None and linha.documento == {"cod_orgao": "1"}


def test_competencia_com_escala(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    importar_posicao(DIA, [_linha("A", num_ano_competencia=Decimal("2101.0"), num_mes_competencia=3.0)])
    a = _ativos()["A"]
    assert (a.num_ano_competencia, a.num_mes_competencia) == (2101, 3)


def test_api_opcional_ausente_e_conta_so_quando_mapeada(ilha, monkeypatch):
    from types import SimpleNamespace as NS

    from fluxocaixa.extracao.mapeamento_json import mapear_item
    from fluxocaixa.services.extracao_service import _carregar_documentos

    layout = {"campos": [{"caminho": "doc", "destino": "cod_documento"}, {"caminho": "org", "destino": "cod_orgao"},
                         {"caminho": "emi", "destino": "dat_emissao"}, {"caminho": "pro", "destino": "dat_programacao"},
                         {"caminho": "val", "destino": "val_documento"}, {"caminho": "ret", "destino": "val_retencao"}]}
    linha = mapear_item({"doc": "A", "org": "974401", "emi": "2101-03-01", "pro": "2101-03-12", "val": "5"},
                        layout, cod_banco="001", agencia="0", conta="0")   # sem "ret": não informado
    assert linha.documento.get("val_retencao") is None and linha.num_conta == "0"
    gravadas, erros, _itens, erro_lote = _carregar_documentos(NS(json_layout=layout, seq_fonte_extracao=None),
                                                              [linha], DIA)
    assert (gravadas, erros, erro_lote) == (1, [], None)
    a = _ativos()["A"]
    assert (a.num_conta, a.num_agencia, a.cod_banco, a.ind_outra_conta) == (None, None, None, 'N')   # não mapeada
    sem_chave = mapear_item({"org": "974401", "emi": "2101-03-01", "pro": "2101-03-12", "val": "5"},
                            layout, cod_banco="001", agencia="0", conta="0")
    assert "campo ausente" in sem_chave.mensagem                    # obrigatório ausente continua erro
