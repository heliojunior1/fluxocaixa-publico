"""repasse mensal consolidado

Revision ID: 0085
Revises: 0084
Create Date: 2026-12-14 23:30:00.000000

Change `consolidar-repasses-por-planilha` (desembolso R94–R96).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0085'
down_revision: Union[str, None] = '0084'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_REPASSE_BENEFICIARIO = 'fk_flc_repasse_mensal_beneficiario'
FK_REPASSE_FONTE = 'fk_flc_repasse_mensal_fonte'
_ATIVO = sa.text("ind_status = 'A'")


def upgrade() -> None:
    op.create_table(
        'flc_repasse_mensal',
        sa.Column('seq_repasse_mensal', sa.Integer(), primary_key=True),
        sa.Column('num_ano', sa.Integer(), nullable=False),
        sa.Column('num_mes', sa.Integer(), nullable=False),
        sa.Column('seq_beneficiario_repasse', sa.Integer(),
                  sa.ForeignKey('flc_beneficiario_repasse.seq_beneficiario_repasse', name=FK_REPASSE_BENEFICIARIO),
                  nullable=False),
        sa.Column('val_repasse', sa.Numeric(18, 2), nullable=False),
        sa.Column('cod_origem', sa.String(1), nullable=False),
        sa.Column('seq_fonte_extracao', sa.Integer(),
                  sa.ForeignKey('flc_fonte_extracao.seq_fonte_extracao', name=FK_REPASSE_FONTE)),
        sa.Column('ind_status', sa.String(1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.Column('dat_alteracao', sa.Date()),
        sa.Column('cod_pessoa_alteracao', sa.Integer()),
        sa.CheckConstraint("num_mes BETWEEN 1 AND 12", name='mes'),
        sa.CheckConstraint("cod_origem IN ('A', 'M')", name='origem'),
    )
    op.create_index('ux_flc_repasse_mensal_chave', 'flc_repasse_mensal',
                    ['num_ano', 'num_mes', 'seq_beneficiario_repasse'], unique=True,
                    sqlite_where=_ATIVO, postgresql_where=_ATIVO)


def downgrade() -> None:
    op.drop_index('ux_flc_repasse_mensal_chave', table_name='flc_repasse_mensal')
    op.drop_table('flc_repasse_mensal')
