"""método de previsão pela programação de desembolso no catálogo

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-13 23:00:00.000000

Change `prever-despesa-pela-programacao-de-desembolso` (previsao R47): a
sigla PROGRAMACAO (só despesa, ativa) entra no catálogo de métodos (R45).
Só dados — banco já montado recebe a sigla por aqui; o `seed_dominio` cobre
a montagem do zero.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0065'
down_revision: Union[str, None] = '0064'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text(
        "INSERT INTO flc_tipo_modelo_previsao (cod_sigla, dsc_tipo_modelo_previsao, "
        "cod_tipo_lancamento_aplicavel, ind_status) "
        "SELECT 'PROGRAMACAO', 'Programação de desembolso', 'D', 'A' "
        "WHERE NOT EXISTS (SELECT 1 FROM flc_tipo_modelo_previsao WHERE cod_sigla = 'PROGRAMACAO')"))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM flc_tipo_modelo_previsao WHERE cod_sigla = 'PROGRAMACAO'"))
