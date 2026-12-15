"""Indicador "Dias desde a última carga" e regra padrão (alertas R27, CH-43).

O alvo é a fonte de extração (`seq_fonte_extracao`). Diferente da referência
(dias corridos desde a última gravação de cinco cargas fixas), mede os dias
ÚTEIS de atraso do dado em relação ao esperado — o mesmo frescor da saúde
das cargas (extracao R38), para alerta, KPI e endpoint darem um número só.
"""
from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal

from .indicadores import Apuracao, SemDado

log = logging.getLogger(__name__)

SEM_DADO_CARGA = "a carga ainda não gravou nenhum dado"
FONTE_INATIVA = "a fonte de extração está inativa"
PREFIXO_REGRA = "Dias desde a última carga — "


def defasagem(alvo, data: date):
    from ...models.base import db
    from ...models.extracao import FonteExtracao
    from ..saude_cargas_service import data_esperada, dias_uteis_de_atraso, ultima_data

    fonte = db.session.get(FonteExtracao, alvo.seq_fonte_extracao) if alvo.seq_fonte_extracao else None
    if fonte is None or fonte.ind_status != 'A':
        return SemDado(FONTE_INATIVA)
    ultima = ultima_data(fonte, data)
    if ultima is None:
        return SemDado(SEM_DADO_CARGA)
    esperada = data_esperada(fonte, data)
    return Apuracao(Decimal(dias_uteis_de_atraso(ultima, esperada)), ultima, [
        ("Última data do dado", ultima.strftime('%d/%m/%Y')),
        ("Data esperada", esperada.strftime('%d/%m/%Y')),
        ("Defasagem da fonte (dias úteis)", str(fonte.num_defasagem_dias or 0))])


def garantir_regras_padrao() -> int:
    """Uma regra "Dias desde a última carga — {fonte}" por fonte ativa que
    NUNCA teve regra DEFASAGEM (ativa ou inativa): regra inativada não volta."""
    from ...models.base import db
    from ...models.extracao import FonteExtracao
    from ...models.motor_alerta import AlertaMetrica, AlertaCriterio
    from ..validacao import RegraNegocioError
    from . import regras

    indicador = AlertaMetrica.query.filter_by(cod_indicador='DEFASAGEM', ind_status='A').first()
    if indicador is None:
        return 0
    com_regra = {r.seq_fonte_extracao for r in AlertaCriterio.query.filter_by(
        seq_indicador_alerta=indicador.seq_indicador_alerta)}
    criadas = 0
    for fonte in FonteExtracao.query.filter_by(ind_status='A').order_by(FonteExtracao.seq_fonte_extracao):
        if fonte.seq_fonte_extracao in com_regra:
            continue
        nome = PREFIXO_REGRA + fonte.nom_fonte
        if len(nome) > 100 or AlertaCriterio.query.filter(AlertaCriterio.nom_regra == nome[:100],
                                                       AlertaCriterio.ind_status == 'A').first():
            sufixo = f" #{fonte.seq_fonte_extracao}"   # truncado ou ocupado: o seq desempata
            nome = nome[:100 - len(sufixo)] + sufixo
        try:
            regras.criar({'nom_regra': nome,
                          'seq_indicador_alerta': indicador.seq_indicador_alerta,
                          'seq_fonte_extracao': fonte.seq_fonte_extracao, 'cod_operador': 'MAIOR',
                          'cod_forma_comparacao': 'V', 'val_referencia': '1', 'cod_periodicidade': 'D',
                          'num_severidade': '2'})
            criadas += 1
        except RegraNegocioError as erro:   # nome ainda ocupado: não insiste
            db.session.rollback()
            log.info("regra padrão de defasagem da fonte %s não criada: %s", fonte.seq_fonte_extracao, erro)
        except Exception:   # noqa: BLE001 — a subida da aplicação não cai por causa da regra padrão
            db.session.rollback()
            log.exception("regra padrão de defasagem da fonte %s: erro inesperado", fonte.seq_fonte_extracao)
    return criadas


CALCULOS = {'DEFASAGEM': defasagem}
