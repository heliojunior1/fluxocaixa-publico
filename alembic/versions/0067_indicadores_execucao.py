"""indicadores de execução orçamentária no catálogo do motor de alertas

Revision ID: 0067
Revises: 0066
Create Date: 2026-12-14 02:00:00.000000

Change `calcular-indicadores-de-execucao-orcamentaria` (alertas R10): só
dados — os sete indicadores calculados pela raiz da rubrica entram no
catálogo (os que já existirem ficam como estão). O downgrade tira os que
nenhuma regra usa; os usados ficam e o motor da 0066 os lê como "ainda não
apurado nesta versão".
"""
import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from fluxocaixa.utils import relogio

revision: str = '0067'
down_revision: Union[str, None] = '0066'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

log = logging.getLogger('alembic.runtime.migration')

EXECUCAO = (
    ('REC_PREV_REAL', 'Receita realizada sobre a prevista', 'RECEITA', 'PERCENTUAL'),
    ('EST_REC_ANO', 'Estimativa de fechamento da receita no exercício', 'RECEITA', 'REAIS'),
    ('REC_VAR_ANO', 'Variação da receita sobre o ano anterior', 'RECEITA', 'PERCENTUAL'),
    ('DESP_VAR_ANO', 'Crescimento da despesa sobre o ano anterior', 'DESPESA', 'PERCENTUAL'),
    ('DESP_PREV_REAL', 'Despesa realizada sobre a prevista', 'DESPESA', 'PERCENTUAL'),
    ('EST_DESP_ANO', 'Estimativa de fechamento da despesa no exercício', 'DESPESA', 'REAIS'),
    ('DESP_MEDIA', 'Desvio da despesa do mês sobre a média histórica', 'DESPESA', 'PERCENTUAL'),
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
             for c, n, cat, u in EXECUCAO if c not in existentes]
    if novos:
        op.bulk_insert(indicador, novos)


def downgrade() -> None:
    con = op.get_bind()
    for codigo, *_resto in EXECUCAO:
        usado = con.execute(sa.text(
            "SELECT COUNT(*) FROM flc_regra_alerta r JOIN flc_indicador_alerta i "
            "ON i.seq_indicador_alerta = r.seq_indicador_alerta WHERE i.cod_indicador = :c"), {'c': codigo}).scalar()
        if usado:
            log.info("indicador %s fica: usado por %s regra(s)", codigo, usado)
            continue
        con.execute(sa.text("DELETE FROM flc_indicador_alerta WHERE cod_indicador = :c"), {'c': codigo})
