"""lote de documentos a pagar: lote e itens com retrato

Revision ID: 0074
Revises: 0073
Create Date: 2026-12-14 06:00:00.000000

Change `registrar-e-editar-lote-de-documentos` (desembolso R38–R46): o lote
e os documentos dele, com o índice único parcial "um lote vivo por documento".
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0074'
down_revision: Union[str, None] = '0073'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_ITEM_LOTE = 'fk_flc_lote_documento_item_lote'   # o nome da convenção passa de 63 caracteres


def _auditoria():
    return [sa.Column('ind_status', sa.String(1), nullable=False),
            sa.Column('dat_inclusao', sa.Date(), nullable=False),
            sa.Column('cod_pessoa_inclusao', sa.Integer()),
            sa.Column('dat_alteracao', sa.Date()),
            sa.Column('cod_pessoa_alteracao', sa.Integer())]


def upgrade() -> None:
    op.create_table(
        'flc_lote_documento',
        sa.Column('seq_lote_documento', sa.Integer(), primary_key=True),
        sa.Column('dat_posicao', sa.Date(), nullable=False),
        sa.Column('num_ano_exercicio', sa.Integer(), nullable=False),
        sa.Column('dsc_finalidade', sa.String(1000), nullable=False),
        sa.Column('cod_situacao', sa.String(1), nullable=False, server_default='P'),
        sa.Column('cod_pessoa_aprovacao', sa.Integer()),
        sa.Column('dat_aprovacao', sa.DateTime()),
        sa.Column('cod_pessoa_encerramento', sa.Integer()),
        sa.Column('dat_encerramento', sa.DateTime()),
        sa.Column('dsc_justificativa_encerramento', sa.String(500)),
        *_auditoria(),
        sa.CheckConstraint("cod_situacao IN ('P', 'L', 'R', 'A')", name='situacao'),
    )
    op.create_index('ix_flc_lote_documento_situacao', 'flc_lote_documento', ['cod_situacao', 'dat_inclusao'])
    op.create_table(
        'flc_lote_documento_item',
        sa.Column('seq_lote_documento_item', sa.Integer(), primary_key=True),
        sa.Column('seq_lote_documento', sa.Integer(),
                  sa.ForeignKey('flc_lote_documento.seq_lote_documento', name=FK_ITEM_LOTE), nullable=False),
        sa.Column('cod_orgao', sa.Integer(), sa.ForeignKey('flc_orgao.cod_orgao'), nullable=False),
        sa.Column('cod_documento', sa.String(60), nullable=False),
        sa.Column('dat_posicao', sa.Date(), nullable=False),
        sa.Column('val_documento', sa.Numeric(18, 2), nullable=False),
        sa.Column('cod_fonte', sa.String(20), nullable=False, server_default=''),
        sa.Column('dat_programacao', sa.Date(), nullable=False),
        sa.Column('cod_tipo_obrigacao', sa.String(1), nullable=False),
        sa.Column('dsc_classe_obrigacao', sa.String(30), nullable=False),
        sa.Column('cod_situacao', sa.String(1), nullable=False, server_default='S'),
        sa.Column('ind_vivo', sa.String(1), nullable=False, server_default='N'),
        *_auditoria(),
        sa.CheckConstraint("cod_situacao IN ('S', 'L', 'A')", name='situacao'),
        sa.CheckConstraint("ind_vivo IN ('S', 'N')", name='vivo'),
        sa.CheckConstraint("cod_tipo_obrigacao IN ('O', 'D')", name='tipo_obrigacao'),
    )
    op.create_index('ux_flc_lote_documento_item_chave', 'flc_lote_documento_item',
                    ['seq_lote_documento', 'cod_orgao', 'cod_documento'], unique=True)
    op.create_index('ux_flc_lote_documento_item_vivo', 'flc_lote_documento_item', ['cod_orgao', 'cod_documento'],
                    unique=True, sqlite_where=sa.text("ind_vivo = 'S'"), postgresql_where=sa.text("ind_vivo = 'S'"))
    op.create_index('ix_flc_lote_documento_item_documento', 'flc_lote_documento_item',
                    ['cod_orgao', 'cod_documento'])


def downgrade() -> None:
    op.drop_index('ix_flc_lote_documento_item_documento', table_name='flc_lote_documento_item')
    op.drop_index('ux_flc_lote_documento_item_vivo', table_name='flc_lote_documento_item')
    op.drop_index('ux_flc_lote_documento_item_chave', table_name='flc_lote_documento_item')
    op.drop_table('flc_lote_documento_item')
    op.drop_index('ix_flc_lote_documento_situacao', table_name='flc_lote_documento')
    op.drop_table('flc_lote_documento')
