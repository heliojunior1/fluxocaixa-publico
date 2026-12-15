"""Steps BDD — saldo pela tela com layout cadastrado (importacao-arquivos R17).

Change importar-saldo-por-layout-cadastrado. Massa fictícia: fonte "Relatório
R17" (sistema SISR17, banco constante 999), conta 999/0001/01000123456, 2162.
"""
import html as html_mod
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../importacao-arquivos/saldo_por_layout_cadastrado.feature")

LAYOUT = {
    "separador": ";", "encoding": "utf-8-sig", "tem_header": True,
    "header_esperado": ["Conta", "Produto", "Valor Líquido"],
    "cabecalho_apos_preambulo": True,
    "rotulo_data_referencia": "Data de Referência:",
    "rotulo_total_controle": "Total:",
    "valor_constante": {"destino": "cod_banco", "valor": "999"},
    "de_para_produto": {"PRODUTO SEM CODIGO": "95"},
    "colunas": [
        {"origem": 0, "destino": "num_agencia+num_conta", "transformacao": "conta_composta"},
        {"origem": 1, "destino": "cod_fundo+dsc_fundo", "transformacao": "codigo_antes_hifen_sem_zeros"},
        {"origem": 2, "destino": "val_saldo", "transformacao": "decimal"},
    ],
}
NOMES = ("Relatório R17", "Relatório R17 B", "Relatório R17 C", "Relatório R17 M", "Relatório R17 Lanc")


def _db():
    from fluxocaixa.models.base import db

    return db


def _relatorio(data="01/03/2162", preambulo=True) -> bytes:
    linhas = ["Banco Fictício S.A.;"]
    if preambulo:
        linhas += [f"Data de Referência:;{data}", "Total:;1.500,00"]
    linhas += ["Conta;Produto;Valor Líquido",
               "0001 01 00012345-6;0055 - FUNDO ALFA;1.000,00",
               "0001 01 00012345-6;PRODUTO SEM CODIGO;300,00",
               "0001 01 00012345-6;OUTRO SEM CODIGO;200,00"]
    return "\n".join(linhas).encode()


def _modelo(dia="01/03/2162") -> bytes:
    return (f"Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo\n"
            f"{dia};999;0001;01000123456;55;;;1.234,00\n").encode()


def _limpar():
    from fluxocaixa.models import (
        DomicilioBancario,
        ExecucaoExtracao,
        FonteExtracao,
        PosicaoFundo,
        SistemaExterno,
    )

    _db().session.rollback()
    sistema = SistemaExterno.query.filter_by(txt_sigla="SISR17").first()
    if sistema is not None and sistema.ind_status != "A":
        sistema.ind_status = "A"
    conta = DomicilioBancario.query.filter_by(cod_banco="999", num_conta="01000123456").first()
    if conta is not None:
        PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta).delete()
    for nome in NOMES:
        fonte = FonteExtracao.query.filter_by(nom_fonte=nome).first()
        if fonte is not None:
            ExecucaoExtracao.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
            _db().session.delete(fonte)
    _db().session.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _criar_fonte(nome, sigla, layout=LAYOUT):
    from fluxocaixa.services.extracao_service import criar_fonte

    from ..conftest_extracao import garantir_sistema_origem

    garantir_sistema_origem(sigla)
    return criar_fonte(nom_fonte=nome, cod_tipo_conector="FTP_ARQUIVO", sigla_sistema=sigla,
                       json_config={"protocolo": "PASTA_LOCAL", "diretorio": _raiz(),
                                    "padrao_nome": "rel_{:%Y%m%d}.csv"},
                       json_layout=layout)


def _raiz():
    import os

    return os.environ.get("EXTRACAO_PASTA_RAIZ", ".")


def _fonte(nome):
    from fluxocaixa.models import FonteExtracao

    _db().session.expire_all()
    return FonteExtracao.query.filter_by(nom_fonte=nome).first()


@given(parsers.parse('a fonte de layout de relatório "{nome}" e a conta do relatório'))
def fonte_e_conta(nome):
    from fluxocaixa.models import DomicilioBancario

    if DomicilioBancario.query.filter_by(cod_banco="999", num_agencia="0001", num_conta="01000123456").first() is None:
        _db().session.add(DomicilioBancario(cod_banco="999", num_agencia="0001", num_conta="01000123456",
                                        dsc_conta="Conta R17", ind_status="A"))
        _db().session.commit()
    _criar_fonte(nome, "SISR17")


