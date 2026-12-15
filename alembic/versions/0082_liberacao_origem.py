"""liberações registradas na origem; confirmação e expiração da remessa

Revision ID: 0082
Revises: 0081
Create Date: 2026-12-15 07:00:00.000000

Change `confirmar-e-expirar-remessa` (extracao R44, desembolso R74–R77).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0082'
down_revision: Union[str, None] = '0081'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_ORIGEM_LINHA = 'fk_flc_liberacao_origem_linha'
FK_ORIGEM_FONTE = 'fk_flc_liberacao_origem_fonte'
_ATIVO = sa.text("ind_status = 'A'")


def upgrade() -> None:
    with op.batch_alter_table('flc_remessa_lote_linha') as batch:
        batch.add_column(sa.Column('cod_registro_origem', sa.String(60)))
        batch.add_column(sa.Column('dat_registro_origem', sa.Date()))
        batch.add_column(sa.Column('dat_confirmacao', sa.DateTime()))
        batch.add_column(sa.Column('dat_expiracao', sa.Date()))
    op.create_table(
        'flc_liberacao_origem',
        sa.Column('seq_liberacao_origem', sa.Integer(), primary_key=True),
        sa.Column('num_ano_exercicio', sa.Integer(), nullable=False),
        sa.Column('cod_orgao', sa.Integer(), sa.ForeignKey('flc_orgao.cod_orgao'), nullable=False),
        sa.Column('cod_documento', sa.String(60), nullable=False),
        sa.Column('cod_registro', sa.String(60), nullable=False),
        sa.Column('dat_registro', sa.Date(), nullable=False),
        sa.Column('val_registro', sa.Numeric(18, 2), nullable=False),
        sa.Column('cod_fonte', sa.String(20)),
        sa.Column('cod_classe_prioridade', sa.String(20)),
        sa.Column('seq_remessa_lote_linha', sa.Integer(),
                  sa.ForeignKey('flc_remessa_lote_linha.seq_remessa_lote_linha', name=FK_ORIGEM_LINHA)),
        sa.Column('seq_fonte_extracao', sa.Integer(),
                  sa.ForeignKey('flc_fonte_extracao.seq_fonte_extracao', name=FK_ORIGEM_FONTE)),
        sa.Column('ind_status', sa.String(1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.Column('dat_alteracao', sa.Date()),
        sa.Column('cod_pessoa_alteracao', sa.Integer()),
    )
    op.create_index('ux_flc_liberacao_origem_chave', 'flc_liberacao_origem',
                    ['num_ano_exercicio', 'cod_orgao', 'cod_registro', 'cod_documento'], unique=True,
                    sqlite_where=_ATIVO, postgresql_where=_ATIVO)
    op.create_index('ix_flc_liberacao_origem_documento', 'flc_liberacao_origem', ['cod_orgao', 'cod_documento'])


def downgrade() -> None:
    op.drop_index('ix_flc_liberacao_origem_documento', table_name='flc_liberacao_origem')
    op.drop_index('ux_flc_liberacao_origem_chave', table_name='flc_liberacao_origem')
    op.drop_table('flc_liberacao_origem')
    with op.batch_alter_table('flc_remessa_lote_linha') as batch:
        batch.drop_column('dat_expiracao')
        batch.drop_column('dat_confirmacao')
        batch.drop_column('dat_registro_origem')
        batch.drop_column('cod_registro_origem')
