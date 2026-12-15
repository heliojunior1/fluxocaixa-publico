"""exercício: data do fechamento, relatório do evento e recuperação

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-10 21:00:00.000000

Change `reabrir-exercicio-com-previa-e-recuperacao` (cadastros-nucleo R37).
Ano fechado antes desta migração fica com `dat_fechamento` nulo (não se
inventa data); a recuperação dele começa na data da reabertura.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0045'
down_revision: Union[str, None] = '0044'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_exercicio') as batch:
        batch.add_column(sa.Column('dat_fechamento', sa.Date(), nullable=True))
    with op.batch_alter_table('flc_exercicio_evento') as batch:
        batch.add_column(sa.Column('json_relatorio', sa.JSON(), nullable=True))
    op.create_table(
        'flc_recuperacao_exercicio',
        sa.Column('seq_recuperacao_exercicio', sa.Integer(), nullable=False),
        sa.Column('num_ano_exercicio', sa.Integer(), nullable=False),
        sa.Column('dat_inicio', sa.Date(), nullable=False),
        sa.Column('cod_situacao', sa.String(length=1), nullable=False),
        sa.Column('seq_exercicio_evento', sa.Integer(), nullable=True),
        sa.Column('dat_inicio_execucao', sa.DateTime(), nullable=True),
        sa.Column('dat_fim_execucao', sa.DateTime(), nullable=True),
        sa.Column('dsc_resultado', sa.String(length=2000), nullable=True),
        sa.Column('cod_pessoa_execucao', sa.Integer(), nullable=True),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ['seq_exercicio_evento'], ['flc_exercicio_evento.seq_exercicio_evento'],
            name=op.f('fk_flc_recuperacao_exercicio_seq_exercicio_evento_flc_exercicio_evento')),
        sa.PrimaryKeyConstraint('seq_recuperacao_exercicio',
                                name=op.f('pk_flc_recuperacao_exercicio')),
    )


def downgrade() -> None:
    op.drop_table('flc_recuperacao_exercicio')
    with op.batch_alter_table('flc_exercicio_evento') as batch:
        batch.drop_column('json_relatorio')
    with op.batch_alter_table('flc_exercicio') as batch:
        batch.drop_column('dat_fechamento')