def _importar(contexto, arquivos, escolha="auto"):
    from fluxocaixa.services.preprocessamento import criar_preview_varios

    contexto["sessao"] = {}
    contexto["token"], contexto["preview"] = criar_preview_varios(
        "saldos", [(nome, conteudo, None) for nome, conteudo in arquivos], contexto["sessao"],
        {"layout": escolha})
    contexto["arquivos"] = contexto["preview"].contexto["arquivos"]


@when("importo pela tela, com o layout detectado, o modelo e o relatório de 01/03/2162")
def modelo_e_relatorio(contexto):
    # o modelo vem PRIMEIRO no envio; mesmo assim prevalece (gravado por último)
    _importar(contexto, [("modelo.csv", _modelo()), ("rel_21620301.csv", _relatorio())])


@when("importo pela tela, com o layout detectado, dois relatórios de 01/03/2162")
def dois_relatorios(contexto):
    _importar(contexto, [("rel_a.csv", _relatorio()), ("rel_b.csv", _relatorio())])


@when(parsers.parse('importo pela tela, com o layout "{nome}" escolhido, o modelo CSV'))
def escolhido(contexto, nome):
    _importar(contexto, [("modelo.csv", _modelo())], f"fonte:{_fonte(nome).seq_fonte_extracao}")


@given(parsers.parse('o layout "{nome}" sem a data de referência e sem o total'))
def sem_data(nome):
    fonte = _fonte(nome)
    layout = {k: v for k, v in LAYOUT.items() if k not in ("rotulo_data_referencia", "rotulo_total_controle")}
    fonte.json_layout = layout
    _db().session.commit()


@when(parsers.parse('importo pela tela, com o layout detectado, o relatório chamado "{nome}"'))
def relatorio_nome(contexto, nome):
    _importar(contexto, [(nome, _relatorio(preambulo=False))])


@when(parsers.parse('importo pela tela, com o layout detectado, o relatório de {data} chamado "{nome}"'))
def relatorio_data_nome(contexto, data, nome):
    _importar(contexto, [(nome, _relatorio(data=data))])


@when(parsers.parse("importo pela tela, com o layout detectado, o relatório de {data}"))
def relatorio(contexto, data):
    _importar(contexto, [("rel_21620301.csv", _relatorio(data=data))])


def _item(contexto, nome=None):
    itens = [a for a in contexto["arquivos"] if nome is None or a["nome"].startswith(nome)]
    return itens[-1]


@then(parsers.parse('o resumo traz o relatório com o formato "{fmt}", a data {data} e {n:d} pulada'))
def resumo(contexto, fmt, data, n):
    item = _item(contexto, "rel_")
    assert item["situacao"] == "ACEITO", item
    d, m, a = data.split("/")
    assert (item["formato"], item["data_referencia"], item["puladas"]) == (fmt, f"{a}-{m}-{d}", n)


@then(parsers.parse("o resumo traz o relatório com a data {data}"))
def resumo_data(contexto, data):
    item = _item(contexto)
    d, m, a = data.split("/")
    assert item["situacao"] == "ACEITO" and item["data_referencia"] == f"{a}-{m}-{d}", item


@when("confirmo a importação desses arquivos")
def confirma(contexto):
    from fluxocaixa.services.preprocessamento import confirmar

    contexto["resultado"] = confirmar(contexto["token"], contexto["sessao"])


def _saldo(cod, dia):
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento, PosicaoFundo

    _db().session.expire_all()
    conta = DomicilioBancario.query.filter_by(cod_banco="999", num_conta="01000123456").one()
    fundo = FundoInvestimento.query.filter_by(cod_fundo=cod).one()
    d, m, a = (int(x) for x in dia.split("/"))
    return PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta, seq_fundo=fundo.seq_fundo,
                                           dat_saldo=date(a, m, d), ind_status="A").one()


def _origem(saldo):
    from fluxocaixa.models import SistemaExterno, CanalSaldo

    tipo = CanalSaldo.query.get(saldo.seq_tipo_origem).txt_sigla
    sistema = SistemaExterno.query.get(saldo.seq_sistema_origem).txt_sigla if saldo.seq_sistema_origem else None
    return tipo, sistema


@then(parsers.parse('o fundo "{cod}" em {dia} tem "{valor}" IMPORTADO'))
def importado(cod, dia, valor):
    saldo = _saldo(cod, dia)
    assert (Decimal(str(saldo.val_saldo)), _origem(saldo)) == (Decimal(valor), ("IMPORTADO", None))


