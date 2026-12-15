"""Unitários — funções puras da importação de lançamentos (importacao-arquivos
R9–R16, porte da referência). O primeiro teste pede `app`."""
from datetime import date
from decimal import Decimal

import pytest


def _svc():
    from fluxocaixa.services import importacao_lancamento_service as svc

    return svc


@pytest.mark.parametrize("texto, esperado", [
    ("10/03/2202", date(2202, 3, 10)), (" 01/01/2026 ", date(2026, 1, 1)),
])
def test_data_br_estrita(app, texto, esperado):
    assert _svc().ler_data_br(texto) == esperado


@pytest.mark.parametrize("texto, mensagem", [
    ("", "Data não informada."),
    ("31/02/2026", 'Data "31/02/2026" inválida: use uma data existente no formato dd/MM/aaaa.'),
    ("2026-03-10", 'Data "2026-03-10" inválida'),
    ("1/3/2026", 'Data "1/3/2026" inválida'),
])
def test_data_br_recusada(app, texto, mensagem):
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as erro:
        _svc().ler_data_br(texto)
    assert str(erro.value).startswith(mensagem)


@pytest.mark.parametrize("texto, esperado", [
    ("1000", "1000"), ("1000,5", "1000.5"), ("1.234,56", "1234.56"), ("12.345.678,90", "12345678.90"),
    ("-10,00", "-10.00"),
])
def test_numero_br_estrito(app, texto, esperado):
    assert _svc().ler_numero_br(texto) == Decimal(esperado)


@pytest.mark.parametrize("texto", ["1234.56", "1.000", "1.234,5", "1,234", "12,345", "+10", "1 000", "٣"])
def test_numero_br_recusado(app, texto):
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="em formato inválido"):
        _svc().ler_numero_br(texto)


def test_cabecalho_tolerante_e_estrito(app):
    from fluxocaixa.services.validacao import RegraNegocioError

    svc = _svc()
    svc.conferir_cabecalho(['﻿"data"', " Qualificador ", "banco", "AGENCIA", "domicilio",
                            "tipo_lancamento", "valor", "", ""])
    for ruim in (["DATA", "QUALIFICADOR"], list(svc.CABECALHO) + ["EXTRA"],
                 ["DATA", "", "QUALIFICADOR", "BANCO", "AGENCIA", "DOMICILIO", "TIPO_LANCAMENTO", "VALOR"]):
        with pytest.raises(RegraNegocioError, match="Cabeçalho do arquivo diferente do modelo"):
            svc.conferir_cabecalho(ruim)


def test_ler_arquivo_recusas_e_linhas_em_branco(app):
    from fluxocaixa.services.validacao import RegraNegocioError

    svc = _svc()
    cab = ";".join(svc.CABECALHO)
    with pytest.raises(RegraNegocioError, match="Formato de arquivo inválido."):
        svc.ler_arquivo(b"x", "lanc.xlsx")
    with pytest.raises(RegraNegocioError, match="codificação UTF-8"):
        svc.ler_arquivo((cab + "\n10/03/2026;Previdência").encode("latin-1"), "lanc.csv")
    with pytest.raises(RegraNegocioError, match="aspas sem fechar"):
        svc.ler_arquivo((cab + '\n10/03/2026;"1.1;1;1;1;C;1,00').encode(), "lanc.csv")
    with pytest.raises(RegraNegocioError, match="O arquivo está vazio."):
        svc.ler_arquivo((cab + "\n;;;;;;\n\n").encode(), "lanc.csv")
    linhas = svc.ler_arquivo((cab + "\n;;;;;;\n10/03/2026;1.1;1;1;1;C;1,00").encode(), "lanc.csv")
    assert [n for n, _ in linhas] == [3]          # numeração do arquivo; em branco não conta


def test_modelo_so_com_o_cabecalho(app):
    svc = _svc()
    assert svc.modelo_csv().decode() == ";".join(svc.CABECALHO) + "\r\n"


def test_leitura_como_a_referencia(app):
    from fluxocaixa.services.validacao import RegraNegocioError

    svc = _svc()
    cab = ";".join(svc.CABECALHO)
    # fim de linha só \r; espaço antes da aspa ignorado; 8ª coluna sozinha = em branco
    linhas = svc.ler_arquivo((cab + '\r10/03/2026; "1.1";1;1;1;C;1,00\r;;;;;;;x').encode(), "a.csv")
    assert linhas == [(2, ["10/03/2026", "1.1", "1", "1", "1", "C", "1,00"])]
    # erro de leitura que não é de aspas tem mensagem própria
    with pytest.raises(RegraNegocioError, match="Não foi possível ler o arquivo. Corrija"):
        svc.ler_arquivo((cab + '\n"1.1"x;1;1;1;1;C;1,00').encode(), "a.csv")


def test_limite_de_linhas_conta_o_arquivo_inteiro(app, monkeypatch):
    from fluxocaixa.services import preprocessamento
    from fluxocaixa.services.validacao import RegraNegocioError

    svc = _svc()
    monkeypatch.setattr(preprocessamento, "MAX_LINHAS", 2)
    conteudo = "\n".join([";".join(svc.CABECALHO)] + ["10/04/2026;1.1;1;1;1;C;1,00"] * 3).encode()
    with pytest.raises(RegraNegocioError, match="excede o limite de 2 linhas"):
        svc.analisar(conteudo, "a.csv", date(2026, 3, 1), date(2026, 3, 31))  # todas fora


def test_rota_exige_competencia_e_so_validas_explicito(client, monkeypatch):
    from fluxocaixa.services import preprocessamento

    svc = _svc()
    conteudo = (";".join(svc.CABECALHO) + "\n10/03/2026;9.9;1;1;1;C;1,00").encode()
    resp = client.post("/saldos/import", files={"file": ("a.csv", conteudo, "text/csv")},
                       headers={"Accept": "text/html"}, follow_redirects=False)
    assert resp.status_code == 303                      # sem competência: recusa com flash
    assert "competência" in client.get(resp.headers["location"]).text

    capturado = {}

    def falso(token, sessao, opcoes=None):
        capturado.update(opcoes or {})
        return {"sucesso": 0, "erros": ["Lote desfeito X"]}

    monkeypatch.setattr("fluxocaixa.web.importacao.confirmar", falso)
    monkeypatch.setattr("fluxocaixa.web.importacao.obter_preview",
                        lambda token, sessao: preprocessamento.Preview(
                            tipo="lancamentos", arquivo="a.csv", colunas=[], linhas=[],
                            contexto={"retorno": "/saldos"}))
    resp = client.post("/importacoes/tok/confirmar", data={}, headers={"Accept": "text/html"},
                       follow_redirects=False)
    assert capturado == {"somente_validas": False}      # sem escolha explícita, não força
    html = client.get(resp.headers["location"]).text
    assert 'data-testid="flash-erro"' in html and "Importação não concluída: Lote desfeito X" in html
