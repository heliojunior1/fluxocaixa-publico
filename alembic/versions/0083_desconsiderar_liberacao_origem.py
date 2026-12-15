"""marca de registro de liberação da origem desconsiderado

Revision ID: 0083
Revises: 0082
Create Date: 2026-12-15 09:00:00.000000

Change `listar-duplicidades-e-desconsiderar-registro` (desembolso R90–R91, extracao R45).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0083'
down_revision: Union[str, None] = '0082'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_liberacao_origem') as batch:
        batch.add_column(sa.Column('ind_desconsiderado', sa.String(1), nullable=False, server_default='N'))
        batch.add_column(sa.Column('dsc_justificativa_desconsiderado', sa.String(500)))
        batch.add_column(sa.Column('dat_desconsiderado', sa.Date()))
        batch.add_column(sa.Column('cod_pessoa_desconsiderado', sa.Integer()))
        batch.create_check_constraint('desconsiderado', "ind_desconsiderado IN ('S', 'N')")


def downgrade() -> None:
    with op.batch_alter_table('flc_liberacao_origem') as batch:
        batch.drop_constraint('desconsiderado', type_='check')
        batch.drop_column('cod_pessoa_desconsiderado')
        batch.drop_column('dat_desconsiderado')
        batch.drop_column('dsc_justificativa_desconsiderado')
        batch.drop_column('ind_desconsiderado')
