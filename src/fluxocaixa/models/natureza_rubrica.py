"""Correspondência natureza da despesa → rubrica (desembolso R47–R48, CH-45c).

A fila de documentos traz a natureza em texto; a liberação do público exige
rubrica. A primeira correspondência ativa cuja máscara casa, pela ordem de
avaliação, dá a rubrica. A rubrica é guardada pela identidade estável
(`cod_rubrica_raiz`, sem FK) e resolvida no plano do exercício. Nunca
excluída: inativada.
"""
from sqlalchemy import Column, Date, Index, Integer, String, text

from .base import Base
from ..utils import relogio


class NaturezaRubrica(Base):
    __tablename__ = 'fluxo_natureza_rubrica'
    __table_args__ = (
        Index('ix_fluxo_natureza_rubrica_ordem', 'ind_status', 'num_ordem_avaliacao'),
        # uma correspondência ativa por máscara, também sob corrida (revisão R4)
        Index('ux_fluxo_natureza_rubrica_mascara', 'txt_mascara_natureza', unique=True,
              sqlite_where=text("ind_status = 'A'"), postgresql_where=text("ind_status = 'A'")),
    )

    seq_natureza_rubrica = Column(Integer, primary_key=True)
    #: dígitos e _ (qualquer dígito), comparada do início da natureza sem pontos
    txt_mascara_natureza = Column(String(20), nullable=False)
    cod_rubrica_raiz = Column(Integer, nullable=False)
    num_ordem_avaliacao = Column(Integer, nullable=False)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
