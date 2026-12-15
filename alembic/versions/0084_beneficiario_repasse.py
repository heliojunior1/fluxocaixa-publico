"""beneficiário de repasse

Revision ID: 0084
Revises: 0083
Create Date: 2026-12-14 23:00:00.000000

Change `cadastrar-beneficiarios-de-repasse` (desembolso R92–R93).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0084'
down_revision: Union[str, None] = '0083'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ATIVO = sa.text("ind_status = 'A'")


def upgrade() -> None:
    op.create_table(
        'flc_beneficiario_repasse',
        sa.Column('seq_beneficiario_repasse', sa.Integer(), primary_key=True),
        sa.Column('nom_beneficiario', sa.String(100), nullable=False),
        sa.Column('cod_orgao', sa.Integer(), sa.ForeignKey('flc_orgao.cod_orgao'), nullable=False),
        sa.Column('cod_rubrica_raiz', sa.Integer(), nullable=False),
        sa.Column('cod_grupo', sa.String(1), nullable=False),
        sa.Column('ind_referencia', sa.String(1), nullable=False, server_default='S'),
        sa.Column('ind_status', sa.String(1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.Column('dat_alteracao', sa.Date()),
        sa.Column('cod_pessoa_alteracao', sa.Integer()),
        sa.CheckConstraint("cod_grupo IN ('P', 'C', 'O')", name='grupo'),
        sa.CheckConstraint("ind_referencia IN ('S', 'N')", name='referencia'),
    )
    op.create_index('ux_flc_beneficiario_repasse_orgao', 'flc_beneficiario_repasse', ['cod_orgao'], unique=True,
                    sqlite_where=_ATIVO, postgresql_where=_ATIVO)
    op.create_index('ux_flc_beneficiario_repasse_rubrica', 'flc_beneficiario_repasse', ['cod_rubrica_raiz'],
                    unique=True, sqlite_where=_ATIVO, postgresql_where=_ATIVO)


def downgrade() -> None:
    op.drop_index('ux_flc_beneficiario_repasse_rubrica', table_name='flc_beneficiario_repasse')
    op.drop_index('ux_flc_beneficiario_repasse_orgao', table_name='flc_beneficiario_repasse')
    op.drop_table('flc_beneficiario_repasse')
