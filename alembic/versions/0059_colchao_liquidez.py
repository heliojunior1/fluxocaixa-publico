"""colchão mínimo de liquidez com data de referência

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-12 12:00:00.000000

Change `projetar-liquidez-e-colchao-no-dfc` (relatorios R28): o colchão
geral do caixa reaproveita `flc_parametro_desembolso` (parâmetro
`COLCHAO_LIQUIDEZ`) e ganha a data de referência; o histórico fica ativo.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0059'
down_revision: Union[str, None] = '0058'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_parametro_desembolso') as batch:
        batch.add_column(sa.Column('dat_referencia', sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('flc_parametro_desembolso') as batch:
        batch.drop_column('dat_referencia')
