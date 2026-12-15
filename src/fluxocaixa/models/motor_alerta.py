"""Motor de regras de alerta — regras e indicadores (alertas R1–R9, CH-41a).

Porte do motor de alertas da referência com domínios por CHECK (não por
tabelas tipológicas). A regra aponta para um alvo ESTÁVEL — conta, grupo de
contas, fundo, raiz da rubrica (`cod_rubrica_raiz`, sem FK: atravessa
exercícios) ou fonte de extração —, nunca para o qualificador de um ano.
"""
from sqlalchemy import (
    CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text,
)
from sqlalchemy.orm import relationship

from .base import Base
from ..utils import relogio

CATEGORIAS = ('CAIXA', 'RECEITA', 'DESPESA', 'LIMITES', 'OPERACIONAL', 'PARAMETROS')
UNIDADES = ('REAIS', 'PERCENTUAL', 'DIAS', 'QUANTIDADE')
OPERADORES = ('MENOR', 'MENOR_IGUAL', 'MAIOR', 'MAIOR_IGUAL')
FORMAS = ('V', 'I', 'M')          # valor, IPCA de 12 meses, metas datadas
PERIODICIDADES = ('D', 'S', 'M', 'Q')
REPETICOES = ('P', '7', 'S')      # só a primeira, a cada 7 dias, a cada conferência
VERSOES = ('U', 'P')              # última ou primeira publicada
RESULTADOS = ('VIOLADA', 'DENTRO_DO_LIMITE', 'SEM_DADO', 'ERRO')   # gravados (41b)
SITUACOES = ('A', 'R', 'N')       # aberta, reconhecida, normalizada


def _em(coluna, valores) -> str:
    return f"{coluna} IN ({', '.join(repr(v) for v in valores)})"


class AlertaMetrica(Base):
    __tablename__ = 'fluxo_alerta_metrica'
    __table_args__ = (
        CheckConstraint(_em('cod_categoria', CATEGORIAS), name='categoria'),
        CheckConstraint(_em('cod_unidade', UNIDADES), name='unidade'),
        CheckConstraint("cod_origem_valor IN ('C', 'I')", name='origem'),
        CheckConstraint("ind_sistema IN ('S', 'N')", name='sistema'),
        CheckConstraint("ind_status IN ('A', 'I')", name='status'),
    )

    seq_indicador_alerta = Column(Integer, primary_key=True)
    cod_indicador = Column(String(30), nullable=False, unique=True)
    nom_indicador = Column(String(100), nullable=False)
    dsc_indicador = Column(String(500))
    cod_categoria = Column(String(12), nullable=False)
    cod_unidade = Column(String(12), nullable=False)
    #: C calculado pelo sistema | I informado
    cod_origem_valor = Column(String(1), nullable=False)
    #: S mantido pelo sistema (catálogo) | N criado pelo gestor
    ind_sistema = Column(String(1), nullable=False, default='N')
    ind_status = Column(String(1), nullable=False, default='A')
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


class MetricaApurada(Base):
    __tablename__ = 'fluxo_metrica_apurada'
    __table_args__ = (UniqueConstraint('seq_indicador_alerta', 'dat_referencia', name='ux_indicador_data'),)

    seq_indicador_valor = Column(Integer, primary_key=True)
    seq_indicador_alerta = Column(Integer, ForeignKey('fluxo_alerta_metrica.seq_indicador_alerta'),
                                  nullable=False)
    dat_referencia = Column(Date, nullable=False)
    val_informado = Column(Numeric(18, 2), nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)


