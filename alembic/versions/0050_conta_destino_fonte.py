"""fonte de extração: conta de destino dos lançamentos automáticos

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-11 06:00:00.000000

Change `definir-conta-de-destino-do-lancamento-automatico`
(automacao-lancamentos R46–R47, extracao-configuravel R27).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0050'
down_revision: Union[str, None] = '0049'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_fonte_extracao') as batch:
        batch.add_column(sa.Column('seq_conta_destino', sa.Integer(), nullable=True))
        batch.create_foreign_key(
            op.f('fk_flc_fonte_extracao_seq_conta_destino_flc_conta_bancaria'),
            'flc_conta_bancaria', ['seq_conta_destino'], ['seq_conta'])


def downgrade() -> None:
    with op.batch_alter_table('flc_fonte_extracao') as batch:
        batch.drop_constraint(
            op.f('fk_flc_fonte_extracao_seq_conta_destino_flc_conta_bancaria'),
            type_='foreignkey')
        batch.drop_column('seq_conta_destino')
