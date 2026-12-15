"""Simulação de disponibilidade do desembolso (spec desembolso R9–R12).

- `fluxo_parametro_desembolso`: parâmetros OPERACIONAIS do módulo — o colchão
  mínimo por grupo de fonte, com default global (grupo nulo), e o colchão
  mínimo de LIQUIDEZ do caixa total (`COLCHAO_LIQUIDEZ`, relatorios R28), com
  data de referência e histórico ativo (uma linha ativa por data).
  ⚠️ Não é `fluxo_variavel_macro`: aquele par pertence ao motor de fórmulas
  (macro, permissões de fórmula) — decisão da revisão v2 do módulo.
- `fluxo_simulacao_desembolso`: snapshot IMUTÁVEL da simulação no momento da
  confirmação do lote — com que números a decisão foi tomada (espírito dos
  snapshots do simulador de cenários). Os eventos de confirmação das
  liberações referenciam `SIM-{seq}`.
"""

from sqlalchemy import Column, Date, DateTime, Integer, JSON, Numeric, String

from .base import Base
from ..utils import relogio

#: Parâmetros conhecidos.
PARAM_COLCHAO_MINIMO = 'COLCHAO_MINIMO'
#: Colchão geral do caixa comparado à trajetória do DFC anual projetado.
PARAM_COLCHAO_LIQUIDEZ = 'COLCHAO_LIQUIDEZ'


class ParametroDesembolso(Base):
    __tablename__ = 'fluxo_parametro_desembolso'

    seq_parametro_desembolso = Column(Integer, primary_key=True)
    cod_parametro = Column(String(30), nullable=False)
    #: 'L'/'V' — nulo = default global (o override por grupo vence)
    cod_grupo = Column(String(1))
    val_parametro = Column(Numeric(18, 2), nullable=False)
    #: só do `COLCHAO_LIQUIDEZ`: data de referência do valor (vale o mais
    #: recente até a data da consulta)
    dat_referencia = Column(Date)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
    #: desembolso R103: data E hora da gravação (trilha da segregação)
    dat_registro = Column(DateTime)


class SimulacaoDesembolso(Base):
    """Snapshot imutável — nunca é editado nem apagado (rastro da decisão)."""

    __tablename__ = 'fluxo_simulacao_desembolso'

    seq_simulacao_desembolso = Column(Integer, primary_key=True)
    dat_simulacao = Column(Date, default=relogio.hoje, nullable=False)
    cod_grupo = Column(String(1), nullable=False)
    cod_veredicto = Column(String(10), nullable=False)
    json_snapshot = Column(JSON, nullable=False)
    cod_pessoa_inclusao = Column(Integer)

    @property
    def referencia(self) -> str:
        return f"SIM-{self.seq_simulacao_desembolso}"
