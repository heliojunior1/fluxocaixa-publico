"""Steps BDD — conta de destino do lançamento automático (automacao-lancamentos R46–R47).

Change definir-conta-de-destino-do-lancamento-automatico. Ilha 2241, sistema
SIS20, ramo 1.80, contas 990/0990/9902xx. Massa fictícia.
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake, garantir_sistema_origem
from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

scenarios("../automacao-lancamentos/conta_destino_automatico.feature")

ANO, SIGLA = 2241, "SIS20"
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
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like("1.80%"),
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
    DomicilioBancario.query.filter(DomicilioBancario.cod_banco == "990",
                               DomicilioBancario.num_conta.like("9902%")).delete(
        synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def contexto():
    return {"desativadas": []}


@pytest.fixture(autouse=True)
def _estado_limpo(app, contexto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _db().session.rollback()
    for seq in contexto["desativadas"]:  # devolve as Contas Únicas da suíte
        from fluxocaixa.models import DomicilioBancario

        conta = _db().session.get(DomicilioBancario, seq)
        conta.ind_status, conta.dat_inativacao = 'A', None
    _db().session.commit()
    _limpar()


def _fonte():
    from fluxocaixa.services.extracao_service import criar_fonte

    from ..conftest_extracao import fonte_por_nome

    garantir_conector_fake()
    garantir_sistema_origem(SIGLA)
    return fonte_por_nome("Fonte SIS20 BDD") or criar_fonte(
        nom_fonte="Fonte SIS20 BDD", cod_tipo_conector="FAKE", sigla_sistema=SIGLA,
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout=LAYOUT, cod_destino="LANCAMENTO")


def _conta(rotulo, tipo=None):
    from fluxocaixa.models import DomicilioBancario

    banco, agencia, numero = rotulo.split("/")
    conta = DomicilioBancario.query.filter_by(cod_banco=banco, num_agencia=agencia,
                                          num_conta=numero).first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=banco, num_agencia=agencia, num_conta=numero,
                              dsc_conta="Conta BDD20", ind_status='A')
        _db().session.add(conta)
    if tipo is not None:
        conta.seq_tipo_conta = tipo
    _db().session.commit()
    return conta


def _automaticos():
    from fluxocaixa.models import Movimento, Qualificador

    _db().session.expire_all()
    q = Qualificador.query.filter_by(num_qualificador="1.80.1", num_ano_exercicio=ANO).first()
    return Movimento.query.filter_by(seq_qualificador=q.seq_qualificador).all()


@given(parsers.parse('um mapeamento de {ano:d} do "{sigla}" com o item "{codigo}" "{regra}"'))
def mapeamento(contexto, ano, sigla, codigo, regra):
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from . import apoio_exercicio as apoio

    garantir_termos_padrao()
    _fonte()
    m = criar_mapeamento(num_ano_exercicio=ano,
                         seq_sistema_origem=sistema_por_sigla(sigla).seq_sistema_origem,
                         dsc_mapeamento=f"BDD20 {ano}",
                         itens=[{"seq_qualificador": apoio.rubrica(codigo, ano).seq_qualificador,
                                 "txt_regra": regra}])
    contexto["mapeamento"] = m.seq_mapeamento


@given(parsers.parse("uma linha pendente de {ano:d} com data {dia:d}/{mes:d}/{ano2:d}"))
def linha(contexto, ano, dia, mes, ano2):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao

    fonte = _fonte()
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ano2, mes, dia),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ano2, mes, dia), dat_janela_fim=date(ano2, mes, dia))
    _db().session.add(execucao)
    _db().session.flush()
    _db().session.add(EtlStaging(
        seq_fonte_extracao=fonte.seq_fonte_extracao,
        seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=ano,
        dat_referencia=date(ano2, mes, dia), val_referencia=Decimal("10.00"),
        json_atributos={"natureza": "11"}, ind_status_processamento='0'))
    _db().session.commit()


@given(parsers.parse('a conta "{rotulo}" configurada na fonte de "{sigla}"'))
def conta_na_fonte(rotulo, sigla):
    from fluxocaixa.services.extracao_service import alterar_fonte

    alterar_fonte(_fonte().seq_fonte_extracao, seq_conta_destino=_conta(rotulo).seq_conta)


@given(parsers.parse('a conta "{rotulo}" inativa desde {dia:d}/{mes:d}/{ano:d}'))
def conta_inativa(rotulo, dia, mes, ano):
    conta = _conta(rotulo)
    conta.ind_status, conta.dat_inativacao = 'I', date(ano, mes, dia)
    _db().session.commit()


@given("nenhuma conta ativa do tipo Conta Única")
def sem_unica(contexto):
    from fluxocaixa.services.classificacao_conta_service import contas_ativas_do_tipo

    for conta in contas_ativas_do_tipo("CONTA_UNICA"):
        conta.ind_status, conta.dat_inativacao = 'I', date(2000, 1, 1)
        contexto["desativadas"].append(conta.seq_conta)
    _db().session.commit()


@given(parsers.parse('uma segunda conta ativa do tipo Conta Única "{rotulo}"'))
def segunda_unica(rotulo):
    from fluxocaixa.models.classificacao_conta import TipoDomicilioBancario

    tipo = TipoDomicilioBancario.query.filter_by(txt_sigla="CONTA_UNICA").first()
    _conta(rotulo, tipo=tipo.seq_tipo_conta)


@when(parsers.parse("processo o mapeamento de {ano:d}"))
def processa(contexto, ano):
    from fluxocaixa.services.processamento_service import processar_mapeamento

    contexto["execucao"] = processar_mapeamento(contexto["mapeamento"])


@then("o lançamento automático está na Conta Única")
def na_unica():
    from fluxocaixa.services.classificacao_conta_service import contas_ativas_do_tipo

    unica = contas_ativas_do_tipo("CONTA_UNICA")[0]
    assert [l.seq_conta for l in _automaticos()] == [unica.seq_conta]


@then(parsers.parse('o lançamento automático está na conta "{rotulo}"'))
def na_conta(rotulo):
    assert [l.seq_conta for l in _automaticos()] == [_conta(rotulo).seq_conta]


@then(parsers.parse('a execução sai em ERRO com "{texto}"'))
def erro(contexto, texto):
    e = contexto["execucao"]
    assert e.cod_status == "ERRO" and texto in (e.txt_detalhe_erros or ""), e.txt_detalhe_erros


@then(parsers.parse('a mensagem cita a conta "{texto}"'))
def cita(contexto, texto):
    assert texto in contexto["execucao"].txt_detalhe_erros


@then(parsers.parse("nenhum lançamento automático foi gerado em {ano:d}"))
def nenhum(ano):
    assert _automaticos() == []


@then(parsers.parse("a linha de {ano:d} continua pendente"))
def pendente(ano):
    from fluxocaixa.models import EtlStaging

    linhas = EtlStaging.query.filter_by(num_ano_exercicio=ano).all()
    assert linhas and all(l.ind_status_processamento == '0' for l in linhas)


@then(parsers.parse("há {n:d} lançamento automático em {ano:d}"))
def ha(n, ano):
    assert len(_automaticos()) == n


@then(parsers.parse('a linha de {dia:d}/{mes:d}/{ano:d} está em erro com "{texto}"'))
def linha_erro(dia, mes, ano, texto):
    from fluxocaixa.models import EtlStaging

    _db().session.expire_all()
    linha = EtlStaging.query.filter_by(dat_referencia=date(ano, mes, dia)).first()
    assert linha.ind_status_processamento == '2' and texto in (linha.dsc_erro or ""), linha.dsc_erro


@when("configuro uma conta de destino numa fonte de saldo")
def em_saldo(contexto):
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        criar_fonte(nom_fonte="Fonte SIS20 saldo", cod_tipo_conector="FAKE", sigla_sistema=SIGLA,
                    json_config=dict(CONFIG_FAKE_VALIDO), seq_conta_destino=_conta("990/0990/990204").seq_conta)
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@when(parsers.parse('configuro uma conta inativa como destino da fonte de "{sigla}"'))
def inativa_destino(contexto, sigla):
    from fluxocaixa.services.extracao_service import alterar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError

    conta = _conta("990/0990/990205")
    conta.ind_status, conta.dat_inativacao = 'I', date(2000, 1, 1)
    _db().session.commit()
    try:
        alterar_fonte(_fonte().seq_fonte_extracao, seq_conta_destino=conta.seq_conta)
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@then(parsers.parse('a configuração é recusada com "{texto}"'))
def recusada(contexto, texto):
    assert contexto["recusa"] == texto


# --- cenários da revisão ----------------------------------------------------------

@when(parsers.parse('abro a edição da fonte de "{sigla}"'))
def abre_fonte(contexto, client):
    contexto["html"] = client.get(f"/extracao/fontes/{_fonte().seq_fonte_extracao}/editar").text


@then(parsers.parse('o select da conta de destino vem com "{rotulo}" selecionada'))
def select_marcado(contexto, rotulo):
    import re

    casado = re.search(r'<option value="(\d+)"\s*selected>\s*([^<]*)</option>',
                       contexto["html"].split('data-testid="fonte-conta-destino"', 1)[1])
    assert casado and casado.group(2).startswith(rotulo), (casado.group(0) if casado else None)


@when(parsers.parse('salvo a fonte de "{sigla}" pela tela mudando só os dias retroativos'))
def salva_fonte(contexto, client):
    import html as html_mod
    import re

    fonte = _fonte()
    trecho = contexto["html"].split('data-testid="fonte-conta-destino"', 1)[1]
    selecionado = re.search(r'<option value="(\d*)"\s*selected>', trecho)
    dados = {"nom_fonte": fonte.nom_fonte, "cod_tipo_conector": fonte.cod_tipo_conector,
             "num_dias_retroativos": "3", **CONFIG_FAKE_VALIDO,
             "seq_conta_destino": selecionado.group(1) if selecionado else "",
             "json_layout_raw": html_mod.unescape(__import__("json").dumps(LAYOUT))}
    contexto["resp"] = client.post(f"/extracao/fontes/{fonte.seq_fonte_extracao}/editar", data=dados)
    assert contexto["resp"].status_code in (200, 302, 303), contexto["resp"].text[:300]


@then(parsers.parse('a fonte de "{sigla}" continua com a conta "{rotulo}"'))
def fonte_com_conta(sigla, rotulo):
    _db().session.expire_all()
    assert _fonte().seq_conta_destino == _conta(rotulo).seq_conta


@given(parsers.parse("a linha de {ano:d} já processada"))
def linha_processada(ano):
    from fluxocaixa.models import EtlStaging

    for linha in EtlStaging.query.filter_by(num_ano_exercicio=ano).all():
        linha.ind_status_processamento = '1'
    _db().session.commit()


@then("a execução não sai em ERRO")
def sem_erro(contexto):
    assert contexto["execucao"].cod_status != "ERRO", contexto["execucao"].txt_detalhe_erros


@given(parsers.parse("o item do mapeamento de {ano:d} alterado"))
def item_alterado(contexto, ano):
    from fluxocaixa.models import RegraClassificacao

    for item in RegraClassificacao.query.filter_by(seq_mapeamento=contexto["mapeamento"]).all():
        item.dat_ultima_execucao = None  # sujo: o resync apagaria o lançamento
    _db().session.commit()
