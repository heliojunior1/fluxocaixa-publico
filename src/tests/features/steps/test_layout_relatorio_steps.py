"""Steps BDD — layout de relatório (extracao-configuravel R33). Massa fictícia."""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../extracao-configuravel/layout_relatorio.feature")

LAYOUT = {
    "separador": ";", "encoding": "utf-8-sig", "tem_header": True,
    "header_esperado": ["Conta", "Produto", "Valor Líquido"],
    "cabecalho_apos_preambulo": True,
    "rotulo_data_referencia": "Data de Referência:",
    "rotulo_total_controle": "Total:",
    "valor_constante": {"destino": "num_agencia", "valor": "0001"},
    "de_para_produto": {"produto  sem codigo": "95"},
    "colunas": [
        {"origem": 0, "destino": "num_agencia+num_conta", "transformacao": "conta_composta"},
        {"origem": 1, "destino": "cod_fundo+dsc_fundo", "transformacao": "codigo_antes_hifen_sem_zeros"},
        {"origem": 2, "destino": "val_saldo", "transformacao": "decimal"},
    ],
}


def _relatorio(data="01/03/2161", total="1.500,00", agencia="0001", cabecalho="Conta;Produto;Valor Líquido",
               conta="0001 01 00012345-6", sem_data=False, sem_total=False) -> bytes:
    linhas = ["Banco Fictício S.A.;"]
    if not sem_data:
        linhas.append(f"Data de Referência:;{data}")
    if not sem_total:
        linhas.append(f"Total:;{total}")
    linhas += [cabecalho,
               f"{conta};0055 - FUNDO ALFA;1.000,00",
               "0001 01 00012345-6;PRODUTO SEM CODIGO;300,00",
               f"{agencia} 01 00012345-6;OUTRO SEM CODIGO;200,00"]
    return "\n".join(linhas).encode()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _app(app):
    """Importar `fluxocaixa` antes do fixture `app` cria o engine no banco
    errado e quebra o login dos arquivos seguintes."""
    yield


def _ler(contexto, conteudo, dia=date(2161, 3, 1)):
    from fluxocaixa.extracao.parser_arquivo import ParserArquivoError, parsear

    try:
        contexto["itens"] = list(parsear(conteudo, LAYOUT, "rel.csv", dia_esperado=dia))
        contexto["recusa"] = None
    except ParserArquivoError as exc:
        contexto["recusa"] = str(exc)


def _dia(texto):
    d, m, a = (int(x) for x in texto.split("/"))
    return date(a, m, d)


@when(parsers.parse('leio o relatório do dia {dia} com o total "{total}"'))
def le(contexto, dia, total):
    _ler(contexto, _relatorio(total=total), _dia(dia))


@when(parsers.parse('leio o relatório com uma linha da agência "{agencia}"'))
def le_agencia(contexto, agencia):
    _ler(contexto, _relatorio(agencia=agencia))


@when("leio o relatório sem a linha da data de referência")
def le_sem_data(contexto):
    _ler(contexto, _relatorio(sem_data=True))


@when(parsers.parse('leio o relatório com a data de referência "{data}"'))
def le_data(contexto, data):
    _ler(contexto, _relatorio(data=data), None)


@when("leio o relatório sem a linha do total")
def le_sem_total(contexto):
    _ler(contexto, _relatorio(sem_total=True))


@when(parsers.parse('leio o relatório com o cabeçalho "{cabecalho}"'))
def le_cabecalho(contexto, cabecalho):
    _ler(contexto, _relatorio(cabecalho=cabecalho))


@when(parsers.parse('leio o relatório com uma conta "{conta}"'))
def le_conta(contexto, conta):
    _ler(contexto, _relatorio(conta=conta))


def _linhas(contexto):
    from fluxocaixa.extracao.conector import LinhaExtraida

    return [i for i in contexto["itens"] if isinstance(i, LinhaExtraida)]


def _avisos(contexto):
    from fluxocaixa.extracao.conector import ErroLinha

    return [i for i in contexto["itens"] if isinstance(i, ErroLinha) and i.aviso]


@then(parsers.parse("saem {n:d} linhas e {a:d} aviso"))
def saem(contexto, n, a):
    assert contexto["recusa"] is None, contexto["recusa"]
    assert (len(_linhas(contexto)), len(_avisos(contexto))) == (n, a), contexto["itens"]


@then(parsers.parse('a linha do fundo "{cod}" tem agência "{ag}", conta "{conta}", saldo "{saldo}" e data {dia}'))
def linha_fundo(contexto, cod, ag, conta, saldo, dia):
    (linha,) = [x for x in _linhas(contexto) if x.cod_fundo == cod]
    assert (linha.num_agencia, linha.num_conta, linha.val_saldo, linha.dat_saldo) == \
        (ag, conta, Decimal(saldo), _dia(dia))


