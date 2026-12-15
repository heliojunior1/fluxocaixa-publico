"""Conferência de totais da extração (extracao-configuravel R30).

Depois de uma extração de lançamentos que gravou linhas, para cada (exercício,
mês) que recebeu linhas, compara o total da ORIGEM (consulta de totais da
fonte, opcional) com o total da STAGING da fonte. Diferença acima de um
centavo vira execução CONFERENCIA em AVISO ("Divergência de X entre a origem e
a staging."); senão SUCESSO ("Totais conferem."). Nunca interrompe a carga:
qualquer falha vai ao log.
"""
import calendar
import logging
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func

from ..models.base import db
from ..models.etl_staging import EtlStaging
from ..models.execucao_mapeamento import (
    STATUS_AVISO,
    STATUS_SUCESSO,
    TIPO_CONFERENCIA,
    ClassificacaoRodada,
)
from ..utils import relogio

logger = logging.getLogger(__name__)

TOLERANCIA = Decimal("0.01")
CONFEREM = "Totais conferem."


def _centavos(valor) -> Decimal:
    return Decimal(valor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def mensagem_divergencia(diferenca: Decimal) -> str:
    return f"Divergência de {_centavos(diferenca)} entre a origem e a staging."


def _total_staging(seq_fonte: int, ano: int, mes: int, ate: date) -> Decimal:
    """Total da staging da fonte no mês ATÉ o fim da janela — o mesmo corte da
    origem ("até o fim do período carregado")."""
    inicio = date(ano, mes, 1)
    fim = min(date(ano, mes, calendar.monthrange(ano, mes)[1]), ate)
    total = (db.session.query(func.coalesce(func.sum(EtlStaging.val_referencia), 0))
             .filter(EtlStaging.seq_fonte_extracao == seq_fonte,
                     EtlStaging.num_ano_exercicio == ano,
                     EtlStaging.dat_referencia.between(inicio, fim)).scalar())
    return Decimal(str(total or 0))


def conferir(fonte, conector, config: dict, janela, meses_por_ano: dict, disparo: str) -> list:
    """Uma execução CONFERENCIA por (exercício, mês) que recebeu linhas.
    `meses_por_ano`: `{ano: {mes, ...}}`. Sem consulta de totais, nada."""
    from ..models import Classificacao
    from ..extracao.conector import Janela

    from ..models.execucao_mapeamento import DISPARO_AUTOMATICO, DISPARO_MANUAL

    if not hasattr(conector, "totais_mensais"):
        return []
    # vocabulário da tabela de execuções: agendado é automático
    disparo = DISPARO_MANUAL if disparo == DISPARO_MANUAL else DISPARO_AUTOMATICO
    registradas = []
    for ano in sorted(meses_por_ano):
        fim = min(janela.data_fim, date(ano, 12, 31))
        try:
            origem = conector.totais_mensais(
                config, Janela(data_inicio=date(ano, 1, 1), data_fim=fim, num_ano_exercicio=ano))
            if origem is None:
                return []  # a fonte não tem consulta de totais: não confere
            dono = Classificacao.query.filter_by(seq_sistema_origem=fonte.seq_sistema_origem,
                                              num_ano_exercicio=ano, ind_status='A').first()
            for mes in sorted(meses_por_ano[ano]):
                total_origem = Decimal(str(origem.get(mes, 0)))
                total_staging = _total_staging(fonte.seq_fonte_extracao, ano, mes, fim)
                diferenca = total_origem - total_staging
                diverge = abs(diferenca) > TOLERANCIA  # valores crus, estrita (D4)
                execucao = ClassificacaoRodada(
                    seq_mapeamento=dono.seq_mapeamento if dono else None,
                    seq_fonte_extracao=fonte.seq_fonte_extracao,
                    cod_tipo_execucao=TIPO_CONFERENCIA, num_ano_exercicio=ano, num_mes=mes,
                    val_total_origem=_centavos(total_origem),
                    val_total_staging=_centavos(total_staging),
                    dat_inicio_execucao=relogio.agora(), num_duracao_segundos=0,
                    cod_disparo=disparo, cod_status=STATUS_AVISO if diverge else STATUS_SUCESSO,
                    txt_detalhe_erros=mensagem_divergencia(diferenca) if diverge else CONFEREM)
                db.session.add(execucao)
                registradas.append(execucao)
            db.session.commit()  # por exercício: a falha de um não apaga os outros
        except Exception:
            db.session.rollback()
            logger.exception("Falha na conferência de totais da fonte %s, exercício %s",
                             fonte.seq_fonte_extracao, ano)
    return registradas


def divergencias_recentes(limite: int = 50) -> list:
    """A conferência MAIS RECENTE de cada (fonte, exercício, mês), só se diverge
   ."""
    ultimas = (db.session.query(func.max(ClassificacaoRodada.seq_execucao_mapeamento))
               .filter(ClassificacaoRodada.cod_tipo_execucao == TIPO_CONFERENCIA)
               .group_by(ClassificacaoRodada.seq_fonte_extracao,
                         ClassificacaoRodada.num_ano_exercicio, ClassificacaoRodada.num_mes))
    return (ClassificacaoRodada.query
            .filter(ClassificacaoRodada.seq_execucao_mapeamento.in_(ultimas.subquery().select()),
                    ClassificacaoRodada.cod_status == STATUS_AVISO)
            .order_by(ClassificacaoRodada.num_ano_exercicio.desc(),
                      ClassificacaoRodada.num_mes.desc()).limit(limite).all())
