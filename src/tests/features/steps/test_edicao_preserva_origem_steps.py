"""Steps BDD — edição de saldo pela tela preserva a origem (saldo-por-fundo R23).

Change: preservar-origem-na-edicao-de-saldo. Ilha 2156, conta fictícia
996/0001/12345-6, fundo 9999, sistema SISF02. Chama o serviço da tela
(`editar_saldo_tela`), que é o que a rota de edição chama.
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import garantir_sistema_origem

scenarios("../saldo-por-fundo/edicao_preserva_origem.feature")

BANCO, AGENCIA, CONTA = "996", "0001", "12345-6"
FUNDO = "9999"


@pytest.fixture()
def contexto():
    return {}


def _db():
    from fluxocaixa.models.base import db

    return db


def _chaves():
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento

    conta = DomicilioBancario.query.filter_by(cod_banco=BANCO, num_agencia=AGENCIA,
                                          num_conta=CONTA).first()
    fundo = FundoInvestimento.query.filter_by(cod_fundo=FUNDO).first()
    return conta, fundo


def _linhas(dia, **filtro):
    from fluxocaixa.models import PosicaoFundo

    conta, fundo = _chaves()
    _db().session.expire_all()
    return PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta, seq_fundo=fundo.seq_fundo,
                                           dat_saldo=dia, **filtro).all()


def _limpar():
    from fluxocaixa.models import PosicaoFundo

    _db().session.rollback()
    conta, fundo = _chaves()
    if fundo is not None and fundo.ind_status != "A":
        fundo.ind_status = "A"  # cenário de fundo inativo
        _db().session.commit()
    from fluxocaixa.models import SistemaExterno

    sistema = SistemaExterno.query.filter_by(txt_sigla="SISF02").first()
    if sistema is not None and sistema.ind_status != "A":
        sistema.ind_status = "A"  # cenário de sistema inativado
        _db().session.commit()
    if conta and fundo:
        PosicaoFundo.query.filter(
            PosicaoFundo.seq_conta == conta.seq_conta,
            PosicaoFundo.seq_fundo == fundo.seq_fundo,
            PosicaoFundo.dat_saldo >= date(2156, 1, 1),
            PosicaoFundo.dat_saldo <= date(2156, 12, 31),
        ).delete(synchronize_session=False)
        _db().session.commit()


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


@given(parsers.parse('a conta fictícia "{ident}" e o fundo "{cod}"'))
def conta_e_fundo(app, ident, cod):
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento
    from fluxocaixa.services.fundo_service import criar_fundo

    _db().session.rollback()
    if DomicilioBancario.query.filter_by(cod_banco=BANCO, num_agencia=AGENCIA,
                                     num_conta=CONTA).first() is None:
        _db().session.add(DomicilioBancario(cod_banco=BANCO, num_agencia=AGENCIA, num_conta=CONTA,
                                        dsc_conta="Conta BDD F02", ind_status="A"))
        _db().session.commit()
    if FundoInvestimento.query.filter_by(cod_fundo=cod).first() is None:
        criar_fundo(cod, "Fundo fictício BDD")


@given(parsers.parse('um saldo ativo automatizado do sistema "{sigla}" de "{valor}" em {dia}'))
def saldo_automatizado(app, sigla, valor, dia):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    garantir_sistema_origem(sigla)
    conta, fundo = _chaves()
    gravar_saldo(conta.seq_conta, fundo.seq_fundo, _dia(dia), Decimal(valor),
                 sigla_tipo_origem="AUTOMATIZADO", sigla_sistema_origem=sigla)


@given(parsers.parse('um saldo ativo manual de "{valor}" em {dia}'))
def saldo_manual(app, valor, dia):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    conta, fundo = _chaves()
    gravar_saldo(conta.seq_conta, fundo.seq_fundo, _dia(dia), Decimal(valor))


@when(parsers.parse('edito pela tela o saldo de {dia} para "{valor}"'))
def edita(contexto, dia, valor):
    from fluxocaixa.services.saldo_conta_service import editar_saldo_tela
    from fluxocaixa.services.validacao import RegraNegocioError

    conta, fundo = _chaves()
    try:
        editar_saldo_tela(conta.seq_conta, fundo.seq_fundo, _dia(dia), valor)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc.mensagem


def _origem(linha):
    from fluxocaixa.models import SistemaExterno, CanalSaldo

    tipo = _db().session.get(CanalSaldo, linha.seq_tipo_origem)
    sistema = (_db().session.get(SistemaExterno, linha.seq_sistema_origem)
               if linha.seq_sistema_origem else None)
    return tipo.txt_sigla, sistema.txt_sigla if sistema else None


@then(parsers.parse('o saldo ativo de {dia} é "{valor}", automatizado, do sistema "{sigla}"'))
def ativo_automatizado(dia, valor, sigla):
    ativas = _linhas(_dia(dia), ind_status="A")
    assert len(ativas) == 1
    assert Decimal(str(ativas[0].val_saldo)) == Decimal(valor)
    assert _origem(ativas[0]) == ("AUTOMATIZADO", sigla)


@then(parsers.parse('o saldo ativo de {dia} é "{valor}", manual, sem sistema de origem'))
def ativo_manual(dia, valor):
    ativas = _linhas(_dia(dia), ind_status="A")
    assert len(ativas) == 1
    assert Decimal(str(ativas[0].val_saldo)) == Decimal(valor)
    assert _origem(ativas[0]) == ("MANUAL", None)


@then(parsers.parse("a linha anterior de {dia} está inativa"))
def anterior_inativa(dia):
    assert len(_linhas(_dia(dia), ind_status="I")) == 1


@then(parsers.parse('a edição é recusada com mensagem contendo "{trecho}"'))
def recusada(contexto, trecho):
    assert contexto["erro"] and trecho in contexto["erro"], contexto["erro"]


@then(parsers.parse("não há saldo gravado em {dia}"))
def nada_gravado(dia):
    assert _linhas(_dia(dia)) == []



# --- proteger-saldo-automatizado (saldo-por-fundo R25/R26) -----------------------------

def _tentar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc.mensagem


@when(parsers.parse('edito pela tela o saldo de {dia} para "{valor}" com aplicações "{apl}" e resgates "{resg}"'))
def edita_movimentacao(contexto, dia, valor, apl, resg):
    from fluxocaixa.services.saldo_conta_service import editar_saldo_tela

    conta, fundo = _chaves()
    _tentar(contexto, editar_saldo_tela, conta.seq_conta, fundo.seq_fundo, _dia(dia), valor, apl, resg)
    assert contexto["erro"] is None, contexto["erro"]


@then(parsers.parse('o saldo ativo de {dia} tem aplicações "{apl}" e resgates "{resg}"'))
def movimentacao(dia, apl, resg):
    (ativa,) = _linhas(_dia(dia), ind_status="A")
    assert (Decimal(str(ativa.val_aplicacoes)), Decimal(str(ativa.val_resgates))) == \
        (Decimal(apl), Decimal(resg))


@when(parsers.parse("excluo pela tela o saldo de {dia}"))
def exclui(contexto, dia):
    from fluxocaixa.services.saldo_conta_service import inativar_saldo_tela

    conta, fundo = _chaves()
    _tentar(contexto, inativar_saldo_tela, conta.seq_conta, fundo.seq_fundo, _dia(dia))


@then(parsers.parse("não há saldo ativo em {dia}"))
def sem_ativo(dia):
    assert _linhas(_dia(dia), ind_status="A") == []


@when(parsers.parse('incluo pela tela o saldo de {dia} de "{valor}"'))
def inclui(contexto, dia, valor):
    from fluxocaixa.services.saldo_conta_service import criar_saldo_tela

    conta, fundo = _chaves()
    _tentar(contexto, criar_saldo_tela, conta.seq_conta, fundo.seq_fundo, _dia(dia), valor)


@given(parsers.parse('o fundo "{cod}" inativo'))
def fundo_inativo(cod):
    _, fundo = _chaves()
    fundo.ind_status = "I"
    _db().session.commit()


@given(parsers.parse('um saldo ativo automatizado com aplicações "{apl}" e resgates "{resg}" em {dia}'))
def automatizado_com_movimentacao(apl, resg, dia):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    garantir_sistema_origem("SISF02")
    conta, fundo = _chaves()
    gravar_saldo(conta.seq_conta, fundo.seq_fundo, _dia(dia), Decimal("1000.00"),
                 Decimal(apl), Decimal(resg),
                 sigla_tipo_origem="AUTOMATIZADO", sigla_sistema_origem="SISF02")


def _carga(contexto, sigla, dia, valor, apl, resg):
    from fluxocaixa.services.importacao_lote_service import LinhaLote, importar_lote

    garantir_sistema_origem(sigla)
    contexto["carga"] = importar_lote(
        [LinhaLote(cod_banco=BANCO, num_agencia=AGENCIA, num_conta=CONTA, cod_fundo=FUNDO,
                   dsc_fundo="Fundo fictício BDD", val_saldo=Decimal(valor),
                   val_aplicacoes=apl, val_resgates=resg)],
        dat_saldo_lote=_dia(dia), sigla_sistema=sigla)


@when(parsers.parse('a carga do sistema "{sigla}" traz o saldo de {dia} de "{valor}" sem aplicações e com resgates "{resg}"'))
def carga_parcial(contexto, sigla, dia, valor, resg):
    _carga(contexto, sigla, dia, valor, None, Decimal(resg))


@when(parsers.parse('a carga do sistema "{sigla}" traz o saldo de {dia} de "{valor}" sem aplicações e sem resgates'))
def carga_sem(contexto, sigla, dia, valor):
    _carga(contexto, sigla, dia, valor, None, None)


@then(parsers.parse("a carga conta {n:d} saldo com movimentação mantida"))
def mantida(contexto, n):
    assert contexto["carga"].saldos_com_movimentacao_mantida == n


@then(parsers.parse('a carga tem 1 linha com erro "{texto}"'))
def carga_erro(contexto, texto):
    carga = contexto["carga"]
    assert carga.linhas_com_erro == 1 and carga.detalhe_erros[0]["mensagem"] == texto, carga.detalhe_erros



@given(parsers.parse('o sistema de origem "{sigla}" inativo'))
def sistema_inativo(sigla):
    from fluxocaixa.models import SistemaExterno

    sistema = SistemaExterno.query.filter_by(txt_sigla=sigla).first()
    sistema.ind_status = "I"
    _db().session.commit()


@given(parsers.parse('um saldo ativo importado de "{valor}" em {dia}'))
def saldo_importado(valor, dia):
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    conta, fundo = _chaves()
    gravar_saldo(conta.seq_conta, fundo.seq_fundo, _dia(dia), Decimal(valor),
                 sigla_tipo_origem="IMPORTADO")


@given(parsers.parse("o saldo de {dia} excluído pela tela"))
def excluido(contexto, dia):
    exclui(contexto, dia)
    assert contexto["erro"] is None


@when(parsers.parse('a carga do sistema "{sigla}" traz o saldo de {dia} de "{valor}" com aplicações "{apl}" e sem resgates'))
def carga_so_apl(contexto, sigla, dia, valor, apl):
    _carga(contexto, sigla, dia, valor, Decimal(apl), None)