@then(parsers.parse('o fundo "{cod}" em {dia} tem "{valor}" AUTOMATIZADO do sistema "{sigla}"'))
def automatizado(cod, dia, valor, sigla):
    saldo = _saldo(cod, dia)
    assert (Decimal(str(saldo.val_saldo)), _origem(saldo)) == (Decimal(valor), ("AUTOMATIZADO", sigla))


@then(parsers.re(r'os dois relatórios estão recusados com "(?P<texto>.+)"$'))
def dois_recusados(contexto, texto):
    assert [a["motivo"] for a in contexto["arquivos"]] == [texto, texto]
    assert contexto["preview"].linhas == []


@then(parsers.re(r'o arquivo é recusado com "(?P<texto>.+)"$'))
def recusado(contexto, texto):
    texto = texto.replace('\\"', '"')
    item = _item(contexto)
    assert item["situacao"] == "RECUSADO" and item["motivo"].startswith(texto), item


@given(parsers.parse('outra fonte "{nome}" com o mesmo cabeçalho e outro sistema'))
def outra_fonte(nome):
    _criar_fonte(nome, "SISR17B")


@when(parsers.parse('a fonte "{nome}" é inativada'))
def inativa(nome):
    fonte = _fonte(nome)
    fonte.ind_status = "I"
    _db().session.commit()


@then(parsers.parse('o resultado diz que o relatório foi recusado com "{texto}"'))
def recusado_no_gravar(contexto, texto):
    assert contexto["resultado"].por_arquivo == [{"nome": "rel_21620301.csv", "recusado": texto}]


@when("abro a tela de saldos")
def tela(contexto, client):
    contexto["html"] = html_mod.unescape(client.get("/saldos-bancarios").text)


@then(parsers.parse('o seletor de layout oferece "{nome}"'))
def seletor(contexto, nome):
    trecho = contexto["html"].split('data-testid="import-layout"')[1].split("</select>")[0]
    assert f">{nome}<" in trecho



@then(parsers.parse('o fundo "{cod}" foi auto-cadastrado com a descrição "{dsc}"'))
def fundo_auto(cod, dsc):
    from fluxocaixa.models import FundoInvestimento

    assert FundoInvestimento.query.filter_by(cod_fundo=cod).one().dsc_fundo == dsc


@then("um layout sem preâmbulo não reconhece o cabeçalho fora da primeira linha")
def reconhece_primeira():
    from fluxocaixa.extracao.parser_arquivo import reconhece

    layout = {"header_esperado": ["A", "B"], "colunas": [{"origem": 0, "destino": "cod_fundo"}]}
    assert reconhece(b"A;B\n1;2", layout)
    assert not reconhece(b"x;y\nA;B\n1;2", layout)
    assert reconhece(b"x:;y\nA;B\n1;2", dict(layout, cabecalho_apos_preambulo=True))



# --- revisão ------------------------------------------------------------------------

@given(parsers.parse('uma fonte de arquivo "{nome}" de lançamentos com o mesmo layout'))
def fonte_lancamento(nome):
    from fluxocaixa.models import FonteExtracao

    from ..conftest_extracao import garantir_sistema_origem

    from fluxocaixa.models import SistemaExterno

    garantir_sistema_origem("SISR17")
    sistema = SistemaExterno.query.filter_by(txt_sigla="SISR17").one()
    # direto no banco: o serviço não cria fonte de arquivo com destino de lançamento
    _db().session.add(FonteExtracao(
        nom_fonte=nome, cod_tipo_conector="FTP_ARQUIVO", cod_destino="LANCAMENTO",
        seq_sistema_origem=sistema.seq_sistema_origem, ind_status="A",
        json_config={"protocolo": "PASTA_LOCAL", "diretorio": _raiz(), "padrao_nome": "x.csv"},
        json_layout=LAYOUT))
    _db().session.commit()


@when(parsers.parse('importo pela tela, com a fonte "{nome}" escolhida, o relatório de {data}'))
def escolhida(contexto, nome, data):
    _importar(contexto, [("rel_21620301.csv", _relatorio(data=data))],
              f"fonte:{_fonte(nome).seq_fonte_extracao}")


@when(parsers.parse('envio pela rota o layout "{valor}"'))
def rota_layout(contexto, client, valor):
    contexto["resp"] = client.post("/saldos-bancarios/importar",
                                   files=[("file", ("m.csv", _modelo(), "text/csv"))],
                                   data={"layout": valor}, headers={"Accept": "text/html"})


