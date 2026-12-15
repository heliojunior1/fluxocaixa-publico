"""Steps BDD — repescagem da fonte (extracao-configuravel R32).

Change repescar-fonte-sem-carga-no-dia. Fonte FAKE, sistema SIS26, relógio
fixo (quarta 16/07/2031, sábado 19/07/2031). `executar_fonte` é espionado
na decisão; a trava é exercida com uma thread real.
"""
import html as html_mod
import threading
from datetime import date, datetime, timedelta, timezone

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake, garantir_sistema_origem

scenarios("../extracao-configuravel/repescagem.feature")

NOME, SIGLA = "Fonte repescagem", "SIS26"


def _db():
    from fluxocaixa.models.base import db

    return db


def _fonte():
    from fluxocaixa.models import FonteExtracao

    _db().session.expire_all()
    return FonteExtracao.query.filter_by(nom_fonte=NOME).first()


def _limpar():
    from fluxocaixa.extracao import scheduler
    from fluxocaixa.models import ExecucaoExtracao

    scheduler.encerrar()
    _db().session.rollback()
    fonte = _fonte()
    if fonte is not None:
        ExecucaoExtracao.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
        _db().session.delete(fonte)
    from fluxocaixa.models.feriado import Feriado

    Feriado.query.filter(Feriado.dsc_feriado == "Feriado BDD26").delete()
    _db().session.commit()


@pytest.fixture()
def contexto():
    return {"execucoes": []}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


@pytest.fixture()
def espiao(contexto, monkeypatch):
    from fluxocaixa.services import extracao_service

    def executar(seq, janela=None, disparo=None):
        contexto["execucoes"].append(disparo)

    monkeypatch.setattr(extracao_service, "executar_fonte", executar)
    return contexto


@given("que estou autenticado como administrador para a repescagem")
def admin(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)


@given(parsers.parse('a fonte "{nome}" com cron "{cron}" e repescagem "{horarios}"'))
def fonte(nome, cron, horarios):
    from fluxocaixa.services.extracao_service import criar_fonte

    garantir_conector_fake()
    garantir_sistema_origem(SIGLA)
    criar_fonte(nom_fonte=nome, cod_tipo_conector="FAKE", sigla_sistema=SIGLA, txt_cron=cron,
                json_config=dict(CONFIG_FAKE_VALIDO), txt_horarios_repescagem=horarios)


@then(parsers.parse('a repescagem da fonte é "{texto}"'))
def repescagem_e(texto):
    assert _fonte().txt_horarios_repescagem == texto


@then("a repescagem da fonte é vazia")
def repescagem_vazia():
    assert _fonte().txt_horarios_repescagem is None


def _alterar(contexto, **campos):
    from fluxocaixa.services.extracao_service import alterar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError

    contexto["recusa"] = None
    try:
        alterar_fonte(_fonte().seq_fonte_extracao, **campos)
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["recusa"] = exc.mensagem


@when(parsers.re(r'altero a repescagem da fonte para "(?P<texto>[^"]*)"'))
def altera_repescagem(contexto, texto):
    _alterar(contexto, txt_horarios_repescagem=texto)


@when(parsers.parse('altero o cron da fonte para "{cron}"'))
def altera_cron(contexto, cron):
    _alterar(contexto, txt_cron=cron)


@then(parsers.parse('a alteração é recusada com "{texto}"'))
def recusada(contexto, texto):
    assert contexto["recusa"] and contexto["recusa"].startswith(texto), contexto["recusa"]


@given("o agendador de extração iniciado")
def agendador(app, monkeypatch):
    from fluxocaixa.extracao import scheduler

    monkeypatch.delenv("EXTRACAO_SCHEDULER", raising=False)
    scheduler.iniciar()


def _jobs():
    from fluxocaixa.extracao import scheduler

    return scheduler.jobs_de_repescagem(_fonte().seq_fonte_extracao)


@then(parsers.parse("a fonte tem {n:d} jobs de repescagem, às 08:00 e às 10:00 no fuso da aplicação"))
def jobs_horarios(n):
    from fluxocaixa.utils import relogio

    jobs = _jobs()
    assert len(jobs) == n
    campos = [{f.name: str(f) for f in j.trigger.fields} for j in jobs]
    assert [(c["hour"], c["minute"]) for c in campos] == [("8", "0"), ("10", "0")]
    assert all(str(j.trigger.timezone) == relogio.nome_do_fuso() for j in jobs)


@then(parsers.re(r"a fonte tem (?P<n>\d+) jobs? de repescagem$"))
def jobs_qtd(n):
    assert len(_jobs()) == int(n)


@when("inativo a fonte da repescagem")
def inativa():
    from fluxocaixa.services.extracao_service import inativar_fonte

    inativar_fonte(_fonte().seq_fonte_extracao)


@given(parsers.parse("hoje é {dia:d}/{mes:d}/{ano:d}"))
def hoje_e(relogio_fixo, dia, mes, ano):
    # 15h UTC = 12h em São Paulo: o mesmo dia nos dois fusos
    relogio_fixo(datetime(ano, mes, dia, 15, 0, tzinfo=timezone.utc))


def _gravar_execucao(quando, status, janela_fim):
    from fluxocaixa.models import ExecucaoExtracao

    _db().session.add(ExecucaoExtracao(
        seq_fonte_extracao=_fonte().seq_fonte_extracao, dat_inicio_execucao=quando,
        cod_disparo="AGENDADO", cod_status=status, dat_janela_inicio=janela_fim,
        dat_janela_fim=janela_fim))
    _db().session.commit()


