"""Steps BDD — limpeza de lançamentos automáticos órfãos (automacao-lancamentos R39–R40).

Change limpar-lancamentos-automaticos-orfaos. Ilhas 2221/2222, sistemas
SIS18/SIS18B, ramo 7.18. Massa fictícia.
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake, garantir_sistema_origem
from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

scenarios("../automacao-lancamentos/limpeza_orfaos.feature")

ANOS = (2221, 2222)
SISTEMAS = ("SIS18", "SIS18B")
LAYOUT = {"campos": [{"caminho": "d", "destino": "dat_saldo"},
                     {"caminho": "v", "destino": "val_saldo"}],
          "capturar_atributos": True}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        EtlStaging,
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
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like("7.18%"),
                                      Qualificador.num_ano_exercicio.in_(ANOS)).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    for sistema in SistemaExterno.query.filter(SistemaExterno.txt_sigla.in_(SISTEMAS)).all():
        for m in Classificacao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            ClassificacaoRodada.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            sessao.delete(m)
        for fonte in FonteExtracao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    ExercicioHistorico.query.filter(ExercicioHistorico.num_ano_exercicio.in_(ANOS)).delete(
        synchronize_session=False)
    Exercicio.query.filter(Exercicio.num_ano_exercicio.in_(ANOS)).delete(
        synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def contexto():
    return {"mapeamentos": {}}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _rubrica(codigo, ano):
    from . import apoio_exercicio as apoio

    return apoio.rubrica(codigo, ano)


def _fonte(sigla):
    from fluxocaixa.services.extracao_service import criar_fonte

    from ..conftest_extracao import fonte_por_nome

    garantir_conector_fake()
    garantir_sistema_origem(sigla)
    nome = f"Fonte {sigla} BDD18"
    return fonte_por_nome(nome) or criar_fonte(
        nom_fonte=nome, cod_tipo_conector="FAKE", sigla_sistema=sigla,
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout=LAYOUT, cod_destino="LANCAMENTO")


def _linhas(ano, sigla, naturezas):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao

    fonte = _fonte(sigla)
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ano, 6, 1),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ano, 6, 1), dat_janela_fim=date(ano, 6, 1))
    _db().session.add(execucao)
    _db().session.flush()
    for natureza in naturezas:
        _db().session.add(EtlStaging(
            seq_fonte_extracao=fonte.seq_fonte_extracao,
            seq_execucao_extracao=execucao.seq_execucao_extracao,
            num_ano_exercicio=ano, dat_referencia=date(ano, 6, 1),
            val_referencia=Decimal("10.00"), json_atributos={"natureza": natureza},
            ind_status_processamento='0'))
    _db().session.commit()


def _mapeamento(contexto, ano, sigla, itens):
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    garantir_termos_padrao()
    m = criar_mapeamento(
        num_ano_exercicio=ano, seq_sistema_origem=sistema_por_sigla(sigla).seq_sistema_origem,
        dsc_mapeamento=f"BDD18 {sigla} {ano}",
        itens=[{"seq_qualificador": _rubrica(cod, ano).seq_qualificador, "txt_regra": regra}
               for cod, regra in itens])
    contexto["mapeamentos"][(ano, sigla)] = m.seq_mapeamento
    return m


def _processar(seq):
    from fluxocaixa.services.processamento_service import processar_mapeamento

    return processar_mapeamento(seq)


def _automaticos(codigo, ano, sigla=None):
    from fluxocaixa.models import EtlStaging, FonteExtracao, Movimento, Qualificador
    from fluxocaixa.services.dominio_lancamento import ORIGEM_AUTOMATICO, resolver_origem

    _db().session.expire_all()
    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ano).first()
    if q is None:
        return 0
    consulta = (Movimento.query
                .join(EtlStaging, EtlStaging.seq_etl_staging == Movimento.seq_etl_staging)
                .join(FonteExtracao, FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
                .filter(Movimento.seq_qualificador == q.seq_qualificador,
                        Movimento.cod_origem_lancamento
                        == resolver_origem(ORIGEM_AUTOMATICO).cod_origem_lancamento,
                        EtlStaging.num_ano_exercicio == ano))
    if sigla:
        consulta = consulta.filter(FonteExtracao.seq_sistema_origem
                                   == sistema_por_sigla(sigla).seq_sistema_origem)
    return consulta.count()


def _alterar_itens(contexto, ano, novos):
    from fluxocaixa.models import Classificacao
    from fluxocaixa.services.mapeamento_service import alterar_mapeamento

    m = Classificacao.query.get(contexto["mapeamentos"][(ano, "SIS18")])
    alterar_mapeamento(m.seq_mapeamento, num_ano_exercicio=m.num_ano_exercicio,
                       seq_sistema_origem=m.seq_sistema_origem,
                       dsc_mapeamento=m.dsc_mapeamento, itens=novos(m), confirmado_itens=True)


def _como_dados(item, **mudancas):
    dados = {"seq_item_mapeamento": item.seq_item_mapeamento,
             "seq_qualificador": item.seq_qualificador, "txt_regra": item.txt_regra,
             "ind_inversao_sinal": item.ind_inversao_sinal}
    dados.update(mudancas)
    return dados


# --- Dado -----------------------------------------------------------------------

@given(parsers.parse('um mapeamento de {ano:d} do "{sigla}" com os itens "{c1}" "{r1}" e "{c2}" "{r2}"'))
def mapeamento_dois(contexto, ano, sigla, c1, r1, c2, r2):
    _mapeamento(contexto, ano, sigla, [(c1, r1), (c2, r2)])


@given(parsers.parse('linhas pendentes de {ano:d} do "{sigla}" com as naturezas "{n1}" e "{n2}"'))
def linhas(ano, sigla, n1, n2):
    _linhas(ano, sigla, [n1, n2])


@given(parsers.parse("o mapeamento de {ano:d} processado com {n:d} lançamentos automáticos"))
def processado(contexto, ano, n):
    execucao = _processar(contexto["mapeamentos"][(ano, "SIS18")])
    assert execucao.qtd_lancamentos_gerados == n, execucao.txt_detalhe_erros


@given(parsers.parse('um lançamento manual do qualificador "{codigo}" em {ano:d}'))
def manual(contexto, codigo, ano):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import ORIGEM_MANUAL, resolver_origem

    lancamento = Movimento(
        dat_lancamento=date(ano, 6, 1), seq_qualificador=_rubrica(codigo, ano).seq_qualificador,
        val_lancamento=Decimal("5.00"), cod_tipo_lancamento='C', ind_status='A',
        cod_origem_lancamento=resolver_origem(ORIGEM_MANUAL).cod_origem_lancamento,
        cod_pessoa_inclusao=1)
    _db().session.add(lancamento)
    _db().session.commit()
    contexto["manual"] = lancamento.seq_lancamento


@given(parsers.parse('um mapeamento de {ano:d} do "{sigla}" com o item "{codigo}" processado com 1 lançamento'))
def outro_escopo(contexto, ano, sigla, codigo):
    _linhas(ano, sigla, ["22"])
    m = _mapeamento(contexto, ano, sigla, [(codigo, "Natureza começa com '2'")])
    assert _processar(m.seq_mapeamento).qtd_lancamentos_gerados == 1


@given(parsers.parse("o mapeamento de {ano:d} inativado e o exercício {ano2:d} fechado"))
def inativado_fechado(contexto, ano, ano2):
    from fluxocaixa.services.exercicio_service import fechar_exercicio
    from fluxocaixa.services.mapeamento_service import inativar_mapeamento

    inativar_mapeamento(contexto["mapeamentos"][(ano, "SIS18")])
    fechar_exercicio(ano2, "Encerramento BDD18", confirmado=True, user_id=1)


# --- Quando ---------------------------------------------------------------------

@when(parsers.parse('retiro do mapeamento de {ano:d} o item "{codigo}"'))
def retira(contexto, ano, codigo):
    _alterar_itens(contexto, ano, lambda m: [
        _como_dados(i) for i in m.itens
        if i.ind_status == 'A' and i.qualificador.num_qualificador != codigo])


@when(parsers.parse('troco no mapeamento de {ano:d} o qualificador do item "{velho}" para "{novo}"'))
def troca(contexto, ano, velho, novo):
    seq_novo = _rubrica(novo, ano).seq_qualificador
    _alterar_itens(contexto, ano, lambda m: [
        _como_dados(i, seq_qualificador=seq_novo) if i.qualificador.num_qualificador == velho
        else _como_dados(i) for i in m.itens if i.ind_status == 'A'])


@when(parsers.parse("processo o mapeamento de {ano:d}"))
def processa(contexto, ano):
    contexto["execucao"] = _processar(contexto["mapeamentos"][(ano, "SIS18")])


@when(parsers.parse("inativo o mapeamento de {ano:d}"))
def inativa(contexto, ano):
    from fluxocaixa.services.mapeamento_service import inativar_mapeamento

    inativar_mapeamento(contexto["mapeamentos"][(ano, "SIS18")])


@when(parsers.parse('disparo o processamento do sistema "{sigla}"'))
def dispara(sigla):
    from fluxocaixa.services.processamento_service import processar_sistema_origem

    processar_sistema_origem(sistema_por_sigla(sigla).seq_sistema_origem)


@when("abro a tela de execuções")
def tela(contexto, client):
    contexto["html"] = client.get("/mapeamentos/execucoes").text


# --- Então ----------------------------------------------------------------------

@then(parsers.parse('não há lançamento automático do qualificador "{codigo}" em {ano:d} do "{sigla}"'))
def nenhum_do_sistema(codigo, ano, sigla):
    assert _automaticos(codigo, ano, sigla) == 0


@then(parsers.parse('não há lançamento automático do qualificador "{codigo}" em {ano:d}'))
def nenhum(codigo, ano):
    assert _automaticos(codigo, ano) == 0


@then(parsers.parse('há {n:d} lançamento automático do qualificador "{codigo}" em {ano:d} do "{sigla}"'))
def ha_do_sistema(n, codigo, ano, sigla):
    assert _automaticos(codigo, ano, sigla) == n


@then(parsers.parse('há {n:d} lançamento automático do qualificador "{codigo}" em {ano:d}'))
def ha(n, codigo, ano):
    assert _automaticos(codigo, ano) == n


@then(parsers.parse('há uma execução de limpeza do qualificador "{codigo}" com {n:d} removido'))
def rastro(codigo, n):
    from fluxocaixa.models import ClassificacaoRodada, Qualificador

    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=2221).first()
    linhas = ClassificacaoRodada.query.filter_by(cod_tipo_execucao="LIMPEZA",
                                                seq_qualificador=q.seq_qualificador).all()
    assert [(e.qtd_lancamentos_removidos, e.cod_status) for e in linhas] == [(n, "SUCESSO")]
    assert linhas[0].txt_detalhe_erros == ("Lançamentos automáticos de qualificador sem item "
                                           "ativo no mapeamento ativo removidos.")


@then(parsers.parse('a linha de natureza "{natureza}" de {ano:d} está pendente'))
def pendente(natureza, ano):
    from fluxocaixa.models import EtlStaging

    linhas = [ln for ln in EtlStaging.query.filter_by(num_ano_exercicio=ano).all()
              if (ln.json_atributos or {}).get("natureza") == natureza]
    assert linhas and all(ln.ind_status_processamento == '0' for ln in linhas)


@then(parsers.parse('o lançamento manual do qualificador "{codigo}" continua ativo'))
def manual_intacto(contexto, codigo):
    from fluxocaixa.models import Movimento

    _db().session.expire_all()
    lancamento = _db().session.get(Movimento, contexto["manual"])
    assert lancamento is not None and lancamento.ind_status == 'A'


@then(parsers.parse('a tela mostra "{texto}" com o qualificador "{codigo}"'))
def tela_mostra(contexto, texto, codigo):
    assert texto in contexto["html"]
    assert f"{codigo} - " in contexto["html"]


# --- cenários da revisão ----------------------------------------------------------

@given(parsers.parse('os lançamentos automáticos do qualificador "{codigo}" em {ano:d} inativados'))
def inativa_automaticos(codigo, ano):
    from fluxocaixa.models import Movimento, Qualificador

    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ano).first()
    for lancamento in Movimento.query.filter_by(seq_qualificador=q.seq_qualificador).all():
        lancamento.ind_status = 'I'
    _db().session.commit()


@given("a limpeza devolvendo as linhas em fatias de 1")
def fatias(monkeypatch):
    from fluxocaixa.services import processamento_service

    monkeypatch.setattr(processamento_service, "_FATIA_IN", 1)


@given(parsers.parse("o mapeamento de {ano:d} inativado"))
def so_inativado(contexto, ano):
    from fluxocaixa.services.mapeamento_service import inativar_mapeamento

    inativar_mapeamento(contexto["mapeamentos"][(ano, "SIS18")], confirmado=True)


@given(parsers.parse('uma linha pendente de {ano:d} do "{sigla}" com a natureza "{natureza}"'))
def uma_linha(ano, sigla, natureza):
    _linhas(ano, sigla, [natureza])


@given("a limpeza dos exercícios sem mapeamento falhando")
def limpeza_falha(monkeypatch):
    from fluxocaixa.services import processamento_service

    original = processamento_service._limpar_orfaos

    def falha(ano, *a, **k):
        if ano == 2221:
            raise RuntimeError("falha simulada")
        return original(ano, *a, **k)

    monkeypatch.setattr(processamento_service, "_limpar_orfaos", falha)


@then(parsers.parse('a execução de limpeza do qualificador "{codigo}" está no mapeamento de {ano:d}'))
def rastro_no_mapeamento(contexto, codigo, ano):
    from fluxocaixa.models import ClassificacaoRodada, Qualificador

    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ano).first()
    linhas = ClassificacaoRodada.query.filter_by(cod_tipo_execucao="LIMPEZA",
                                                seq_qualificador=q.seq_qualificador).all()
    assert [e.seq_mapeamento for e in linhas] == [contexto["mapeamentos"][(ano, "SIS18")]]
