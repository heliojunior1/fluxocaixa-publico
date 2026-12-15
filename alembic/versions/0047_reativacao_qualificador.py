"""reativação de qualificador no registro da inativação

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-11 00:30:00.000000

Change `reativar-qualificador` (cadastros-nucleo R39).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0047'
down_revision: Union[str, None] = '0046'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_inativacao_qualificador') as batch:
        batch.add_column(sa.Column('dat_reativacao', sa.DateTime(), nullable=True))
        batch.add_column(sa.Column('cod_pessoa_reativacao', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('json_reativacao', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('flc_inativacao_qualificador') as batch:
        batch.drop_column('json_reativacao')
        batch.drop_column('cod_pessoa_reativacao')
        batch.drop_column('dat_reativacao')
