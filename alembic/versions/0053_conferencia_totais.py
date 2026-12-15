"""execução de mapeamento: conferência de totais da extração

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-11 12:00:00.000000

Change `conferir-totais-da-extracao` (extracao-configuravel R30, automacao-lancamentos R53):
a conferência é por FONTE e mês — a execução passa a aceitar fonte sem
mapeamento e guarda os dois totais.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0053'
down_revision: Union[str, None] = '0052'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_execucao_mapeamento') as batch:
        batch.alter_column('seq_mapeamento', existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column('seq_fonte_extracao', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('num_mes', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('val_total_origem', sa.Numeric(18, 2), nullable=True))
        batch.add_column(sa.Column('val_total_staging', sa.Numeric(18, 2), nullable=True))
        batch.create_foreign_key(
            op.f('fk_flc_execucao_mapeamento_seq_fonte_extracao_flc_fonte_extracao'),
            'flc_fonte_extracao', ['seq_fonte_extracao'], ['seq_fonte_extracao'])
        batch.create_index('ix_flc_execucao_mapeamento_conferencia',
                           ['cod_tipo_execucao', 'seq_fonte_extracao', 'num_ano_exercicio',
                            'num_mes'])


def downgrade() -> None:
    # conferência é rastro recalculável e não faz sentido sem fonte/mês/totais
    op.execute("DELETE FROM flc_execucao_mapeamento WHERE cod_tipo_execucao = 'CONFERENCIA' "
               "OR seq_mapeamento IS NULL")
    with op.batch_alter_table('flc_execucao_mapeamento') as batch:
        batch.drop_index('ix_flc_execucao_mapeamento_conferencia')
        batch.drop_constraint(
            op.f('fk_flc_execucao_mapeamento_seq_fonte_extracao_flc_fonte_extracao'),
            type_='foreignkey')
        batch.drop_column('val_total_staging')
        batch.drop_column('val_total_origem')
        batch.drop_column('num_mes')
        batch.drop_column('seq_fonte_extracao')
        batch.alter_column('seq_mapeamento', existing_type=sa.Integer(), nullable=False)
