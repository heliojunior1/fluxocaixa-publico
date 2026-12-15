"""Steps BDD — agendamento e janela da extração no fuso da aplicação.

Spec extracao-configuravel R26 (change centralizar-relogio-e-fuso).

"Servidor em UTC" é simulado trocando o fuso local que o APScheduler consulta
(`tzlocal.get_localzone`, importado nos dois módulos que o usam). Sem isso, o
cenário passaria por acaso numa máquina que já estivesse no fuso de Brasília.
"""
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import (
    execucoes_da_fonte,
    fonte_por_nome,
    garantir_conector_fake,
    garantir_fonte_ativa,
    garantir_sistema_origem,
)

scenarios("../extracao-configuravel/agendamento_fuso.feature")

SISTEMA = "SIS_FUSO"


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _agendador_limpo(app):
    os.environ.pop("EXTRACAO_SCHEDULER", None)
    yield
    from fluxocaixa.extracao import scheduler

    scheduler.encerrar()
    os.environ.pop("EXTRACAO_SCHEDULER", None)


# ------------------------------------------------------------------ Dado


@given("que estou autenticado como administrador")
def autenticado_admin(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(777)


@given(parsers.parse('um sistema de origem "{sigla}" cadastrado'))
def sistema_cadastrado(app, sigla):
    garantir_sistema_origem(sigla)


@given('o conector de teste "FAKE" registrado', target_fixture="conector_fake")
def conector_fake_registrado(app):
    return garantir_conector_fake()


@given(parsers.parse('o fuso da aplicação "{nome}"'))
def fuso_da_aplicacao(monkeypatch, nome):
    monkeypatch.setenv("APP_TIMEZONE", nome)


@given(parsers.parse('o instante corrente "{texto}" em UTC'))
def instante_corrente(relogio_fixo, texto):
    instante = datetime.strptime(texto, "%d/%m/%Y %H:%M").replace(tzinfo=timezone.utc)
    relogio_fixo(instante)


@given(parsers.parse('uma fonte ativa "{nome}" agendada para "{cron}"'))
def fonte_agendada(app, nome, cron):
    from fluxocaixa.models.base import db

    fonte = garantir_fonte_ativa(nome, cron=cron, sigla_sistema=SISTEMA)
    fonte.txt_cron = cron
    db.session.commit()


@given(parsers.parse('uma fonte ativa "{nome}" com {dias:d} dias retroativos'))
def fonte_com_retroativos(app, nome, dias):
    from fluxocaixa.models.base import db

    fonte = garantir_fonte_ativa(nome, sigla_sistema=SISTEMA)
    fonte.num_dias_retroativos = dias
    db.session.commit()


# ---------------------------------------------------------------- Quando


@when("o agendador registra a fonte num servidor cujo fuso é UTC")
def agendador_em_utc(monkeypatch):
    import apscheduler.schedulers.base as base_agendador
    import apscheduler.triggers.cron as gatilho_cron

    from fluxocaixa.extracao import scheduler

    utc = ZoneInfo("UTC")
    monkeypatch.setattr(base_agendador, "get_localzone", lambda: utc)
    monkeypatch.setattr(gatilho_cron, "get_localzone", lambda: utc)
    scheduler.encerrar()
    scheduler.iniciar()


@when(parsers.parse('a fonte "{nome}" executa sem janela informada'))
def executa(contexto, nome):
    from fluxocaixa.services.extracao_service import executar_fonte

    contexto["nome"] = nome
    fonte = fonte_por_nome(nome)
    executar_fonte(fonte.seq_fonte_extracao)


# ------------------------------------------------------------------ Então


@then(parsers.parse('a próxima execução da fonte "{nome}" é às {hora:d}:{minuto:d} de "{fuso}"'))
def proxima_execucao(nome, hora, minuto, fuso):
    from fluxocaixa.extracao import scheduler

    job = scheduler.job_da_fonte(fonte_por_nome(nome).seq_fonte_extracao)
    assert job is not None, "a fonte não foi agendada"
    proxima = job.next_run_time.astimezone(ZoneInfo(fuso))
    assert (proxima.hour, proxima.minute) == (hora, minuto), job.next_run_time


@then(parsers.parse('a janela da execução vai de "{inicio}" a "{fim}"'))
def janela_da_execucao(contexto, inicio, fim):
    execucao = execucoes_da_fonte(contexto["nome"])[-1]
    assert execucao.dat_janela_inicio == datetime.strptime(inicio, "%d/%m/%Y").date()
    assert execucao.dat_janela_fim == datetime.strptime(fim, "%d/%m/%Y").date()


@then(parsers.parse('o início registrado da execução é "{texto}"'))
def inicio_da_execucao(contexto, texto):
    execucao = execucoes_da_fonte(contexto["nome"])[-1]
    inicio = execucao.dat_inicio_execucao.replace(second=0, microsecond=0)
    assert inicio == datetime.strptime(texto, "%d/%m/%Y %H:%M")
