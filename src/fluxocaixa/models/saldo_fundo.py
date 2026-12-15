"""Saldo por conta × fundo × dia (spec saldo-por-fundo).

Mesmo modelo da implementação de referência (fundo, saldo por conta e
fundo, tipo de origem e sistema de origem). As views de cálculo
(vw_fluxo_posicao_fundo_calc, vw_fluxo_saldo_conta_agregado) vivem nas
migrações — NUNCA mapeá-las aqui (quebraria o teste anti-deriva).
"""

from sqlalchemy import (
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    event,
    select,
    text,
)

from .base import Base
from ..utils import relogio


class CanalSaldo(Base):
    """Domínio fixo: MANUAL, AUTOMATIZADO, IMPORTADO (seedado)."""

    __tablename__ = 'fluxo_canal_saldo'

    seq_tipo_origem_saldo = Column(Integer, primary_key=True)
    txt_sigla = Column(String(20), nullable=False, unique=True)
    dsc_tipo_origem = Column(String(120))
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


class SistemaExterno(Base):
    """Sistemas de origem de extração — cadastráveis pela instalação (sem seed)."""

    __tablename__ = 'fluxo_sistema_externo'

    seq_sistema_origem = Column(Integer, primary_key=True)
    txt_sigla = Column(String(30), nullable=False, unique=True)
    dsc_sistema_origem = Column(String(120))
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


class TipoInstrumento(Base):
    """Domínio dos tipos de instrumento financeiro (change
    tipo-instrumento-financeiro, spec saldo-por-fundo R22).

    Seedado com FUNDO, CONTA_MOVIMENTO, CDB, POUPANCA e TESOURO; cadastrável
    pela instalação (tudo parametrizável por cadastro). O tipo carrega a
    semântica do compartimento — a tabela `fluxo_fundo_investimento` NÃO foi renomeada.
    """

    __tablename__ = 'fluxo_tipo_instrumento'

    seq_tipo_instrumento = Column(Integer, primary_key=True)
    txt_sigla = Column(String(20), nullable=False, unique=True)
    dsc_tipo_instrumento = Column(String(120))
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


class FundoInvestimento(Base):
    """Compartimento de saldo — fundo, CDB, poupança, Tesouro, conta
    movimento (cod_fundo imutável — regra aplicada na F2.2)."""

    __tablename__ = 'fluxo_fundo_investimento'

    seq_fundo = Column(Integer, primary_key=True)
    cod_fundo = Column(String(10), nullable=False, unique=True)
    dsc_fundo = Column(String(120))
    seq_tipo_origem = Column(
        Integer, ForeignKey('fluxo_canal_saldo.seq_tipo_origem_saldo'), nullable=False
    )
    seq_sistema_origem = Column(
        Integer, ForeignKey('fluxo_sistema_externo.seq_sistema_origem'), nullable=True
    )
    # 'S' = auto-cadastrado por importação, aguardando aprovação (F2.2/F2.3)
    ind_pendente_revisao = Column(String(1), default='N', nullable=False)
    dat_auto_cadastro = Column(Date)
    # Classificação por fonte de recursos (spec saldo-por-fundo R21).
    # NULA = pendente de classificação → o saldo do fundo fica FORA do grupo
    # livre nas leituras de disponibilidade (tratamento conservador). A ponte
    # pressupõe fundo mono-fonte (hipótese da prova de dados da F9.1); fundo
    # multi-fonte não recebe FK e permanece pendente.
    seq_fonte_recurso = Column(
        Integer, ForeignKey('fluxo_fonte_recurso.seq_fonte_recurso'), nullable=True
    )
    # Tipo de instrumento financeiro (R22): FUNDO, CONTA_MOVIMENTO, CDB, ...
    # A liquidez é atributo do INSTRUMENTO, não do tipo (dois CDBs podem ter
    # liquidez diferente) e é DECLARADA — nunca derivada do vencimento, que é
    # informativo. Só a parcela com liquidez imediata ('S') entra na
    # disponibilidade operacional autorizativa (F7.2/F7.4); a com carência é
    # patrimônio visível, fora do "posso pagar amanhã".
    seq_tipo_instrumento = Column(
        Integer, ForeignKey('fluxo_tipo_instrumento.seq_tipo_instrumento'),
        nullable=False
    )
    ind_liquidez_imediata = Column(
        String(1), nullable=False, default='S', server_default='S'
    )
    dat_vencimento = Column(Date)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


@event.listens_for(FundoInvestimento, 'before_insert')
def _fundo_default_tipo_instrumento(mapper, connection, fundo):
    """Default do legado (R22): construção sem tipo explícito → FUNDO.

    Evento ORM (padrão do `cod_rubrica_raiz` da F10.1) para valer em TODA
    porta — seeds, testes e serviços. O serviço continua validando valores
    explícitos; aqui só se preenche a ausência (o seq do tipo é dinâmico,
    então um default de coluna não alcança).
    """
    if fundo.seq_tipo_instrumento is None:
        fundo.seq_tipo_instrumento = connection.execute(
            select(TipoInstrumento.seq_tipo_instrumento).where(
                TipoInstrumento.txt_sigla == 'FUNDO')
        ).scalar_one()


class PosicaoFundo(Base):
    """Fato: saldo diário por (conta, fundo). Histórico por inativação."""

    __tablename__ = 'fluxo_posicao_fundo'
    __table_args__ = (
        # No máximo UMA linha ativa por chave; inativas convivem (histórico)
        Index(
            'ux_fluxo_posicao_fundo_ativo',
            'seq_conta',
            'seq_fundo',
            'dat_saldo',
            unique=True,
            sqlite_where=text("ind_status = 'A'"),
            postgresql_where=text("ind_status = 'A'"),
        ),
        # saúde das cargas (extracao R38): última data do dado por sistema
        Index('ix_fluxo_posicao_fundo_sistema', 'seq_sistema_origem', 'dat_saldo'),
    )

    seq_saldo_conta_fundo = Column(Integer, primary_key=True)
    seq_conta = Column(Integer, ForeignKey('fluxo_domicilio_bancario.seq_conta'), nullable=False)
    seq_fundo = Column(Integer, ForeignKey('fluxo_fundo_investimento.seq_fundo'), nullable=False)
    dat_saldo = Column(Date, nullable=False)
    val_saldo = Column(Numeric(18, 2), nullable=False)
    val_aplicacoes = Column(Numeric(18, 2), nullable=False, default=0)
    val_resgates = Column(Numeric(18, 2), nullable=False, default=0)
    seq_tipo_origem = Column(
        Integer, ForeignKey('fluxo_canal_saldo.seq_tipo_origem_saldo'), nullable=False
    )
    seq_sistema_origem = Column(
        Integer, ForeignKey('fluxo_sistema_externo.seq_sistema_origem'), nullable=True
    )
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
