"""valor do evento da liberação (redução da parcela em aberto)

Revision ID: 0080
Revises: 0079
Create Date: 2026-12-15 03:00:00.000000

Change `anular-parcela-em-aberto-do-documento` (desembolso R66).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0080'
down_revision: Union[str, None] = '0079'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_liberacao_evento') as batch:
        batch.add_column(sa.Column('val_evento', sa.Numeric(18, 2)))


def downgrade() -> None:
    with op.batch_alter_table('flc_liberacao_evento') as batch:
        batch.drop_column('val_evento')
