"""fonte de extração: só dias sem saldo e defasagem da data do saldo

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-11 23:00:00.000000

Change `recuperar-dias-sem-saldo-e-defasagem-por-fonte` (extracao-configuravel R35).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0057'
down_revision: Union[str, None] = '0056'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_fonte_extracao') as batch:
        batch.add_column(sa.Column('ind_somente_dias_sem_saldo', sa.String(length=1),
                                   nullable=False, server_default='N'))
        batch.add_column(sa.Column('num_defasagem_dias', sa.Integer(), nullable=False,
                                   server_default='0'))


def downgrade() -> None:
    with op.batch_alter_table('flc_fonte_extracao') as batch:
        batch.drop_column('num_defasagem_dias')
        batch.drop_column('ind_somente_dias_sem_saldo')
