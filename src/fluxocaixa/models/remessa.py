"""Arquivo de remessa do lote liberado (desembolso R69–R73; CH-47b).

- `LayoutRemessa`: o layout configurável (um ativo por vez; alterar = inativar
  e incluir, como os parâmetros).
- `RemessaLote`: uma versão da remessa do lote (modo, retrato do layout da
  APROVAÇÃO e SHA-256 do conteúdo). Uma ativa por lote; trocar de modo grava
  outra versão e inativa a anterior.
- `RemessaLoteLinha`: uma linha do arquivo, já renderizada (`json_celulas`),
  com os valores do catálogo (`json_campos`, base do reagrupamento) e a
  situação: G gerada, X arquivo baixado, C confirmada, E expirada (47c),
  A anulada.
- `RemessaLoteLinhaItem`: linha × item do lote, com a parte do valor (a linha
  agrupada cobre vários documentos).

O arquivo NÃO é guardado em bytes: o download remonta das linhas e confere o
hash (o XLSX do openpyxl não é reprodutível byte a byte).
"""
from sqlalchemy import CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, text
from sqlalchemy.orm import relationship

from .base import Base
from ..utils import relogio

GERADA, BAIXADA, CONFIRMADA, EXPIRADA, ANULADA = 'G', 'X', 'C', 'E', 'A'
SITUACOES_LINHA = {GERADA: 'gerada', BAIXADA: 'arquivo baixado', CONFIRMADA: 'confirmada', EXPIRADA: 'expirada',
                   ANULADA: 'anulada'}
# os nomes da convenção passam de 63 caracteres
FK_REMESSA_LOTE = 'fk_fluxo_remessa_lote_lote'
FK_LINHA_REMESSA = 'fk_fluxo_remessa_lote_linha_remessa'
FK_LINHA_LOTE = 'fk_fluxo_remessa_lote_linha_lote'
FK_ITEM_LINHA = 'fk_fluxo_remessa_lote_linha_item_linha'
FK_ITEM_LOTE_ITEM = 'fk_fluxo_remessa_lote_linha_item_item'
_ATIVO = "ind_status = 'A'"


class LayoutRemessa(Base):
    __tablename__ = 'fluxo_layout_remessa'
    __table_args__ = (
        CheckConstraint("cod_modo_padrao IN ('I', 'A')", name='modo'),
        CheckConstraint("ind_cabecalho IN ('S', 'N')", name='cabecalho'),
        Index('ux_fluxo_layout_remessa_ativo', 'ind_status', unique=True,
              sqlite_where=text(_ATIVO), postgresql_where=text(_ATIVO)),
    )

    seq_layout_remessa = Column(Integer, primary_key=True)
    nom_layout = Column(String(100), nullable=False)
    nom_aba = Column(String(31), nullable=False)
    ind_cabecalho = Column(String(1), nullable=False, default='S', server_default='S')
    cod_modo_padrao = Column(String(1), nullable=False, default='I', server_default='I')
    json_colunas = Column(Text, nullable=False)
    json_agrupamento = Column(Text, nullable=False)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)


class RemessaLote(Base):
    __tablename__ = 'fluxo_remessa_lote'
    __table_args__ = (
        CheckConstraint("cod_modo IN ('I', 'A')", name='modo'),
        Index('ux_fluxo_remessa_lote_versao', 'seq_lote_documento', 'num_versao', unique=True),
        Index('ux_fluxo_remessa_lote_ativa', 'seq_lote_documento', unique=True,
              sqlite_where=text(_ATIVO), postgresql_where=text(_ATIVO)),
    )

    seq_remessa_lote = Column(Integer, primary_key=True)
    seq_lote_documento = Column(Integer, ForeignKey('fluxo_lote_documento.seq_lote_documento', name=FK_REMESSA_LOTE),
                                nullable=False)
    num_versao = Column(Integer, nullable=False)
    cod_modo = Column(String(1), nullable=False)
    json_layout = Column(Text, nullable=False)
    txt_hash = Column(String(64), nullable=False)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(DateTime, default=relogio.agora, nullable=False)
    cod_pessoa_inclusao = Column(Integer)

    linhas = relationship('RemessaLoteLinha', back_populates='remessa', order_by='RemessaLoteLinha.num_ordem')


