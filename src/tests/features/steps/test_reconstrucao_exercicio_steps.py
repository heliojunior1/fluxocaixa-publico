"""Steps BDD — reconstrução do exercício (automacao-lancamentos R52).

Change reconstruir-lancamentos-do-exercicio. Ilhas 2271/2272, sistemas
SIS23/SIS23B, ramo 1.83x. Massa fictícia.
"""
import html as html_mod
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake, garantir_sistema_origem
from ..conftest_permissoes import criar_usuario_com_perfil
from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

scenarios("../automacao-lancamentos/reconstrucao_exercicio.feature")

ANOS = (2271, 2272)
SISTEMAS = ("SIS23", "SIS23B")
LAYOUT = {"campos": [{"caminho": "d", "destino": "dat_saldo"},
                     {"caminho": "v", "destino": "val_saldo"}], "capturar_atributos": True}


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
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like("1.83%"),
                                      Qualificador.num_ano_exercicio.in_(ANOS)).all()
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(
            [q.seq_qualificador for q in quals])).delete(synchronize_session=False)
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
    from fluxocaixa.models import ReconstrucaoExercicio

    ReconstrucaoExercicio.query.filter(ReconstrucaoExercicio.num_ano_exercicio.in_(ANOS)).delete(
        synchronize_session=False)
    ExercicioHistorico.query.filter(ExercicioHistorico.num_ano_exercicio.in_(ANOS)).delete(
        synchronize_session=False)
    Exercicio.query.filter(Exercicio.num_ano_exercicio.in_(ANOS)).delete(synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def contexto():
    return {"mapeamentos": {}}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


def _processado(contexto, ano, sigla, codigo):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.mapeamento_service import criar_mapeamento
    from fluxocaixa.services.processamento_service import processar_mapeamento

    from ..conftest_extracao import fonte_por_nome
    from . import apoio_exercicio as apoio

    garantir_termos_padrao()
    garantir_conector_fake()
    garantir_sistema_origem(sigla)
    nome = f"Fonte {sigla} BDD23"
    fonte = fonte_por_nome(nome) or criar_fonte(
        nom_fonte=nome, cod_tipo_conector="FAKE", sigla_sistema=sigla,
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout=LAYOUT, cod_destino="LANCAMENTO")
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ano, 6, 1),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ano, 6, 1), dat_janela_fim=date(ano, 6, 1))
    _db().session.add(execucao)
    _db().session.flush()
    for natureza in ("11", "12"):
        _db().session.add(EtlStaging(
            seq_fonte_extracao=fonte.seq_fonte_extracao,
            seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=ano,
            dat_referencia=date(ano, 6, 1), val_referencia=Decimal("10.00"),
            json_atributos={"natureza": natureza}, ind_status_processamento='0'))
    _db().session.commit()
    q = apoio.rubrica(codigo, ano)
    m = criar_mapeamento(num_ano_exercicio=ano,
                         seq_sistema_origem=sistema_por_sigla(sigla).seq_sistema_origem,
                         dsc_mapeamento=f"BDD23 {sigla} {ano}",
                         itens=[{"seq_qualificador": q.seq_qualificador,
                                 "txt_regra": "Natureza começa com '1'"}])
    contexto["mapeamentos"][(ano, sigla)] = m.seq_mapeamento
    contexto.setdefault("qualificadores", {})[(ano, sigla)] = q.seq_qualificador
    assert processar_mapeamento(m.seq_mapeamento).qtd_lancamentos_gerados == 2
    return m