class AlertaCriterio(Base):
    __tablename__ = 'fluxo_alerta_criterio'
    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN seq_conta IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN seq_grupo_conta IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN seq_fundo IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN cod_rubrica_raiz IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN seq_fonte_extracao IS NULL THEN 0 ELSE 1 END) <= 1",
            name='um_alvo'),
        CheckConstraint(_em('cod_operador', OPERADORES), name='operador'),
        CheckConstraint(_em('cod_forma_comparacao', FORMAS), name='forma'),
        CheckConstraint(_em('cod_periodicidade', PERIODICIDADES), name='periodicidade'),
        CheckConstraint('num_severidade BETWEEN 1 AND 3', name='severidade'),
        CheckConstraint(_em('cod_repeticao_aviso', REPETICOES), name='repeticao'),
        CheckConstraint("cod_versao_cenario IS NULL OR cod_versao_cenario IN ('U', 'P')", name='versao'),
        CheckConstraint("ind_avisa_normalizacao IN ('S', 'N')", name='avisa_normalizacao'),
        CheckConstraint("ind_status IN ('A', 'I')", name='status'),
        Index('ix_fluxo_alerta_criterio_agenda', 'ind_status', 'dat_proxima_conferencia'),
    )

    seq_regra_alerta = Column(Integer, primary_key=True)
    nom_regra = Column(String(100), nullable=False)
    seq_indicador_alerta = Column(Integer, ForeignKey('fluxo_alerta_metrica.seq_indicador_alerta'),
                                  nullable=False)
    # alvo — no máximo um (CHECK um_alvo)
    seq_conta = Column(Integer, ForeignKey('fluxo_domicilio_bancario.seq_conta'))
    seq_grupo_conta = Column(Integer, ForeignKey('fluxo_agrupamento_conta.seq_grupo_conta'))
    seq_fundo = Column(Integer, ForeignKey('fluxo_fundo_investimento.seq_fundo'))
    cod_rubrica_raiz = Column(Integer)
    seq_fonte_extracao = Column(Integer)
    cod_operador = Column(String(12), nullable=False)
    cod_forma_comparacao = Column(String(1), nullable=False, default='V')
    val_referencia = Column(Numeric(18, 2))
    cod_periodicidade = Column(String(1), nullable=False)
    num_dia_periodicidade = Column(Integer)
    dat_inicio_vigencia = Column(Date)
    dat_fim_vigencia = Column(Date)
    num_severidade = Column(Integer, nullable=False, default=2)
    cod_repeticao_aviso = Column(String(1), nullable=False, default='P')
    ind_avisa_normalizacao = Column(String(1), nullable=False, default='N')
    seq_simulador_cenario = Column(Integer, ForeignKey('fluxo_simulador_cenario.seq_simulador_cenario'))
    cod_versao_cenario = Column(String(1))
    dat_proxima_conferencia = Column(Date)
    dat_ultima_conferencia = Column(Date)
    ind_status = Column(String(1), nullable=False, default='A')
    dsc_justificativa_inativacao = Column(String(500))
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)

    indicador = relationship('AlertaMetrica')
    metas = relationship('AlertaLimiar', order_by='AlertaLimiar.dat_meta',
                         cascade='all, delete-orphan')
    destinos = relationship('AlertaDestinatario', order_by='AlertaDestinatario.txt_email',
                            cascade='all, delete-orphan')


class AlertaLimiar(Base):
    __tablename__ = 'fluxo_alerta_limiar'
    __table_args__ = (UniqueConstraint('seq_regra_alerta', 'dat_meta', name='ux_regra_meta_data'),)

    seq_regra_alerta_meta = Column(Integer, primary_key=True)
    seq_regra_alerta = Column(Integer, ForeignKey('fluxo_alerta_criterio.seq_regra_alerta'), nullable=False)
    dat_meta = Column(Date, nullable=False)
    val_meta = Column(Numeric(18, 2), nullable=False)


class AlertaDestinatario(Base):
    __tablename__ = 'fluxo_alerta_destinatario'
    __table_args__ = (UniqueConstraint('seq_regra_alerta', 'txt_email', name='ux_regra_destino'),)

    seq_regra_alerta_destino = Column(Integer, primary_key=True)
    seq_regra_alerta = Column(Integer, ForeignKey('fluxo_alerta_criterio.seq_regra_alerta'), nullable=False)
    txt_email = Column(String(254), nullable=False)


# ------------------------------------------------------------ conferência (41b)

class AlertaRodada(Base):
    """Uma execução da conferência: rotina ('R') ou na hora ('M')."""
    __tablename__ = 'fluxo_alerta_rodada'
    __table_args__ = (
        CheckConstraint("cod_origem IN ('R', 'M')", name='origem'),
        Index('ix_fluxo_alerta_rodada_data', 'dat_conferencia', 'cod_origem'),
    )

    seq_execucao_alerta = Column(Integer, primary_key=True)
    dat_conferencia = Column(Date, nullable=False)
    cod_origem = Column(String(1), nullable=False)
    dat_inicio = Column(DateTime, nullable=False, default=relogio.agora)
    dat_fim = Column(DateTime)
    cod_pessoa_inclusao = Column(Integer)


