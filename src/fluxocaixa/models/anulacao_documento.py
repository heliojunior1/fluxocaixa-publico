"""Anulação de documento (extracao-configuravel R31, automacao-lancamentos R54).

Registro por chave (sistema de origem, exercício, documento): sobrevive à
reextração da staging — o lançamento refeito depois nasce já marcado.
"""
from sqlalchemy import Column, Date, ForeignKey, Integer, String, UniqueConstraint

from ..utils import relogio
from .base import Base


class AnulacaoDocumento(Base):
    __tablename__ = 'fluxo_anulacao_documento'
    __table_args__ = (
        UniqueConstraint('seq_sistema_origem', 'num_ano_exercicio', 'cod_documento',
                         name='uq_fluxo_anulacao_documento_seq_sistema_origem'),
    )

    seq_anulacao_documento = Column(Integer, primary_key=True)
    seq_sistema_origem = Column(Integer, ForeignKey('fluxo_sistema_externo.seq_sistema_origem'),
                                nullable=False)
    num_ano_exercicio = Column(Integer, nullable=False)
    cod_documento = Column(String(60), nullable=False)
    cod_documento_anulacao = Column(String(60), nullable=False)
    dat_cancelamento = Column(Date, nullable=False)
    seq_fonte_extracao = Column(Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao'))
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
