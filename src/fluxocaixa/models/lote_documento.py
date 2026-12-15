"""Lote de documentos a pagar (desembolso R38–R46, CH-45a/45b).

O lote junta documentos da fila (qualquer órgão, fonte e classe) num pedido
de liberação com finalidade. Cada documento guarda um RETRATO da posição do
registro (valor total, fonte do primeiro item, programação, tipo e classe),
que a aprovação (45d) compara com a posição vigente.

Um documento fica em no máximo um lote VIVO (pendente ou liberado, item ativo
e não anulado). Como o índice parcial só enxerga a própria linha, a condição
é gravada no item (`ind_vivo`) por um único ponto do serviço
(`lote_documento_service._marcar_vivo`).
"""
from sqlalchemy import CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, text
from sqlalchemy.orm import relationship

from .base import Base
from ..utils import relogio

PENDENTE, LIBERADO, RECUSADO, ANULADO = 'P', 'L', 'R', 'A'
SITUACOES_LOTE = {PENDENTE: 'Pendente', LIBERADO: 'Liberado', RECUSADO: 'Recusado', ANULADO: 'Anulado'}
ITEM_SELECIONADO, ITEM_LIBERADO, ITEM_ANULADO = 'S', 'L', 'A'
FK_ITEM_LOTE = 'fk_fluxo_lote_documento_item_lote'   # o nome da convenção passa de 63 caracteres


class LoteDocumento(Base):
    __tablename__ = 'fluxo_lote_documento'
    __table_args__ = (
        CheckConstraint("cod_situacao IN ('P', 'L', 'R', 'A')", name='situacao'),
        Index('ix_fluxo_lote_documento_situacao', 'cod_situacao', 'dat_inclusao'),
    )

    seq_lote_documento = Column(Integer, primary_key=True)
    #: posição vigente no registro
    dat_posicao = Column(Date, nullable=False)
    num_ano_exercicio = Column(Integer, nullable=False)
    dsc_finalidade = Column(String(1000), nullable=False)
    cod_situacao = Column(String(1), nullable=False, default=PENDENTE, server_default=PENDENTE)
    cod_pessoa_aprovacao = Column(Integer)
    dat_aprovacao = Column(DateTime)
    #: recusa ou anulação total
    cod_pessoa_encerramento = Column(Integer)
    dat_encerramento = Column(DateTime)
    dsc_justificativa_encerramento = Column(String(500))
    #: desembolso R56 (CH-46a): retrato da trava pelo caixa no registro
    #: (regravado na inclusão e na retirada) e na aprovação; nulo antes da 46a
    dat_referencia_caixa_registro = Column(Date)
    cod_tipo_posicao_registro = Column(String(30))
    val_caixa_registro = Column(Numeric(18, 2))
    val_teto_registro = Column(Numeric(18, 2))
    val_liberado_aberto_registro = Column(Numeric(18, 2))
    val_lotes_pendentes_registro = Column(Numeric(18, 2))
    val_obrigatorias_fora_registro = Column(Numeric(18, 2))
    val_limite_registro = Column(Numeric(18, 2))
    dat_referencia_caixa_aprovacao = Column(Date)
    cod_tipo_posicao_aprovacao = Column(String(30))
    val_caixa_aprovacao = Column(Numeric(18, 2))
    val_teto_aprovacao = Column(Numeric(18, 2))
    val_liberado_aberto_aprovacao = Column(Numeric(18, 2))
    val_lotes_pendentes_aprovacao = Column(Numeric(18, 2))
    val_obrigatorias_fora_aprovacao = Column(Numeric(18, 2))
    val_limite_aprovacao = Column(Numeric(18, 2))
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    #: quem registrou o lote
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)

    itens = relationship('LoteDocumentoItem', back_populates='lote', order_by='LoteDocumentoItem.seq_lote_documento_item')


class LoteDocumentoItem(Base):
    __tablename__ = 'fluxo_lote_documento_item'
    __table_args__ = (
        CheckConstraint("cod_situacao IN ('S', 'L', 'A')", name='situacao'),
        CheckConstraint("ind_vivo IN ('S', 'N')", name='vivo'),
        CheckConstraint("cod_tipo_obrigacao IN ('O', 'D')", name='tipo_obrigacao'),
        Index('ux_fluxo_lote_documento_item_chave', 'seq_lote_documento', 'cod_orgao', 'cod_documento', unique=True),
        Index('ux_fluxo_lote_documento_item_vivo', 'cod_orgao', 'cod_documento', unique=True,
              sqlite_where=text("ind_vivo = 'S'"), postgresql_where=text("ind_vivo = 'S'")),
        Index('ix_fluxo_lote_documento_item_documento', 'cod_orgao', 'cod_documento'),
    )

    seq_lote_documento_item = Column(Integer, primary_key=True)
    seq_lote_documento = Column(Integer, ForeignKey('fluxo_lote_documento.seq_lote_documento', name=FK_ITEM_LOTE),
                                nullable=False)
    cod_orgao = Column(Integer, ForeignKey('fluxo_orgao.cod_orgao'), nullable=False)
    cod_documento = Column(String(60), nullable=False)
    #: posição de onde o retrato foi tirado (muda se o item for reincluído)
    dat_posicao = Column(Date, nullable=False)
    val_documento = Column(Numeric(18, 2), nullable=False)
    cod_fonte = Column(String(20), nullable=False, default='', server_default='')
    dat_programacao = Column(Date, nullable=False)
    cod_tipo_obrigacao = Column(String(1), nullable=False)
    dsc_classe_obrigacao = Column(String(30), nullable=False)
    cod_situacao = Column(String(1), nullable=False, default=ITEM_SELECIONADO, server_default=ITEM_SELECIONADO)
    ind_vivo = Column(String(1), nullable=False, default='N', server_default='N')
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)

    lote = relationship('LoteDocumento', back_populates='itens')
