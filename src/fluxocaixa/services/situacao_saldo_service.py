"""Situação da carga de saldo por dia e por origem (extracao-configuravel R35).

Change `recuperar-dias-sem-saldo-e-defasagem-por-fonte` (porte da consulta de
situação da importação de saldo da referência — mensagens literais).
`carregado` = há saldo ATIVO com a data e o sistema de origem (o tipo não
entra: o ajuste pela tela mantém o sistema, e o dia segue carregado);
`diaUtil` pelo calendário bancário. Intervalo de até 31 dias.
"""
from datetime import date, timedelta

from .validacao import RegraNegocioError

MAX_DIAS_INTERVALO = 31


def dias_carregados(seq_sistema: int, inicio: date, fim: date) -> set[date]:
    """Dias com saldo ativo da origem no intervalo fechado (uma consulta)."""
    from ..models import PosicaoFundo
    from ..models.base import db

    linhas = (db.session.query(PosicaoFundo.dat_saldo).distinct()
              .filter(PosicaoFundo.seq_sistema_origem == seq_sistema,
                      PosicaoFundo.ind_status == 'A',
                      PosicaoFundo.dat_saldo >= inicio, PosicaoFundo.dat_saldo <= fim))
    return {d for (d,) in linhas}


def situacao(origem: str | None, inicio: date | None, fim: date | None) -> list[dict]:
    """`[{data, carregado, diaUtil}]`, um item por dia, em ordem crescente."""
    from ..models import SistemaExterno
    from .calendario_bancario_service import eh_dia_util, feriados_bancarios

    if inicio is None:
        raise RegraNegocioError("A data de início é obrigatória.")
    if fim is None:
        raise RegraNegocioError("A data de fim é obrigatória.")
    if inicio > fim:
        raise RegraNegocioError("A data de início não pode ser posterior à data de fim.")
    if (fim - inicio).days + 1 > MAX_DIAS_INTERVALO:
        raise RegraNegocioError(f"O intervalo não pode passar de {MAX_DIAS_INTERVALO} dias.")
    if not (origem or "").strip():
        raise RegraNegocioError("O sistema de origem é obrigatório.")
    sistema = SistemaExterno.query.filter_by(txt_sigla=(origem or "").strip()).first()
    if sistema is None:
        raise RegraNegocioError(f"Sistema de origem desconhecido: {origem}")
    carregados = dias_carregados(sistema.seq_sistema_origem, inicio, fim)
    feriados = feriados_bancarios(inicio, fim)
    saida = []
    for i in range((fim - inicio).days + 1):  # por índice: 31/12/9999 não estoura
        dia = inicio + timedelta(days=i)
        saida.append({"data": dia.isoformat(), "carregado": dia in carregados,
                      "diaUtil": eh_dia_util(dia, feriados)})
    return saida