@then(parsers.parse('a linha do fundo "{cod}" tem a descrição "{dsc}"'))
def descricao(contexto, cod, dsc):
    (linha,) = [x for x in _linhas(contexto) if x.cod_fundo == cod]
    assert linha.dsc_fundo == dsc


@then(parsers.parse('o aviso diz "{texto}"'))
def aviso(contexto, texto):
    assert [a.mensagem for a in _avisos(contexto)] == [texto]


@then(parsers.parse('o arquivo é recusado com "{texto}"'))
def recusado(contexto, texto):
    texto = texto.replace('\\"', '"')
    assert contexto["recusa"] is not None and contexto["recusa"].startswith(texto), contexto["recusa"]


@given(parsers.parse('na pasta de extração o relatório de {d1} com o total "{t1}" e o de {d2} com o total "{t2}"'))
def pasta(contexto, tmp_path, d1, t1, d2, t2):
    for dia, total in ((d1, t1), (d2, t2)):
        dt = _dia(dia)
        (tmp_path / f"rel_{dt:%Y%m%d}.csv").write_bytes(_relatorio(data=dia, total=total))
    contexto["pasta"] = str(tmp_path)


@when(parsers.parse("o conector lê a janela de {ini} a {fim}"))
def conector(contexto, app, ini, fim):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores.ftp_arquivo import ConectorFtpArquivo

    config = {"protocolo": "PASTA_LOCAL", "diretorio": contexto["pasta"],
              "padrao_nome": "rel_{:%Y%m%d}.csv"}
    contexto["itens"] = list(ConectorFtpArquivo().extrair(config, LAYOUT, Janela(_dia(ini), _dia(fim))))


@then(parsers.parse("o conector entrega {n:d} linhas de {dia} e um erro do arquivo de {dia2}"))
def entrega(contexto, n, dia, dia2):
    from fluxocaixa.extracao.conector import ErroLinha

    linhas = _linhas(contexto)
    assert len(linhas) == n and {x.dat_saldo for x in linhas} == {_dia(dia)}
    erros = [i for i in contexto["itens"] if isinstance(i, ErroLinha) and not i.aviso]
    assert len(erros) == 1 and erros[0].arquivo == f"rel_{_dia(dia2):%Y%m%d}.csv"
    assert erros[0].mensagem.startswith("A soma dos valores das linhas")


@then("o layout com preâmbulo sem header esperado é recusado")
def layout_sem_header():
    from pydantic import ValidationError

    from fluxocaixa.extracao.parser_arquivo import LayoutArquivo

    ruim = {k: v for k, v in LAYOUT.items() if k != "header_esperado"}
    with pytest.raises(ValidationError):
        LayoutArquivo.model_validate(ruim)


@then("o layout com de-para repetido depois de normalizar é recusado")
def layout_de_para():
    from pydantic import ValidationError

    from fluxocaixa.extracao.parser_arquivo import LayoutArquivo

    with pytest.raises(ValidationError):
        LayoutArquivo.model_validate(dict(LAYOUT, de_para_produto={"a  b": "1", "A B": "2"}))


@then(parsers.parse('a transformação "codigo_antes_hifen" mantém os zeros de "{valor}"'))
def antiga(valor):
    from fluxocaixa.extracao.parser_arquivo import LayoutArquivo, TRANSFORMACOES

    cfg = LayoutArquivo.model_validate({"colunas": [{"origem": 0, "destino": "cod_fundo"}]})
    assert TRANSFORMACOES["codigo_antes_hifen"](valor, cfg) == ("0055", "FUNDO ALFA")


# --- revisão ------------------------------------------------------------------------

@then(parsers.parse('um layout antigo com o valor em texto lê "{valor}" sem erro'))
def antigo_texto(valor):
    from fluxocaixa.extracao.parser_arquivo import parsear

    layout = {"colunas": [{"origem": 1, "destino": "cod_fundo+dsc_fundo", "transformacao": "codigo_antes_hifen"},
                          {"origem": 2, "destino": "val_saldo"}]}
    (linha,) = list(parsear(f"c;p;v\n1;01 - A;{valor}".encode(), layout, "a.csv"))
    assert linha.val_saldo == valor


@given(parsers.parse('a conta "{ident}" cadastrada e o sistema "{sigla}"'))
def conta_sistema(ident, sigla):
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.models.base import db

    from ..conftest_extracao import garantir_sistema_origem

    banco, ag, num = ident.split("/")
    if DomicilioBancario.query.filter_by(cod_banco=banco, num_agencia=ag, num_conta=num).first() is None:
        db.session.add(DomicilioBancario(cod_banco=banco, num_agencia=ag, num_conta=num,
                                     dsc_conta="Conta relatório", ind_status="A"))
        db.session.commit()
    garantir_sistema_origem(sigla)


