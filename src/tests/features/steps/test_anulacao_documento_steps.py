"""Steps BDD — anulação de documento (extracao-configuravel R31, automacao R54).

Change registrar-anulacao-de-documento. Ilha 2291, sistema SIS25, ramo 1.86.
Conectores FAKE (as linhas são programadas). Massa fictícia.
"""
import html as html_mod
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake, garantir_sistema_origem
from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

scenarios("../extracao-configuravel/anulacao_documento.feature")

ANO, SIGLA = 2291, "SIS25"
LAYOUT_LANC = {"campos": [{"caminho": "d", "destino": "dat_saldo"},
                          {"caminho": "v", "destino": "val_saldo"},
                          {"caminho": "doc", "destino": "cod_documento"}],
               "capturar_atributos": True}
LAYOUT_ANUL = {"campos": [{"caminho": "doc", "destino": "cod_documento"},
                          {"caminho": "anul", "destino": "cod_documento_anulacao"},
                          {"caminho": "data", "destino": "dat_cancelamento"},
                          {"caminho": "ano", "destino": "num_ano_exercicio"}]}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        AnulacaoDocumento,
        EtlStaging,
        ExecucaoExtracao,
        ClassificacaoRodada,
        FonteExtracao,
        RegraClassificacao,
        Movimento,
        Classificacao,
        Qualificador,
        SistemaExterno,
    )
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like("1.86%"),
                                      Qualificador.num_ano_exercicio == ANO).all()
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(
            [q.seq_qualificador for q in quals])).delete(synchronize_session=False)
    sistema = SistemaExterno.query.filter_by(txt_sigla=SIGLA).first()
    if sistema is not None:
        AnulacaoDocumento.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).delete()
        for m in Classificacao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            ClassificacaoRodada.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            sessao.delete(m)
        for fonte in FonteExtracao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            ClassificacaoRodada.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
            EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
            ExecucaoExtracao.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
            sessao.delete(fonte)
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    ExercicioHistorico.query.filter(ExercicioHistorico.num_ano_exercicio == ANO).delete(
        synchronize_session=False)
    Exercicio.query.filter(Exercicio.num_ano_exercicio == ANO).delete(synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


def _fonte(nome, destino, layout):
    from fluxocaixa.services.extracao_service import criar_fonte

    from ..conftest_extracao import fonte_por_nome

    garantir_conector_fake()
    garantir_sistema_origem(SIGLA)
    return fonte_por_nome(nome) or criar_fonte(
        nom_fonte=nome, cod_tipo_conector="FAKE", sigla_sistema=SIGLA,
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout=layout, cod_destino=destino)


def _executar(fonte, linhas, inicio, fim):
    from fluxocaixa.services.extracao_service import executar_fonte, montar_janela

    fake = garantir_conector_fake()
    fake.linhas = linhas
    return executar_fonte(fonte.seq_fonte_extracao, montar_janela(inicio, fim))


def _linha_lanc(doc, valor):
    from fluxocaixa.extracao.conector import LinhaExtraida

    return LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="",
                         val_saldo=Decimal(valor), dat_saldo=date(ANO, 7, 10),
                         json_atributos={"natureza": "11", "doc": doc}, cod_documento=doc,
                         num_ano_exercicio=ANO)


def _linha_anul(doc, anul, data, ano=ANO):
    from fluxocaixa.extracao.conector import LinhaExtraida

    return LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="",
                         val_saldo=Decimal(0), cod_documento=doc, cod_documento_anulacao=anul,
                         dat_cancelamento=data, num_ano_exercicio=ano)


def _lancamento(doc):
    from fluxocaixa.models import EtlStaging, Movimento

    _db().session.expire_all()
    return (Movimento.query.join(EtlStaging, EtlStaging.seq_etl_staging == Movimento.seq_etl_staging)
            .filter(EtlStaging.cod_documento == doc, EtlStaging.num_ano_exercicio == ANO).one())


def _anular(contexto, doc, anul, dia, mes, ano):
    fonte = _fonte("Fonte SIS25 anulações", "ANULACAO", LAYOUT_ANUL)
    contexto["extracao"] = _executar(fonte, [_linha_anul(doc, anul, date(ano, mes, dia))],
                                     date(ano, mes, dia), date(ano, mes, dia))


@given("que estou autenticado como administrador para anulações")
def admin(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)


@given(parsers.parse('um mapeamento de {ano:d} do "{sigla}" que classifica a natureza "{natureza}"'))
def mapeamento(ano, sigla, natureza):
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from . import apoio_exercicio as apoio

    garantir_termos_padrao()
    _fonte("Fonte SIS25 lançamentos", "LANCAMENTO", LAYOUT_LANC)
    criar_mapeamento(num_ano_exercicio=ano, seq_sistema_origem=sistema_por_sigla(sigla).seq_sistema_origem,
                     dsc_mapeamento=f"BDD25 {ano}",
                     itens=[{"seq_qualificador": apoio.rubrica("1.86.1", ano).seq_qualificador,
                             "txt_regra": f"Natureza = '{natureza}'"}])


