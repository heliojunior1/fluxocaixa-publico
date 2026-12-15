"""conta bancária: data de inativação e número anterior

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-10 15:00:00.000000

Change `inativar-conta-com-data-preservando-historico` (cadastros-nucleo
R22/R34). A conta vale até a véspera da data de inativação.

Conta já inativa ganha a data da última alteração — pela regra antiga, a
alteração que a inativou, e ela não tinha saldo ativo, então nenhum histórico
some — ou a de inclusão, ou a data corrente. Só depois disso o CHECK de
coerência (ativa ⇔ sem data) é criado.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from fluxocaixa.utils import relogio

revision: str = '0043'
down_revision: Union[str, None] = '0042'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('flc_conta_bancaria') as batch:
        batch.add_column(sa.Column('dat_inativacao', sa.Date(), nullable=True))
        batch.add_column(sa.Column('num_conta_anterior', sa.String(length=30), nullable=True))

    op.execute(sa.text(
        "UPDATE flc_conta_bancaria "
        "SET dat_inativacao = COALESCE(dat_alteracao, dat_inclusao, :hoje) "
        "WHERE ind_status = 'I'"
    ).bindparams(hoje=relogio.hoje()))

    with op.batch_alter_table('flc_conta_bancaria') as batch:
        batch.create_check_constraint(
            'inativacao_coerente',
            "(ind_status = 'A' AND dat_inativacao IS NULL) OR "
            "(ind_status = 'I' AND dat_inativacao IS NOT NULL)")


def downgrade() -> None:
    with op.batch_alter_table('flc_conta_bancaria') as batch:
        batch.drop_constraint('inativacao_coerente', type_='check')
        batch.drop_column('num_conta_anterior')
        batch.drop_column('dat_inativacao')