def _automaticos(ano, sigla="SIS23"):
    from fluxocaixa.models import EtlStaging, FonteExtracao, Movimento
    from fluxocaixa.services.dominio_lancamento import ORIGEM_AUTOMATICO, resolver_origem

    _db().session.expire_all()
    return (Movimento.query
            .join(EtlStaging, EtlStaging.seq_etl_staging == Movimento.seq_etl_staging)
            .join(FonteExtracao, FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
            .filter(Movimento.cod_origem_lancamento
                    == resolver_origem(ORIGEM_AUTOMATICO).cod_origem_lancamento,
                    EtlStaging.num_ano_exercicio == ano,
                    FonteExtracao.seq_sistema_origem == sistema_por_sigla(sigla).seq_sistema_origem)
            .all())


def _cliente(app, perfil=None, client=None):
    from fastapi.testclient import TestClient

    if perfil is None:
        client.headers.update({"Accept": "text/html"})
        client.follow_redirects = False
        return client
    login, senha, _ = criar_usuario_com_perfil(perfil)
    tc = TestClient(app, follow_redirects=False, headers={"Accept": "text/html"})
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    return tc


@given("que estou autenticado como administrador na tela de reconstrução")
def admin(app, client, contexto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    contexto["cliente"] = _cliente(app, client=client)


@given("que estou autenticado como usuário só de consulta na tela de reconstrução")
def consulta(app, contexto):
    contexto["cliente"] = _cliente(app, "CONSULTA")


@given(parsers.parse('um mapeamento de {ano:d} do "{sigla}" processado com 2 lançamentos automáticos'))
def processado(contexto, ano, sigla):
    _processado(contexto, ano, sigla, "1.83.1")


@given(parsers.parse('um mapeamento de {ano:d} do "{sigla}" processado com 2 lançamentos automáticos e depois inativado'))
def processado_inativado(contexto, ano, sigla):
    from fluxocaixa.services.mapeamento_service import inativar_mapeamento

    m = _processado(contexto, ano, sigla, "1.83.2")
    inativar_mapeamento(m.seq_mapeamento, confirmado=True)


@given(parsers.parse("um lançamento manual do qualificador do mapeamento em {ano:d}"))
def manual(contexto, ano):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import ORIGEM_MANUAL, resolver_origem

    lancamento = Movimento(
        dat_lancamento=date(ano, 6, 1), seq_qualificador=contexto["qualificadores"][(ano, "SIS23")],
        val_lancamento=Decimal("5.00"), cod_tipo_lancamento='C', ind_status='A',
        cod_origem_lancamento=resolver_origem(ORIGEM_MANUAL).cod_origem_lancamento,
        cod_pessoa_inclusao=1)
    _db().session.add(lancamento)
    _db().session.commit()
    contexto["manual"] = lancamento.seq_lancamento


@given(parsers.parse("um lançamento automático de {ano:d} adulterado para R$ 999,00"))
def adulterado(ano):
    lancamento = sorted(_automaticos(ano), key=lambda l: l.seq_lancamento)[0]
    lancamento.val_lancamento = Decimal("999.00")
    _db().session.commit()


@given(parsers.parse('uma linha de {ano:d} do "{sigla}" em erro'))
def linha_em_erro(ano, sigla):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao

    from ..conftest_extracao import fonte_por_nome

    fonte = fonte_por_nome(f"Fonte {sigla} BDD23")
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ano, 6, 2),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ano, 6, 2), dat_janela_fim=date(ano, 6, 2))
    _db().session.add(execucao)
    _db().session.flush()
    _db().session.add(EtlStaging(
        seq_fonte_extracao=fonte.seq_fonte_extracao,
        seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=ano,
        dat_referencia=date(ano, 6, 2), val_referencia=Decimal("10.00"),
        json_atributos={"natureza": "13"}, ind_status_processamento='2', dsc_erro="erro antigo"))
    _db().session.commit()


@given(parsers.parse("o exercício {ano:d} fechado"))
def fechado(ano):
    from fluxocaixa.services.exercicio_service import fechar_exercicio

    fechar_exercicio(ano, "Encerramento BDD23", confirmado=True, user_id=1)


