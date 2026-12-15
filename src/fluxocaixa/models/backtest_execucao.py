"""Execução de backtest agendada e seus candidatos (previsao R44, CH-37a).

O backtest roda em segundo plano (`backtest_execucao_service`): o pedido grava
a execução PENDENTE e a fila única a calcula. Cada execução guarda TODOS os
candidatos de cada rubrica (folha e nó), recomendado ou não — o motivo de quem
não foi escolhido é calculado na leitura (`backtest_execucao_service.motivo`).
`txt_resultado` guarda o JSON que a tela consome (ranking, intra-ano, gráfico).
"""
from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, Numeric, String, Text,
    UniqueConstraint,
)

from .base import Base

PENDENTE, EM_EXECUCAO, CONCLUIDA, ERRO = 'P', 'E', 'C', 'X'
SITUACOES = {PENDENTE: 'Pendente', EM_EXECUCAO: 'Em execução', CONCLUIDA: 'Concluída',
             ERRO: 'Erro'}


class BacktestRodada(Base):
    __tablename__ = 'fluxo_backtest_rodada'
    __table_args__ = (
        CheckConstraint("cod_situacao IN ('P', 'E', 'C', 'X')", name='situacao'),
        CheckConstraint("cod_tipo_lancamento IN ('C', 'D')", name='perna'),
        Index('ix_fluxo_backtest_rodada_situacao', 'cod_situacao'),
    )

    seq_backtest_execucao = Column(Integer, primary_key=True)
    cod_situacao = Column(String(1), nullable=False, default=PENDENTE)
    cod_tipo_lancamento = Column(String(1), nullable=False)
    txt_parametro = Column(Text, nullable=False)
    txt_resultado = Column(Text)
    dsc_mensagem = Column(String(4000))
    dat_inclusao = Column(DateTime, nullable=False)
    dat_inicio = Column(DateTime)
    dat_fim = Column(DateTime)
    cod_pessoa_inclusao = Column(Integer)


class BacktestCandidato(Base):
    __tablename__ = 'fluxo_backtest_candidato'
    __table_args__ = (
        CheckConstraint("ind_folha IN ('S', 'N')", name='folha'),
        CheckConstraint("ind_recomendado IN ('S', 'N')", name='recomendado'),
        UniqueConstraint('seq_backtest_execucao', 'seq_qualificador', 'cod_modelo',
                         name='ux_fluxo_backtest_candidato'),
        Index('ix_fluxo_backtest_candidato_execucao', 'seq_backtest_execucao'),
    )

    seq_backtest_candidato = Column(Integer, primary_key=True)
    seq_backtest_execucao = Column(
        Integer, ForeignKey('fluxo_backtest_rodada.seq_backtest_execucao', ondelete='CASCADE'),
        nullable=False)
    seq_qualificador = Column(
        Integer, ForeignKey('fluxo_qualificador.seq_qualificador', ondelete='SET NULL'))
    cod_rubrica_raiz = Column(Integer)
    num_qualificador = Column(String(60))
    ind_folha = Column(String(1), nullable=False, default='S')
    cod_modelo = Column(String(30), nullable=False)
    val_wmape = Column(Numeric(18, 6))
    val_mape = Column(Numeric(18, 6))
    val_bias = Column(Numeric(18, 6))
    val_mae = Column(Numeric(18, 6))
    txt_anos = Column(Text)  # {"anos": [...], "medidos": N, "degradados": [...]}
    ind_recomendado = Column(String(1), nullable=False, default='N')