class RemessaLoteLinha(Base):
    __tablename__ = 'fluxo_remessa_lote_linha'
    __table_args__ = (
        CheckConstraint("cod_situacao IN ('G', 'X', 'C', 'E', 'A')", name='situacao'),
        CheckConstraint("ind_truncada IN ('S', 'N')", name='truncada'),
        # a ordem nunca se repete no lote, entre todas as versões
        Index('ux_fluxo_remessa_lote_linha_ordem', 'seq_lote_documento', 'num_ordem', unique=True),
        Index('ix_fluxo_remessa_lote_linha_remessa', 'seq_remessa_lote'),
    )

    seq_remessa_lote_linha = Column(Integer, primary_key=True)
    seq_remessa_lote = Column(Integer, ForeignKey('fluxo_remessa_lote.seq_remessa_lote', name=FK_LINHA_REMESSA),
                              nullable=False)
    seq_lote_documento = Column(Integer, ForeignKey('fluxo_lote_documento.seq_lote_documento', name=FK_LINHA_LOTE),
                                nullable=False)
    num_ordem = Column(Integer, nullable=False)
    cod_situacao = Column(String(1), nullable=False, default=GERADA, server_default=GERADA)
    val_linha = Column(Numeric(18, 2), nullable=False)
    json_campos = Column(Text, nullable=False)
    json_celulas = Column(Text, nullable=False)
    ind_truncada = Column(String(1), nullable=False, default='N', server_default='N')
    dat_exportacao = Column(DateTime)
    cod_pessoa_exportacao = Column(Integer)
    # CH-47c: confirmação pela origem e expiração pelo prazo
    cod_registro_origem = Column(String(60))
    dat_registro_origem = Column(Date)
    dat_confirmacao = Column(DateTime)
    dat_expiracao = Column(Date)

    remessa = relationship('RemessaLote', back_populates='linhas')
    itens = relationship('RemessaLoteLinhaItem', back_populates='linha',
                         order_by='RemessaLoteLinhaItem.seq_remessa_lote_linha_item')


class RemessaLoteLinhaItem(Base):
    __tablename__ = 'fluxo_remessa_lote_linha_item'
    __table_args__ = (
        Index('ix_fluxo_remessa_lote_linha_item_linha', 'seq_remessa_lote_linha'),
        Index('ix_fluxo_remessa_lote_linha_item_item', 'seq_lote_documento_item'),
    )

    seq_remessa_lote_linha_item = Column(Integer, primary_key=True)
    seq_remessa_lote_linha = Column(Integer, ForeignKey('fluxo_remessa_lote_linha.seq_remessa_lote_linha',
                                                        name=FK_ITEM_LINHA), nullable=False)
    seq_lote_documento_item = Column(Integer, ForeignKey('fluxo_lote_documento_item.seq_lote_documento_item',
                                                         name=FK_ITEM_LOTE_ITEM), nullable=False)
    val_parte = Column(Numeric(18, 2), nullable=False)

    linha = relationship('RemessaLoteLinha', back_populates='itens')


FK_ORIGEM_LINHA = 'fk_fluxo_liberacao_origem_linha'
FK_ORIGEM_FONTE = 'fk_fluxo_liberacao_origem_fonte'


class LiberacaoOrigem(Base):
    """Liberação registrada na origem (extracao R44, desembolso R74/R76;
    CH-47c): gravada sempre, ligada à linha da remessa que confirmou ou
    sem ligação (registrada por fora do módulo)."""
    __tablename__ = 'fluxo_liberacao_origem'
    __table_args__ = (
        Index('ux_fluxo_liberacao_origem_chave', 'num_ano_exercicio', 'cod_orgao', 'cod_registro', 'cod_documento',
              unique=True, sqlite_where=text(_ATIVO), postgresql_where=text(_ATIVO)),
        Index('ix_fluxo_liberacao_origem_documento', 'cod_orgao', 'cod_documento'),
        CheckConstraint("ind_desconsiderado IN ('S', 'N')", name='desconsiderado'),
    )

    seq_liberacao_origem = Column(Integer, primary_key=True)
    num_ano_exercicio = Column(Integer, nullable=False)
    cod_orgao = Column(Integer, ForeignKey('fluxo_orgao.cod_orgao'), nullable=False)
    cod_documento = Column(String(60), nullable=False)
    cod_registro = Column(String(60), nullable=False)
    dat_registro = Column(Date, nullable=False)
    val_registro = Column(Numeric(18, 2), nullable=False)
    cod_fonte = Column(String(20))
    cod_classe_prioridade = Column(String(20))
    seq_remessa_lote_linha = Column(Integer, ForeignKey('fluxo_remessa_lote_linha.seq_remessa_lote_linha',
                                                        name=FK_ORIGEM_LINHA))
    seq_fonte_extracao = Column(Integer, ForeignKey('fluxo_fonte_extracao.seq_fonte_extracao', name=FK_ORIGEM_FONTE))
    # CH-48d: liberação estornada na origem — a marca fica na linha ATIVA (a
    # carga procura os ativos pela chave e reincluiria uma linha inativada)
    ind_desconsiderado = Column(String(1), nullable=False, default='N', server_default='N')
    dsc_justificativa_desconsiderado = Column(String(500))
    dat_desconsiderado = Column(Date)
    cod_pessoa_desconsiderado = Column(Integer)
    ind_status = Column(String(1), default='A', nullable=False)
    dat_inclusao = Column(Date, default=relogio.hoje, nullable=False)
    cod_pessoa_inclusao = Column(Integer)
    dat_alteracao = Column(Date)
    cod_pessoa_alteracao = Column(Integer)