@given(parsers.parse('extraídos e processados os documentos "{d1}" de 10,00 e "{d2}" de 20,00 em {ano:d}'))
def documentos(contexto, d1, d2, ano):
    fonte = _fonte("Fonte SIS25 lançamentos", "LANCAMENTO", LAYOUT_LANC)
    _executar(fonte, [_linha_lanc(d1, "10.00"), _linha_lanc(d2, "20.00")],
              date(ano, 7, 10), date(ano, 7, 10))
    assert _lancamento(d1) and _lancamento(d2)


@when(parsers.parse('extraio as anulações do documento "{doc}" pelo "{anul}" em {dia:d}/{mes:d}/{ano:d}'))
def anula(contexto, doc, anul, dia, mes, ano):
    _anular(contexto, doc, anul, dia, mes, ano)


@given(parsers.parse('extraídas as anulações do documento "{doc}" pelo "{anul}" em {dia:d}/{mes:d}/{ano:d}'))
def anulado(contexto, doc, anul, dia, mes, ano):
    _anular(contexto, doc, anul, dia, mes, ano)


@then(parsers.parse("a extração de anulações registra {r:d} e marca {m:d} lançamento"))
def registra(contexto, r, m):
    e = contexto["extracao"]
    assert e.qtd_linhas_inseridas == r, e.txt_detalhe_erros
    assert f"{m} lançamento(s) marcado(s)" in (e.txt_detalhe_erros or ""), e.txt_detalhe_erros


@then(parsers.parse('o lançamento do documento "{doc}" está cancelado em {dia:d}/{mes:d}/{ano:d} pelo "{anul}" e vale {valor}'))
def cancelado(doc, dia, mes, ano, anul, valor):
    lancamento = _lancamento(doc)
    assert (lancamento.dat_cancelamento, lancamento.cod_documento_anulacao) == (date(ano, mes, dia), anul)
    assert lancamento.val_lancamento == Decimal(valor.replace(",", ".")) and lancamento.ind_status == 'A'


@then(parsers.parse('o lançamento do documento "{doc}" não está cancelado'))
def nao_cancelado(doc):
    assert _lancamento(doc).dat_cancelamento is None


@when(parsers.parse("reextraio e processo os documentos de {ano:d}"))
def reextrai(ano):
    fonte = _fonte("Fonte SIS25 lançamentos", "LANCAMENTO", LAYOUT_LANC)
    _executar(fonte, [_linha_lanc("D1", "10.00"), _linha_lanc("D2", "20.00")],
              date(ano, 7, 10), date(ano, 7, 10))


@when(parsers.parse('abro o detalhe do lançamento do documento "{doc}"'))
def detalhe(contexto, client, doc):
    contexto["html"] = html_mod.unescape(
        client.get(f"/saldos/{_lancamento(doc).seq_lancamento}/visualizar").text)


@then(parsers.parse('o detalhe mostra "{texto}"'))
def detalhe_mostra(contexto, texto):
    assert texto in contexto["html"]


@when("extraio uma anulação sem o documento de anulação")
def incompleta(contexto):
    fonte = _fonte("Fonte SIS25 anulações", "ANULACAO", LAYOUT_ANUL)
    contexto["extracao"] = _executar(fonte, [_linha_anul("D1", None, date(ANO, 7, 15))],
                                     date(ANO, 7, 15), date(ANO, 7, 15))


@then(parsers.parse('a extração de anulações tem 1 erro "{texto}"'))
def um_erro(contexto, texto):
    e = contexto["extracao"]
    assert e.qtd_linhas_erro == 1 and texto in (e.txt_detalhe_erros or ""), e.txt_detalhe_erros


@given(parsers.parse("o exercício {ano:d} fechado"))
def fechado(ano):
    from fluxocaixa.services.exercicio_service import fechar_exercicio

    fechar_exercicio(ano, "Encerramento BDD25", confirmado=True, user_id=1)


@then(parsers.parse('o detalhe da extração cita "{texto}"'))
def cita(contexto, texto):
    assert texto in (contexto["extracao"].txt_detalhe_erros or "")


@when("cadastro uma fonte de anulações sem a data de cancelamento no layout")
def sem_data(contexto):
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError

    garantir_conector_fake()
    garantir_sistema_origem(SIGLA)
    layout = {"campos": LAYOUT_ANUL["campos"][:2] + LAYOUT_ANUL["campos"][3:]}
    try:
        criar_fonte(nom_fonte="Fonte SIS25 anulações ruim", cod_tipo_conector="FAKE",
                    sigla_sistema=SIGLA, json_config=dict(CONFIG_FAKE_VALIDO),
                    json_layout=layout, cod_destino="ANULACAO")
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@then(parsers.parse('o cadastro é recusado com "{texto}"'))
def recusado(contexto, texto):
    assert contexto["recusa"] and contexto["recusa"].startswith(texto), contexto["recusa"]



