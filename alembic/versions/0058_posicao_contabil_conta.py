"""posição contábil por conta

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-12 01:00:00.000000

Change `registrar-posicao-contabil-por-conta` (saldo-por-fundo R28).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0058'
down_revision: Union[str, None] = '0057'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_posicao_contabil_conta',
        sa.Column('seq_posicao_contabil', sa.Integer(), nullable=False),
        sa.Column('dat_posicao', sa.Date(), nullable=False),
        sa.Column('cod_banco', sa.String(length=10), nullable=False),
        sa.Column('num_agencia', sa.String(length=20), nullable=False),
        sa.Column('num_conta', sa.String(length=30), nullable=False),
        sa.Column('cod_fonte', sa.String(length=20), nullable=False),
        sa.Column('cod_unidade_gestora', sa.String(length=20), nullable=False, server_default=''),
        sa.Column('sgl_unidade_gestora', sa.String(length=60), nullable=True),
        sa.Column('nom_conta', sa.String(length=300), nullable=True),
        sa.Column('nom_fonte', sa.String(length=300), nullable=True),
        sa.Column('val_conta_corrente', sa.Numeric(18, 2), nullable=False),
        sa.Column('val_aplicacao', sa.Numeric(18, 2), nullable=False),
        sa.Column('val_total', sa.Numeric(18, 2), nullable=False),
        sa.Column('seq_fonte_extracao', sa.Integer(), nullable=True),
        sa.Column('ind_status', sa.String(length=1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=True),
        sa.Column('dat_alteracao', sa.Date(), nullable=True),
        sa.Column('cod_pessoa_alteracao', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ['seq_fonte_extracao'], ['flc_fonte_extracao.seq_fonte_extracao'],
            name=op.f('fk_flc_posicao_contabil_conta_seq_fonte_extracao_flc_fonte_extracao')),
        sa.PrimaryKeyConstraint('seq_posicao_contabil', name=op.f('pk_flc_posicao_contabil_conta')),
    )
    op.create_index('ux_flc_posicao_contabil_chave', 'flc_posicao_contabil_conta',
                    ['dat_posicao', 'cod_banco', 'num_agencia', 'num_conta', 'cod_fonte',
                     'cod_unidade_gestora'], unique=True)
    op.create_index('ix_flc_posicao_contabil_data', 'flc_posicao_contabil_conta',
                    ['dat_posicao', 'ind_status'])


def downgrade() -> None:
    op.drop_index('ix_flc_posicao_contabil_data', table_name='flc_posicao_contabil_conta')
    op.drop_index('ux_flc_posicao_contabil_chave', table_name='flc_posicao_contabil_conta')
    op.drop_table('flc_posicao_contabil_conta')
