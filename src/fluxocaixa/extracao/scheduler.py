"""Agendador embutido das fontes de extração (spec R5, design D8).

`BackgroundScheduler` iniciado no lifespan do FastAPI, atrás da flag
`EXTRACAO_SCHEDULER` (default true). Os jobs são funções SÍNCRONAS (o
conector e o `importar_lote` são bloqueantes) — o BackgroundScheduler as
roda no seu próprio thread pool, sem depender de um event loop. Isso mantém
o agendador independente do asyncio (não interfere no event loop do
servidor nem no do TestClient nos testes) e faz o comportamento ser idêntico
em produção e em teste. Perfil single-instance: em produção rode 1 worker
(ver render.yaml); com N workers cada processo agendaria os mesmos jobs.

`coalesce=True` + `misfire_grace_time=3600`: disparos perdidos (app
hibernada) executam UMA vez ao acordar dentro da tolerância de 1h.
`max_instances=1`: nunca duas execuções simultâneas da mesma fonte.
"""
import logging
import threading

from ..bootstrap_db import env_flag

logger = logging.getLogger(__name__)

_scheduler = None


def habilitado() -> bool:
    return env_flag("EXTRACAO_SCHEDULER", True)


def _job_id(seq_fonte: int) -> str:
    return f"fonte-{seq_fonte}"


def _prefixo_repescagem(seq_fonte: int) -> str:
    # com o hífen: "fonte-1-r" não casa "fonte-12-r…"
    return f"fonte-{seq_fonte}-r"


# extracao R32: UMA execução por fonte de cada vez entre o job principal e os
# de repescagem (ids diferentes não se bloqueiam pelo `max_instances`; ao
# acordar da hibernação os dois disparam juntos). Perfil de um worker.
_travas_lock = threading.Lock()
_travas: dict[int, threading.Lock] = {}


def trava_da_fonte(seq_fonte: int) -> threading.Lock:
    with _travas_lock:
        return _travas.setdefault(seq_fonte, threading.Lock())


def _executar_repescagem(seq_fonte: int) -> None:
    """Job de repescagem: espera a execução em curso da fonte e só executa
    se o dia ficou sem carga (`repescar_fonte`)."""
    from ..models.base import SessionLocal
    from ..services.extracao_service import repescar_fonte

    try:
        with trava_da_fonte(seq_fonte):
            repescar_fonte(seq_fonte)
    except Exception:
        logger.exception("Repescagem da fonte %s falhou", seq_fonte)
    finally:
        SessionLocal.remove()


def _executar_job(seq_fonte: int) -> None:
    """Corpo do job agendado — roda em thread do executor (design D5).

    A thread usa a scoped_session própria; `remove()` em finally é a mesma
    disciplina do teardown de request."""
    from ..models.base import SessionLocal
    from ..services.extracao_service import DISPARO_AGENDADO, executar_fonte

    try:
        with trava_da_fonte(seq_fonte):
            executar_fonte(seq_fonte, disparo=DISPARO_AGENDADO)
    except Exception:
        # Pré-condição violada entre o disparo e a execução (ex.: fonte
        # inativada); a execução com ERRO já é registrada pelo serviço nos
        # demais casos.
        logger.exception("Execução agendada da fonte %s falhou", seq_fonte)
    finally:
        SessionLocal.remove()


JOB_ALERTAS = "alertas-conferencia"
CRON_ALERTAS_PADRAO = "0 13 * * *"   # 13h do ente, depois das cargas do dia (como a rotina da referência)


def cron_alertas() -> str:
    import os

    return (os.environ.get("ALERTAS_CONFERENCIA_CRON") or CRON_ALERTAS_PADRAO).strip()


def _executar_conferencia_alertas() -> None:
    """Job diário do motor de alertas (alertas R11, CH-41b): confere as regras
    na vez com a data de hoje do ente. Sem usuário técnico."""
    from ..models.base import SessionLocal
    from ..services.alertas.conferencia import conferir
    from ..services.alertas.notificacoes import enviar_pendentes

    try:
        try:
            conferir()
        except Exception:
            SessionLocal.rollback()   # o envio não grava por cima de sobra da conferência
            logger.exception("Conferência agendada dos alertas falhou")
        try:   # passo separado (alertas R22): a falha do envio não desfaz a conferência
            enviar_pendentes()
        except Exception:
            SessionLocal.rollback()
            logger.exception("Envio agendado das notificações de alerta falhou")
    finally:
        SessionLocal.remove()


