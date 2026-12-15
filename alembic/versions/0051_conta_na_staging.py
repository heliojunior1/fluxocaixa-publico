"""staging: banco, agência e conta trazidos pela linha

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-11 08:00:00.000000

Change `conta-de-destino-pela-linha` (automacao-lancamentos R48, extracao-configuravel R28).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0051'
down_revision: Union[str, None] = '0050'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_etl_staging') as batch:
        batch.add_column(sa.Column('cod_banco', sa.String(length=10), nullable=True))
        batch.add_column(sa.Column('num_agencia', sa.String(length=20), nullable=True))
        batch.add_column(sa.Column('num_conta', sa.String(length=30), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('flc_etl_staging') as batch:
        batch.drop_column('num_conta')
        batch.drop_column('num_agencia')
        batch.drop_column('cod_banco')
