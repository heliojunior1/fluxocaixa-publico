"""anulação de documento: tabela por chave, documento na staging, marca no lançamento

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-11 14:00:00.000000

Change `registrar-anulacao-de-documento` (extracao-configuravel R31, automacao-lancamentos R54).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0054'
down_revision: Union[str, None] = '0053'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_anulacao_documento',
        sa.Column('seq_anulacao_documento', sa.Integer(), nullable=False),
        sa.Column('seq_sistema_origem', sa.Integer(), nullable=False),
        sa.Column('num_ano_exercicio', sa.Integer(), nullable=False),
        sa.Column('cod_documento', sa.String(length=60), nullable=False),
        sa.Column('cod_documento_anulacao', sa.String(length=60), nullable=False),
        sa.Column('dat_cancelamento', sa.Date(), nullable=False),
        sa.Column('seq_fonte_extracao', sa.Integer(), nullable=True),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['seq_sistema_origem'], ['flc_sistema_origem.seq_sistema_origem'],
                                name=op.f('fk_flc_anulacao_documento_seq_sistema_origem_flc_sistema_origem')),
        sa.ForeignKeyConstraint(['seq_fonte_extracao'], ['flc_fonte_extracao.seq_fonte_extracao'],
                                name=op.f('fk_flc_anulacao_documento_seq_fonte_extracao_flc_fonte_extracao')),
        sa.PrimaryKeyConstraint('seq_anulacao_documento', name=op.f('pk_flc_anulacao_documento')),
        sa.UniqueConstraint('seq_sistema_origem', 'num_ano_exercicio', 'cod_documento',
                            name=op.f('uq_flc_anulacao_documento_seq_sistema_origem')),
    )
    with op.batch_alter_table('flc_etl_staging') as batch:
        batch.add_column(sa.Column('cod_documento', sa.String(length=60), nullable=True))
        batch.create_index('ix_flc_etl_staging_documento', ['num_ano_exercicio', 'cod_documento'])
    with op.batch_alter_table('flc_lancamento') as batch:
        batch.add_column(sa.Column('cod_documento_anulacao', sa.String(length=60), nullable=True))
        batch.add_column(sa.Column('dat_cancelamento', sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('flc_lancamento') as batch:
        batch.drop_column('dat_cancelamento')
        batch.drop_column('cod_documento_anulacao')
    with op.batch_alter_table('flc_etl_staging') as batch:
        batch.drop_index('ix_flc_etl_staging_documento')
        batch.drop_column('cod_documento')
    op.drop_table('flc_anulacao_documento')