def _agendar_alertas() -> None:
    from apscheduler.triggers.cron import CronTrigger

    from ..utils import relogio

    try:
        gatilho = CronTrigger.from_crontab(cron_alertas(), timezone=relogio.fuso())
    except ValueError:
        logger.error("ALERTAS_CONFERENCIA_CRON inválido (%r): usando %s", cron_alertas(), CRON_ALERTAS_PADRAO)
        gatilho = CronTrigger.from_crontab(CRON_ALERTAS_PADRAO, timezone=relogio.fuso())
    _scheduler.add_job(_executar_conferencia_alertas, gatilho, id=JOB_ALERTAS, name="Conferência dos alertas",
                       replace_existing=True)


def iniciar() -> None:
    """Inicia o agendador e agenda as fontes ativas com cron (R5)."""
    global _scheduler
    if not habilitado():
        logger.info("EXTRACAO_SCHEDULER desabilitado — agendador não iniciado")
        return
    if _scheduler is not None:
        return

    from apscheduler.schedulers.background import BackgroundScheduler

    from ..utils import relogio

    # O cron das fontes é horário do ENTE, não do servidor (extracao R26).
    _scheduler = BackgroundScheduler(
        timezone=relogio.fuso(),
        job_defaults={
            "coalesce": True,
            "max_instances": 1,
            "misfire_grace_time": 3600,
        },
    )
    _scheduler.start()

    from ..models import FonteExtracao
    from ..models.base import SessionLocal

    try:
        _agendar_alertas()   # antes das fontes: falha em uma fonte não o deixa de fora
        for fonte in FonteExtracao.query.filter_by(ind_status="A").all():
            reagendar(fonte)
        logger.info("Agendador de extração iniciado no fuso %s (%d job(s))",
                    relogio.nome_do_fuso(), len(_scheduler.get_jobs()))
        # Quem hospedava em UTC e compensou o fuso à mão no cron vê aqui o
        # novo horário de cada carga — é o ponto de conferência da atualização.
        for job in _scheduler.get_jobs():
            logger.info("  %s: próxima execução %s", job.name, job.next_run_time)
    finally:
        SessionLocal.remove()


def encerrar() -> None:
    global _scheduler
    if _scheduler is None:
        return
    try:
        _scheduler.shutdown(wait=False)
    except Exception:  # já parado — nada a fazer
        pass
    _scheduler = None


def reagendar(fonte) -> None:
    """Sincroniza o job da fonte com o cadastro (criar/alterar/inativar)."""
    if _scheduler is None:
        return

    from apscheduler.triggers.cron import CronTrigger

    from ..utils import relogio

    job_id = _job_id(fonte.seq_fonte_extracao)
    if _scheduler.get_job(job_id) is not None:
        _scheduler.remove_job(job_id)
    prefixo = _prefixo_repescagem(fonte.seq_fonte_extracao)
    for job in _scheduler.get_jobs():
        if job.id.startswith(prefixo):
            _scheduler.remove_job(job.id)
    if fonte.ind_status == "A" and fonte.txt_cron:
        _scheduler.add_job(
            _executar_job,
            # ⚠️ O fuso vai NO GATILHO: o CronTrigger do APScheduler 3.x sem
            # `timezone` usa o fuso LOCAL da máquina, e não o do agendador.
            CronTrigger.from_crontab(fonte.txt_cron, timezone=relogio.fuso()),
            args=[fonte.seq_fonte_extracao],
            id=job_id,
            name=f"Extração: {fonte.nom_fonte}",
        )
        from ..services.extracao_service import crontab_da_repescagem, horarios_de_repescagem

        try:
            horarios = horarios_de_repescagem(fonte)
            gatilhos = [(h, m, CronTrigger.from_crontab(crontab_da_repescagem(fonte, h, m),
                                                        timezone=relogio.fuso()))
                        for h, m in horarios]
        except (ValueError, IndexError):
            # valor gravado fora do serviço: a fonte fica sem repescagem, o
            # agendador (e o boot) seguem
            logger.exception("Repescagem inválida na fonte %s: ignorada", fonte.seq_fonte_extracao)
            gatilhos = []
        for n, (hora, minuto, gatilho) in enumerate(gatilhos, start=1):
            _scheduler.add_job(
                _executar_repescagem,
                gatilho,
                args=[fonte.seq_fonte_extracao],
                id=f"{prefixo}{n}",
                name=f"Repescagem {hora:02d}:{minuto:02d}: {fonte.nom_fonte}",
            )


def jobs_de_repescagem(seq_fonte: int) -> list:
    """Jobs de repescagem da fonte (consulta para testes)."""
    if _scheduler is None:
        return []
    prefixo = _prefixo_repescagem(seq_fonte)
    return sorted((j for j in _scheduler.get_jobs() if j.id.startswith(prefixo)),
                  key=lambda j: j.id)


def job_da_fonte(seq_fonte: int):
    """Job agendado da fonte, ou None (consulta para telas/testes)."""
    if _scheduler is None:
        return None
    return _scheduler.get_job(_job_id(seq_fonte))