class AlertaApuracao(Base):
    """Resultado de uma regra numa execução. Antes da meta e fora da vigência
    não são gravados (como na referência)."""
    __tablename__ = 'fluxo_alerta_apuracao'
    __table_args__ = (
        CheckConstraint(_em('cod_resultado', RESULTADOS), name='resultado'),
        Index('ix_fluxo_alerta_apuracao_regra', 'seq_regra_alerta', 'dat_inclusao'),
    )

    seq_resultado_alerta = Column(Integer, primary_key=True)
    seq_execucao_alerta = Column(Integer, ForeignKey('fluxo_alerta_rodada.seq_execucao_alerta'), nullable=False)
    seq_regra_alerta = Column(Integer, ForeignKey('fluxo_alerta_criterio.seq_regra_alerta'), nullable=False)
    cod_resultado = Column(String(20), nullable=False)
    val_apurado = Column(Numeric(18, 2))
    val_referencia = Column(Numeric(18, 2))
    dat_referencia = Column(Date)
    txt_calculo = Column(String(2000))
    txt_motivo = Column(String(1000))
    #: com hora: o histórico da ocorrência ordena por ela
    dat_inclusao = Column(DateTime, nullable=False, default=relogio.agora)
    cod_pessoa_inclusao = Column(Integer)

    execucao = relationship('AlertaRodada')


class AlertaDisparo(Base):
    """Uma por violação contínua. O índice único parcial garante no máximo uma
    não normalizada por regra."""
    __tablename__ = 'fluxo_alerta_disparo'
    __table_args__ = (
        CheckConstraint(_em('cod_situacao', SITUACOES), name='situacao'),
        CheckConstraint('num_severidade BETWEEN 1 AND 3', name='severidade'),
        Index('ux_fluxo_alerta_disparo_aberta', 'seq_regra_alerta', unique=True,
              sqlite_where=text("cod_situacao <> 'N'"), postgresql_where=text("cod_situacao <> 'N'")),
        Index('ix_fluxo_alerta_disparo_painel', 'cod_situacao', 'num_severidade'),
    )

    seq_ocorrencia_alerta = Column(Integer, primary_key=True)
    seq_regra_alerta = Column(Integer, ForeignKey('fluxo_alerta_criterio.seq_regra_alerta'), nullable=False)
    cod_situacao = Column(String(1), nullable=False, default='A')
    #: copiada da regra na abertura: não muda com a regra
    num_severidade = Column(Integer, nullable=False)
    val_apurado = Column(Numeric(18, 2))
    val_referencia = Column(Numeric(18, 2))
    dat_referencia = Column(Date)
    txt_mensagem = Column(String(1000), nullable=False)
    txt_calculo = Column(String(2000))
    dat_abertura = Column(DateTime, nullable=False)
    dat_ultima_conferencia = Column(DateTime, nullable=False)
    dat_ultimo_aviso = Column(DateTime)
    dat_reconhecimento = Column(DateTime)
    cod_pessoa_reconhecimento = Column(Integer)
    dsc_providencia = Column(String(1000))
    dat_normalizacao = Column(DateTime)
    cod_pessoa_inclusao = Column(Integer)
    cod_pessoa_alteracao = Column(Integer)

    regra = relationship('AlertaCriterio')


# ------------------------------------------------------------ notificação (41c)

SITUACOES_NOTIFICACAO = ('PENDENTE', 'ENVIADA', 'FALHOU', 'DESISTIDA', 'NAO_ENVIADA')


class AlertaAviso(Base):
    """Uma por destinatário (divergência declarada: a referência manda uma
    mensagem com cópia oculta) — tentativa e falha individuais."""
    __tablename__ = 'fluxo_alerta_aviso'
    __table_args__ = (
        CheckConstraint("cod_motivo IN ('N', 'C', 'Z')", name='motivo'),
        CheckConstraint(_em('cod_situacao', SITUACOES_NOTIFICACAO), name='situacao'),
        Index('ix_fluxo_alerta_aviso_situacao', 'cod_situacao'),
        Index('ix_fluxo_alerta_aviso_ocorrencia', 'seq_ocorrencia_alerta'),
    )

    seq_notificacao_alerta = Column(Integer, primary_key=True)
    seq_ocorrencia_alerta = Column(Integer, ForeignKey('fluxo_alerta_disparo.seq_ocorrencia_alerta'), nullable=False)
    cod_motivo = Column(String(1), nullable=False)
    txt_email = Column(String(254), nullable=False)
    txt_assunto = Column(String(200), nullable=False)
    cod_situacao = Column(String(12), nullable=False, default='PENDENTE')
    num_tentativas = Column(Integer, nullable=False, default=0)
    txt_erro = Column(String(500))
    dat_envio = Column(DateTime)
    dat_inclusao = Column(DateTime, nullable=False, default=relogio.agora)

    ocorrencia = relationship('AlertaDisparo')
