"""Fila de documentos a pagar (desembolso R27–R29, CH-44a).

Posição DIÁRIA completa dos documentos de pagamento pendentes no sistema
contábil, no grão documento × item, com cabeçalho por data. Fonte, natureza,
credor e conta pagadora ficam em TEXTO (a fonte é resolvida para o cadastro
quando o lote vira liberação, CH-45); o órgão é o cadastro (inexistente
recusa o lote). Campos da chave ausentes são '' — nulo furaria a unicidade.
"""
from sqlalchemy import CheckConstraint, Column, Date, ForeignKey, Index, Integer, Numeric, String

from .base import Base
from ..utils import relogio


class PosicaoDocumento(Base):
    """Cabeçalho da posição de uma data: posição vazia é válida."""
    __tablename__ = 'fluxo_posicao_documento'
    __table_args__ = (
        Index('ux_fluxo_posicao_documento_data', 'dat_posicao', unique=True),
    )

    seq_posicao_documento = Column(Integer, primary_key=True)
    dat_posicao = Column(Date, nullable=False)
    num_ano_exercicio = Column(Integer, nullable=False)
    #: linhas recebidas (inclusive as com erro) e a soma delas
    qtd_importada = Column(Integer, nullable=False, default=0, server_default='0')
    val_importada = Column(Numeric(18, 2), nullable=False, default=0, server_default='0')
    #: o que ficou ativo na data depois da carga
    qtd_ativa = Column(Integer, nullable=False, default=0, server_default='0')
    val_ativa = Column(Numeric(18, 2), nullable=False, default=0, server_default='0')
    #: descartados por falta de data de programação (fora da fila)
    qtd_sem_programacao = Column(Integer, nullable=False, default=0, server_default='0')
    seq_fonte_extracao = Column(Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao'), nullable=True)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


class DocumentoPagar(Base):
    __tablename__ = 'fluxo_documento_pagar'
    __table_args__ = (
        Index('ux_fluxo_documento_pagar_chave', 'dat_posicao', 'cod_orgao', 'cod_documento', 'cod_fonte',
              'cod_natureza', 'cod_credor', 'cod_complemento', unique=True),
        Index('ix_fluxo_documento_pagar_posicao', 'dat_posicao', 'ind_status'),
        Index('ix_fluxo_documento_pagar_documento', 'cod_orgao', 'cod_documento', 'dat_posicao'),
        CheckConstraint("cod_situacao IN ('D', 'E')", name='situacao'),
        CheckConstraint("ind_restos_a_pagar IN ('S', 'N')", name='restos'),
        CheckConstraint("ind_outra_conta IN ('S', 'N')", name='outra_conta'),
        CheckConstraint("cod_tipo_obrigacao IN ('O', 'D')", name='tipo_obrigacao'),
        CheckConstraint("num_mes_competencia IS NULL OR num_mes_competencia BETWEEN 1 AND 12",
                        name='mes_competencia'),
        CheckConstraint("(num_ano_competencia IS NULL) = (num_mes_competencia IS NULL)", name='competencia'),
    )

    seq_documento_pagar = Column(Integer, primary_key=True)
    dat_posicao = Column(Date, nullable=False)
    num_ano_exercicio = Column(Integer, nullable=False)
    cod_orgao = Column(Integer, ForeignKey('fluxo_orgao.cod_orgao'), nullable=False)
    cod_documento = Column(String(60), nullable=False)
    cod_fonte = Column(String(20), nullable=False, default='', server_default='')
    cod_natureza = Column(String(20), nullable=False, default='', server_default='')   # só dígitos
    cod_credor = Column(String(20), nullable=False, default='', server_default='')
    cod_complemento = Column(String(60), nullable=False, default='', server_default='')
    nom_credor = Column(String(150))
    dsc_item = Column(String(255))
    dat_emissao = Column(Date, nullable=False)
    dat_programacao = Column(Date, nullable=False)
    num_ano_competencia = Column(Integer)
    num_mes_competencia = Column(Integer)
    cod_classe_prioridade = Column(String(20))
    cod_situacao = Column(String(1), nullable=False, default='D', server_default='D')
    ind_restos_a_pagar = Column(String(1), nullable=False, default='N', server_default='N')
    cod_tipo_documento = Column(String(10))
    val_documento = Column(Numeric(18, 2), nullable=False)
    val_retencao = Column(Numeric(18, 2), nullable=False, default=0, server_default='0')
    cod_banco = Column(String(10))
    num_agencia = Column(String(20))
    num_conta = Column(String(30))
    ind_outra_conta = Column(String(1), nullable=False, default='N', server_default='N')
    #: classificação gravada na linha (44b); sem regra = não classificada → obrigatória
    seq_regra_classificacao = Column(Integer, ForeignKey('fluxo_regra_classe_obrigacao.seq_regra_classificacao',
                                                         name='fk_fluxo_documento_pagar_regra'), nullable=True)
    cod_tipo_obrigacao = Column(String(1), nullable=False, default='O', server_default='O')
    dsc_classe_obrigacao = Column(String(30), nullable=False, default='NAO_CLASSIFICADA',
                                  server_default='NAO_CLASSIFICADA')
    seq_fonte_extracao = Column(Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao'), nullable=True)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


class RegraClasseObrigacao(Base):
    """Regra de classificação obrigatória × discricionária (desembolso R30,
    CH-44b). Campo vazio = qualquer valor; a primeira regra ativa e vigente,
    pela ordem de avaliação, vence. Nunca excluída: inativada."""
    __tablename__ = 'fluxo_regra_classe_obrigacao'
    __table_args__ = (
        CheckConstraint("cod_tipo_obrigacao IN ('O', 'D')", name='tipo_obrigacao'),
        Index('ix_fluxo_regra_classe_obrigacao_ordem', 'ind_status', 'num_ordem_avaliacao'),
    )

    seq_regra_classificacao = Column(Integer, primary_key=True)
    dsc_regra = Column(String(300), nullable=False)
    cod_classe_prioridade = Column(String(20))
    #: dígitos e _ (qualquer dígito), comparada do início da natureza sem pontos
    txt_mascara_natureza = Column(String(20))
    cod_tipo_obrigacao = Column(String(1), nullable=False)
    dsc_classe_obrigacao = Column(String(30), nullable=False)
    num_prioridade = Column(Integer, nullable=False)
    num_ordem_avaliacao = Column(Integer, nullable=False)
    dat_inicio_vigencia = Column(Date, nullable=False)
    dat_fim_vigencia = Column(Date)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
