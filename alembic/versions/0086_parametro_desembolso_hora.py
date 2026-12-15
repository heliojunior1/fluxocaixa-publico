"""hora na trilha do parâmetro do desembolso

Revision ID: 0086
Revises: 0085
Create Date: 2026-12-15 12:00:00.000000

Change `fortalecer-segregacao-do-lote` (desembolso R103): quem ligou ou
desligou a segregação, com data E hora.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0086'
down_revision: Union[str, None] = '0085'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_parametro_desembolso') as batch:
        batch.add_column(sa.Column('dat_registro', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('flc_parametro_desembolso') as batch:
        batch.drop_column('dat_registro')
