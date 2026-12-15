"""O banco mapeado no layout vence o do config (change conta-de-destino-pela-linha)."""


def test_banco_mapeado_tem_prioridade(app):
    from fluxocaixa.extracao.mapeamento_json import mapear_item

    layout = {"campos": [{"caminho": "v", "destino": "val_saldo"},
                         {"caminho": "b", "destino": "cod_banco"}]}
    linha = mapear_item({"v": "1.00", "b": "777"}, layout, cod_banco="001", agencia="1", conta="2")
    assert linha.cod_banco == "777"
    sem = mapear_item({"v": "1.00"}, {"campos": [{"caminho": "v", "destino": "val_saldo"}]},
                      cod_banco="001", agencia="1", conta="2")
    assert sem.cod_banco == "001"
