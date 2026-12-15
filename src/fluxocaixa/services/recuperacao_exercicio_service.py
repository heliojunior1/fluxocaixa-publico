"""Recuperação do exercício reaberto (spec cadastros-nucleo R37).

Change: reabrir-exercicio-com-previa-e-recuperacao. Enquanto o ano esteve
fechado, a extração descartou as linhas dele (extracao R24). A reabertura cria
uma recuperação PENDENTE desde a data do fechamento; executá-la reexecuta as
fontes de LANÇAMENTO ativas, em janelas de no máximo 90 dias, da data do
fechamento até hoje. A reextração substitui a janela (extracao R25) e o
processamento automático vem depois de cada execução, como em qualquer carga.

Estados: P pendente → E em execução → C concluída | X erro. Erro pode ser
executado de novo; em execução e concluída recusam.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from ..models.base import db
from ..models.exercicio import (
    RECUPERACAO_CONCLUIDA,
    RECUPERACAO_EM_EXECUCAO,
    RECUPERACAO_ERRO,
    RECUPERACAO_PENDENTE,
    RecuperacaoExercicio,
)
from ..utils import relogio
from .validacao import RegraNegocioError

logger = logging.getLogger(__name__)

_LIMITE_RESULTADO = 2000
# EM EXECUÇÃO há mais que isto = abandonada (processo morto no meio: timeout
# do worker, deploy, falta de memória) — pode ser executada de novo
MINUTOS_PARA_ABANDONO = 60
# Ano fechado antes de a data do fechamento ser registrada (migração 0045)
AVISO_SEM_DATA = ("exercício fechado antes do registro da data do fechamento — "
                  "a recuperação começa na reabertura e não cobre o período fechado")


def resumo(linhas: list[str], limite: int = _LIMITE_RESULTADO) -> str:
    """Falhas PRIMEIRO, depois o resto; o que não couber é indicado — o
    motivo do erro nunca é o que se perde no corte."""
    falhas = [l for l in linhas if "ERRO" in l or l.startswith(("interrompida", "exercício"))]
    ordenadas = falhas + [l for l in linhas if l not in falhas]
    texto, usadas = "", 0
    for linha in ordenadas:
        candidato = f"{texto}; {linha}" if texto else linha
        if len(candidato) > limite - 40:
            break
        texto, usadas = candidato, usadas + 1
    if usadas < len(ordenadas):
        texto += f"; … {len(ordenadas) - usadas} linha(s) omitida(s)"
    return texto[:limite]


def abandonada(recuperacao, agora=None) -> bool:
    if recuperacao.cod_situacao != RECUPERACAO_EM_EXECUCAO or recuperacao.dat_inicio_execucao is None:
        return False
    return (agora or relogio.agora()) - recuperacao.dat_inicio_execucao > timedelta(
        minutes=MINUTOS_PARA_ABANDONO)


def janelas(inicio: date, fim: date, dias: int | None = None) -> list[tuple[date, date]]:
    """Fatia [inicio, fim] em janelas de até `dias` dias (inclusive nas duas
    pontas). Fim antes do início → nenhuma janela."""
    from .extracao_service import JANELA_MAXIMA_DIAS

    passo = dias or JANELA_MAXIMA_DIAS
    fatias, atual = [], inicio
    while atual <= fim:
        ultimo = min(atual + timedelta(days=passo - 1), fim)
        fatias.append((atual, ultimo))
        atual = ultimo + timedelta(days=1)
    return fatias


def listar(somente_abertas: bool = False) -> list[RecuperacaoExercicio]:
    q = RecuperacaoExercicio.query
    if somente_abertas:
        q = q.filter(RecuperacaoExercicio.cod_situacao.in_(
            (RECUPERACAO_PENDENTE, RECUPERACAO_ERRO, RECUPERACAO_EM_EXECUCAO)))
    return q.order_by(RecuperacaoExercicio.seq_recuperacao_exercicio.desc()).all()


def pendentes() -> list[RecuperacaoExercicio]:
    return [r for r in listar(somente_abertas=True) if r.cod_situacao == RECUPERACAO_PENDENTE]


def _fontes_de_lancamento():
    from ..models import FonteExtracao
    from .extracao_service import DESTINO_LANCAMENTO

    return (FonteExtracao.query
            .filter_by(cod_destino=DESTINO_LANCAMENTO, ind_status='A')
            .order_by(FonteExtracao.seq_fonte_extracao).all())


def executar_recuperacao(seq: int, user_id: int | None = None) -> RecuperacaoExercicio:
    """Executa a recuperação. A passagem para EM EXECUÇÃO é comitada ANTES
    de começar: uma segunda execução concorrente a vê e é recusada."""
    from .extracao_service import DISPARO_MANUAL, executar_fonte
    from ..extracao.conector import Janela

    recuperacao = (RecuperacaoExercicio.query.filter_by(seq_recuperacao_exercicio=seq)
                   .with_for_update().first())
    if recuperacao is None:
        raise RegraNegocioError("Recuperação não encontrada")
    if recuperacao.cod_situacao == RECUPERACAO_EM_EXECUCAO and not abandonada(recuperacao):
        db.session.rollback()
        raise RegraNegocioError(
            "A recuperação já está em execução. Se o processo foi interrompido, ela pode "
            f"ser executada de novo {MINUTOS_PARA_ABANDONO} minutos depois do início")
    if recuperacao.cod_situacao == RECUPERACAO_CONCLUIDA:
        db.session.rollback()
        raise RegraNegocioError("A recuperação já foi concluída")
    from ..auth.contexto import cod_pessoa_atual

    recuperacao.cod_situacao = RECUPERACAO_EM_EXECUCAO
    recuperacao.dat_inicio_execucao = relogio.agora()
    recuperacao.dat_fim_execucao = None
    recuperacao.cod_pessoa_execucao = user_id if user_id is not None else cod_pessoa_atual()
    db.session.commit()

    hoje = relogio.hoje()
    linhas, falhou = [], False
    if (recuperacao.dsc_resultado or "").startswith(AVISO_SEM_DATA):
        linhas.append(AVISO_SEM_DATA)
    try:
        fontes = _fontes_de_lancamento()
        fatias = janelas(recuperacao.dat_inicio, hoje)
        if not fontes:
            linhas.append("nenhuma fonte de lançamento ativa — nada a reexecutar")
        elif not fatias:
            linhas.append("início depois de hoje — nenhuma janela a reexecutar")
        for fonte in fontes:
            for inicio, fim in fatias:
                execucao = executar_fonte(fonte.seq_fonte_extracao,
                                          Janela(data_inicio=inicio, data_fim=fim),
                                          disparo=DISPARO_MANUAL)
                linhas.append(f"{fonte.nom_fonte} {inicio:%d/%m/%Y}–{fim:%d/%m/%Y}: "
                              f"{execucao.cod_status}")
                if execucao.cod_status == 'ERRO':
                    falhou = True
    except Exception as exc:  # noqa: BLE001 - toda falha vira situação ERRO
        db.session.rollback()
        logger.exception("Falha na recuperação %s", seq)
        mensagem = str(exc) if isinstance(exc, RegraNegocioError) else "falha interna (ver log)"
        linhas.append(f"interrompida: {mensagem}")
        falhou = True

    recuperacao = db.session.get(RecuperacaoExercicio, seq, populate_existing=True)
    recuperacao.cod_situacao = RECUPERACAO_ERRO if falhou else RECUPERACAO_CONCLUIDA
    recuperacao.dat_fim_execucao = relogio.agora()
    recuperacao.dsc_resultado = resumo(linhas)
    db.session.commit()
    return recuperacao