def _reconstruir(contexto, ano, confirmado):
    from fluxocaixa.services.processamento_service import reconstruir_exercicio
    from fluxocaixa.services.validacao import RegraNegocioError

    contexto["recusa"] = None
    try:
        reconstruir_exercicio(ano, confirmado=confirmado)
    except RegraNegocioError as exc:
        contexto["recusa"] = exc.mensagem


@when(parsers.parse("reconstruo o exercício {ano:d} confirmando"))
def reconstroi(contexto, ano):
    _reconstruir(contexto, ano, True)


@when(parsers.parse("reconstruo o exercício {ano:d} sem confirmar"))
def reconstroi_sem(contexto, ano):
    _reconstruir(contexto, ano, False)


@then(parsers.parse("há {n:d} lançamentos automáticos em {ano:d}, todos de R$ 10,00"))
def automaticos(n, ano):
    valores = [l.val_lancamento for l in _automaticos(ano)]
    assert len(valores) == n and all(v == Decimal("10.00") for v in valores), valores


@then(parsers.parse("o lançamento manual de {ano:d} continua ativo"))
def manual_intacto(contexto, ano):
    from fluxocaixa.models import Movimento

    assert _db().session.get(Movimento, contexto["manual"]).ind_status == 'A'


@then(parsers.parse('a última execução de {ano:d} tem o tipo "{tipo}" e {n:d} removidos'))
def ultima(contexto, ano, tipo, n):
    from fluxocaixa.models import ClassificacaoRodada

    e = (ClassificacaoRodada.query.filter_by(seq_mapeamento=contexto["mapeamentos"][(ano, "SIS23")])
         .order_by(ClassificacaoRodada.seq_execucao_mapeamento.desc()).first())
    assert (e.cod_tipo_execucao, e.qtd_lancamentos_removidos) == (tipo, n), e.txt_detalhe_erros


@then(parsers.parse('recebo o pedido "{texto}"'))
def pedido(contexto, texto):
    assert contexto["recusa"] and contexto["recusa"].startswith(texto), contexto["recusa"]


@then(parsers.parse('a reconstrução é recusada com "{trecho}"'))
def recusada(contexto, trecho):
    assert contexto["recusa"] and trecho in contexto["recusa"], contexto["recusa"]


@then(parsers.parse('não há lançamento automático do "{sigla}" em {ano:d}'))
def nenhum(sigla, ano):
    assert _automaticos(ano, sigla) == []


@when(parsers.parse("abro a prévia da reconstrução de {ano:d}"))
def previa(contexto, ano):
    contexto["html"] = html_mod.unescape(
        contexto["cliente"].get(f"/mapeamentos/execucoes?reconstruir={ano}").text)


@then(parsers.parse('a prévia mostra "{texto}"'))
def previa_mostra(contexto, texto):
    assert texto in contexto["html"]


@then("a prévia não aparece")
def sem_previa(contexto):
    assert 'data-testid="faixa-reconstrucao"' not in contexto["html"]


@when(parsers.parse("confirmo a reconstrução de {ano:d} pela tela"))
def confirma_tela(contexto, ano):
    contexto["resp"] = contexto["cliente"].post("/mapeamentos/reconstruir",
                                                data={"ano": str(ano), "confirmado": "true"})


@then(parsers.parse('a tela informa "{texto}"'))
def informa(contexto, texto):
    resp = contexto["resp"]
    assert resp.status_code in (302, 303), resp.text[:300]
    assert texto in html_mod.unescape(contexto["cliente"].get(resp.headers["location"]).text)


@then("a reconstrução é recusada por permissão")
def sem_permissao(contexto):
    from fluxocaixa.models import ClassificacaoRodada

    assert contexto["resp"].status_code == 403, contexto["resp"].status_code
    assert ClassificacaoRodada.query.filter_by(num_ano_exercicio=2271,
                                              cod_tipo_execucao="RECONSTRUCAO").count() == 0



# --- cenários da revisão ----------------------------------------------------------

