"""Steps BDD — recuperar dias sem saldo e defasagem (extracao-configuravel R35). Massa fictícia."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake, garantir_sistema_origem

scenarios("../extracao-configuravel/recuperacao_saldo.feature")

NOME, SIGLA = "Saldos R35", "SIS35"
BANCO, AG, CONTA, FUNDO = "935", "0001", "R35-1", "R35F"


def _db():
    from fluxocaixa.models.base import db

    return db


def _conta():
    from fluxocaixa.models import DomicilioBancario

    return DomicilioBancario.query.filter_by(cod_banco=BANCO, num_agencia=AG, num_conta=CONTA).first()


def _fonte():
    from fluxocaixa.models import FonteExtracao

    _db().session.expire_all()
    return FonteExtracao.query.filter_by(nom_fonte=NOME).first()


def _limpar():
    from fluxocaixa.models import ExecucaoExtracao, FonteExtracao, PosicaoFundo

    _db().session.rollback()
    conta = _conta()
    if conta is not None:
        PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta).delete()
    for nome in (NOME, "Lançamentos R35"):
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


def _dia(texto):
    d, m, a = (int(x) for x in texto.split("/"))
    return date(a, m, d)


@given(parsers.parse('a fonte de saldos "{nome}" do sistema "{sigla}" com a conta e o fundo'))
def fonte(nome, sigla):
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.fundo_service import criar_fundo

    garantir_conector_fake()
    garantir_sistema_origem(sigla)
    if _conta() is None:
        _db().session.add(DomicilioBancario(cod_banco=BANCO, num_agencia=AG, num_conta=CONTA,
                                        dsc_conta="Conta R35", ind_status="A"))
        _db().session.commit()
    if FundoInvestimento.query.filter_by(cod_fundo=FUNDO).first() is None:
        criar_fundo(FUNDO, "Fundo R35")
    criar_fonte(nom_fonte=nome, cod_tipo_conector="FAKE", sigla_sistema=sigla,
                json_config=dict(CONFIG_FAKE_VALIDO))


def _gravar(dia, valor="1.00"):
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    fundo = FundoInvestimento.query.filter_by(cod_fundo=FUNDO).one()
    gravar_saldo(_conta().seq_conta, fundo.seq_fundo, dia, Decimal(valor),
                 sigla_tipo_origem="AUTOMATIZADO", sigla_sistema_origem=SIGLA)


@given(parsers.parse('um saldo do sistema "{sigla}" em {dia}'))
def saldo(sigla, dia):
    _gravar(_dia(dia))


@given(parsers.parse('um saldo do sistema "{sigla}" em {dia} de "{valor}" ajustado pela tela'))
def ajustado(sigla, dia, valor):
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.saldo_conta_service import editar_saldo_tela

    _gravar(_dia(dia), valor)
    fundo = FundoInvestimento.query.filter_by(cod_fundo=FUNDO).one()
    # ajuste manual de movimentação: o saldo continua desta origem
    editar_saldo_tela(_conta().seq_conta, fundo.seq_fundo, _dia(dia), valor, "5.00", "0")


@when(parsers.parse('consulto a situação do "{sigla}" de {ini} a {fim}'))
def consulta(contexto, sigla, ini, fim):
    from fluxocaixa.services.situacao_saldo_service import situacao

    contexto["situacao"] = situacao(sigla, _dia(ini), _dia(fim))


@then(parsers.parse('a situação é "{texto}"'))
def situacao_e(contexto, texto):
    esperado = []
    for item in texto.split("; "):
        data, resto = item.split(" ", 1)
        esperado.append({"data": data, "carregado": not resto.startswith("não carregado"),
                         "diaUtil": not resto.endswith("não útil")})
    assert contexto["situacao"] == esperado


def _recusa(funcao, *args):
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        funcao(*args)
    return exc.value.mensagem


@then(parsers.parse('a situação de {ini} a {fim} é recusada com "{texto}"'))
def recusa_intervalo(ini, fim, texto):
    from fluxocaixa.services.situacao_saldo_service import situacao

    assert _recusa(situacao, SIGLA, _dia(ini), _dia(fim)) == texto


@then(parsers.parse('a situação sem início é recusada com "{texto}"'))
def recusa_sem_inicio(texto):
    from fluxocaixa.services.situacao_saldo_service import situacao

    assert _recusa(situacao, SIGLA, None, date(2164, 3, 1)) == texto


@then(parsers.parse('a situação do sistema "{sigla}" é recusada com "{texto}"'))
def recusa_sistema(sigla, texto):
    from fluxocaixa.services.situacao_saldo_service import situacao

    assert _recusa(situacao, sigla, date(2164, 3, 1), date(2164, 3, 1)) == texto


@given(parsers.parse('a fonte "{nome}" com só dias sem saldo'))
def somente(nome):
    from fluxocaixa.services.extracao_service import alterar_fonte

    alterar_fonte(_fonte().seq_fonte_extracao, ind_somente_dias_sem_saldo=True)


@given(parsers.parse('a fonte "{nome}" com defasagem de {n:d} dia'))
def defasagem(nome, n):
    from fluxocaixa.services.extracao_service import alterar_fonte

    alterar_fonte(_fonte().seq_fonte_extracao, num_defasagem_dias=n)


@given(parsers.parse("hoje é {dia} e a fonte tem {n:d} dia retroativo"))
def hoje(relogio_fixo, dia, n):
    from fluxocaixa.services.extracao_service import alterar_fonte

    d = _dia(dia)
    relogio_fixo(datetime(d.year, d.month, d.day, 15, 0, tzinfo=timezone.utc))
    alterar_fonte(_fonte().seq_fonte_extracao, num_dias_retroativos=n)


def _linha(dia, valor):
    from fluxocaixa.extracao.conector import LinhaExtraida

    return LinhaExtraida(cod_banco=BANCO, num_agencia=AG, num_conta=CONTA, cod_fundo=FUNDO,
                         dsc_fundo="Fundo R35", val_saldo=Decimal(valor), dat_saldo=dia)


def _executar(contexto, linhas, janela=None):
    from fluxocaixa.services.extracao_service import executar_fonte

    garantir_conector_fake().linhas = linhas
    contexto["execucao"] = executar_fonte(_fonte().seq_fonte_extracao, janela)


@when(parsers.parse("a fonte é executada pelo agendador com saldos de {d1} e {d2}"))
def executa_dois(contexto, d1, d2):
    _executar(contexto, [_linha(_dia(d1), "100.00"), _linha(_dia(d2), "200.00")])


@when(parsers.parse("a fonte é executada pelo agendador com saldos de {d1}"))
def executa_um(contexto, d1):
    _executar(contexto, [_linha(_dia(d1), "100.00")])


@when("a fonte é executada pelo agendador com um saldo sem data")
def executa_sem_data(contexto):
    _executar(contexto, [_linha(None, "50.00")])


@when(parsers.parse("a fonte é executada manualmente de {ini} a {fim} com saldo de {dia}"))
def executa_manual(contexto, ini, fim, dia):
    from fluxocaixa.services.extracao_service import montar_janela

    _executar(contexto, [_linha(_dia(dia), "100.00")], montar_janela(_dia(ini), _dia(fim)))


def _saldo(dia):
    from fluxocaixa.models import PosicaoFundo

    _db().session.expire_all()
    return PosicaoFundo.query.filter_by(seq_conta=_conta().seq_conta, dat_saldo=dia,
                                           ind_status="A").first()


@then(parsers.re(r'o saldo de (?P<dia>\S+) (continua|é) "(?P<valor>[^"]+)"'))
def saldo_e(dia, valor):
    linha = _saldo(_dia(dia))
    assert linha is not None and Decimal(str(linha.val_saldo)) == Decimal(valor)


@then(parsers.parse("não há saldo em {dia}"))
def sem_saldo(dia):
    assert _saldo(_dia(dia)) is None


@then(parsers.parse('o detalhe da execução cita "{texto}"'))
def cita(contexto, texto):
    assert texto in (contexto["execucao"].txt_detalhe_erros or ""), contexto["execucao"].txt_detalhe_erros


@then(parsers.parse('a execução termina "{status}" com o alerta do dia útil {dia}'))
def com_alerta(contexto, status, dia):
    import json

    e = contexto["execucao"]
    itens = json.loads(e.txt_detalhe_erros or "[]")
    d = _dia(dia)
    assert e.cod_status == status, e.txt_detalhe_erros
    assert [i for i in itens if i.get("dia_util_sem_saldo") == d.isoformat()]


@then(parsers.parse('a execução termina "{status}" sem alerta'))
def sem_alerta(contexto, status):
    e = contexto["execucao"]
    assert e.cod_status == status and "dia_util_sem_saldo" not in (e.txt_detalhe_erros or ""), \
        e.txt_detalhe_erros


@then(parsers.parse('a defasagem de {n:d} dias é recusada com "{texto}"'))
def defasagem_invalida(n, texto):
    from fluxocaixa.services.extracao_service import alterar_fonte

    assert _recusa(lambda: alterar_fonte(_fonte().seq_fonte_extracao, num_defasagem_dias=n)) == texto


@then(parsers.parse('a opção numa fonte de lançamentos é recusada com "{texto}"'))
def opcao_lancamento(texto):
    from fluxocaixa.services.extracao_service import criar_fonte

    layout = {"campos": [{"caminho": "d", "destino": "dat_saldo"}, {"caminho": "v", "destino": "val_saldo"}],
              "capturar_atributos": True}
    mensagem = _recusa(lambda: criar_fonte(
        nom_fonte="Lançamentos R35", cod_tipo_conector="FAKE", sigla_sistema=SIGLA,
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout=layout, cod_destino="LANCAMENTO",
        ind_somente_dias_sem_saldo=True))
    assert texto in mensagem


@given(parsers.parse('uma execução de hoje "{status}" sem linhas gravadas'))
def execucao_vazia(status):
    from fluxocaixa.models import ExecucaoExtracao
    from fluxocaixa.utils import relogio

    _db().session.add(ExecucaoExtracao(
        seq_fonte_extracao=_fonte().seq_fonte_extracao, dat_inicio_execucao=relogio.agora(),
        cod_disparo="AGENDADO", cod_status=status, dat_janela_inicio=relogio.hoje(),
        dat_janela_fim=relogio.hoje(), qtd_linhas_inseridas=0))
    _db().session.commit()


@then("a repescagem não é dispensada")
def repesca():
    from fluxocaixa.services.extracao_service import motivo_para_nao_repescar

    assert motivo_para_nao_repescar(_fonte()) is None


@then("a repescagem é dispensada")
def dispensa():
    from fluxocaixa.services.extracao_service import motivo_para_nao_repescar

    assert motivo_para_nao_repescar(_fonte()) == "a carga de hoje já foi feita"


@when(parsers.parse('consulto pela API a situação do "{sigla}" de {ini} a {fim}'))
def consulta_api(contexto, client, sigla, ini, fim):
    a, b = _dia(ini), _dia(fim)
    contexto["resp"] = client.get(f"/api/saldo/situacao?origem={sigla}&inicio={a}&fim={b}")


@then(parsers.parse("a API devolve '{json_texto}'"))
def api_devolve(contexto, json_texto):
    import json

    assert contexto["resp"].status_code == 200 and contexto["resp"].json() == json.loads(json_texto)


@then("quem só consulta não acessa a situação")
def sem_permissao(app):
    from fastapi.testclient import TestClient

    from ..conftest_permissoes import criar_usuario_com_perfil

    login, senha, _ = criar_usuario_com_perfil("CONSULTA")
    cliente = TestClient(app, follow_redirects=False)
    assert cliente.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    resp = cliente.get("/api/saldo/situacao?origem=SIS35&inicio=2164-03-02&fim=2164-03-02")
    assert resp.status_code == 403


@then("o conector de arquivo data cada linha sem data pelo dia do arquivo")
def arquivo_dia(tmp_path):
    import os

    from fluxocaixa.extracao.conector import Janela, LinhaExtraida
    from fluxocaixa.extracao.conectores.ftp_arquivo import ConectorFtpArquivo

    pasta = os.path.join(os.environ.get("EXTRACAO_PASTA_RAIZ", "."), "r35_arquivo")
    os.makedirs(pasta, exist_ok=True)
    for dia in ("20640301", "20640302"):
        with open(os.path.join(pasta, f"s_{dia}.csv"), "w", encoding="utf-8") as fh:
            fh.write("Conta;Valor\nR35-1;1,00\n")
    layout = {"header_esperado": ["Conta", "Valor"],
              "colunas": [{"origem": 0, "destino": "num_conta"},
                          {"origem": 1, "destino": "val_saldo", "transformacao": "decimal"}]}
    config = {"protocolo": "PASTA_LOCAL", "diretorio": pasta, "padrao_nome": "s_{:%Y%m%d}.csv"}
    itens = list(ConectorFtpArquivo().extrair(config, layout, Janela(date(2064, 3, 1), date(2064, 3, 2))))
    assert [i.dat_saldo for i in itens if isinstance(i, LinhaExtraida)] == [date(2064, 3, 1), date(2064, 3, 2)]



@given(parsers.parse('um saldo INATIVO do sistema "{sigla}" em {dia}'))
def saldo_inativo(sigla, dia):
    from fluxocaixa.models import PosicaoFundo

    _gravar(_dia(dia))
    PosicaoFundo.query.filter_by(seq_conta=_conta().seq_conta, dat_saldo=_dia(dia)).update(
        {"ind_status": "I"})
    _db().session.commit()


# --- revisão ------------------------------------------------------------------------

@when(parsers.parse("a fonte é executada pelo agendador com saldo de {dia} e {n:d} erros de linha longos"))
def executa_erros(contexto, dia, n):
    from fluxocaixa.extracao.conector import ErroLinha

    erros = [ErroLinha(numero=i, arquivo="f.csv", mensagem="x" * 120) for i in range(n)]
    _executar(contexto, [_linha(_dia(dia), "100.00")] + erros)


@then(parsers.parse('a execução termina "{status}" com 1 linha gravada e o alerta à frente do detalhe'))
def alerta_frente(contexto, status):
    import json

    e = contexto["execucao"]
    assert (e.cod_status, e.qtd_linhas_inseridas) == (status, 1), e.txt_detalhe_erros[:200]
    assert e.txt_detalhe_erros.startswith('[{"mensagem": "O dia útil 01/03/2164')
    assert "dia_util_sem_saldo" in e.txt_detalhe_erros
    try:
        json.loads(e.txt_detalhe_erros)
    except ValueError:
        pass  # o texto é truncado em 4000 — o alerta está no começo


@when("a fonte é executada pelo agendador e o conector falha")
def executa_falha(contexto):
    from fluxocaixa.services.extracao_service import executar_fonte

    fake = garantir_conector_fake()
    fake.excecao = RuntimeError("origem fora do ar")
    try:
        contexto["execucao"] = executar_fonte(_fonte().seq_fonte_extracao)
    finally:
        fake.excecao = None


@when(parsers.parse("a fonte é executada pelo agendador por um conector sem histórico com saldo de {dia}"))
def executa_sem_historico(contexto, dia, monkeypatch):
    fake = garantir_conector_fake()
    monkeypatch.setattr(type(fake), "tem_historico", False, raising=False)
    _executar(contexto, [_linha(_dia(dia), "100.00")])


@given("um saldo de outro sistema em 01/03/2164")
def outro_sistema():
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    garantir_sistema_origem("SIS35B")
    fundo = FundoInvestimento.query.filter_by(cod_fundo=FUNDO).one()
    gravar_saldo(_conta().seq_conta, fundo.seq_fundo, date(2164, 3, 1), Decimal("1"),
                 sigla_tipo_origem="AUTOMATIZADO", sigla_sistema_origem="SIS35B")


@given("um saldo manual sem sistema em 02/03/2164")
def manual_sem_sistema():
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    fundo = FundoInvestimento.query.filter_by(cod_fundo=FUNDO).one()
    gravar_saldo(_conta().seq_conta, fundo.seq_fundo, date(2164, 3, 2), Decimal("1"))


@then("o arquivo de nome fixo numa janela de um dia sai sem data na linha")
def nome_fixo_um_dia():
    import os

    from fluxocaixa.extracao.conector import Janela, LinhaExtraida
    from fluxocaixa.extracao.conectores.ftp_arquivo import ConectorFtpArquivo

    pasta = os.path.join(os.environ.get("EXTRACAO_PASTA_RAIZ", "."), "r35_fixo")
    os.makedirs(pasta, exist_ok=True)
    with open(os.path.join(pasta, "posicao.csv"), "w", encoding="utf-8") as fh:
        fh.write("Conta;Valor\nR35-1;1,00\n")
    layout = {"header_esperado": ["Conta", "Valor"],
              "colunas": [{"origem": 0, "destino": "num_conta"},
                          {"origem": 1, "destino": "val_saldo", "transformacao": "decimal"}]}
    config = {"protocolo": "PASTA_LOCAL", "diretorio": pasta, "padrao_nome": "posicao.csv"}
    itens = list(ConectorFtpArquivo().extrair(config, layout, Janela(date(2064, 3, 2), date(2064, 3, 2))))
    assert [i.dat_saldo for i in itens if isinstance(i, LinhaExtraida)] == [None]


@then(parsers.parse('a situação sem origem é recusada com "{texto}"'))
def sem_origem(texto):
    from fluxocaixa.services.situacao_saldo_service import situacao

    assert _recusa(situacao, None, date(2164, 3, 1), date(2164, 3, 1)) == texto


@then(parsers.parse('a situação de 30/12/9999 a 31/12/9999 do "{sigla}" responde dois dias'))
def extremo(sigla):
    from fluxocaixa.services.situacao_saldo_service import situacao

    assert [d["data"] for d in situacao(sigla, date(9999, 12, 30), date(9999, 12, 31))] == \
        ["9999-12-30", "9999-12-31"]



@when("a fonte é executada pelo agendador sem linhas")
def executa_vazio(contexto):
    _executar(contexto, [])
