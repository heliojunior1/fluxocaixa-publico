"""Devolução de pagamento (desembolso R62, extracao R43; CH-46c).

Fato vindo da origem: o dinheiro que volta reabre a parcela do documento que
o pagamento devolvido quitava. Não é um segundo livro de consumo: o efeito
passa pelas linhas 'E' da apropriação pelo documento (CH-46b1).
"""
from sqlalchemy import Column, Date, ForeignKey, Index, Integer, Numeric, String, text

from .base import Base
from ..utils import relogio


class DevolucaoPagamento(Base):
    __tablename__ = 'fluxo_devolucao_pagamento'
    __table_args__ = (
        Index('ux_fluxo_devolucao_pagamento_documento', 'cod_orgao', 'cod_documento', unique=True,
              sqlite_where=text("ind_status = 'A'"), postgresql_where=text("ind_status = 'A'")),
        Index('ix_fluxo_devolucao_pagamento_pagamento', 'cod_orgao', 'cod_documento_pagamento'),
    )

    seq_devolucao_pagamento = Column(Integer, primary_key=True)
    cod_orgao = Column(Integer, ForeignKey('fluxo_orgao.cod_orgao'), nullable=False)
    #: número da própria devolução
    cod_documento = Column(String(60), nullable=False)
    #: pagamento devolvido (pode faltar: a aba mostra "—")
    cod_documento_pagamento = Column(String(60))
    dat_devolucao = Column(Date, nullable=False)
    cod_tipo_devolucao = Column(String(30))
    dsc_tipo_devolucao = Column(String(200))
    val_devolucao = Column(Numeric(18, 2), nullable=False)
    seq_fonte_extracao = Column(Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao',
                                                    name='fk_fluxo_devolucao_pagamento_fonte'))
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
