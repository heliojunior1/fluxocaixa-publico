"""pagamento ligado ao documento de origem e apropriação pelo documento

Revision ID: 0078
Revises: 0077
Create Date: 2026-12-14 21:00:00.000000

Change `apropriar-pagamento-pelo-documento` (desembolso R58–R60).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0078'
down_revision: Union[str, None] = '0077'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ONDE = "cod_documento IS NOT NULL AND ind_status = 'A'"


def upgrade() -> None:
    with op.batch_alter_table('flc_pagamento') as batch:
        batch.add_column(sa.Column('cod_documento', sa.String(60)))
        batch.add_column(sa.Column('cod_documento_origem', sa.String(60)))
        batch.add_column(sa.Column('dat_cancelamento', sa.Date()))
        batch.add_column(sa.Column('cod_documento_anulacao', sa.String(60)))
        batch.add_column(sa.Column('seq_fonte_extracao', sa.Integer()))
        batch.create_foreign_key('fk_flc_pagamento_seq_fonte_extracao_flc_fonte_extracao', 'flc_fonte_extracao',
                                 ['seq_fonte_extracao'], ['seq_fonte_extracao'])
    op.create_index('ux_flc_pagamento_documento', 'flc_pagamento', ['cod_orgao', 'cod_documento'], unique=True,
                    sqlite_where=sa.text(_ONDE), postgresql_where=sa.text(_ONDE))
    op.create_index('ix_flc_pagamento_documento_origem', 'flc_pagamento', ['cod_orgao', 'cod_documento_origem'])
    with op.batch_alter_table('flc_pagamento_liberacao') as batch:
        batch.add_column(sa.Column('cod_origem_evento', sa.String(1), nullable=False, server_default='M'))
        batch.create_check_constraint('origem_evento', "cod_origem_evento IN ('M', 'D')")


def downgrade() -> None:
    with op.batch_alter_table('flc_pagamento_liberacao') as batch:
        batch.drop_constraint('origem_evento', type_='check')
        batch.drop_column('cod_origem_evento')
    op.drop_index('ix_flc_pagamento_documento_origem', table_name='flc_pagamento')
    op.drop_index('ux_flc_pagamento_documento', table_name='flc_pagamento')
    with op.batch_alter_table('flc_pagamento') as batch:
        batch.drop_constraint('fk_flc_pagamento_seq_fonte_extracao_flc_fonte_extracao', type_='foreignkey')
        for coluna in ('seq_fonte_extracao', 'cod_documento_anulacao', 'dat_cancelamento', 'cod_documento_origem',
                       'cod_documento'):
            batch.drop_column(coluna)
