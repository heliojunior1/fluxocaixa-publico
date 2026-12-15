"""Steps BDD — conta de destino trazida pela linha (automacao-lancamentos R48).

Change conta-de-destino-pela-linha. Ilha 2242, sistema SIS21, ramo 1.81, contas
991/992. Massa fictícia.
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake, garantir_sistema_origem
from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

scenarios("../automacao-lancamentos/conta_destino_pela_linha.feature")

ANO, SIGLA = 2242, "SIS21"
LAYOUT = {"campos": [{"caminho": "d", "destino": "dat_saldo"},
                     {"caminho": "v", "destino": "val_saldo"}],
          "capturar_atributos": True}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        DomicilioBancario,
        EtlStaging,
        ClassificacaoRodada,
        FonteExtracao,
        RegraClassificacao,
        Movimento,
        Classificacao,
        Qualificador,
        SistemaExterno,
    )

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like("1.81%"),
                                      Qualificador.num_ano_exercicio == ANO).all()
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(
            [q.seq_qualificador for q in quals])).delete(synchronize_session=False)
    sistema = SistemaExterno.query.filter_by(txt_sigla=SIGLA).first()
    if sistema is not None:
        for m in Classificacao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            ClassificacaoRodada.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            sessao.delete(m)
        for fonte in FonteExtracao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
            fonte.seq_conta_destino = None
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    DomicilioBancario.query.filter(DomicilioBancario.cod_banco.in_(["991", "992"])).delete(
        synchronize_session=False)
    for fonte in FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("Fonte SIS21%")).all():
        fonte.json_layout = LAYOUT
    sessao.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _fonte():
    from fluxocaixa.services.extracao_service import criar_fonte

    from ..conftest_extracao import fonte_por_nome

    garantir_conector_fake()
    garantir_sistema_origem(SIGLA)
    return fonte_por_nome("Fonte SIS21 BDD") or criar_fonte(
        nom_fonte="Fonte SIS21 BDD", cod_tipo_conector="FAKE", sigla_sistema=SIGLA,
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout=LAYOUT, cod_destino="LANCAMENTO")


def _conta(rotulo):
    from fluxocaixa.models import DomicilioBancario

    banco, agencia, numero = rotulo.split("/")
    conta = DomicilioBancario.query.filter_by(cod_banco=banco, num_agencia=agencia,
                                          num_conta=numero).first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=banco, num_agencia=agencia, num_conta=numero,
                              dsc_conta="Conta BDD21", ind_status='A')
        _db().session.add(conta)
        _db().session.commit()
    return conta


def _linha(banco=None, agencia=None, numero=None):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao

    fonte = _fonte()
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ANO, 6, 1),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ANO, 6, 1), dat_janela_fim=date(ANO, 6, 1))
    _db().session.add(execucao)
    _db().session.flush()
    _db().session.add(EtlStaging(
        seq_fonte_extracao=fonte.seq_fonte_extracao,
        seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=ANO,
        dat_referencia=date(ANO, 6, 1), val_referencia=Decimal("10.00"),
        json_atributos={"natureza": "11"}, ind_status_processamento='0',
        cod_banco=banco, num_agencia=agencia, num_conta=numero))
    _db().session.commit()


def _automaticos():
    from fluxocaixa.models import Movimento, Qualificador

    _db().session.expire_all()
    q = Qualificador.query.filter_by(num_qualificador="1.81.1", num_ano_exercicio=ANO).first()
    return Movimento.query.filter_by(seq_qualificador=q.seq_qualificador).all()


@given(parsers.parse('um mapeamento de {ano:d} do "{sigla}" com o item "{codigo}" "{regra}"'))
def mapeamento(contexto, ano, sigla, codigo, regra):
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from . import apoio_exercicio as apoio

    garantir_termos_padrao()
    _fonte()
    m = criar_mapeamento(num_ano_exercicio=ano,
                         seq_sistema_origem=sistema_por_sigla(sigla).seq_sistema_origem,
                         dsc_mapeamento=f"BDD21 {ano}",
                         itens=[{"seq_qualificador": apoio.rubrica(codigo, ano).seq_qualificador,
                                 "txt_regra": regra}])
    contexto["mapeamento"] = m.seq_mapeamento


@given(parsers.parse('a conta "{rotulo}" cadastrada'))
def cadastrada(rotulo):
    _conta(rotulo)


@given(parsers.parse('a conta "{rotulo}" configurada na fonte de "{sigla}"'))
def na_fonte(rotulo, sigla):
    from fluxocaixa.services.extracao_service import alterar_fonte

    alterar_fonte(_fonte().seq_fonte_extracao, seq_conta_destino=_conta(rotulo).seq_conta)


@given(parsers.parse('a conta "{rotulo}" inativa desde {dia:d}/{mes:d}/{ano:d}'))
def inativa(rotulo, dia, mes, ano):
    conta = _conta(rotulo)
    conta.ind_status, conta.dat_inativacao = 'I', date(ano, mes, dia)
    _db().session.commit()


@given(parsers.parse('uma linha de {ano:d} com a conta "{rotulo}"'))
def linha_com_conta(ano, rotulo):
    _linha(*rotulo.split("/"))  # sem aparar: espaços fazem parte do caso


@given(parsers.parse("uma linha de {ano:d} sem conta"))
def linha_sem_conta(ano):
    _linha()


@given(parsers.re(r'uma linha de (?P<ano>\d+) com agência "(?P<agencia>[^"]*)" e conta "(?P<numero>[^"]*)" sem banco'))
def linha_sem_banco(ano, agencia, numero):
    _linha(None, agencia or None, numero or None)


@when(parsers.parse("processo o mapeamento de {ano:d}"))
def processa(contexto, ano):
    from fluxocaixa.services.processamento_service import processar_mapeamento

    contexto["execucao"] = processar_mapeamento(contexto["mapeamento"])


@then(parsers.parse('o lançamento automático de {ano:d} está na conta "{rotulo}"'))
def na_conta(ano, rotulo):
    assert [l.seq_conta for l in _automaticos()] == [_conta(rotulo).seq_conta]


@then(parsers.parse("o lançamento automático de {ano:d} está na Conta Única"))
def na_unica(ano):
    from fluxocaixa.services.classificacao_conta_service import contas_ativas_do_tipo

    assert [l.seq_conta for l in _automaticos()] == [contas_ativas_do_tipo("CONTA_UNICA")[0].seq_conta]


@then(parsers.parse('a linha de {ano:d} está em erro com "{texto}"'))
def em_erro(ano, texto):
    from fluxocaixa.models import EtlStaging

    _db().session.expire_all()
    linha = EtlStaging.query.filter_by(num_ano_exercicio=ano).one()
    assert linha.ind_status_processamento == '2' and linha.dsc_erro == texto, linha.dsc_erro


@then(parsers.parse("não há lançamento automático em {ano:d}"))
def nenhum(ano):
    assert _automaticos() == []


@when(parsers.parse('gravo na staging uma linha extraída com conta "{rotulo}" e o layout {como}'))
def grava(contexto, rotulo, como):
    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao
    from fluxocaixa.services import staging_service

    fonte = _fonte()
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ANO, 6, 1),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ANO, 6, 1), dat_janela_fim=date(ANO, 6, 1))
    _db().session.add(execucao)
    _db().session.flush()
    banco, agencia, numero = rotulo.split("/")
    layout = dict(LAYOUT, campos=LAYOUT["campos"] + (
        [{"caminho": "c", "destino": "num_conta"}] if como == "mapeando a conta" else []))
    linha = LinhaExtraida(cod_banco=banco, num_agencia=agencia, num_conta=numero,
                          cod_fundo="", dsc_fundo="", val_saldo=Decimal("1.00"),
                          dat_saldo=date(ANO, 6, 1), json_atributos={"natureza": "9"})
    EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
    staging_service.gravar_lote(fonte.seq_fonte_extracao, execucao.seq_execucao_extracao, ANO,
                                [linha], com_conta=staging_service.layout_traz_conta(layout))


def _gravada():
    from fluxocaixa.models import EtlStaging

    _db().session.expire_all()
    return EtlStaging.query.filter_by(seq_fonte_extracao=_fonte().seq_fonte_extracao).one()


@then(parsers.parse('a linha gravada tem a conta "{rotulo}"'))
def tem_conta(rotulo):
    linha = _gravada()
    assert (linha.cod_banco, linha.num_agencia, linha.num_conta) == tuple(rotulo.split("/"))


@then("a linha gravada não tem conta")
def sem_conta():
    linha = _gravada()
    assert (linha.cod_banco, linha.num_agencia, linha.num_conta) == (None, None, None)


# --- cenários da revisão ----------------------------------------------------------

LAYOUT_COM_CONTA = dict(LAYOUT, campos=LAYOUT["campos"] + [
    {"caminho": "a", "destino": "num_agencia"}, {"caminho": "c", "destino": "num_conta"}])


def _extrair(contexto, rotulo, layout):
    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.models import EtlStaging
    from fluxocaixa.services.extracao_service import alterar_fonte, executar_fonte, montar_janela

    fonte = _fonte()
    alterar_fonte(fonte.seq_fonte_extracao, json_layout=layout)
    EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
    _db().session.commit()
    banco, agencia, numero = rotulo.split("/")
    fake = garantir_conector_fake()
    fake.linhas = [LinhaExtraida(cod_banco=banco, num_agencia=agencia, num_conta=numero,
                                 cod_fundo="", dsc_fundo="", val_saldo=Decimal("1.00"),
                                 dat_saldo=date(ANO, 6, 1), json_atributos={"natureza": "9"},
                                 num_ano_exercicio=ANO)]
    contexto["extracao"] = executar_fonte(fonte.seq_fonte_extracao,
                                          montar_janela(date(ANO, 6, 1), date(ANO, 6, 1)))


@when(parsers.parse('extraio pela fonte de "{sigla}" uma linha com a conta "{rotulo}" e o layout {como}'))
def extrai(contexto, sigla, rotulo, como):
    _extrair(contexto, rotulo, LAYOUT_COM_CONTA if como == "mapeando a conta" else LAYOUT)


@when(parsers.parse('extraio pela fonte de "{sigla}" uma linha com conta de 40 caracteres e o layout mapeando a conta'))
def extrai_longa(contexto, sigla):
    _extrair(contexto, "991/0991/" + "9" * 40, LAYOUT_COM_CONTA)


@then("a execução da extração registra 1 erro de linha e nenhuma linha gravada")
def erro_extracao(contexto):
    from fluxocaixa.models import EtlStaging

    e = contexto["extracao"]
    assert e.qtd_linhas_erro == 1, e.txt_detalhe_erros
    assert EtlStaging.query.filter_by(seq_fonte_extracao=_fonte().seq_fonte_extracao).count() == 0


@when("mapeio um item da origem com a conta nula e o layout mapeando a conta")
def mapeia_nulo(contexto):
    from fluxocaixa.extracao.mapeamento_json import mapear_item

    layout = {"campos": [{"caminho": "v", "destino": "val_saldo"},
                         {"caminho": "a", "destino": "num_agencia"},
                         {"caminho": "c", "destino": "num_conta"}]}
    contexto["item"] = mapear_item({"v": "1.00", "a": None, "c": None}, layout,
                                   cod_banco="", agencia="", conta="")


@then("o item mapeado não traz conta")
def sem_conta_item(contexto):
    from fluxocaixa.services.staging_service import _texto

    item = contexto["item"]
    assert _texto(item.num_agencia) is None and _texto(item.num_conta) is None, item


@when("cadastro uma fonte de lançamento com layout mapeando a conta sem a agência")
def fonte_sem_agencia(contexto):
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError

    layout = dict(LAYOUT, campos=LAYOUT["campos"] + [{"caminho": "c", "destino": "num_conta"}])
    try:
        criar_fonte(nom_fonte="Fonte SIS21 sem agencia", cod_tipo_conector="FAKE",
                    sigla_sistema=SIGLA, json_config=dict(CONFIG_FAKE_VALIDO),
                    json_layout=layout, cod_destino="LANCAMENTO")
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@then(parsers.parse('o cadastro da fonte é recusado com "{texto}"'))
def fonte_recusada(contexto, texto):
    assert contexto["recusa"] == texto