@then(parsers.parse("há um lançamento automático de {ano:d} de R$ 999,00"))
def ainda_adulterado(ano):
    assert Decimal("999.00") in [l.val_lancamento for l in _automaticos(ano)]


@then(parsers.parse('há {n:d} lançamentos automáticos do "{sigla}" em {ano:d}'))
def automaticos_sistema(n, sigla, ano):
    assert len(_automaticos(ano, sigla)) == n


@given(parsers.parse("um lançamento automático de {ano:d} inativado"))
def automatico_inativado(ano):
    lancamento = sorted(_automaticos(ano), key=lambda l: l.seq_lancamento)[0]
    lancamento.ind_status = 'I'
    _db().session.commit()


@then("o formulário de reconstrução não aparece")
def sem_formulario(contexto):
    assert 'data-testid="form-previa-reconstrucao"' not in contexto["html"]


@given("que estou autenticado como quem só processa mapeamentos")
def so_processa(app, contexto):
    from fastapi.testclient import TestClient
    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao

    perfil = Perfil.query.filter_by(cod_perfil="BDD_SO_PROCESSA").first()
    if perfil is None:
        perfil = Perfil(cod_perfil="BDD_SO_PROCESSA", dsc_perfil="BDD: só processa", ind_status='A')
        _db().session.add(perfil)
        _db().session.flush()
        for cod in ("execucao_mapeamento.consultar", "mapeamento.executar", "mapeamento.consultar"):
            permissao = Permissao.query.filter_by(cod_permissao=cod).first()
            _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil,
                                              seq_permissao=permissao.seq_permissao))
        _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil("BDD_SO_PROCESSA")
    tc = TestClient(app, follow_redirects=False, headers={"Accept": "text/html"})
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["cliente"] = tc


def _post(contexto, ano, **extra):
    contexto["resp"] = contexto["cliente"].post("/mapeamentos/reconstruir",
                                                data={"ano": str(ano), **extra})


@when(parsers.parse("envio a reconstrução de {ano:d} pela tela sem confirmar"))
def post_sem(contexto, ano):
    _post(contexto, ano)


@when(parsers.parse("envio a reconstrução de {ano:d} pela tela confirmando"))
def post_com(contexto, ano):
    _post(contexto, ano, confirmado="true")


@when(parsers.parse("envio a reconstrução de {ano:d} pela tela confirmando com {n:d} lançamento previsto"))
def post_previsto(contexto, ano, n):
    _post(contexto, ano, confirmado="true", lancamentos_previstos=str(n))


@then(parsers.parse('a tela volta para as execuções com "{texto}"'))
def volta(contexto, texto):
    resp = contexto["resp"]
    assert resp.status_code in (302, 303)
    assert resp.headers["location"].endswith("/mapeamentos/execucoes"), resp.headers["location"]
    assert texto in html_mod.unescape(contexto["cliente"].get(resp.headers["location"]).text)


@given("nenhuma Conta Única ativa")
def sem_conta_unica(contexto, request):
    from fluxocaixa.services.classificacao_conta_service import contas_ativas_do_tipo

    desativadas = []
    for conta in contas_ativas_do_tipo("CONTA_UNICA"):
        conta.ind_status, conta.dat_inativacao = 'I', date(2000, 1, 1)
        desativadas.append(conta.seq_conta)
    _db().session.commit()

    def restaura():
        from fluxocaixa.models import DomicilioBancario

        _db().session.rollback()
        for seq in desativadas:
            conta = _db().session.get(DomicilioBancario, seq)
            conta.ind_status, conta.dat_inativacao = 'A', None
        _db().session.commit()

    request.addfinalizer(restaura)



# --- avisar-exercicio-em-reconstrucao (automacao R55) ---------------------------------

AVISO = 'data-testid="aviso-reconstrucao"'


