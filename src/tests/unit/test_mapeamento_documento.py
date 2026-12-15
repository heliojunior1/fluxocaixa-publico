"""Destinos de documento no mapeamento de campos (change registrar-anulacao-de-documento)."""
from datetime import date


def test_mapear_item_repassa_documento_e_coage_a_data(app):
    from fluxocaixa.extracao.mapeamento_json import mapear_item

    layout = {"campos": [{"caminho": "v", "destino": "val_saldo"},
                         {"caminho": "doc", "destino": "cod_documento"},
                         {"caminho": "anul", "destino": "cod_documento_anulacao"},
                         {"caminho": "data", "destino": "dat_cancelamento"}]}
    linha = mapear_item({"v": "0", "doc": "D1", "anul": "A9", "data": "2291-07-15"}, layout,
                        cod_banco="", agencia="", conta="")
    assert (linha.cod_documento, linha.cod_documento_anulacao, linha.dat_cancelamento) == \
        ("D1", "A9", date(2291, 7, 15))


def test_layout_de_arquivo_nao_oferece_os_destinos_de_documento(app):
    from fluxocaixa.extracao.parser_arquivo import _DESTINOS_SIMPLES

    assert not {"cod_documento", "cod_documento_anulacao", "dat_cancelamento"} & _DESTINOS_SIMPLES
