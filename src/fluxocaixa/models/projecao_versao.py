"""Histórico de projeções (versões salvas de cenários do simulador).

Modelo normalizado em duas tabelas:
- fluxo_projecao_versao: cabeçalho de cada versão (snapshot publicável).
- fluxo_projecao_valor:  uma linha por (qualificador, ano, mes, tipo) com valor projetado.

Permite que relatórios comparativos (RF-21, RF-25 do documento de requisitos)
sejam montados em SQL puro sem desserializar o JSON do snapshot.
"""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .base import Base
from ..utils import relogio


class ProjecaoVersao(Base):
    """Cabeçalho de uma versão salva da projeção."""

    __tablename__ = 'fluxo_projecao_versao'

    seq_projecao_versao = Column(Integer, primary_key=True)
    seq_simulador_cenario = Column(
        Integer,
        ForeignKey('fluxo_simulador_cenario.seq_simulador_cenario'),
        nullable=False,
    )
    nom_versao = Column(String(80), nullable=False)
    dsc_motivo = Column(String(255))
    dat_versao = Column(DateTime, default=relogio.agora, nullable=False)
    cod_pessoa = Column(Integer)
    # 'S' publicada (imutável), 'N' rascunho
    ind_publicado = Column(String(1), default='N', nullable=False)
    # Inputs (config + ajustes serializados) — auditoria, não consultado em queries
    json_inputs = Column(Text)
    # Resumo agregado para listagem rápida (total_receita, total_despesa,
    # saldo_final) + a cobertura da execução (lacunas — previsao R12)
    json_resumo = Column(Text)
    # Proposta setorial (previsao R26) — só em versão de cenário SETORIAL:
    # 'E' enviada, 'A' aceita, 'D' devolvida. Nula nas demais versões.
    cod_situacao_proposta = Column(String(1))
    # previsao R37: metadados de INTERPRETAÇÃO gravados no cálculo — o par
    # (ano, período) dos valores só tem sentido com eles; nulos = versão sem
    # metadados (fica fora do DFC e do previsão × realizado, com aviso)
    num_ano_base = Column(Integer)
    cod_periodicidade = Column(String(15))
    dat_publicacao = Column(DateTime)
    cod_pessoa_publicacao = Column(Integer)
    dsc_motivo_devolucao = Column(String(255))
    dat_avaliacao = Column(DateTime)
    cod_pessoa_avaliacao = Column(Integer)

    valores = relationship(
        'ProjecaoValor',
        backref='versao',
        cascade='all, delete-orphan',
        lazy='dynamic',
    )
    # previsao R39: série de entrada congelada no cálculo
    series = relationship(
        'ProjecaoSerie',
        backref='versao',
        cascade='all, delete-orphan',
        lazy='dynamic',
    )


class ProjecaoValor(Base):
    """Valor projetado para um (qualificador, ano, mes, tipo) dentro de uma versão."""

    __tablename__ = 'fluxo_projecao_valor'
    __table_args__ = (
        Index(
            'ix_projecao_valor_versao_qual_periodo',
            'seq_projecao_versao',
            'seq_qualificador',
            'ano',
            'num_periodo',
        ),
        Index('ix_projecao_valor_tipo', 'cod_tipo'),
    )

    seq_projecao_valor = Column(Integer, primary_key=True)
    seq_projecao_versao = Column(
        Integer,
        ForeignKey('fluxo_projecao_versao.seq_projecao_versao', ondelete='CASCADE'),
        nullable=False,
    )
    seq_qualificador = Column(
        Integer,
        ForeignKey('fluxo_qualificador.seq_qualificador'),
        nullable=True,
    )
    cod_tipo = Column(String(1), nullable=False)  # 'C' crédito/receita, 'D' débito/despesa (convergiu de 'R' na F6.1b)
    ano = Column(Integer, nullable=False)
    # Granularidade REAL do cenário (F6.3): mês, quinzena ou semana ISO,
    # conforme a periodicidade. ⚠️ `mes` saiu: é função pura de
    # (periodicidade, ano, período) e vem de `periodo_resolver.mes_do_periodo`
    # na leitura — mesmo princípio da F2.1, onde o agregado nunca é persistido.
    num_periodo = Column(Integer, nullable=False)
    val_projetado = Column(Numeric(18, 2), nullable=False, default=0)
    # Realizado é preenchido posteriormente (job/rotina) para meses já fechados.
    val_realizado = Column(Numeric(18, 2))
    # Rastro do número (previsao R14): o método que o produziu e o nó onde foi
    # calculado (bloco treinado e distribuído às folhas). Nulos em versões
    # anteriores à mudança.
    cod_metodo = Column(String(40))
    seq_qualificador_calculo = Column(
        Integer, ForeignKey('fluxo_qualificador.seq_qualificador'), nullable=True)
    # Distribuição pendente (previsao R32): valor do GRUPO de destinos de um
    # desdobramento sem divisão fundamentada — linha sem folha
    # (`seq_qualificador` nulo), contada uma vez, identificada pela
    # correspondência.
    seq_correspondencia_rubrica = Column(
        Integer, ForeignKey('fluxo_correspondencia_rubrica.seq_correspondencia_rubrica'),
        nullable=True)

    # foreign_keys explícito: há duas FKs para fluxo_qualificador (a folha e o
    # nó de cálculo) e a relação é a da folha.
    qualificador = relationship('Qualificador', foreign_keys=[seq_qualificador])


class ProjecaoSerie(Base):
    """Série histórica que alimentou o cálculo da versão (previsao R39).

    Uma linha por (perna, raiz, ano, mês) dentro do período carregado: zero é
    mês carregado sem movimento; sem linha é ausência. `ind_estimado='S'` marca
    o mês que veio do rateio do De/Para. Valor em magnitude.
    """

    __tablename__ = 'fluxo_projecao_serie'
    __table_args__ = (
        CheckConstraint("cod_tipo IN ('C', 'D')", name='tipo'),
        CheckConstraint('mes BETWEEN 1 AND 12', name='mes'),
        CheckConstraint("ind_estimado IN ('S', 'N')", name='estimado'),
        UniqueConstraint('seq_projecao_versao', 'cod_tipo', 'cod_rubrica_raiz', 'ano', 'mes',
                         name='ux_fluxo_projecao_serie'),
    )

    seq_projecao_serie = Column(Integer, primary_key=True)
    seq_projecao_versao = Column(
        Integer,
        ForeignKey('fluxo_projecao_versao.seq_projecao_versao', ondelete='CASCADE'),
        nullable=False,
    )
    cod_tipo = Column(String(1), nullable=False)
    cod_rubrica_raiz = Column(Integer, nullable=False)
    # folha do plano no cálculo (exibição); a identidade é a raiz
    seq_qualificador = Column(Integer, ForeignKey('fluxo_qualificador.seq_qualificador', ondelete='SET NULL'),
                              nullable=True)
    ano = Column(Integer, nullable=False)
    mes = Column(Integer, nullable=False)
    val_serie = Column(Numeric(18, 2), nullable=False)
    ind_estimado = Column(String(1), nullable=False, default='N', server_default='N')