@when(parsers.parse("reconstruo o exercício {ano:d} confirmando e abro uma tela no meio"))
def reconstroi_olhando(contexto, ano, monkeypatch):
    from fluxocaixa.services import processamento_service as ps

    original = ps.processar_mapeamento

    def espiao(*args, **kwargs):
        contexto["html_meio"] = html_mod.unescape(
            contexto["cliente"].get("/mapeamentos/execucoes").text)
        return original(*args, **kwargs)

    monkeypatch.setattr(ps, "processar_mapeamento", espiao)
    _reconstruir(contexto, ano, True)
    assert contexto["recusa"] is None, contexto["recusa"]


@when(parsers.parse("reconstruo o exercício {ano:d} confirmando com uma falha inesperada"))
def reconstroi_falha(contexto, ano, monkeypatch):
    from fluxocaixa.services import processamento_service as ps

    def quebra(*args, **kwargs):
        raise RuntimeError("falha de teste")

    monkeypatch.setattr(ps, "processar_mapeamento", quebra)
    with pytest.raises(RuntimeError):
        ps.reconstruir_exercicio(ano, confirmado=True)


@then(parsers.parse('a tela aberta no meio avisa "{texto}"'))
def aviso_no_meio(contexto, texto):
    assert AVISO in contexto["html_meio"] and texto in contexto["html_meio"]


def _registros(ano):
    from fluxocaixa.models import ReconstrucaoExercicio

    _db().session.expire_all()
    return ReconstrucaoExercicio.query.filter_by(num_ano_exercicio=ano).order_by(
        ReconstrucaoExercicio.seq_reconstrucao_exercicio).all()


@then(parsers.parse('a reconstrução de {ano:d} está registrada como "{situacao}" com "{texto}"'))
def registrada(ano, situacao, texto):
    ultimo = _registros(ano)[-1]
    assert ultimo.cod_situacao == situacao and texto in (ultimo.dsc_resultado or ""), \
        (ultimo.cod_situacao, ultimo.dsc_resultado)
    assert ultimo.dat_fim is not None


@then(parsers.parse('a reconstrução antiga de {ano:d} está registrada como "{situacao}" com "{texto}"'))
def antiga(ano, situacao, texto):
    primeiro = _registros(ano)[0]
    assert primeiro.cod_situacao == situacao and texto in (primeiro.dsc_resultado or "")


def _tela_execucoes(contexto):
    return html_mod.unescape(contexto["cliente"].get("/mapeamentos/execucoes").text)


@then("a tela de execuções não avisa reconstrução")
def sem_aviso(contexto):
    assert AVISO not in _tela_execucoes(contexto)


@then(parsers.parse('a tela de execuções avisa "{texto}"'))
def com_aviso(contexto, texto):
    html = _tela_execucoes(contexto)
    assert AVISO in html and texto in html


def _em_andamento(ano, minutos, atividade=None):
    from datetime import timedelta

    from fluxocaixa.models import ReconstrucaoExercicio
    from fluxocaixa.utils import relogio

    agora = relogio.agora()
    _db().session.add(ReconstrucaoExercicio(
        num_ano_exercicio=ano, cod_situacao="E",
        dat_inicio=agora - timedelta(minutes=minutos),
        dat_atividade=agora - timedelta(minutes=minutos if atividade is None else atividade)))
    _db().session.commit()


@given(parsers.parse("uma reconstrução de {ano:d} em andamento há {minutos:d} minutos"))
def em_andamento(ano, minutos):
    _em_andamento(ano, minutos)


@then(parsers.parse("gravar outra reconstrução de {ano:d} em execução é recusado pelo banco"))
def recusado_banco(ano):
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        _em_andamento(ano, 1)
    _db().session.rollback()



@then(parsers.parse("a reconstrução de {ano:d} registra o autor"))
def autor(ano):
    assert _registros(ano)[-1].cod_pessoa_inclusao is not None


@then("a reconstrução é recusada com a data e a hora do início")
def recusa_com_data(contexto):
    import re

    assert re.fullmatch(r"A reconstrução de 2271 já está em andamento desde "
                        r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}\.", contexto["recusa"] or ""), contexto["recusa"]


