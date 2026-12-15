"""Exercício aberto/fechado (cadastros-nucleo R31).

`fluxo_exercicio` guarda a situação ATUAL de um ano (cache, gravado na mesma
transação do evento); `fluxo_exercicio_historico` é o registro imutável — abertura,
fechamento e reabertura, com autor, data e motivo. Ano sem linha é ABERTO:
instalação que nunca fechou nada se comporta como sempre.
"""

from sqlalchemy import JSON, Column, Date, DateTime, ForeignKey, Integer, String

from .base import Base
from ..utils import relogio

SITUACAO_ABERTO = 'A'
SITUACAO_FECHADO = 'F'

EVENTO_ABERTURA = 'A'
EVENTO_FECHAMENTO = 'F'
EVENTO_REABERTURA = 'R'
ROTULO_EVENTO = {EVENTO_ABERTURA: 'ABERTURA', EVENTO_FECHAMENTO: 'FECHAMENTO',
                 EVENTO_REABERTURA: 'REABERTURA'}


class Exercicio(Base):
    __tablename__ = 'fluxo_exercicio'

    num_ano_exercicio = Column(Integer, primary_key=True, autoincrement=False)
    cod_situacao = Column(String(1), nullable=False, default=SITUACAO_ABERTO)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
    # Data do ÚLTIMO fechamento (cadastros-nucleo R37): a recuperação da
    # reabertura começa nela. Nula em ano fechado antes da migração 0045.
    dat_fechamento = Column(Date)


class ExercicioHistorico(Base):
    """Linha IMUTÁVEL do livro de eventos do exercício."""

    __tablename__ = 'fluxo_exercicio_historico'

    seq_exercicio_evento = Column(Integer, primary_key=True)
    num_ano_exercicio = Column(Integer, nullable=False)
    cod_tipo_evento = Column(String(1), nullable=False)
    dsc_motivo = Column(String(1000))
    dat_evento = Column(DateTime, default=relogio.agora, nullable=False)
    cod_pessoa_evento = Column(Integer)
    # Relatório estruturado (abertura: o mesmo da prévia — R37)
    json_relatorio = Column(JSON)

    @property
    def rotulo(self) -> str:
        return ROTULO_EVENTO.get(self.cod_tipo_evento, self.cod_tipo_evento)


RECUPERACAO_PENDENTE = 'P'
RECUPERACAO_EM_EXECUCAO = 'E'
RECUPERACAO_CONCLUIDA = 'C'
RECUPERACAO_ERRO = 'X'
ROTULO_RECUPERACAO = {RECUPERACAO_PENDENTE: 'Pendente', RECUPERACAO_EM_EXECUCAO: 'Em execução',
                      RECUPERACAO_CONCLUIDA: 'Concluída', RECUPERACAO_ERRO: 'Erro'}


class RecuperacaoExercicio(Base):
    """Recuperação criada pela reabertura (cadastros-nucleo R37): reexecuta
    as fontes de lançamento desde a data do fechamento — enquanto fechado, a
    extração descartou as linhas do ano."""

    __tablename__ = 'fluxo_recuperacao_exercicio'

    seq_recuperacao_exercicio = Column(Integer, primary_key=True)
    num_ano_exercicio = Column(Integer, nullable=False)
    dat_inicio = Column(Date, nullable=False)
    cod_situacao = Column(String(1), nullable=False, default=RECUPERACAO_PENDENTE)
    seq_exercicio_evento = Column(
        Integer, ForeignKey('fluxo_exercicio_historico.seq_exercicio_evento'))
    dat_inicio_execucao = Column(DateTime)
    dat_fim_execucao = Column(DateTime)
    dsc_resultado = Column(String(2000))
    cod_pessoa_execucao = Column(Integer)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)

    @property
    def rotulo(self) -> str:
        return ROTULO_RECUPERACAO.get(self.cod_situacao, self.cod_situacao)
