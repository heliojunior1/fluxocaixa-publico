"""Recusa da edição de saldo sem linha ativa, pela ROTA da tela.

Spec saldo-por-fundo R23 (change preservar-origem-na-edicao-de-saldo). O BDD
chama o serviço; aqui, o caminho da tela: flash + redirect, nada gravado.
"""


def test_editar_chave_sem_saldo_pela_tela_volta_com_flash(client):
    from fluxocaixa.models import DomicilioBancario, PosicaoFundo
    from fluxocaixa.models.base import db
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    conta = DomicilioBancario.query.filter_by(cod_banco="996", num_agencia="0003",
                                          num_conta="12345-6").first()
    if conta is None:
        conta = DomicilioBancario(cod_banco="996", num_agencia="0003", num_conta="12345-6",
                              dsc_conta="Conta rota F02", ind_status="A")
        db.session.add(conta)
        db.session.commit()
    fundo = garantir_fundo_geral()

    resp = client.post("/saldos-bancarios/editar", data={
        "seq_conta": conta.seq_conta, "seq_fundo": fundo.seq_fundo,
        "dat_saldo": "2158-01-10", "val_saldo": "10.00",
    }, headers={"Accept": "text/html", "Referer": "http://testserver/saldos-bancarios?visao=fundo"},
        follow_redirects=False)

    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/saldos-bancarios")
    pagina = client.get(resp.headers["location"], headers={"Accept": "text/html"}).text
    assert "Não há saldo ativo" in pagina
    assert PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta).count() == 0