# --- cenários da revisão ----------------------------------------------------------

def _executar_anul(contexto, linhas):
    fonte = _fonte("Fonte SIS25 anulações", "ANULACAO", LAYOUT_ANUL)
    contexto["extracao"] = _executar(fonte, linhas, date(ANO, 7, 15), date(ANO, 7, 15))


@given(parsers.parse('o documento "{doc}" também lançado em {ano:d} pelo mesmo sistema'))
def doc_outro_ano(ano, doc):
    from . import apoio_exercicio as apoio
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    criar_mapeamento(num_ano_exercicio=ano, seq_sistema_origem=sistema_por_sigla(SIGLA).seq_sistema_origem,
                     dsc_mapeamento=f"BDD25 {ano}",
                     itens=[{"seq_qualificador": apoio.rubrica("1.86.1", ano).seq_qualificador,
                             "txt_regra": "Natureza = '11'"}])
    linha = _linha_lanc(doc, "30.00")
    linha.num_ano_exercicio, linha.dat_saldo = ano, date(ano, 1, 10)
    _executar(_fonte("Fonte SIS25 lançamentos", "LANCAMENTO", LAYOUT_LANC), [linha],
              date(ano, 1, 10), date(ano, 1, 10))


@then(parsers.parse('o lançamento do documento "{doc}" em {ano:d} não está cancelado'))
def nao_cancelado_ano(doc, ano):
    from fluxocaixa.models import EtlStaging, Movimento

    _db().session.expire_all()
    lancamento = (Movimento.query.join(EtlStaging, EtlStaging.seq_etl_staging == Movimento.seq_etl_staging)
                  .filter(EtlStaging.cod_documento == doc, EtlStaging.num_ano_exercicio == ano).one())
    assert lancamento.dat_cancelamento is None


@when(parsers.parse('extraio a anulação do documento "{doc}" do exercício {ano:d} pelo "{anul}" em {dia:d}/{mes:d}/{ano2:d}'))
def anula_exercicio(contexto, doc, ano, anul, dia, mes, ano2):
    _executar_anul(contexto, [_linha_anul(doc, anul, date(ano2, mes, dia), ano=ano)])


@then(parsers.parse('a extração de anulações termina em "{status}"'))
def status_anul(contexto, status):
    assert contexto["extracao"].cod_status == status, contexto["extracao"].txt_detalhe_erros


@when(parsers.parse('extraio a anulação do documento "{doc}" pelo "{anul}" e uma linha incompleta'))
def mistura(contexto, doc, anul):
    _executar_anul(contexto, [_linha_anul(doc, anul, date(ANO, 7, 15)),
                              _linha_anul("D2", None, date(ANO, 7, 15))])


@when(parsers.parse('extraio a anulação do documento "{doc}" com data inválida e a do "{doc2}" válida'))
def data_invalida(contexto, doc, doc2):
    _executar_anul(contexto, [_linha_anul(doc, "A7", "15-07-2291"),
                              _linha_anul(doc2, "A7", date(ANO, 7, 15))])


@when("extraio uma anulação com documento de 61 caracteres")
def documento_longo(contexto):
    _executar_anul(contexto, [_linha_anul("D" * 61, "A7", date(ANO, 7, 15))])


@when("extraio uma anulação sem o exercício")
def sem_exercicio(contexto):
    _executar_anul(contexto, [_linha_anul("D1", "A7", date(ANO, 7, 15), ano=None)])


@when("cadastro uma fonte de anulações com conector de arquivo")
def conector_arquivo(contexto):
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError

    garantir_sistema_origem(SIGLA)
    try:
        criar_fonte(nom_fonte="Fonte SIS25 arquivo", cod_tipo_conector="FTP_ARQUIVO",
                    sigla_sistema=SIGLA,
                    json_config={"protocolo": "PASTA_LOCAL", "diretorio": "anul",
                                 "padrao_nome": "anul_{data:%Y%m%d}.csv"},
                    json_layout={"delimitador": ";", "colunas": []}, cod_destino="ANULACAO")
        contexto["recusa"] = None
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@when("extraio um lançamento com documento de 61 caracteres")
def lancamento_doc_longo(contexto):
    linhas = [_linha_lanc("X" * 61, "1.00"), _linha_lanc("D9", "2.00")]
    contexto["extracao"] = _executar(_fonte("Fonte SIS25 lançamentos", "LANCAMENTO", LAYOUT_LANC),
                                     linhas, date(ANO, 7, 10), date(ANO, 7, 10))


@then(parsers.parse("a extração tem {erros:d} erro de linha e {inseridas:d} linha gravada"))
def extracao_parcial(contexto, erros, inseridas):
    e = contexto["extracao"]
    assert (e.qtd_linhas_erro, e.qtd_linhas_inseridas) == (erros, inseridas), e.txt_detalhe_erros
