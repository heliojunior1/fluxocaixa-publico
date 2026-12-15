"""Rotas da carga de saldos com movimentação não informada (saldo-por-fundo R26).

Change proteger-saldo-automatizado: a API devolve o contador e mantém a
movimentação; a confirmação da importação pela tela não mostra sucesso quando a
gravação recusou a linha. Massa fictícia (conta 994/0001/55555-1, ano 2157).
"""
import html


def _conta_e_fundo(ind_status_fundo="A"):
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento
    from fluxocaixa.models.base import db

    conta = DomicilioBancario.query.filter_by(cod_banco="994", num_agencia="0001",
                                          num_conta="55555-1").first()
    if conta is None:
        conta = DomicilioBancario(cod_banco="994", num_agencia="0001", num_conta="55555-1",
                              dsc_conta="Conta rota R26", ind_status="A")
        db.session.add(conta)
    fundo = FundoInvestimento.query.filter_by(cod_fundo="R26F").first()
    if fundo is None:
        from fluxocaixa.services.fundo_service import criar_fundo

        fundo = criar_fundo("R26F", "Fundo rota R26")
    fundo.ind_status = ind_status_fundo
    db.session.commit()
    return conta, fundo


def _limpar():
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento, PosicaoFundo
    from fluxocaixa.models.base import db

    db.session.rollback()
    conta = DomicilioBancario.query.filter_by(cod_banco="994", num_conta="55555-1").first()
    fundo = FundoInvestimento.query.filter_by(cod_fundo="R26F").first()
    if conta is not None:
        PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta).delete()
    if fundo is not None:
        fundo.ind_status = "A"
    db.session.commit()


def _lote(**valores):
    linha = {"codBanco": "994", "numAgencia": "0001", "numConta": "55555-1",
             "codFundo": "R26F", "valSaldo": "100.00", **valores}
    return {"dataSaldo": "2157-03-10", "linhas": [linha]}


def test_api_mantem_movimentacao_e_devolve_o_contador(client):
    _conta_e_fundo()
    try:
        primeira = client.post("/api/saldo/importacao-lote",
                               json=_lote(valAplicacoes="40.00", valResgates="0"))
        assert primeira.json()["saldosComMovimentacaoMantida"] == 0
        segunda = client.post("/api/saldo/importacao-lote",
                              json=_lote(valAplicacoes=None))
        corpo = segunda.json()
        assert corpo["linhasInseridas"] == 1 and corpo["saldosComMovimentacaoMantida"] == 1
        from fluxocaixa.models import FundoInvestimento, PosicaoFundo

        fundo = FundoInvestimento.query.filter_by(cod_fundo="R26F").one()
        ativa = PosicaoFundo.query.filter_by(ind_status="A", seq_fundo=fundo.seq_fundo).one()
        assert (str(ativa.val_aplicacoes), str(ativa.val_resgates)) == ("40.00", "0.00")
    finally:
        _limpar()


def test_confirmacao_da_tela_mostra_o_contador(client):
    _conta_e_fundo()
    try:
        client.post("/api/saldo/importacao-lote",
                    json=_lote(valAplicacoes="40.00", valResgates="0"))
        csv = ("Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo\n"
               "10/03/2157;994;0001;55555-1;R26F;;;120,00\n")
        pagina = _importar_e_confirmar(client, csv)
        assert "1 saldo(s) com aplicações/resgates mantidos do saldo substituído." in pagina
    finally:
        _limpar()


def test_confirmacao_com_linha_recusada_na_gravacao_nao_e_sucesso(client, monkeypatch):
    _conta_e_fundo()
    try:
        csv = ("Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo\n"
               "10/03/2157;994;0001;55555-1;R26F;;;120,00\n")
        # o fundo é inativado entre a prévia e a confirmação
        from fluxocaixa.web import importacao as rota

        original = rota.confirmar

        def inativa_antes(*args, **kwargs):
            _conta_e_fundo("I")
            return original(*args, **kwargs)

        monkeypatch.setattr(rota, "confirmar", inativa_antes)
        pagina = _importar_e_confirmar(client, csv)
        assert 'data-testid="flash-erro"' in pagina
        assert "O fundo informado está inativo." in pagina
    finally:
        _limpar()


def _importar_e_confirmar(client, csv):
    import re

    resp = client.post("/saldos-bancarios/importar",
                       files={"file": ("saldos.csv", csv.encode(), "text/csv")},
                       headers={"Accept": "text/html"})
    token = re.search(r"/importacoes/([\w-]+)/confirmar", resp.text).group(1)
    final = client.post(f"/importacoes/{token}/confirmar", data={"tipo": "saldos"},
                        headers={"Accept": "text/html"})
    return html.unescape(final.text)
