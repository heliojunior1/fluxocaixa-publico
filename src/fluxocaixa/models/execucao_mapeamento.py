"""Log de processamento de mapeamento (spec automacao-lancamentos R15).

Espelha `fluxo_execucao_extracao` de propósito — mesmo vocabulário de status e
disparo, mesma tela mental.

Por que não reusar a execução de extração: o grão mente. Processamento é por
**mapeamento** (um sistema de origem tem N fontes), e o **resync não tem
execução de extração onde se pendurar** — ele nasce de alguém editar uma regra.
"""

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import relationship

from .base import Base
from ..utils import relogio

DISPARO_AUTOMATICO = 'AUTOMATICO'
DISPARO_MANUAL = 'MANUAL'

STATUS_SUCESSO = 'SUCESSO'
STATUS_PARCIAL = 'PARCIAL'
STATUS_ERRO = 'ERRO'
STATUS_SEM_DADOS = 'SEM_DADOS'
STATUS_AVISO = 'AVISO'  # conferência com divergência (extracao R30) — não é erro

LIMITE_DETALHE_ERROS = 4000

# change limpar-lancamentos-automaticos-orfaos: a limpeza deixa uma linha por
# qualificador (rastro da referência)
TIPO_INCREMENTAL = 'INCREMENTAL'      # era PROCESSAMENTO (migração 0052)
TIPO_LIMPEZA = 'LIMPEZA'
TIPO_RECONSTRUCAO = 'RECONSTRUCAO'
TIPO_RECUPERACAO = 'RECUPERACAO'
TIPO_CONFERENCIA = 'CONFERENCIA'

# rótulos da tela (change enriquecer-rastro-e-filtrar-execucoes, R50)
ROTULO_TIPO_EXECUCAO = {
    TIPO_INCREMENTAL: 'Processamento',
    TIPO_LIMPEZA: 'Limpeza de item inativo',
    TIPO_RECONSTRUCAO: 'Reconstrução',
    TIPO_RECUPERACAO: 'Recuperação',
    TIPO_CONFERENCIA: 'Conferência',
}


class ClassificacaoRodada(Base):
    __tablename__ = 'fluxo_classificacao_rodada'
    __table_args__ = (
        Index('ix_fluxo_classificacao_rodada_map_data',
              'seq_mapeamento', 'dat_inicio_execucao'),
        Index('ix_fluxo_classificacao_rodada_ano_data',
              'num_ano_exercicio', 'dat_inicio_execucao'),
        Index('ix_fluxo_classificacao_rodada_conferencia', 'cod_tipo_execucao',
              'seq_fonte_extracao', 'num_ano_exercicio', 'num_mes'),
    )

    seq_execucao_mapeamento = Column(Integer, primary_key=True)
    # nulo só na CONFERÊNCIA de fonte sem mapeamento ativo (migração 0053)
    seq_mapeamento = Column(Integer, ForeignKey('fluxo_classificacao.seq_mapeamento'))
    seq_fonte_extracao = Column(Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao'))
    num_mes = Column(Integer)
    val_total_origem = Column(Numeric(18, 2))
    val_total_staging = Column(Numeric(18, 2))
    dat_inicio_execucao = Column(DateTime, nullable=False)
    num_duracao_segundos = Column(Numeric(10, 3))
    cod_tipo_execucao = Column(String(20), nullable=False, default=TIPO_INCREMENTAL,
                               server_default=TIPO_INCREMENTAL)
    # o exercício fica na execução: o rastro sobrevive ao cadastro e filtra a tela
    num_ano_exercicio = Column(Integer, nullable=False)
    seq_qualificador = Column(Integer, ForeignKey('fluxo_qualificador.seq_qualificador'))
    cod_disparo = Column(String(10), nullable=False)   # AUTOMATICO | MANUAL
    cod_status = Column(String(10), nullable=False)    # SUCESSO|PARCIAL|ERRO|SEM_DADOS
    qtd_lancamentos_gerados = Column(Integer, default=0, nullable=False)
    qtd_linhas_erro = Column(Integer, default=0, nullable=False)
    qtd_lancamentos_removidos = Column(Integer, default=0, nullable=False)  # resync
    txt_detalhe_erros = Column(String(LIMITE_DETALHE_ERROS))
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)

    mapeamento = relationship('Classificacao')
    fonte = relationship('FonteExtracao')
    qualificador = relationship('Qualificador')
