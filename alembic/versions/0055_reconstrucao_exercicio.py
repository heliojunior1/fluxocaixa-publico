"""reconstrução de exercício em andamento

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-11 18:00:00.000000

Change `avisar-exercicio-em-reconstrucao` (automacao-lancamentos R55).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0055'
down_revision: Union[str, None] = '0054'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_reconstrucao_exercicio',
        sa.Column('seq_reconstrucao_exercicio', sa.Integer(), nullable=False),
        sa.Column('num_ano_exercicio', sa.Integer(), nullable=False),
        sa.Column('cod_situacao', sa.String(length=1), nullable=False),
        sa.Column('dat_inicio', sa.DateTime(), nullable=False),
        sa.Column('dat_atividade', sa.DateTime(), nullable=False),
        sa.Column('dat_fim', sa.DateTime(), nullable=True),
        sa.Column('dsc_resultado', sa.String(length=500), nullable=True),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint('seq_reconstrucao_exercicio',
                                name=op.f('pk_flc_reconstrucao_exercicio')),
    )
    op.create_index('ux_flc_reconstrucao_exercicio_em_execucao', 'flc_reconstrucao_exercicio',
                    ['num_ano_exercicio'], unique=True,
                    sqlite_where=sa.text("cod_situacao = 'E'"),
                    postgresql_where=sa.text("cod_situacao = 'E'"))


def downgrade() -> None:
    op.drop_index('ux_flc_reconstrucao_exercicio_em_execucao',
                  table_name='flc_reconstrucao_exercicio')
    op.drop_table('flc_reconstrucao_exercicio')
