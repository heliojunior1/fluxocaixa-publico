"""backtest agendado por execução, com todos os candidatos

Revision ID: 0063
Revises: 0062
Create Date: 2026-12-13 18:00:00.000000

Change `executar-backtest-em-segundo-plano` (previsao R44): o backtest deixa
de rodar dentro da requisição. A tabela global `flc_backtest_recomendacao`
NÃO é apagada (dado de instalação; remoção fica para depois) — só deixa de
ser lida e gravada.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0063'
down_revision: Union[str, None] = '0062'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_backtest_execucao',
        sa.Column('seq_backtest_execucao', sa.Integer(), primary_key=True),
        sa.Column('cod_situacao', sa.String(length=1), nullable=False),
        sa.Column('cod_tipo_lancamento', sa.String(length=1), nullable=False),
        sa.Column('txt_parametro', sa.Text(), nullable=False),
        sa.Column('txt_resultado', sa.Text(), nullable=True),
        sa.Column('dsc_mensagem', sa.String(length=4000), nullable=True),
        sa.Column('dat_inclusao', sa.DateTime(), nullable=False),
        sa.Column('dat_inicio', sa.DateTime(), nullable=True),
        sa.Column('dat_fim', sa.DateTime(), nullable=True),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=True),
        sa.CheckConstraint("cod_situacao IN ('P', 'E', 'C', 'X')", name='situacao'),
        sa.CheckConstraint("cod_tipo_lancamento IN ('C', 'D')", name='perna'),
    )
    op.create_table(
        'flc_backtest_candidato',
        sa.Column('seq_backtest_candidato', sa.Integer(), primary_key=True),
        sa.Column('seq_backtest_execucao', sa.Integer(),
                  sa.ForeignKey('flc_backtest_execucao.seq_backtest_execucao', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('seq_qualificador', sa.Integer(),
                  sa.ForeignKey('flc_qualificador.seq_qualificador', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('cod_rubrica_raiz', sa.Integer(), nullable=True),
        sa.Column('num_qualificador', sa.String(length=60), nullable=True),
        sa.Column('ind_folha', sa.String(length=1), nullable=False),
        sa.Column('cod_modelo', sa.String(length=30), nullable=False),
        sa.Column('val_wmape', sa.Numeric(18, 6), nullable=True),
        sa.Column('val_mape', sa.Numeric(18, 6), nullable=True),
        sa.Column('val_bias', sa.Numeric(18, 6), nullable=True),
        sa.Column('val_mae', sa.Numeric(18, 6), nullable=True),
        sa.Column('txt_anos', sa.Text(), nullable=True),
        sa.Column('ind_recomendado', sa.String(length=1), nullable=False),
        sa.CheckConstraint("ind_folha IN ('S', 'N')", name='folha'),
        sa.CheckConstraint("ind_recomendado IN ('S', 'N')", name='recomendado'),
        sa.UniqueConstraint('seq_backtest_execucao', 'seq_qualificador', 'cod_modelo',
                            name='ux_flc_backtest_candidato'),
    )
    op.create_index('ix_flc_backtest_execucao_situacao', 'flc_backtest_execucao',
                    ['cod_situacao'])
    op.create_index('ix_flc_backtest_candidato_execucao', 'flc_backtest_candidato',
                    ['seq_backtest_execucao'])


def downgrade() -> None:
    op.drop_index('ix_flc_backtest_candidato_execucao', table_name='flc_backtest_candidato')
    op.drop_index('ix_flc_backtest_execucao_situacao', table_name='flc_backtest_execucao')
    op.drop_table('flc_backtest_candidato')
    op.drop_table('flc_backtest_execucao')
