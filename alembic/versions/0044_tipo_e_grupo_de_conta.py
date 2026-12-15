"""tipo e grupo de conta bancária

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-10 18:00:00.000000

Change `classificar-contas-por-tipo-e-grupo` (cadastros-nucleo R35). Só a
estrutura: os tipos genéricos são carga do boot (`seed_dominio`), que nunca
altera o que o ente mudou. Conta existente fica "não classificada".
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0044'
down_revision: Union[str, None] = '0043'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _auditoria():
    return [
        sa.Column('ind_status', sa.String(length=1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=True),
        sa.Column('dat_alteracao', sa.Date(), nullable=True),
        sa.Column('cod_pessoa_alteracao', sa.Integer(), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        'flc_tipo_conta_bancaria',
        sa.Column('seq_tipo_conta', sa.Integer(), nullable=False),
        sa.Column('txt_sigla', sa.String(length=30), nullable=False),
        sa.Column('dsc_tipo_conta', sa.String(length=100), nullable=False),
        *_auditoria(),
        sa.PrimaryKeyConstraint('seq_tipo_conta', name=op.f('pk_flc_tipo_conta_bancaria')),
        sa.UniqueConstraint('txt_sigla', name=op.f('uq_flc_tipo_conta_bancaria_txt_sigla')),
    )
    op.create_table(
        'flc_grupo_conta',
        sa.Column('seq_grupo_conta', sa.Integer(), nullable=False),
        sa.Column('txt_sigla', sa.String(length=30), nullable=False),
        sa.Column('dsc_grupo_conta', sa.String(length=100), nullable=False),
        sa.Column('ind_padrao_dfc', sa.String(length=1), nullable=False),
        *_auditoria(),
        sa.PrimaryKeyConstraint('seq_grupo_conta', name=op.f('pk_flc_grupo_conta')),
        sa.UniqueConstraint('txt_sigla', name=op.f('uq_flc_grupo_conta_txt_sigla')),
    )
    # um só padrão do DFC, garantido no banco (índice único parcial)
    op.create_index('ux_flc_grupo_conta_padrao_dfc', 'flc_grupo_conta', ['ind_padrao_dfc'],
                    unique=True, sqlite_where=sa.text("ind_padrao_dfc = 'S'"),
                    postgresql_where=sa.text("ind_padrao_dfc = 'S'"))
    op.create_table(
        'flc_grupo_conta_conta',
        sa.Column('seq_grupo_conta_conta', sa.Integer(), nullable=False),
        sa.Column('seq_grupo_conta', sa.Integer(), nullable=False),
        sa.Column('seq_conta', sa.Integer(), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ['seq_grupo_conta'], ['flc_grupo_conta.seq_grupo_conta'],
            name=op.f('fk_flc_grupo_conta_conta_seq_grupo_conta_flc_grupo_conta')),
        sa.ForeignKeyConstraint(
            ['seq_conta'], ['flc_conta_bancaria.seq_conta'],
            name=op.f('fk_flc_grupo_conta_conta_seq_conta_flc_conta_bancaria')),
        sa.PrimaryKeyConstraint('seq_grupo_conta_conta', name=op.f('pk_flc_grupo_conta_conta')),
        sa.UniqueConstraint('seq_grupo_conta', 'seq_conta',
                            name=op.f('uq_flc_grupo_conta_conta_seq_grupo_conta')),
    )
    with op.batch_alter_table('flc_conta_bancaria') as batch:
        batch.add_column(sa.Column('seq_tipo_conta', sa.Integer(), nullable=True))
        batch.create_foreign_key(
            op.f('fk_flc_conta_bancaria_seq_tipo_conta_flc_tipo_conta_bancaria'),
            'flc_tipo_conta_bancaria', ['seq_tipo_conta'], ['seq_tipo_conta'])


def downgrade() -> None:
    with op.batch_alter_table('flc_conta_bancaria') as batch:
        batch.drop_constraint(
            op.f('fk_flc_conta_bancaria_seq_tipo_conta_flc_tipo_conta_bancaria'),
            type_='foreignkey')
        batch.drop_column('seq_tipo_conta')
    op.drop_table('flc_grupo_conta_conta')
    op.drop_index('ux_flc_grupo_conta_padrao_dfc', table_name='flc_grupo_conta')
    op.drop_table('flc_grupo_conta')
    op.drop_table('flc_tipo_conta_bancaria')
