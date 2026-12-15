"""liberação gerada pelo lote de documentos

Revision ID: 0076
Revises: 0075
Create Date: 2026-12-14 14:00:00.000000

Change `aprovar-e-anular-lote-de-documentos` (desembolso R49–R53): a
liberação guarda o documento do lote que a gerou.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0076'
down_revision: Union[str, None] = '0075'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK = 'fk_flc_liberacao_lote_item'   # nome curto: o da convenção passa de 63 caracteres


def upgrade() -> None:
    with op.batch_alter_table('flc_liberacao') as batch:
        batch.add_column(sa.Column('seq_lote_documento_item', sa.Integer()))
        batch.create_foreign_key(FK, 'flc_lote_documento_item', ['seq_lote_documento_item'],
                                 ['seq_lote_documento_item'])
    op.create_index('ix_flc_liberacao_seq_lote_documento_item', 'flc_liberacao', ['seq_lote_documento_item'])


def downgrade() -> None:
    op.drop_index('ix_flc_liberacao_seq_lote_documento_item', table_name='flc_liberacao')
    with op.batch_alter_table('flc_liberacao') as batch:
        batch.drop_constraint(FK, type_='foreignkey')
        batch.drop_column('seq_lote_documento_item')
