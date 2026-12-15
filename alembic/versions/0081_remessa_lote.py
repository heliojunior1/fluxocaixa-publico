"""arquivo de remessa do lote liberado e layout

Revision ID: 0081
Revises: 0080
Create Date: 2026-12-15 05:00:00.000000

Change `gerar-remessa-do-lote-aprovado` (desembolso R69–R73).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0081'
down_revision: Union[str, None] = '0080'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# os nomes da convenção passam de 63 caracteres
FK_REMESSA_LOTE = 'fk_flc_remessa_lote_lote'
FK_LINHA_REMESSA = 'fk_flc_remessa_lote_linha_remessa'
FK_LINHA_LOTE = 'fk_flc_remessa_lote_linha_lote'
FK_ITEM_LINHA = 'fk_flc_remessa_lote_linha_item_linha'
FK_ITEM_LOTE_ITEM = 'fk_flc_remessa_lote_linha_item_item'
_ATIVO = sa.text("ind_status = 'A'")


def upgrade() -> None:
    op.create_table(
        'flc_layout_remessa',
        sa.Column('seq_layout_remessa', sa.Integer(), primary_key=True),
        sa.Column('nom_layout', sa.String(100), nullable=False),
        sa.Column('nom_aba', sa.String(31), nullable=False),
        sa.Column('ind_cabecalho', sa.String(1), nullable=False, server_default='S'),
        sa.Column('cod_modo_padrao', sa.String(1), nullable=False, server_default='I'),
        sa.Column('json_colunas', sa.Text(), nullable=False),
        sa.Column('json_agrupamento', sa.Text(), nullable=False),
        sa.Column('ind_status', sa.String(1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.Column('dat_alteracao', sa.Date()),
        sa.Column('cod_pessoa_alteracao', sa.Integer()),
        sa.CheckConstraint("cod_modo_padrao IN ('I', 'A')", name='modo'),
        sa.CheckConstraint("ind_cabecalho IN ('S', 'N')", name='cabecalho'),
    )
    op.create_index('ux_flc_layout_remessa_ativo', 'flc_layout_remessa', ['ind_status'], unique=True,
                    sqlite_where=_ATIVO, postgresql_where=_ATIVO)
    op.create_table(
        'flc_remessa_lote',
        sa.Column('seq_remessa_lote', sa.Integer(), primary_key=True),
        sa.Column('seq_lote_documento', sa.Integer(),
                  sa.ForeignKey('flc_lote_documento.seq_lote_documento', name=FK_REMESSA_LOTE), nullable=False),
        sa.Column('num_versao', sa.Integer(), nullable=False),
        sa.Column('cod_modo', sa.String(1), nullable=False),
        sa.Column('json_layout', sa.Text(), nullable=False),
        sa.Column('txt_hash', sa.String(64), nullable=False),
        sa.Column('ind_status', sa.String(1), nullable=False),
        sa.Column('dat_inclusao', sa.DateTime(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.CheckConstraint("cod_modo IN ('I', 'A')", name='modo'),
    )
    op.create_index('ux_flc_remessa_lote_versao', 'flc_remessa_lote', ['seq_lote_documento', 'num_versao'],
                    unique=True)
    op.create_index('ux_flc_remessa_lote_ativa', 'flc_remessa_lote', ['seq_lote_documento'], unique=True,
                    sqlite_where=_ATIVO, postgresql_where=_ATIVO)
    op.create_table(
        'flc_remessa_lote_linha',
        sa.Column('seq_remessa_lote_linha', sa.Integer(), primary_key=True),
        sa.Column('seq_remessa_lote', sa.Integer(),
                  sa.ForeignKey('flc_remessa_lote.seq_remessa_lote', name=FK_LINHA_REMESSA), nullable=False),
        sa.Column('seq_lote_documento', sa.Integer(),
                  sa.ForeignKey('flc_lote_documento.seq_lote_documento', name=FK_LINHA_LOTE), nullable=False),
        sa.Column('num_ordem', sa.Integer(), nullable=False),
        sa.Column('cod_situacao', sa.String(1), nullable=False, server_default='G'),
        sa.Column('val_linha', sa.Numeric(18, 2), nullable=False),
        sa.Column('json_campos', sa.Text(), nullable=False),
        sa.Column('json_celulas', sa.Text(), nullable=False),
        sa.Column('ind_truncada', sa.String(1), nullable=False, server_default='N'),
        sa.Column('dat_exportacao', sa.DateTime()),
        sa.Column('cod_pessoa_exportacao', sa.Integer()),
        sa.CheckConstraint("cod_situacao IN ('G', 'X', 'C', 'E', 'A')", name='situacao'),
        sa.CheckConstraint("ind_truncada IN ('S', 'N')", name='truncada'),
    )
    op.create_index('ux_flc_remessa_lote_linha_ordem', 'flc_remessa_lote_linha', ['seq_lote_documento', 'num_ordem'],
                    unique=True)
    op.create_index('ix_flc_remessa_lote_linha_remessa', 'flc_remessa_lote_linha', ['seq_remessa_lote'])
    op.create_table(
        'flc_remessa_lote_linha_item',
        sa.Column('seq_remessa_lote_linha_item', sa.Integer(), primary_key=True),
        sa.Column('seq_remessa_lote_linha', sa.Integer(),
                  sa.ForeignKey('flc_remessa_lote_linha.seq_remessa_lote_linha', name=FK_ITEM_LINHA), nullable=False),
        sa.Column('seq_lote_documento_item', sa.Integer(),
                  sa.ForeignKey('flc_lote_documento_item.seq_lote_documento_item', name=FK_ITEM_LOTE_ITEM),
                  nullable=False),
        sa.Column('val_parte', sa.Numeric(18, 2), nullable=False),
    )
    op.create_index('ix_flc_remessa_lote_linha_item_linha', 'flc_remessa_lote_linha_item', ['seq_remessa_lote_linha'])
    op.create_index('ix_flc_remessa_lote_linha_item_item', 'flc_remessa_lote_linha_item', ['seq_lote_documento_item'])


def downgrade() -> None:
    op.drop_index('ix_flc_remessa_lote_linha_item_item', table_name='flc_remessa_lote_linha_item')
    op.drop_index('ix_flc_remessa_lote_linha_item_linha', table_name='flc_remessa_lote_linha_item')
    op.drop_table('flc_remessa_lote_linha_item')
    op.drop_index('ix_flc_remessa_lote_linha_remessa', table_name='flc_remessa_lote_linha')
    op.drop_index('ux_flc_remessa_lote_linha_ordem', table_name='flc_remessa_lote_linha')
    op.drop_table('flc_remessa_lote_linha')
    op.drop_index('ux_flc_remessa_lote_ativa', table_name='flc_remessa_lote')
    op.drop_index('ux_flc_remessa_lote_versao', table_name='flc_remessa_lote')
    op.drop_table('flc_remessa_lote')
    op.drop_index('ux_flc_layout_remessa_ativo', table_name='flc_layout_remessa')
    op.drop_table('flc_layout_remessa')