@given(parsers.re(r'uma execução de (?P<dia>hoje|ontem) "(?P<status>\w+)" com janela até (?P<fim>hoje|ontem)'))
def execucao(dia, status, fim):
    from fluxocaixa.utils import relogio

    hoje = relogio.hoje()
    quando = datetime.combine(hoje if dia == "hoje" else hoje - timedelta(days=1),
                              datetime.min.time()) + timedelta(hours=6)
    _gravar_execucao(quando, status, hoje if fim == "hoje" else hoje - timedelta(days=1))


@when("chega o horário de repescagem")
def repesca(espiao):
    from fluxocaixa.services.extracao_service import repescar_fonte

    espiao["execucoes"].clear()
    repescar_fonte(_fonte().seq_fonte_extracao)


@then(parsers.parse('a fonte é executada com o disparo "{disparo}"'))
def executada(contexto, disparo):
    assert contexto["execucoes"] == [disparo]


@then("a fonte não é executada")
def nao_executada(contexto):
    assert contexto["execucoes"] == []


@when("a execução principal está em curso e a repescagem dispara")
def em_curso(contexto, espiao):
    from fluxocaixa.extracao import scheduler

    seq = _fonte().seq_fonte_extracao
    trava = scheduler.trava_da_fonte(seq)
    trava.acquire()
    contexto["trava"] = trava
    contexto["thread"] = threading.Thread(target=scheduler._executar_repescagem, args=(seq,))
    contexto["thread"].start()
    contexto["thread"].join(timeout=0.5)
    assert contexto["thread"].is_alive(), "a repescagem não esperou a trava da fonte"


@when(parsers.parse('a execução principal termina "{status}"'))
def termina(contexto, status):
    from fluxocaixa.utils import relogio

    _gravar_execucao(relogio.agora(), status, relogio.hoje())
    contexto["trava"].release()
    contexto["thread"].join(timeout=10)
    assert not contexto["thread"].is_alive()


@when(parsers.parse('gravo pela tela a repescagem "{horarios}" da fonte'))
def pela_tela(contexto, client, horarios):
    fonte = _fonte()
    resp = client.post(f"/extracao/fontes/{fonte.seq_fonte_extracao}/editar", data={
        "cod_tipo_conector": "FAKE", "nom_fonte": NOME, "txt_cron": "0 6 * * *",
        "txt_horarios_repescagem": horarios, "num_dias_retroativos": "0",
        "caminho": "/dados/entrada"})
    assert resp.status_code == 200 and "flash-erro" not in resp.text, resp.text[:300]
    contexto["html"] = html_mod.unescape(client.get("/extracao/fontes").text)


@then(parsers.parse('a lista de fontes mostra "{texto}"'))
def lista_mostra(contexto, texto):
    assert texto in contexto["html"]
    assert _fonte().txt_horarios_repescagem == texto.split()[-1]



# --- cenários da revisão ------------------------------------------------------------

@then(parsers.parse('o cron da fonte continua "{cron}"'))
def cron_continua(cron):
    assert _fonte().txt_cron == cron


@given(parsers.parse('o cron da fonte "{cron}" com repescagem "{horarios}"'))
def cron_com_repescagem(cron, horarios):
    from fluxocaixa.services.extracao_service import alterar_fonte

    alterar_fonte(_fonte().seq_fonte_extracao, txt_cron=cron, txt_horarios_repescagem=horarios)


@then(parsers.parse('o job de repescagem roda às 08:00 só nos dias do cron "{cron}"'))
def respeita_dias(cron):
    from apscheduler.triggers.cron import CronTrigger

    from fluxocaixa.utils import relogio

    (job,) = _jobs()
    campos = {f.name: str(f) for f in job.trigger.fields}
    esperado = {f.name: str(f) for f in CronTrigger.from_crontab(
        "0 8 " + " ".join(cron.split()[2:]), timezone=relogio.fuso()).fields}
    assert campos == esperado and campos["day_of_week"] != "*"


@given(parsers.parse("{dia:d}/{mes:d}/{ano:d} é feriado bancário"))
def feriado(dia, mes, ano):
    from fluxocaixa.models.feriado import Feriado

    _db().session.add(Feriado(dat_feriado=date(ano, mes, dia), dsc_feriado="Feriado BDD26",
                              cod_abrangencia="N", ind_bancario="S", ind_status="A"))
    _db().session.commit()


@when("a repescagem está em curso e o job principal dispara")
def principal_espera(contexto, monkeypatch):
    from fluxocaixa.extracao import scheduler
    from fluxocaixa.services import extracao_service

    seq = _fonte().seq_fonte_extracao
    monkeypatch.setattr(extracao_service, "executar_fonte",
                        lambda s, janela=None, disparo=None: contexto["execucoes"].append(disparo))
    trava = scheduler.trava_da_fonte(seq)
    trava.acquire()
    thread = threading.Thread(target=scheduler._executar_job, args=(seq,))
    thread.start()
    thread.join(timeout=0.5)
    contexto["esperou"] = thread.is_alive() and contexto["execucoes"] == []
    trava.release()
    thread.join(timeout=10)


@then("o job principal só executa depois de a trava ser solta")
def principal_depois(contexto):
    assert contexto["esperou"] and contexto["execucoes"] == ["AGENDADO"]


@given(parsers.parse('a repescagem da fonte gravada direto no banco como "{valor}"'))
def gravada_direto(valor):
    fonte = _fonte()
    fonte.txt_horarios_repescagem = valor
    _db().session.commit()
