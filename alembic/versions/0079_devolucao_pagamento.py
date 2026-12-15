"""devolução de pagamento

Revision ID: 0079
Revises: 0078
Create Date: 2026-12-15 01:00:00.000000

Change `registrar-devolucoes-e-exibir-pago-por-lote` (desembolso R62, extracao R43).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0079'
down_revision: Union[str, None] = '0078'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_FK_FONTE = 'fk_flc_devolucao_pagamento_fonte'   # o nome da convenção passa de 63


def upgrade() -> None:
    op.create_table(
        'flc_devolucao_pagamento',
        sa.Column('seq_devolucao_pagamento', sa.Integer(), primary_key=True),
        sa.Column('cod_orgao', sa.Integer(), sa.ForeignKey('flc_orgao.cod_orgao'), nullable=False),
        sa.Column('cod_documento', sa.String(60), nullable=False),
        sa.Column('cod_documento_pagamento', sa.String(60)),
        sa.Column('dat_devolucao', sa.Date(), nullable=False),
        sa.Column('cod_tipo_devolucao', sa.String(30)),
        sa.Column('dsc_tipo_devolucao', sa.String(200)),
        sa.Column('val_devolucao', sa.Numeric(18, 2), nullable=False),
        sa.Column('seq_fonte_extracao', sa.Integer(),
                  sa.ForeignKey('flc_fonte_extracao.seq_fonte_extracao', name=_FK_FONTE)),
        sa.Column('ind_status', sa.String(1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.Column('dat_alteracao', sa.Date()),
        sa.Column('cod_pessoa_alteracao', sa.Integer()),
    )
    op.create_index('ux_flc_devolucao_pagamento_documento', 'flc_devolucao_pagamento', ['cod_orgao', 'cod_documento'],
                    unique=True, sqlite_where=sa.text("ind_status = 'A'"), postgresql_where=sa.text("ind_status = 'A'"))
    op.create_index('ix_flc_devolucao_pagamento_pagamento', 'flc_devolucao_pagamento',
                    ['cod_orgao', 'cod_documento_pagamento'])


def downgrade() -> None:
    op.drop_index('ix_flc_devolucao_pagamento_pagamento', table_name='flc_devolucao_pagamento')
    op.drop_index('ux_flc_devolucao_pagamento_documento', table_name='flc_devolucao_pagamento')
    op.drop_table('flc_devolucao_pagamento')
