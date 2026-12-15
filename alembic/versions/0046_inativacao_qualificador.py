"""registro da inativação de qualificador

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-10 23:00:00.000000

Change `inativar-qualificador-com-impacto-e-cascata` (cadastros-nucleo R4).
Inativações anteriores não têm registro (não se reconstrói o que não foi
guardado).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0046'
down_revision: Union[str, None] = '0045'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_inativacao_qualificador',
        sa.Column('seq_inativacao_qualificador', sa.Integer(), nullable=False),
        sa.Column('seq_qualificador', sa.Integer(), nullable=False),
        sa.Column('num_ano_exercicio', sa.Integer(), nullable=False),
        sa.Column('json_impacto', sa.JSON(), nullable=False),
        sa.Column('json_itens', sa.JSON(), nullable=False),
        sa.Column('json_lancamentos', sa.JSON(), nullable=False),
        sa.Column('dat_inativacao', sa.DateTime(), nullable=False),
        sa.Column('cod_pessoa_inativacao', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ['seq_qualificador'], ['flc_qualificador.seq_qualificador'],
            name=op.f('fk_flc_inativacao_qualificador_seq_qualificador_flc_qualificador')),
        sa.PrimaryKeyConstraint('seq_inativacao_qualificador',
                                name=op.f('pk_flc_inativacao_qualificador')),
    )


def downgrade() -> None:
    op.drop_table('flc_inativacao_qualificador')