@given(parsers.parse("uma reconstrução de {ano:d} iniciada há {minutos:d} minutos com atividade há {atividade:d} minutos"))
def viva(ano, minutos, atividade):
    _em_andamento(ano, minutos, atividade)


@when(parsers.parse("reconstruo o exercício {ano:d} confirmando e anoto a atividade no meio"))
def anota_atividade(contexto, ano, monkeypatch):
    from fluxocaixa.services import processamento_service as ps

    original = ps.limpar_escopos_sem_mapeamento

    def espiao(*args, **kwargs):
        registro = _registros(ano)[-1]
        contexto["atividade"] = (registro.dat_inicio, registro.dat_atividade)
        return original(*args, **kwargs)

    # a limpeza só roda com escopo sem mapeamento ativo: força uma passada
    monkeypatch.setattr(ps, "_escopos_da_reconstrucao", lambda a: ({1}, {999999}))
    monkeypatch.setattr(ps, "limpar_escopos_sem_mapeamento", espiao)
    import time

    original_proc = ps.processar_mapeamento

    def devagar(*args, **kwargs):
        time.sleep(0.01)
        return original_proc(*args, **kwargs)

    monkeypatch.setattr(ps, "processar_mapeamento", devagar)
    _reconstruir(contexto, ano, True)


@then("a atividade anotada no meio é posterior ao início")
def atividade_posterior(contexto):
    inicio, atividade = contexto["atividade"]
    assert atividade > inicio


@when(parsers.parse("outra reconstrução de {ano:d} entra entre a verificação e a gravação"))
def corrida(contexto, ano, monkeypatch):
    from fluxocaixa.services import processamento_service as ps

    _em_andamento(ano, 1)
    monkeypatch.setattr(ps, "_exigir_sem_reconstrucao_viva", lambda a: None)
    monkeypatch.setattr(ps, "_em_execucao", lambda a: None)
    _reconstruir(contexto, ano, True)


@when(parsers.parse("reconstruo o exercício {ano:d} confirmando e outra a marca abandonada no meio"))
def outra_marca(contexto, ano, monkeypatch):
    from fluxocaixa.services import processamento_service as ps

    original = ps.processar_mapeamento

    def espiao(*args, **kwargs):
        resultado = original(*args, **kwargs)
        registro = _registros(ano)[-1]
        from fluxocaixa.utils import relogio

        registro.cod_situacao, registro.dsc_resultado = "X", "Abandonada por outra"
        registro.dat_fim = relogio.agora()
        _db().session.commit()
        return resultado

    monkeypatch.setattr(ps, "processar_mapeamento", espiao)
    _reconstruir(contexto, ano, True)


@when(parsers.parse("reconstruo o exercício {ano:d} confirmando com uma falha que suja a sessão"))
def falha_suja(contexto, ano, monkeypatch):
    from fluxocaixa.models import ReconstrucaoExercicio
    from fluxocaixa.services import processamento_service as ps

    def suja(*args, **kwargs):
        _db().session.add(ReconstrucaoExercicio(num_ano_exercicio=ano))  # NOT NULL faltando
        _db().session.flush()

    monkeypatch.setattr(ps, "processar_mapeamento", suja)
    with pytest.raises(Exception):
        ps.reconstruir_exercicio(ano, confirmado=True)


@given("a consulta das reconstruções em andamento falhando")
def consulta_falha(monkeypatch):
    from fluxocaixa.services import processamento_service as ps

    def quebra():
        raise RuntimeError("tabela ausente")

    monkeypatch.setattr(ps, "reconstrucoes_em_andamento", quebra)


@then("a tela de execuções abre sem o aviso")
def abre_sem_aviso(contexto):
    resp = contexto["cliente"].get("/mapeamentos/execucoes")
    assert resp.status_code == 200 and AVISO not in resp.text
