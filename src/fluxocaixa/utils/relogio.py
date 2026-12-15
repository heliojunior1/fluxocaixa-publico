"""Relógio único da aplicação (spec infraestrutura-banco R16–R18).

Change: centralizar-relogio-e-fuso.

"Que dia é hoje" e "que horas são" são perguntas de NEGÓCIO: a resposta é a do
ente que usa o sistema, não a do servidor. Perguntadas ao sistema operacional
(`date.today()`), dependiam do fuso da máquina — em hospedagem em UTC, entre
21h e 0h de Brasília o sistema já vivia no dia seguinte (DFC no dia errado,
relatório no ano seguinte, data de inclusão de amanhã).

Este módulo é o ÚNICO lugar que consulta o relógio do sistema operacional; a
guarda `src/tests/unit/test_guarda_relogio.py` derruba a suíte se outro módulo
o fizer.

⚠️ `agora()` devolve hora de parede SEM fuso (`tzinfo=None`). Todas as colunas
`DateTime` do schema são ingênuas e são comparadas com valores ingênuos;
devolver com fuso faria toda comparação com o que já está gravado levantar
`TypeError`. Gravar em UTC e converter na exibição seria o desenho de longo
prazo, mas exige migrar dados — fora desta change.

Durações medidas em segundos (expiração de sessão, validade de token de
prévia) usam `time.time()`/`time.monotonic()` e NÃO passam por aqui: não são
data de negócio e não dependem de fuso.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import date, datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..config_guarda import ConfiguracaoInseguraError

VARIAVEL_FUSO = "APP_TIMEZONE"
FUSO_PADRAO = "America/Sao_Paulo"

# Instante fixado por teste (`fixar`). Variável de módulo, e não ContextVar,
# DE PROPÓSITO: o agendador da extração roda em outra thread e os testes dele
# precisam ver o mesmo instante. Nenhum caminho de produção chama `fixar` —
# a guarda estrutural confere.
_instante_fixo: datetime | None = None


class FusoInvalidoError(ConfiguracaoInseguraError):
    """Fuso configurado que não existe na base de fusos."""


def nome_do_fuso(valor: str | None = None) -> str:
    """Nome do fuso configurado (vazio ou só espaços = não informado)."""
    if valor is None:
        valor = os.getenv("APP_TIMEZONE")
    valor = (valor or "").strip()
    return valor or FUSO_PADRAO


@lru_cache(maxsize=16)
def _zona(nome: str) -> ZoneInfo:
    try:
        return ZoneInfo(nome)
    except (ZoneInfoNotFoundError, ValueError):
        raise FusoInvalidoError(
            f"{VARIAVEL_FUSO}={nome!r} não é um fuso horário conhecido. Use um "
            f"nome da base de fusos, como {FUSO_PADRAO!r} ou 'America/Manaus'."
        ) from None


def fuso(valor: str | None = None) -> ZoneInfo:
    """Fuso da aplicação. Lido a cada chamada (os testes alternam a variável);
    o `ZoneInfo` é reaproveitado por nome."""
    return _zona(nome_do_fuso(valor))


def agora() -> datetime:
    """Instante corrente no fuso da aplicação, como hora de parede sem fuso."""
    base = _instante_fixo if _instante_fixo is not None else datetime.now(timezone.utc)
    return base.astimezone(fuso()).replace(tzinfo=None)


def hoje() -> date:
    """Data corrente no fuso da aplicação: vira à meia-noite do ENTE."""
    return agora().date()


def ultimo_mes_encerrado(referencia: date | None = None) -> tuple[int, int]:
    """(ano, mês) do último mês já encerrado na data de referência (padrão: hoje)."""
    referencia = referencia or hoje()
    if referencia.month == 1:
        return referencia.year - 1, 12
    return referencia.year, referencia.month - 1


def esta_fixado() -> bool:
    return _instante_fixo is not None


@contextmanager
def fixar(instante: datetime):
    """Fixa o relógio em `instante` enquanto durar o bloco. SÓ PARA TESTE.

    O instante tem de ter fuso (normalmente UTC): um instante ingênuo seria
    lido no fuso de quem escreveu o teste — a ambiguidade que este módulo
    existe para eliminar.
    """
    global _instante_fixo
    if instante.tzinfo is None or instante.utcoffset() is None:
        raise ValueError("fixar() exige instante com fuso (ex.: tzinfo=timezone.utc)")
    anterior = _instante_fixo
    _instante_fixo = instante
    try:
        yield
    finally:
        _instante_fixo = anterior


__all__ = [
    "FUSO_PADRAO",
    "VARIAVEL_FUSO",
    "FusoInvalidoError",
    "agora",
    "esta_fixado",
    "fixar",
    "fuso",
    "hoje",
    "nome_do_fuso",
    "ultimo_mes_encerrado",
]
