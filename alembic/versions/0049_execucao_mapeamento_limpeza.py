"""execução de mapeamento: tipo (processamento × limpeza) e qualificador

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-11 04:00:00.000000

Change `limpar-lancamentos-automaticos-orfaos` (automacao-lancamentos R15, R39–R40):
a limpeza de lançamentos automáticos de qualificador sem item ativo deixa uma
linha por qualificador (rastro da referência).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0049'
down_revision: Union[str, None] = '0048'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_execucao_mapeamento') as batch:
        batch.add_column(sa.Column('cod_tipo_execucao', sa.String(length=20), nullable=False,
                                   server_default='PROCESSAMENTO'))
        batch.add_column(sa.Column('seq_qualificador', sa.Integer(), nullable=True))
        batch.create_foreign_key(
            op.f('fk_flc_execucao_mapeamento_seq_qualificador_flc_qualificador'),
            'flc_qualificador', ['seq_qualificador'], ['seq_qualificador'])


def downgrade() -> None:
    with op.batch_alter_table('flc_execucao_mapeamento') as batch:
        batch.drop_constraint(
            op.f('fk_flc_execucao_mapeamento_seq_qualificador_flc_qualificador'),
            type_='foreignkey')
        batch.drop_column('seq_qualificador')
        batch.drop_column('cod_tipo_execucao')
