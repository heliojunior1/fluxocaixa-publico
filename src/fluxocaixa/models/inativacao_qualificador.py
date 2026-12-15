"""Registro da inativação de qualificador (spec cadastros-nucleo R4).

Change: inativar-qualificador-com-impacto-e-cascata. Guarda o impacto
(quantidade e valor por origem, itens) e os identificadores do que a cascata
desligou. A reativação (R39) religa os ITENS elegíveis; lançamentos manuais e
importados ficam inativos e os automáticos voltam pelo processamento.
"""
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer

from ..utils import relogio
from .base import Base


class InativacaoQualificador(Base):
    __tablename__ = 'fluxo_inativacao_qualificador'

    seq_inativacao_qualificador = Column(Integer, primary_key=True)
    seq_qualificador = Column(Integer, ForeignKey('fluxo_qualificador.seq_qualificador'),
                              nullable=False)
    num_ano_exercicio = Column(Integer, nullable=False)
    json_impacto = Column(JSON, nullable=False)
    json_itens = Column(JSON, nullable=False)
    json_lancamentos = Column(JSON, nullable=False)
    dat_inativacao = Column(DateTime, default=relogio.agora, nullable=False)
    cod_pessoa_inativacao = Column(Integer)
    # Reativação (cadastros-nucleo R39): o que foi religado e o que ficou de fora
    dat_reativacao = Column(DateTime)
    cod_pessoa_reativacao = Column(Integer)
    json_reativacao = Column(JSON)