@pytest.fixture()
def _limpa_execucao(app):
    yield
    from fluxocaixa.models import DomicilioBancario, ExecucaoExtracao, FonteExtracao, PosicaoFundo
    from fluxocaixa.models.base import db

    db.session.rollback()
    conta = DomicilioBancario.query.filter_by(cod_banco="999", num_conta="01000123456").first()
    if conta is not None:
        PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta).delete()
    fonte = FonteExtracao.query.filter_by(nom_fonte="Relatório BDD R33").first()
    if fonte is not None:
        ExecucaoExtracao.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
        db.session.delete(fonte)
    db.session.commit()


@given(parsers.parse('uma fonte de saldos do relatório com o banco constante "{banco}" e a pasta com o relatório de {dia}'))
def fonte_relatorio(contexto, tmp_path, banco, dia, _limpa_execucao):
    from fluxocaixa.services.extracao_service import criar_fonte

    dt = _dia(dia)
    (tmp_path / f"rel_{dt:%Y%m%d}.csv").write_bytes(_relatorio(data=dia).replace(b"0001 01", b"0001 01"))
    layout = dict(LAYOUT, valor_constante={"destino": "cod_banco", "valor": banco})
    # a agência deixa de ser conferida aqui (a constante agora é o banco)
    fonte = criar_fonte(nom_fonte="Relatório BDD R33", cod_tipo_conector="FTP_ARQUIVO",
                        sigla_sistema="SISREL",
                        json_config={"protocolo": "PASTA_LOCAL", "diretorio": str(tmp_path),
                                     "padrao_nome": "rel_{:%Y%m%d}.csv"},
                        json_layout=layout)
    contexto["fonte"] = fonte.seq_fonte_extracao


@when(parsers.parse("executo a fonte para {dia}"))
def executa(contexto, dia):
    from fluxocaixa.services.extracao_service import executar_fonte, montar_janela

    contexto["execucao"] = executar_fonte(contexto["fonte"], montar_janela(_dia(dia), _dia(dia)))


@then(parsers.parse('a execução termina "{status}" com {n:d} linhas inseridas'))
def execucao(contexto, status, n):
    e = contexto["execucao"]
    assert (e.cod_status, e.qtd_linhas_inseridas) == (status, n), e.txt_detalhe_erros


@then(parsers.parse('a conta tem o saldo "{valor}" no fundo "{cod}" em {dia} com origem automatizada'))
def saldo_gravado(valor, cod, dia):
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento, PosicaoFundo, CanalSaldo

    conta = DomicilioBancario.query.filter_by(cod_banco="999", num_conta="01000123456").one()
    fundo = FundoInvestimento.query.filter_by(cod_fundo=cod).one()
    saldo = PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta, seq_fundo=fundo.seq_fundo,
                                            dat_saldo=_dia(dia), ind_status="A").one()
    tipo = CanalSaldo.query.get(saldo.seq_tipo_origem)
    assert (Decimal(str(saldo.val_saldo)), tipo.txt_sigla) == (Decimal(valor), "AUTOMATIZADO")


def _parse(conteudo, layout=LAYOUT, **kw):
    from fluxocaixa.extracao.parser_arquivo import ParserArquivoError, parsear

    try:
        return list(parsear(conteudo, layout, "r.csv", **kw)), None
    except ParserArquivoError as exc:
        return None, str(exc)


@then("sem de-para configurado o produto sem código é pulado com aviso")
def sem_de_para():
    from fluxocaixa.extracao.conector import ErroLinha

    layout = {k: v for k, v in LAYOUT.items() if k != "de_para_produto"}
    conteudo = _relatorio(total="1.500,00")
    itens, recusa = _parse(conteudo, layout)
    assert recusa is None, recusa
    assert len([i for i in itens if isinstance(i, ErroLinha) and i.aviso]) == 2


@then('com rótulo repetido vale o último e rótulo vazio "não traz"')
def rotulos():
    base = _relatorio().decode()
    repetido = base.replace("Total:;1.500,00", "Total:;9,99\nTotal:;1.500,00").encode()
    itens, recusa = _parse(repetido)
    assert recusa is None, recusa
    vazio = base.replace("Total:;1.500,00", "Total:;").encode()
    _, recusa = _parse(vazio)
    assert recusa == 'O arquivo não traz o "Total:".'


@then(parsers.parse('o total "{total}" é recusado como valor inválido'))
def total_estrito(total):
    _, recusa = _parse(_relatorio(total=total))
    assert recusa == f'O "Total:" do arquivo ("{total}") não é um valor válido.'


