"""Feriado do calendário bancário (spec cadastros-nucleo R33).

Change: criar-calendario-bancario. Dia NÃO útil = sábado, domingo ou data com
feriado ATIVO marcado como bancário (`ind_bancario='S'`), de qualquer
abrangência: os nacionais nascem bancários pela carga do boot; o ente marca
como bancário o feriado local em que as agências da sua praça fecham.
"""
from sqlalchemy import Column, Date, Index, Integer, String

from ..utils import relogio
from .base import Base

ABRANGENCIA_NACIONAL = 'N'
ABRANGENCIA_ESTADUAL = 'E'
ABRANGENCIA_MUNICIPAL = 'M'
ABRANGENCIAS = {
    ABRANGENCIA_NACIONAL: 'Nacional',
    ABRANGENCIA_ESTADUAL: 'Estadual',
    ABRANGENCIA_MUNICIPAL: 'Municipal',
}


class Feriado(Base):
    __tablename__ = 'fluxo_feriado'
    __table_args__ = (
        Index('ix_fluxo_feriado_dat_feriado', 'dat_feriado'),
    )

    seq_feriado = Column(Integer, primary_key=True)
    dat_feriado = Column(Date, nullable=False)
    dsc_feriado = Column(String(100), nullable=False)
    cod_abrangencia = Column(String(1), nullable=False)
    ind_bancario = Column(String(1), nullable=False, default='S')
    ind_status = Column(String(1), nullable=False, default='A')
    dat_inclusao = Column(Date, nullable=False, default=relogio.hoje)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
