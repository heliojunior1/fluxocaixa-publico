"""Catálogo de métodos de previsão com situação (previsao R45, CH-38).

`exigir_metodo_ativo` é a regra única da ESCRITA (padrão da perna e
marcação): sigla fora do catálogo ou inativa é recusada. As telas e o
backtest usam `siglas_ativas` para FILTRAR, sem erro. Sem catálogo semeado
(banco antigo, teste sem semeadura) tudo vale — a regra não pode travar a
aplicação por falta de dado de domínio.
"""
from __future__ import annotations

from .validacao import RegraNegocioError

MSG_INATIVO = "O método de previsão {sigla} está inativo e não pode ser usado no cenário."
MSG_NAO_ENCONTRADO = "Modelo de previsão '{sigla}' não encontrado."


def _catalogo() -> dict[str, str]:
    """{sigla: situação} — lido do banco a cada chamada (tabela pequena)."""
    from ..models import MetodoPrevisao

    return {t.cod_sigla: t.ind_status for t in MetodoPrevisao.query.all()}


def exigir_metodo_ativo(sigla: str | None) -> None:
    if not sigla:
        return
    catalogo = _catalogo()
    if not catalogo:
        return
    situacao = catalogo.get(sigla)
    if situacao is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADO.format(sigla=sigla))
    if situacao != 'A':
        raise RegraNegocioError(MSG_INATIVO.format(sigla=sigla))


def siglas_ativas() -> set[str] | None:
    """Siglas ativas; None quando o catálogo não está semeado (vale tudo)."""
    catalogo = _catalogo()
    if not catalogo:
        return None
    return {sigla for sigla, situacao in catalogo.items() if situacao == 'A'}


def ativo(sigla: str, ativas: set[str] | None) -> bool:
    return ativas is None or sigla in ativas
