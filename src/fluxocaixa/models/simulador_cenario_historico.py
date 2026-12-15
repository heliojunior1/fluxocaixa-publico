"""Modelo para histórico de cenários do simulador."""

from sqlalchemy import Column, Date, ForeignKey, Integer, Text

from .base import Base
from ..utils import relogio


class SimuladorCenarioHistorico(Base):
    """Armazena snapshots históricos de cenários do simulador."""
    
    __tablename__ = 'fluxo_simulador_cenario_historico'
    
    seq_historico = Column(Integer, primary_key=True)
    seq_simulador_cenario = Column(
        Integer, 
        ForeignKey('fluxo_simulador_cenario.seq_simulador_cenario'),
        nullable=False
    )
    dat_snapshot = Column(Date, nullable=False, default=relogio.hoje)
    cod_pessoa_snapshot = Column(Integer, nullable=False)
    json_snapshot = Column(Text, nullable=False)  # JSON completo do cenário
