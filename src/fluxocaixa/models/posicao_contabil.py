"""Posição contábil por conta (change `registrar-posicao-contabil-por-conta`).

O que a CONTABILIDADE registra em cada conta bancária num dia, por fonte e
(opcionalmente) unidade gestora: conta corrente, aplicação e total. Não é a
disponibilidade fiscal por fonte (`fluxo_disponibilidade_contabil`, F9.4) — são
números diferentes e as duas tabelas convivem.

Banco, agência, conta e fonte ficam em TEXTO (aparado), sem FK: a
contabilidade tem contas fora do cadastro do fluxo e o casamento com a conta
cadastrada (número atual ou anterior) é feito na leitura, pela conciliação.
A chave natural (data, banco, agência, conta, fonte, UG) é única com qualquer
situação — a carga atualiza e reativa NO LUGAR; UG ausente é ''.
"""

from sqlalchemy import Column, Date, ForeignKey, Index, Integer, Numeric, String

from .base import Base
from ..utils import relogio


class PosicaoContabilConta(Base):
    __tablename__ = 'fluxo_posicao_contabil_conta'
    __table_args__ = (
        Index('ux_fluxo_posicao_contabil_chave', 'dat_posicao', 'cod_banco', 'num_agencia',
              'num_conta', 'cod_fonte', 'cod_unidade_gestora', unique=True),
        Index('ix_fluxo_posicao_contabil_data', 'dat_posicao', 'ind_status'),
    )

    seq_posicao_contabil = Column(Integer, primary_key=True)
    dat_posicao = Column(Date, nullable=False)
    cod_banco = Column(String(10), nullable=False)
    num_agencia = Column(String(20), nullable=False)
    num_conta = Column(String(30), nullable=False)
    cod_fonte = Column(String(20), nullable=False)
    cod_unidade_gestora = Column(String(20), nullable=False, default='', server_default='')
    sgl_unidade_gestora = Column(String(60))
    nom_conta = Column(String(300))
    nom_fonte = Column(String(300))
    val_conta_corrente = Column(Numeric(18, 2), nullable=False)
    val_aplicacao = Column(Numeric(18, 2), nullable=False)
    val_total = Column(Numeric(18, 2), nullable=False)
    # origem da carga: a fonte de extração; planilha = nulo
    seq_fonte_extracao = Column(
        Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao'), nullable=True)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