@then("uma linha com uma coluna a mais recusa o arquivo")
def coluna_a_mais():
    conteudo = _relatorio().decode().replace("FUNDO ALFA;1.000,00", "FUNDO ALFA;1.000,00;extra").encode()
    _, recusa = _parse(conteudo)
    assert recusa == "Linha 5: a linha tem 4 colunas; o arquivo tem 3"


@then("uma coluna de data no layout não é sobrescrita pela data de referência")
def data_da_coluna():
    from fluxocaixa.extracao.conector import LinhaExtraida

    layout = dict(LAYOUT, rotulo_total_controle=None,
                  header_esperado=["Conta", "Produto", "Valor Líquido", "Data"],
                  colunas=LAYOUT["colunas"] + [{"origem": 3, "destino": "dat_saldo", "transformacao": "data"}])
    conteudo = ("Data de Referência:;01/03/2161\nConta;Produto;Valor Líquido;Data\n"
                "0001 01 00012345-6;0055 - FUNDO ALFA;1.000,00;28/02/2161\n").encode()
    itens, recusa = _parse(conteudo, layout)
    assert recusa is None, recusa
    (linha,) = [i for i in itens if isinstance(i, LinhaExtraida)]
    assert linha.dat_saldo == date(2161, 2, 28)


@then("um arquivo em Latin-1 com layout UTF-8 vira recusa do arquivo")
def latin1():
    _, recusa = _parse(_relatorio().decode().replace("Fictício", "Fictício").encode("latin-1"))
    assert recusa and recusa.startswith("Não foi possível ler o arquivo com a codificação")


@then("o layout com rótulos sem preâmbulo é recusado")
def rotulo_sem_preambulo():
    from pydantic import ValidationError

    from fluxocaixa.extracao.parser_arquivo import LayoutArquivo

    with pytest.raises(ValidationError):
        LayoutArquivo.model_validate(dict(LAYOUT, cabecalho_apos_preambulo=False))


@given(parsers.re(r"na pasta de extração o relatório de (?P<dia>\d{2}/\d{2}/\d{4}) com a data de (?P<data>\d{2}/\d{2}/\d{4})$"))
def pasta_dia_diferente(contexto, tmp_path, dia, data):
    dt = _dia(dia)
    (tmp_path / f"rel_{dt:%Y%m%d}.csv").write_bytes(_relatorio(data=data))
    contexto["pasta"] = str(tmp_path)


@then(parsers.parse('o conector entrega só um erro "{texto}"'))
def so_erro(contexto, texto):
    from fluxocaixa.extracao.conector import ErroLinha

    (erro,) = contexto["itens"]
    assert isinstance(erro, ErroLinha) and erro.mensagem.startswith(texto) and erro.dia_recusado


@given(parsers.parse("na pasta de extração o relatório de nome fixo com a data de {data}"))
def pasta_fixa(contexto, tmp_path, data):
    (tmp_path / "fixo.csv").write_bytes(_relatorio(data=data))
    contexto["pasta"] = str(tmp_path)


@when(parsers.parse("o conector lê o nome fixo na janela de {ini} a {fim}"))
def conector_fixo(contexto, app, ini, fim):
    from fluxocaixa.extracao.conector import Janela
    from fluxocaixa.extracao.conectores.ftp_arquivo import ConectorFtpArquivo

    config = {"protocolo": "PASTA_LOCAL", "diretorio": contexto["pasta"], "padrao_nome": "fixo.csv"}
    contexto["itens"] = list(ConectorFtpArquivo().extrair(config, LAYOUT, Janela(_dia(ini), _dia(fim))))


@then(parsers.parse("o conector entrega {n:d} linhas de {dia} e nenhum erro"))
def sem_erro(contexto, n, dia):
    from fluxocaixa.extracao.conector import ErroLinha

    linhas = _linhas(contexto)
    assert len(linhas) == n and {x.dat_saldo for x in linhas} == {_dia(dia)}
    assert not [i for i in contexto["itens"] if isinstance(i, ErroLinha) and not i.aviso]


@then("uma execução PARCIAL de hoje com o arquivo de hoje recusado não dispensa a repescagem")
def repescagem(relogio_fixo):
    import json
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from fluxocaixa.services.extracao_service import _recusou_o_dia

    relogio_fixo(datetime(2161, 3, 2, 15, 0, tzinfo=timezone.utc))
    execucao = SimpleNamespace(txt_detalhe_erros=json.dumps(
        [{"linha": 0, "mensagem": "rel: recusado", "dia_recusado": "2161-03-02"}]))
    assert _recusou_o_dia(execucao, date(2161, 3, 2))
    assert not _recusou_o_dia(execucao, date(2161, 3, 1))
