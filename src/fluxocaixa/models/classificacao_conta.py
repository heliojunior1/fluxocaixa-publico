"""Tipo e grupo de conta bancária (spec cadastros-nucleo R35).

Change: classificar-contas-por-tipo-e-grupo. O tipo é uma classificação
única e opcional da conta (`fluxo_domicilio_bancario.seq_tipo_conta`); o grupo é um
recorte N:N (uma conta em vários grupos). No máximo um grupo ativo é o padrão
do DFC (`ind_padrao_dfc='S'`).
"""
from sqlalchemy import Column, Date, ForeignKey, Index, Integer, String, UniqueConstraint, text

from ..utils import relogio
from .base import Base


class TipoDomicilioBancario(Base):
    __tablename__ = 'fluxo_tipo_domicilio_bancario'
    __table_args__ = (UniqueConstraint('txt_sigla'),)

    seq_tipo_conta = Column(Integer, primary_key=True)
    txt_sigla = Column(String(30), nullable=False)
    dsc_tipo_conta = Column(String(100), nullable=False)
    ind_status = Column(String(1), nullable=False, default='A')
    dat_inclusao = Column(Date, nullable=False, default=relogio.hoje)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


class AgrupamentoConta(Base):
    __tablename__ = 'fluxo_agrupamento_conta'
    __table_args__ = (
        UniqueConstraint('txt_sigla'),
        # No máximo UM padrão do DFC, garantido no banco: duas marcações
        # simultâneas não deixam dois padrões (a segunda vira conflito)
        Index('ux_fluxo_agrupamento_conta_padrao_dfc', 'ind_padrao_dfc', unique=True,
              sqlite_where=text("ind_padrao_dfc = 'S'"),
              postgresql_where=text("ind_padrao_dfc = 'S'")),
    )

    seq_grupo_conta = Column(Integer, primary_key=True)
    txt_sigla = Column(String(30), nullable=False)
    dsc_grupo_conta = Column(String(100), nullable=False)
    ind_padrao_dfc = Column(String(1), nullable=False, default='N')
    ind_status = Column(String(1), nullable=False, default='A')
    dat_inclusao = Column(Date, nullable=False, default=relogio.hoje)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


class AgrupamentoContaItem(Base):
    """Associação grupo ↔ conta. Sem situação: desassociar apaga a linha."""
    __tablename__ = 'fluxo_agrupamento_conta_item'
    __table_args__ = (UniqueConstraint('seq_grupo_conta', 'seq_conta'),)

    seq_grupo_conta_conta = Column(Integer, primary_key=True)
    seq_grupo_conta = Column(Integer, ForeignKey('fluxo_agrupamento_conta.seq_grupo_conta'),
                             nullable=False)
    seq_conta = Column(Integer, ForeignKey('fluxo_domicilio_bancario.seq_conta'), nullable=False)
    dat_inclusao = Column(Date, nullable=False, default=relogio.hoje)
    cod_pessoa_inclusao = Column(Integer)
