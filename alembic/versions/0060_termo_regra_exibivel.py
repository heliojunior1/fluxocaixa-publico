"""termo de regra exibível no detalhe dos lançamentos do DFC

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-12 18:00:00.000000

Change `detalhar-lancamentos-da-celula-do-dfc` (relatorios R30): o
dicionário de termos marca quais atributos da linha de staging aparecem no
detalhe dos lançamentos da célula do DFC.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0060'
down_revision: Union[str, None] = '0059'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_termo_regra') as batch:
        batch.add_column(sa.Column('ind_exibivel', sa.String(length=1), nullable=False,
                                   server_default='N'))


def downgrade() -> None:
    with op.batch_alter_table('flc_termo_regra') as batch:
        batch.drop_column('ind_exibivel')
