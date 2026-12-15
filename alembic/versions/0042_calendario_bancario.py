"""calendário bancário: tabela de feriados

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-10 12:00:00.000000

Change `criar-calendario-bancario` (cadastros-nucleo R33). Só a tabela: a
carga dos feriados nacionais é feita pelo `seed_dominio` no boot (janela de
anos que anda com o relógio), idempotente e sem sobrescrever.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0042'
down_revision: Union[str, None] = '0041'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_feriado',
        sa.Column('seq_feriado', sa.Integer(), nullable=False),
        sa.Column('dat_feriado', sa.Date(), nullable=False),
        sa.Column('dsc_feriado', sa.String(length=100), nullable=False),
        sa.Column('cod_abrangencia', sa.String(length=1), nullable=False),
        sa.Column('ind_bancario', sa.String(length=1), nullable=False),
        sa.Column('ind_status', sa.String(length=1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=True),
        sa.Column('dat_alteracao', sa.Date(), nullable=True),
        sa.Column('cod_pessoa_alteracao', sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint('seq_feriado', name=op.f('pk_flc_feriado')),
    )
    op.create_index('ix_flc_feriado_dat_feriado', 'flc_feriado', ['dat_feriado'])


def downgrade() -> None:
    op.drop_index('ix_flc_feriado_dat_feriado', table_name='flc_feriado')
    op.drop_table('flc_feriado')
