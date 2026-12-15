"""horários de repescagem da fonte de extração

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-11 20:00:00.000000

Change `repescar-fonte-sem-carga-no-dia` (extracao-configuravel R32).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0056'
down_revision: Union[str, None] = '0055'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_fonte_extracao') as batch:
        batch.add_column(sa.Column('txt_horarios_repescagem', sa.String(length=30), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('flc_fonte_extracao') as batch:
        batch.drop_column('txt_horarios_repescagem')
