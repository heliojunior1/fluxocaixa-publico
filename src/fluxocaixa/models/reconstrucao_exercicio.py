"""Reconstrução de exercício em andamento (automacao-lancamentos R55).

Change `avisar-exercicio-em-reconstrucao`: a reconstrução comita escopo a
escopo, então os relatórios podem ler o exercício pela metade enquanto ela
dura — o registro em execução alimenta o aviso. Definição própria (a
referência não tem).
"""
from sqlalchemy import Column, DateTime, Index, Integer, String, text

from .base import Base

RECONSTRUCAO_EM_EXECUCAO = 'E'
RECONSTRUCAO_CONCLUIDA = 'C'
RECONSTRUCAO_ERRO = 'X'


class ReconstrucaoExercicio(Base):
    __tablename__ = 'fluxo_reconstrucao_exercicio'
    __table_args__ = (
        # no máximo UMA em execução por exercício, garantido no banco: duas
        # reconstruções simultâneas do mesmo ano — a segunda vira conflito
        Index('ux_fluxo_reconstrucao_exercicio_em_execucao', 'num_ano_exercicio', unique=True,
              sqlite_where=text("cod_situacao = 'E'"),
              postgresql_where=text("cod_situacao = 'E'")),
    )

    seq_reconstrucao_exercicio = Column(Integer, primary_key=True)
    num_ano_exercicio = Column(Integer, nullable=False)
    cod_situacao = Column(String(1), nullable=False, default=RECONSTRUCAO_EM_EXECUCAO)
    dat_inicio = Column(DateTime, nullable=False)
    # renovada a cada escopo comitado: o abandono é medido por ela (uma
    # reconstrução longa, mas viva, não é dada como morta)
    dat_atividade = Column(DateTime, nullable=False)
    dat_fim = Column(DateTime)
    dsc_resultado = Column(String(500))
    cod_pessoa_inclusao = Column(Integer)