@then("a rota responde sem erro de servidor")
def sem_500(contexto):
    resp = contexto["resp"]
    assert resp.status_code == 200 and 'data-testid="resumo-arquivos"' in resp.text, resp.status_code


@given(parsers.parse('o sistema "{sigla}" inativo'))
def sistema_inativo(sigla):
    from fluxocaixa.models import SistemaExterno

    sistema = SistemaExterno.query.filter_by(txt_sigla=sigla).first()
    sistema.ind_status = "I"
    _db().session.commit()


@when(parsers.parse("importo pela tela, com o layout detectado, o relatório de {data} com uma conta não cadastrada"))
def conta_nao_cadastrada(contexto, data):
    conteudo = _relatorio(data=data).decode().replace(
        "0001 01 00012345-6;PRODUTO SEM CODIGO", "0001 01 00099999-9;PRODUTO SEM CODIGO").encode()
    _importar(contexto, [("rel_21620301.csv", conteudo)])


@then(parsers.parse("a linha com erro de conta aparece como a linha {n:d} do arquivo"))
def linha_fisica(contexto, n):
    erros = [l for l in contexto["preview"].linhas if l.status == "erro"]
    assert len(erros) == 1 and "não cadastrada" in erros[0].mensagem
    assert erros[0].dados["_exibe"]["Linha"] == n


@given(parsers.parse('outra fonte "{nome}" com o cabeçalho "{cabecalho}"'))
def outra_cabecalho(nome, cabecalho):
    _criar_fonte(nome, "SISR17", dict(LAYOUT, header_esperado=cabecalho.split(";")))


@when(parsers.parse("importo pela tela, com o layout detectado, um relatório de cada layout em {data}"))
def um_de_cada(contexto, data):
    outro = _relatorio(data=data).decode().replace("Valor Líquido", "Valor Final").encode()
    _importar(contexto, [("rel_a.csv", _relatorio(data=data)), ("rel_c.csv", outro)])


@when(parsers.parse("importo pela tela, com o layout detectado, relatórios de {d1} e {d2}"))
def dois_dias(contexto, d1, d2):
    _importar(contexto, [("rel_a.csv", _relatorio(data=d1)), ("rel_b.csv", _relatorio(data=d2))])


@then("todos os arquivos estão aceitos")
def todos_aceitos(contexto):
    assert [a["situacao"] for a in contexto["arquivos"]] == ["ACEITO"] * len(contexto["arquivos"]), \
        contexto["arquivos"]


@given(parsers.parse('outra fonte "{nome}" com o cabeçalho do modelo'))
def fonte_modelo(nome):
    cabecalho = ["Data", "Banco", "Agencia", "Conta", "CodFundo", "Aplicacoes", "Resgates", "Saldo"]
    layout = {"header_esperado": cabecalho, "colunas": [{"origem": 7, "destino": "val_saldo",
                                                         "transformacao": "decimal"}]}
    _criar_fonte(nome, "SISR17", layout)


@when("importo pela tela, com o layout detectado, só o modelo")
def so_modelo(contexto):
    _importar(contexto, [("modelo.csv", _modelo())])


@then(parsers.parse('o arquivo está aceito no formato "{fmt}"'))
def aceito_formato(contexto, fmt):
    item = _item(contexto)
    assert (item["situacao"], item["formato"]) == ("ACEITO", fmt), item



@given(parsers.parse('o layout "{nome}" sem o total de controle'))
def sem_total(nome):
    fonte = _fonte(nome)
    fonte.json_layout = {k: v for k, v in LAYOUT.items() if k != "rotulo_total_controle"}
    _db().session.commit()


@when(parsers.parse("importo pela tela, com o layout detectado, o relatório de {data} com a primeira conta inválida"))
def primeira_invalida(contexto, data):
    conteudo = _relatorio(data=data).decode().replace(
        "0001 01 00012345-6;0055 - FUNDO ALFA", "ABC;0055 - FUNDO ALFA").encode()
    _importar(contexto, [("rel_21620301.csv", conteudo)])


@then("as linhas da prévia estão na ordem do arquivo")
def ordem_do_arquivo(contexto):
    numeros = [l.dados["_exibe"]["Linha"] for l in contexto["preview"].linhas]
    assert numeros == sorted(numeros) and numeros[0] == 5, numeros
    assert contexto["preview"].linhas[0].status == "erro"
