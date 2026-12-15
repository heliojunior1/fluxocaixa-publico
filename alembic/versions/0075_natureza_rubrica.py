"""correspondência natureza da despesa → rubrica

Revision ID: 0075
Revises: 0074
Create Date: 2026-12-14 10:00:00.000000

Change `mapear-natureza-para-rubrica` (desembolso R47–R48).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0075'
down_revision: Union[str, None] = '0074'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_natureza_rubrica',
        sa.Column('seq_natureza_rubrica', sa.Integer(), primary_key=True),
        sa.Column('txt_mascara_natureza', sa.String(20), nullable=False),
        sa.Column('cod_rubrica_raiz', sa.Integer(), nullable=False),
        sa.Column('num_ordem_avaliacao', sa.Integer(), nullable=False),
        sa.Column('ind_status', sa.String(1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.Column('dat_alteracao', sa.Date()),
        sa.Column('cod_pessoa_alteracao', sa.Integer()),
    )
    op.create_index('ix_flc_natureza_rubrica_ordem', 'flc_natureza_rubrica', ['ind_status', 'num_ordem_avaliacao'])
    op.create_index('ux_flc_natureza_rubrica_mascara', 'flc_natureza_rubrica', ['txt_mascara_natureza'], unique=True,
                    sqlite_where=sa.text("ind_status = 'A'"), postgresql_where=sa.text("ind_status = 'A'"))


def downgrade() -> None:
    op.drop_index('ux_flc_natureza_rubrica_mascara', table_name='flc_natureza_rubrica')
    op.drop_index('ix_flc_natureza_rubrica_ordem', table_name='flc_natureza_rubrica')
    op.drop_table('flc_natureza_rubrica')
