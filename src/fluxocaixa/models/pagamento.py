"""Pagamento — o desembolso financeiro (spec desembolso R6–R8).

Alinhado às convenções na F7.1b (antes: 18 linhas sem status/auditoria/
origem). ⚠️ Distinções que não podem se perder:

- **Pagamento orçamentário ≠ desembolso financeiro**: este registro é o
  financeiro (manual ou, com o funil F8.x, alimentado pela integração —
  `cod_origem` 'A'); os dois nunca se fundem, são conciliados (F8.3).
- **Qualificador é exigido pelo SERVIÇO em escrita nova**; a coluna permanece
  nullable porque o legado pode ter nulos e não se fabrica classificação
  retroativa (D1 do change).
- **A fonte é HERDADA da apropriação** (monofonte, v2.1): primeira
  apropriação estampa; estornar tudo limpa. Nunca editada diretamente.
"""

from sqlalchemy import Column, Date, ForeignKey, Index, Integer, Numeric, String, text
from sqlalchemy.orm import relationship

from .base import Base
from ..utils import relogio

#: Origem do pagamento.
ORIGEM_MANUAL = 'M'
ORIGEM_AUTOMATICA = 'A'  #: chega com o funil orçamentário (F8.x)


class Pagamento(Base):
    __tablename__ = 'fluxo_pagamento'
    __table_args__ = (
        # desembolso R58 (CH-46b1): o número do pagamento é único no órgão
        Index('ux_fluxo_pagamento_documento', 'cod_orgao', 'cod_documento', unique=True,
              sqlite_where=text("cod_documento IS NOT NULL AND ind_status = 'A'"),
              postgresql_where=text("cod_documento IS NOT NULL AND ind_status = 'A'")),
        Index('ix_fluxo_pagamento_documento_origem', 'cod_orgao', 'cod_documento_origem'),
    )

    seq_pagamento = Column(Integer, primary_key=True)
    dat_pagamento = Column(Date, nullable=False)
    cod_orgao = Column(Integer, ForeignKey('fluxo_orgao.cod_orgao'), nullable=False)
    seq_qualificador = Column(
        Integer, ForeignKey('fluxo_qualificador.seq_qualificador'), nullable=True)
    #: herdada da liberação apropriada (R8) — nunca editada diretamente
    seq_fonte_recurso = Column(
        Integer, ForeignKey('fluxo_fonte_recurso.seq_fonte_recurso'), nullable=True)
    val_pagamento = Column(Numeric(18, 2), nullable=False)
    dsc_pagamento = Column(String(255))
    #: desembolso R58 (CH-46b1): número do próprio pagamento, o documento a
    #: pagar que ele quita (mesmo órgão) e o cancelamento na origem
    cod_documento = Column(String(60))
    cod_documento_origem = Column(String(60))
    dat_cancelamento = Column(Date)
    cod_documento_anulacao = Column(String(60))
    seq_fonte_extracao = Column(Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao'))
    # server_default espelha a migração 0020 (ALTER em tabela populada)
    cod_origem = Column(String(1), nullable=False, default=ORIGEM_MANUAL,
                        server_default='M')
    ind_status = Column(String(1), nullable=False, default='A', server_default='A')
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)

    orgao = relationship('Orgao')
    qualificador = relationship('Qualificador')
    fonte_recurso = relationship('FonteRecurso')
