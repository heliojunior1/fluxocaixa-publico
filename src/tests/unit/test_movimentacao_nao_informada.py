"""Aplicações/resgates NÃO INFORMADOS × zero nas portas da carga (saldo-por-fundo R26).

Change proteger-saldo-automatizado: não informado vira None (a carga copia do
saldo substituído); zero informado é zero. Imports tardios (isolamento de banco).
"""
from decimal import Decimal

LAYOUT_JSON = {"campos": [{"caminho": "fundo", "destino": "cod_fundo"},
                          {"caminho": "saldo", "destino": "val_saldo"},
                          {"caminho": "apl", "destino": "val_aplicacoes"},
                          {"caminho": "resg", "destino": "val_resgates"}]}


def _mapear(item, layout=LAYOUT_JSON):
    from fluxocaixa.extracao.mapeamento_json import mapear_item

    return mapear_item(item, layout, cod_banco="001", agencia="0001", conta="1")


def test_mapeamento_sem_o_campo_ou_nulo_e_nao_informado_e_zero_e_zero(app):
    sem_mapear = _mapear({"fundo": "F", "saldo": "10"},
                         {"campos": LAYOUT_JSON["campos"][:2]})
    assert (sem_mapear.val_aplicacoes, sem_mapear.val_resgates) == (None, None)
    nulo = _mapear({"fundo": "F", "saldo": "10", "apl": None, "resg": ""})
    assert (nulo.val_aplicacoes, nulo.val_resgates) == (None, None)
    ausente = _mapear({"fundo": "F", "saldo": "10"})  # mapeado, ausente na resposta
    assert (ausente.val_aplicacoes, ausente.val_resgates) == (None, None)
    zero = _mapear({"fundo": "F", "saldo": "10", "apl": 0, "resg": "0"})
    assert (zero.val_aplicacoes, zero.val_resgates) == (Decimal("0.00"), Decimal("0.00"))


def test_arquivo_com_celula_vazia_e_nao_informado(app):
    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.extracao.parser_arquivo import parsear

    layout = {"separador": ";", "tem_header": False, "formato_decimal": "PT_BR",
              "colunas": [{"origem": 0, "destino": "cod_fundo"},
                          {"origem": 1, "destino": "val_saldo", "transformacao": "decimal"},
                          {"origem": 2, "destino": "val_aplicacoes", "transformacao": "decimal"},
                          {"origem": 3, "destino": "val_resgates", "transformacao": "decimal"}]}
    (linha,) = [e for e in parsear("F;10,00;;0,00\n".encode(), layout, "a.csv")
                if isinstance(e, LinhaExtraida)]
    assert linha.val_aplicacoes is None and linha.val_resgates == Decimal("0.00")


def test_api_ausente_ou_null_e_nao_informado(app):
    from fluxocaixa.domain.importacao_lote import LinhaImportacaoIn

    base = {"codBanco": "1", "numAgencia": "1", "numConta": "1", "codFundo": "F", "valSaldo": "1"}
    ausente = LinhaImportacaoIn.model_validate(base)
    assert (ausente.val_aplicacoes, ausente.val_resgates) == (None, None)
    zero = LinhaImportacaoIn.model_validate(dict(base, valAplicacoes="0", valResgates=None))
    assert (zero.val_aplicacoes, zero.val_resgates) == (Decimal("0"), None)


def test_csv_da_tela_coluna_vazia_e_nao_informado(app):
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.models.base import db
    from fluxocaixa.services.preprocessamento_adapters import _AdapterSaldos

    conta = DomicilioBancario(cod_banco="995", num_agencia="0001", num_conta="77777-1",
                          dsc_conta="Conta fictícia R26")
    db.session.add(conta)
    db.session.commit()
    try:
        _conferir_csv(_AdapterSaldos)
    finally:
        db.session.delete(conta)
        db.session.commit()


def _conferir_csv(_AdapterSaldos):

    csv = ("Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo\n"
           "20/07/2156;995;0001;77777-1;9999;;0;10,00\n")
    preview = _AdapterSaldos().parse_validar(csv.encode(), "saldos.csv", {})
    (linha,) = preview.linhas
    assert linha.dados["val_aplicacoes"] is None and linha.dados["val_resgates"] == "0"
    assert linha.dados["_exibe"]["Aplicações"] == "mantém"
    assert linha.dados["_exibe"]["Resgates"] == "0"
    ruim = ("Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo\n"
            "20/07/2156;995;0001;77777-1;9999;abc;;10,00\n")
    (erro,) = _AdapterSaldos().parse_validar(ruim.encode(), "s.csv", {}).linhas
    assert erro.mensagem == "Valor de aplicações inválido."



def test_padroes_das_portas_sao_nao_informado(app):
    from decimal import Decimal as D

    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.services.importacao_lote_service import LinhaLote

    lote = LinhaLote(cod_banco="1", num_agencia="1", num_conta="1", cod_fundo="F",
                     dsc_fundo="", val_saldo=D(1))
    extraida = LinhaExtraida(cod_banco="1", num_agencia="1", num_conta="1", cod_fundo="F",
                             dsc_fundo="", val_saldo=D(1))
    assert (lote.val_aplicacoes, lote.val_resgates) == (None, None)
    assert (extraida.val_aplicacoes, extraida.val_resgates) == (None, None)


def test_arquivo_sem_a_coluna_mapeada_e_nao_informado(app):
    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.extracao.parser_arquivo import parsear

    layout = {"separador": ";", "tem_header": False, "formato_decimal": "PT_BR",
              "colunas": [{"origem": 0, "destino": "cod_fundo"},
                          {"origem": 1, "destino": "val_saldo", "transformacao": "decimal"}]}
    (linha,) = [e for e in parsear("F;10,00\n".encode(), layout, "a.csv")
                if isinstance(e, LinhaExtraida)]
    assert (linha.val_aplicacoes, linha.val_resgates) == (None, None)


def test_extracao_repassa_nao_informado_ao_lote(app):
    from datetime import date
    from decimal import Decimal as D

    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.services.extracao_service import _linha_lote

    linha = LinhaExtraida(cod_banco="1", num_agencia="1", num_conta="1", cod_fundo="F",
                          dsc_fundo="", val_saldo=D(1))
    lote = _linha_lote(linha, date(2156, 7, 1))
    assert (lote.val_aplicacoes, lote.val_resgates) == (None, None)
