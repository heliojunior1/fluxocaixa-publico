"""série de entrada congelada na versão da previsão

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-12 23:00:00.000000

Change `congelar-serie-na-versao` (previsao R39): a versão guarda a série
histórica que alimentou o cálculo, por perna, raiz, ano e mês, marcando o mês
estimado pelo rateio do De/Para. Sem backfill: gravar hoje o realizado atual
como "congelado" seria falso.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0062'
down_revision: Union[str, None] = '0061'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_projecao_serie',
        sa.Column('seq_projecao_serie', sa.Integer(), primary_key=True),
        sa.Column('seq_projecao_versao', sa.Integer(),
                  sa.ForeignKey('flc_projecao_versao.seq_projecao_versao', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('cod_tipo', sa.String(length=1), nullable=False),
        sa.Column('cod_rubrica_raiz', sa.Integer(), nullable=False),
        sa.Column('seq_qualificador', sa.Integer(),
                  sa.ForeignKey('flc_qualificador.seq_qualificador', ondelete='SET NULL'), nullable=True),
        sa.Column('ano', sa.Integer(), nullable=False),
        sa.Column('mes', sa.Integer(), nullable=False),
        sa.Column('val_serie', sa.Numeric(18, 2), nullable=False),
        sa.Column('ind_estimado', sa.String(length=1), nullable=False, server_default='N'),
        sa.CheckConstraint("cod_tipo IN ('C', 'D')", name='tipo'),
        sa.CheckConstraint('mes BETWEEN 1 AND 12', name='mes'),
        sa.CheckConstraint("ind_estimado IN ('S', 'N')", name='estimado'),
        sa.UniqueConstraint('seq_projecao_versao', 'cod_tipo', 'cod_rubrica_raiz', 'ano', 'mes',
                            name='ux_flc_projecao_serie'),
    )


def downgrade() -> None:
    op.drop_table('flc_projecao_serie')
