"""filtro reutilizável de regra

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-11 02:00:00.000000

Change `criar-filtros-reutilizaveis-de-regra` (automacao-lancamentos R23–R27).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0048'
down_revision: Union[str, None] = '0047'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_filtro_regra',
        sa.Column('seq_filtro_regra', sa.Integer(), nullable=False),
        sa.Column('dsc_filtro', sa.String(length=255), nullable=False),
        sa.Column('txt_filtro', sa.String(length=2000), nullable=False),
        sa.Column('ind_status', sa.String(length=1), nullable=False),
        sa.Column('num_versao_regra', sa.Integer(), nullable=False),
        sa.Column('dat_alteracao_regra', sa.Date(), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=True),
        sa.Column('dat_alteracao', sa.Date(), nullable=True),
        sa.Column('cod_pessoa_alteracao', sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint('seq_filtro_regra', name=op.f('pk_flc_filtro_regra')),
    )


def downgrade() -> None:
    op.drop_table('flc_filtro_regra')
