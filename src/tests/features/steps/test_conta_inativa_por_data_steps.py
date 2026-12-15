"""Steps BDD — conta inativa vale até a véspera (cadastros-nucleo R22/R34).

Change: inativar-conta-com-data-preservando-historico. Ilha 2167, banco
fictício 993, qualificador 1.967.1 (plano 2167), fundo GERAL.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from tests import tempo

scenarios("../cadastros-nucleo/conta_inativa_por_data.feature")


@pytest.fixture()
def contexto():
    return {"sessao": {}}


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    d, m, a = (int(x) for x in texto.split("/"))
    return date(a, m, d)


def _limpar():
    from fluxocaixa.models import DomicilioBancario, Movimento, Qualificador, PosicaoFundo

    sessao = _db().session
    sessao.rollback()
    # exclusão em lote deixa objetos velhos no mapa de identidade, e o SQLite
    # reaproveita a chave: sem esvaziar a sessão, o próximo saldo colide
    sessao.expunge_all()
    contas = DomicilioBancario.query.filter(DomicilioBancario.cod_banco.in_(("993", "99A"))).all()
    for c in contas:
        PosicaoFundo.query.filter_by(seq_conta=c.seq_conta).delete()
        Movimento.query.filter_by(seq_conta=c.seq_conta).delete()
        sessao.delete(c)
    sessao.flush()
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like("1.967%")).all()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        Movimento.query.filter_by(seq_qualificador=q.seq_qualificador).delete()
        sessao.delete(q)
        sessao.flush()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto, relogio_fixo):
    from datetime import datetime, timezone

    from fluxocaixa.auth.contexto import definir_usuario_corrente

    # A ilha é 2167 e inativar com data futura é recusado: o relógio da
    # aplicação fica em dezembro de 2167 durante a feature
    relogio_fixo(datetime(2167, 12, 1, 15, 0, tzinfo=timezone.utc))
    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _conta():
    from fluxocaixa.models import DomicilioBancario

    _db().session.expire_all()
    return DomicilioBancario.query.filter_by(cod_banco="993", num_agencia="0001",
                                         num_conta="12345-6").first()


def _geral():
    from fluxocaixa.services.fundo_service import garantir_fundo_geral

    return garantir_fundo_geral()


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


def _inativar(data, confirmado):
    from fluxocaixa.services.conta_bancaria_service import inativar_conta

    return inativar_conta(_conta().seq_conta, dat_inativacao=data, confirmado=confirmado)


def _gravar_saldo(dia, valor="1.00"):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    return gravar_saldo(_conta().seq_conta, _geral().seq_fundo, dia, Decimal(valor))


# ------------------------------------------------------------------ Dado


@given(parsers.parse('a conta "{ident}" da ilha de inativação'))
def conta(app, ident):
    from fluxocaixa.services.conta_bancaria_service import criar_conta

    banco, agencia, numero = ident.split("/")
    criar_conta(banco, agencia, numero, "Conta BDD67")


@given(parsers.parse('saldos ativos da conta em {d1} de "{v1}" e em {d2} de "{v2}"'))
def saldos(d1, v1, d2, v2):
    _gravar_saldo(_data(d1), v1)
    _gravar_saldo(_data(d2), v2)


@given(parsers.parse("a conta inativa desde {dia}"))
@given(parsers.parse("a conta inativada em {dia} confirmando"))
def conta_inativa(dia):
    _inativar(_data(dia), confirmado=True)


# ---------------------------------------------------------------- Quando


@when(parsers.parse("inativo a conta em {dia} sem confirmar"))
def inativa_sem_confirmar(contexto, dia):
    _capturar(contexto, _inativar, _data(dia), False)


@when(parsers.parse("inativo a conta em {dia} confirmando"))
def inativa_confirmando(contexto, dia):
    from fluxocaixa.repositories.saldo_fundo_repository import saldo_bruto_por_grupo

    contexto["disp_antes"] = saldo_bruto_por_grupo()["total"]["total"]
    _capturar(contexto, _inativar, _data(dia), True)
    contexto["disp_depois"] = saldo_bruto_por_grupo()["total"]["total"]


@when("inativo a conta numa data futura confirmando")
def inativa_futura(contexto):
    _capturar(contexto, _inativar, tempo.hoje() + timedelta(days=1), True)


@when("reativo a conta")
def reativa(contexto):
    from fluxocaixa.services.conta_bancaria_service import reativar_conta

    _capturar(contexto, reativar_conta, _conta().seq_conta)


@when(parsers.parse("gravo um saldo da conta em {dia}"))
def grava_saldo(contexto, dia):
    _capturar(contexto, _gravar_saldo, _data(dia))


@when(parsers.parse("importo em lote saldos da conta em {d1} e em {d2}"))
def importa_lote(contexto, d1, d2):
    from fluxocaixa.services.importacao_lote_service import LinhaLote, importar_lote

    linhas = [LinhaLote(cod_banco="993", num_agencia="0001", num_conta="12345-6",
                        cod_fundo="GERAL", dsc_fundo="Geral", val_saldo=Decimal("1.00"),
                        dat_saldo=_data(d)) for d in (d1, d2)]
    contexto["lote"] = importar_lote(linhas, _data(d1))


def _folha():
    from fluxocaixa.models import Qualificador

    folha = Qualificador.query.filter_by(num_qualificador="1.967.1").first()
    if folha is None:
        pai = Qualificador(num_qualificador="1.967", dsc_qualificador="Ramo BDD67",
                           num_ano_exercicio=2167, ind_status="A")
        _db().session.add(pai)
        _db().session.flush()
        folha = Qualificador(num_qualificador="1.967.1", dsc_qualificador="Receita BDD67",
                             num_ano_exercicio=2167, ind_status="A",
                             cod_qualificador_pai=pai.seq_qualificador)
        _db().session.add(folha)
        _db().session.commit()
    return folha


@when(parsers.parse("lanço manualmente na conta em {dia}"))
def lanca(contexto, dia):
    from fluxocaixa.domain import LancamentoCreate
    from fluxocaixa.services.lancamento_service import create_lancamento

    dados = LancamentoCreate(dat_lancamento=_data(dia), seq_qualificador=_folha().seq_qualificador,
                             val_lancamento=Decimal("10.00"), cod_tipo_lancamento="C",
                             cod_origem_lancamento=1, seq_conta=_conta().seq_conta)
    _capturar(contexto, create_lancamento, dados)


@when(parsers.re(r'gero a prévia de lançamentos com uma linha na conta (?:"(?P<ident>[^"]+)" )?em (?P<dia>[\d/]+)'))
def previa_lancamentos(contexto, ident, dia):
    from fluxocaixa.services.preprocessamento import criar_preview

    _folha()
    banco, agencia, numero = (ident or "993/0001/12345-6").split("/")
    # layout da importação (importacao-arquivos R10): qualificador pelo código
    conteudo = ("DATA;QUALIFICADOR;BANCO;AGENCIA;DOMICILIO;TIPO_LANCAMENTO;VALOR\n"
                f"{dia};1.967.1;{banco};{agencia};{numero};C;10,00").encode("utf-8")
    _, contexto["preview"] = criar_preview(
        "lancamentos", conteudo, "lanc.csv", contexto["sessao"],
        contexto={"competencia_inicio": "2167-01-01", "competencia_fim": "2167-12-31"})


@when(parsers.parse('cadastro a conta "{ident}" com número anterior "{anterior}"'))
def cadastra_com_anterior(ident, anterior):
    from fluxocaixa.services.conta_bancaria_service import criar_conta

    banco, agencia, numero = ident.split("/")
    criar_conta(banco, agencia, numero, "Conta BDD67 renumerada", num_conta_anterior=anterior)


# ------------------------------------------------------------------ Então


@then(parsers.parse("recebo um pedido de confirmação com {n:d} saldo a partir da data"))
def pedido_confirmacao(contexto, n):
    from fluxocaixa.services.validacao import ConfirmacaoNecessariaError

    assert isinstance(contexto["erro"], ConfirmacaoNecessariaError), contexto["erro"]
    assert contexto["erro"].impacto.get("saldos") == n, contexto["erro"].impacto


@then("a conta continua ativa")
def continua_ativa():
    c = _conta()
    assert c.ind_status == "A" and c.dat_inativacao is None


@then(parsers.parse("a conta está inativa desde {dia}"))
def inativa_desde(dia):
    c = _conta()
    assert c.ind_status == "I" and c.dat_inativacao == _data(dia)


@then(parsers.parse("os {n:d} saldos da conta continuam ativos"))
def saldos_ativos(n):
    from fluxocaixa.models import PosicaoFundo

    assert PosicaoFundo.query.filter_by(seq_conta=_conta().seq_conta, ind_status="A").count() == n


@then("a conta está ativa e sem data de inativação")
def ativa_sem_data():
    continua_ativa()


@then(parsers.parse('a operação é recusada com mensagem contendo "{trecho}"'))
def recusada(contexto, trecho):
    assert contexto["erro"] is not None, "a operação foi aceita"
    assert trecho in contexto["erro"].mensagem, contexto["erro"].mensagem


@then("o saldo é gravado")
def saldo_gravado(contexto):
    assert contexto["erro"] is None, contexto["erro"] and contexto["erro"].mensagem


@then(parsers.parse('{n:d} linha é gravada e a outra tem erro contendo "{trecho}"'))
def lote_parcial(contexto, n, trecho):
    lote = contexto["lote"]
    assert lote.linhas_inseridas == n, lote
    assert lote.linhas_com_erro == 1 and trecho in str(lote.detalhe_erros), lote.detalhe_erros


@then(parsers.parse('a linha da prévia tem erro contendo "{trecho}"'))
def erro_previa(contexto, trecho):
    linha = contexto["preview"].linhas[0]
    assert linha.status == "erro" and trecho in (linha.mensagem or ""), (linha.status, linha.mensagem)


@then(parsers.parse('o saldo total de {dia} é "{valor}"'))
def total(dia, valor):
    from fluxocaixa.repositories.saldo_conta_repository import SaldoContaRepository

    total = SaldoContaRepository(_db().session).get_saldo_total_by_date(_data(dia))
    assert total is not None and Decimal(str(total)) == Decimal(valor), total


@then(parsers.parse("o saldo total de {dia} não existe"))
def total_inexistente(dia):
    from fluxocaixa.repositories.saldo_conta_repository import SaldoContaRepository

    assert SaldoContaRepository(_db().session).get_saldo_total_by_date(_data(dia)) is None


@then(parsers.parse("o saldo carregado para {dia} não inclui a conta"))
def carregado_sem_conta(dia):
    from fluxocaixa.repositories.saldo_conta_repository import SaldoContaRepository

    repo = SaldoContaRepository(_db().session)
    conta = _conta()
    # a conta TEM saldo anterior: é a regra de data que a tira do carregado
    assert repo.get_latest_saldo_before_date(conta.seq_conta, _data(dia)) is not None
    contas_somadas = _db().session.execute(__import__("sqlalchemy").text(
        "SELECT seq_conta FROM fluxo_domicilio_bancario WHERE dat_inativacao IS NULL "
        "OR dat_inativacao > :d"), {"d": _data(dia)}).scalars().all()
    assert conta.seq_conta not in contas_somadas


@then(parsers.parse('o saldo carregado para {dia} inclui os "{valor}" da conta'))
def carregado_com_conta(dia, valor):
    from fluxocaixa.repositories.saldo_conta_repository import SaldoContaRepository

    repo = SaldoContaRepository(_db().session)
    parcela = repo.get_latest_saldo_before_date(_conta().seq_conta, _data(dia))
    assert Decimal(str(parcela.val_saldo)) == Decimal(valor)
    contas_somadas = _db().session.execute(__import__("sqlalchemy").text(
        "SELECT seq_conta FROM fluxo_domicilio_bancario WHERE dat_inativacao IS NULL "
        "OR dat_inativacao > :d"), {"d": _data(dia)}).scalars().all()
    assert _conta().seq_conta in contas_somadas


@then(parsers.parse('a disponibilidade corrente diminui em "{valor}"'))
def disponibilidade(contexto, valor):
    assert Decimal(str(contexto["disp_antes"] - contexto["disp_depois"])) == Decimal(valor)


@then(parsers.re(r"o relatório de saldos diários por fundo de (?P<dia>\d{2}/\d{2}/\d{4}) não traz a conta"))
def por_fundo_sem(dia):
    assert _conta().seq_conta not in _contas_por_fundo(_data(dia))


@then(parsers.re(r"o relatório de saldos diários por fundo de (?P<dia>\d{2}/\d{2}/\d{4}) traz a conta"))
def por_fundo_com(dia):
    assert _conta().seq_conta in _contas_por_fundo(_data(dia))


def _contas_por_fundo(dia):
    from fluxocaixa.services.relatorio.saldos_service import (
        FiltroSaldosDiarios,
        get_saldos_diarios_data,
    )

    contas, pagina, paginas = set(), 1, 1
    while pagina <= paginas:  # a tabela é paginada (20 por página)
        dados = get_saldos_diarios_data(FiltroSaldosDiarios(
            data_inicio=dia, data_fim=dia, visao="fundo", pagina=pagina))
        contas |= {linha["conta"].seq_conta for linha in dados["linhas"]}
        pagina, paginas = pagina + 1, dados["paginas"]
    return contas


@then(parsers.parse("os KPIs de saldo de {dia} não trazem a conta"))
def kpis_sem(dia):
    from fluxocaixa.repositories.kpis_repository import linhas_saldo_na_referencia

    assert _conta().seq_conta not in {l["seq_conta"] for l in linhas_saldo_na_referencia(_data(dia))}


@then(parsers.re(r'cadastrar a conta "(?P<ident>[^"]+)" (?P<com>sem|com) descrição é recusado '
                 r'com mensagem contendo "(?P<trecho>[^"]+)"'))
def cadastro_recusado(ident, com, trecho):
    from fluxocaixa.services.conta_bancaria_service import criar_conta
    from fluxocaixa.services.validacao import RegraNegocioError

    banco, agencia, numero = ident.split("/")
    with pytest.raises(RegraNegocioError) as erro:
        criar_conta(banco, agencia, numero, "Conta BDD67" if com == "com" else "")
    _db().session.rollback()
    assert trecho in erro.value.mensagem.lower(), erro.value.mensagem


@then(parsers.parse('a listagem filtrada pelo número anterior "{anterior}" traz a conta "{ident}"'))
def filtro_anterior(anterior, ident):
    from fluxocaixa.services.conta_bancaria_service import listar_contas

    contas = listar_contas(num_conta_anterior=anterior)
    assert [f"{c.cod_banco}/{c.num_agencia}/{c.num_conta}" for c in contas] == [ident]
