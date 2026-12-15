"""indicador "Dias desde a última carga" no catálogo do motor de alertas

Revision ID: 0071
Revises: 0070
Create Date: 2026-12-13 23:30:00.000000

Change `monitorar-saude-das-cargas` (alertas R27, extracao R38): o código
DEFASAGEM entra no catálogo (se já existir, fica) e o saldo ganha o índice
(sistema de origem, data) da última data do dado por fonte. A regra padrão
por fonte é do seed de domínio e da criação da fonte. O downgrade tira o
índice e o código se nenhuma regra o usa.
"""
import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from fluxocaixa.utils import relogio

revision: str = '0071'
down_revision: Union[str, None] = '0070'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

log = logging.getLogger('alembic.runtime.migration')

DEFASAGEM = (
    ('DEFASAGEM', 'Dias desde a última carga', 'OPERACIONAL', 'DIAS'),
)

indicador = sa.table(
    'flc_indicador_alerta',
    sa.column('cod_indicador', sa.String), sa.column('nom_indicador', sa.String),
    sa.column('cod_categoria', sa.String), sa.column('cod_unidade', sa.String),
    sa.column('cod_origem_valor', sa.String), sa.column('ind_sistema', sa.String),
    sa.column('ind_status', sa.String), sa.column('dat_inclusao', sa.Date),
)


def upgrade() -> None:
    con = op.get_bind()
    existentes = {r[0] for r in con.execute(sa.text("SELECT cod_indicador FROM flc_indicador_alerta"))}
    novos = [{'cod_indicador': c, 'nom_indicador': n, 'cod_categoria': cat, 'cod_unidade': u,
              'cod_origem_valor': 'C', 'ind_sistema': 'S', 'ind_status': 'A', 'dat_inclusao': relogio.hoje()}
             for c, n, cat, u in DEFASAGEM if c not in existentes]
    if novos:
        op.bulk_insert(indicador, novos)
    op.create_index('ix_flc_saldo_conta_fundo_sistema', 'flc_saldo_conta_fundo',
                    ['seq_sistema_origem', 'dat_saldo'])


def downgrade() -> None:
    op.drop_index('ix_flc_saldo_conta_fundo_sistema', table_name='flc_saldo_conta_fundo')
    con = op.get_bind()
    for codigo, *_resto in DEFASAGEM:
        usado = con.execute(sa.text(
            "SELECT COUNT(*) FROM flc_regra_alerta r JOIN flc_indicador_alerta i "
            "ON i.seq_indicador_alerta = r.seq_indicador_alerta WHERE i.cod_indicador = :c"), {'c': codigo}).scalar()
        if usado:
            log.info("indicador %s fica: usado por %s regra(s)", codigo, usado)
            continue
        con.execute(sa.text("DELETE FROM flc_indicador_alerta WHERE cod_indicador = :c"), {'c': codigo})
