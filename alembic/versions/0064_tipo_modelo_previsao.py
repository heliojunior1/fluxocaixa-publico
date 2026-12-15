"""catálogo de métodos de previsão com situação

Revision ID: 0064
Revises: 0063
Create Date: 2026-12-13 21:00:00.000000

Change `ajustar-metodos-de-previsao` (previsao R45): os métodos ganham
situação (ativo/inativo) e perna aplicável como DADO. Semeado aqui e no
`seed_dominio` (os dois caminhos de montagem), todos ativos.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0064'
down_revision: Union[str, None] = '0063'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CATALOGO = (
    ('MANUAL', 'Manual (ajustes)', 'A'),
    ('FORMULA', 'Fórmula', 'A'),
    ('CRESCIMENTO_ANO', 'Crescimento do ano', 'A'),
    ('MEDIA_CRESCIMENTO', 'Média de crescimento', 'A'),
    ('HOLT_WINTERS', 'Holt-Winters', 'C'),
    ('ARIMA', 'ARIMA', 'C'),
    ('SARIMA', 'SARIMA', 'C'),
    ('REGRESSAO', 'Regressão', 'C'),
    ('XGBOOST', 'XGBoost', 'C'),
    ('LIGHTGBM', 'LightGBM', 'C'),
    ('LOA', 'LOA', 'D'),
    ('MEDIA_HISTORICA', 'Média histórica', 'D'),
    ('VALOR_FIXO', 'Valor fixo', 'A'),
    ('PERCENTUAL', 'Percentual sobre o realizado', 'A'),
    ('SEM_PROJECAO', 'Sem projeção (declarado)', 'A'),
    ('PROPOSTA_SETORIAL', 'Proposta setorial', 'A'),
)


def upgrade() -> None:
    tabela = op.create_table(
        'flc_tipo_modelo_previsao',
        sa.Column('seq_tipo_modelo_previsao', sa.Integer(), primary_key=True),
        sa.Column('cod_sigla', sa.String(length=30), nullable=False, unique=True),
        sa.Column('dsc_tipo_modelo_previsao', sa.String(length=100), nullable=False),
        sa.Column('cod_tipo_lancamento_aplicavel', sa.String(length=1), nullable=False),
        sa.Column('ind_status', sa.String(length=1), nullable=False),
        sa.CheckConstraint("cod_tipo_lancamento_aplicavel IN ('C', 'D', 'A')", name='perna'),
        sa.CheckConstraint("ind_status IN ('A', 'I')", name='status'),
    )
    op.bulk_insert(tabela, [
        {'cod_sigla': sigla, 'dsc_tipo_modelo_previsao': dsc,
         'cod_tipo_lancamento_aplicavel': perna, 'ind_status': 'A'}
        for sigla, dsc, perna in CATALOGO
    ])


def downgrade() -> None:
    op.drop_table('flc_tipo_modelo_previsao')
