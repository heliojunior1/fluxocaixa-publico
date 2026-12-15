"""retrato da trava do lote pelo caixa

Revision ID: 0077
Revises: 0076
Create Date: 2026-12-14 18:00:00.000000

Change `travar-lote-pelo-caixa` (desembolso R54–R57): componentes e limite
da trava gravados no registro e na aprovação do lote.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0077'
down_revision: Union[str, None] = '0076'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUNAS = (('dat_referencia_caixa', sa.Date), ('cod_tipo_posicao', lambda: sa.String(30)),
            ('val_caixa', lambda: sa.Numeric(18, 2)), ('val_teto', lambda: sa.Numeric(18, 2)),
            ('val_liberado_aberto', lambda: sa.Numeric(18, 2)), ('val_lotes_pendentes', lambda: sa.Numeric(18, 2)),
            ('val_obrigatorias_fora', lambda: sa.Numeric(18, 2)), ('val_limite', lambda: sa.Numeric(18, 2)))
_MOMENTOS = ('registro', 'aprovacao')


def upgrade() -> None:
    with op.batch_alter_table('flc_lote_documento') as batch:
        for momento in _MOMENTOS:
            for nome, tipo in _COLUNAS:
                batch.add_column(sa.Column(f'{nome}_{momento}', tipo()))


def downgrade() -> None:
    with op.batch_alter_table('flc_lote_documento') as batch:
        for momento in reversed(_MOMENTOS):
            for nome, _tipo in reversed(_COLUNAS):
                batch.drop_column(f'{nome}_{momento}')
