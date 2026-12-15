"""conferência das regras de alerta e ocorrências; fim do cadastro antigo

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-14 03:00:00.000000

Change `conferir-regras-e-registrar-ocorrencias` (alertas R11–R19): execução,
resultado por regra e ocorrência (índice único parcial: no máximo uma não
normalizada por regra, em SQLite e PostgreSQL, sem bloqueio de linha). O
cadastro antigo sai — `flc_alerta_gerado` só tinha demonstração e
`flc_alerta` foi convertido pela 0066. O downgrade recria as duas vazias.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0068'
down_revision: Union[str, None] = '0067'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_execucao_alerta',
        sa.Column('seq_execucao_alerta', sa.Integer(), primary_key=True),
        sa.Column('dat_conferencia', sa.Date(), nullable=False),
        sa.Column('cod_origem', sa.String(1), nullable=False),
        sa.Column('dat_inicio', sa.DateTime(), nullable=False),
        sa.Column('dat_fim', sa.DateTime()),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.CheckConstraint("cod_origem IN ('R', 'M')", name='origem'),
    )
    op.create_index('ix_flc_execucao_alerta_data', 'flc_execucao_alerta', ['dat_conferencia', 'cod_origem'])
    op.create_table(
        'flc_resultado_alerta',
        sa.Column('seq_resultado_alerta', sa.Integer(), primary_key=True),
        sa.Column('seq_execucao_alerta', sa.Integer(),
                  sa.ForeignKey('flc_execucao_alerta.seq_execucao_alerta'), nullable=False),
        sa.Column('seq_regra_alerta', sa.Integer(), sa.ForeignKey('flc_regra_alerta.seq_regra_alerta'),
                  nullable=False),
        sa.Column('cod_resultado', sa.String(20), nullable=False),
        sa.Column('val_apurado', sa.Numeric(18, 2)),
        sa.Column('val_referencia', sa.Numeric(18, 2)),
        sa.Column('dat_referencia', sa.Date()),
        sa.Column('txt_calculo', sa.String(2000)),
        sa.Column('txt_motivo', sa.String(1000)),
        sa.Column('dat_inclusao', sa.DateTime(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.CheckConstraint("cod_resultado IN ('VIOLADA', 'DENTRO_DO_LIMITE', 'SEM_DADO', 'ERRO')",
                           name='resultado'),
    )
    op.create_index('ix_flc_resultado_alerta_regra', 'flc_resultado_alerta', ['seq_regra_alerta', 'dat_inclusao'])
    op.create_table(
        'flc_ocorrencia_alerta',
        sa.Column('seq_ocorrencia_alerta', sa.Integer(), primary_key=True),
        sa.Column('seq_regra_alerta', sa.Integer(), sa.ForeignKey('flc_regra_alerta.seq_regra_alerta'),
                  nullable=False),
        sa.Column('cod_situacao', sa.String(1), nullable=False),
        sa.Column('num_severidade', sa.Integer(), nullable=False),
        sa.Column('val_apurado', sa.Numeric(18, 2)),
        sa.Column('val_referencia', sa.Numeric(18, 2)),
        sa.Column('dat_referencia', sa.Date()),
        sa.Column('txt_mensagem', sa.String(1000), nullable=False),
        sa.Column('txt_calculo', sa.String(2000)),
        sa.Column('dat_abertura', sa.DateTime(), nullable=False),
        sa.Column('dat_ultima_conferencia', sa.DateTime(), nullable=False),
        sa.Column('dat_ultimo_aviso', sa.DateTime()),
        sa.Column('dat_reconhecimento', sa.DateTime()),
        sa.Column('cod_pessoa_reconhecimento', sa.Integer()),
        sa.Column('dsc_providencia', sa.String(1000)),
        sa.Column('dat_normalizacao', sa.DateTime()),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.Column('cod_pessoa_alteracao', sa.Integer()),
        sa.CheckConstraint("cod_situacao IN ('A', 'R', 'N')", name='situacao'),
        sa.CheckConstraint('num_severidade BETWEEN 1 AND 3', name='severidade'),
    )
    op.create_index('ux_flc_ocorrencia_alerta_aberta', 'flc_ocorrencia_alerta', ['seq_regra_alerta'], unique=True,
                    sqlite_where=sa.text("cod_situacao <> 'N'"), postgresql_where=sa.text("cod_situacao <> 'N'"))
    op.create_index('ix_flc_ocorrencia_alerta_painel', 'flc_ocorrencia_alerta', ['cod_situacao', 'num_severidade'])
    op.drop_table('flc_alerta_gerado')
    op.drop_table('flc_alerta')


def downgrade() -> None:
    op.create_table(
        'flc_alerta',
        sa.Column('seq_alerta', sa.Integer(), nullable=False),
        sa.Column('nom_alerta', sa.String(length=255), nullable=False),
        sa.Column('metric', sa.String(length=20), nullable=False),
        sa.Column('seq_qualificador', sa.Integer(), nullable=True),
        sa.Column('logic', sa.String(length=20), nullable=False),
        sa.Column('valor', sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column('period', sa.String(length=20), nullable=True),
        sa.Column('emails', sa.String(length=255), nullable=True),
        sa.Column('notif_system', sa.String(length=1), nullable=True),
        sa.Column('notif_email', sa.String(length=1), nullable=True),
        sa.Column('ind_status', sa.String(length=1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=False),
        sa.Column('dat_alteracao', sa.Date(), nullable=True),
        sa.Column('cod_pessoa_alteracao', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['seq_qualificador'], ['flc_qualificador.seq_qualificador'],
                                name=op.f('fk_flc_alerta_seq_qualificador_flc_qualificador')),
        sa.PrimaryKeyConstraint('seq_alerta', name=op.f('pk_flc_alerta')),
    )
    op.create_table(
        'flc_alerta_gerado',
        sa.Column('seq_alerta_gerado', sa.Integer(), nullable=False),
        sa.Column('seq_alerta', sa.Integer(), nullable=True),
        sa.Column('dat_processamento', sa.Date(), nullable=True),
        sa.Column('dat_referencia', sa.Date(), nullable=False),
        sa.Column('valor_obtido', sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column('valor_esperado', sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column('mensagem', sa.Text(), nullable=False),
        sa.Column('categoria', sa.String(length=50), nullable=False),
        sa.Column('severidade', sa.String(length=20), nullable=True),
        sa.Column('ind_lido', sa.String(length=1), nullable=False),
        sa.Column('ind_resolvido', sa.String(length=1), nullable=False),
        sa.Column('dat_leitura', sa.DateTime(), nullable=True),
        sa.Column('dat_resolucao', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['seq_alerta'], ['flc_alerta.seq_alerta'],
                                name=op.f('fk_flc_alerta_gerado_seq_alerta_flc_alerta')),
        sa.PrimaryKeyConstraint('seq_alerta_gerado', name=op.f('pk_flc_alerta_gerado')),
    )
    op.drop_index('ix_flc_ocorrencia_alerta_painel', table_name='flc_ocorrencia_alerta')
    op.drop_index('ux_flc_ocorrencia_alerta_aberta', table_name='flc_ocorrencia_alerta')
    op.drop_table('flc_ocorrencia_alerta')
    op.drop_index('ix_flc_resultado_alerta_regra', table_name='flc_resultado_alerta')
    op.drop_table('flc_resultado_alerta')
    op.drop_index('ix_flc_execucao_alerta_data', table_name='flc_execucao_alerta')
    op.drop_table('flc_execucao_alerta')
