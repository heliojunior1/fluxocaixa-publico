"""notificação das ocorrências de alerta por e-mail

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-14 04:00:00.000000

Change `notificar-ocorrencias-por-email` (alertas R20–R24): fila de
notificação, uma linha por destinatário, com situação, tentativas e erro.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0069'
down_revision: Union[str, None] = '0068'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'flc_notificacao_alerta',
        sa.Column('seq_notificacao_alerta', sa.Integer(), primary_key=True),
        sa.Column('seq_ocorrencia_alerta', sa.Integer(),
                  sa.ForeignKey('flc_ocorrencia_alerta.seq_ocorrencia_alerta'), nullable=False),
        sa.Column('cod_motivo', sa.String(1), nullable=False),
        sa.Column('txt_email', sa.String(254), nullable=False),
        sa.Column('txt_assunto', sa.String(200), nullable=False),
        sa.Column('cod_situacao', sa.String(12), nullable=False),
        sa.Column('num_tentativas', sa.Integer(), nullable=False),
        sa.Column('txt_erro', sa.String(500)),
        sa.Column('dat_envio', sa.DateTime()),
        sa.Column('dat_inclusao', sa.DateTime(), nullable=False),
        sa.CheckConstraint("cod_motivo IN ('N', 'C', 'Z')", name='motivo'),
        sa.CheckConstraint("cod_situacao IN ('PENDENTE', 'ENVIADA', 'FALHOU', 'DESISTIDA', 'NAO_ENVIADA')",
                           name='situacao'),
    )
    op.create_index('ix_flc_notificacao_alerta_situacao', 'flc_notificacao_alerta', ['cod_situacao'])
    op.create_index('ix_flc_notificacao_alerta_ocorrencia', 'flc_notificacao_alerta', ['seq_ocorrencia_alerta'])


def downgrade() -> None:
    op.drop_index('ix_flc_notificacao_alerta_ocorrencia', table_name='flc_notificacao_alerta')
    op.drop_index('ix_flc_notificacao_alerta_situacao', table_name='flc_notificacao_alerta')
    op.drop_table('flc_notificacao_alerta')
