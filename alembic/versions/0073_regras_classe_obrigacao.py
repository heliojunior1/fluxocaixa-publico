"""regras de classificação obrigatória × discricionária dos documentos a pagar

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-14 02:00:00.000000

Change `classificar-documentos-por-obrigacao` (desembolso R30–R31): a regra
e a FK do snapshot gravado na linha do documento.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0073'
down_revision: Union[str, None] = '0072'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK = 'fk_flc_documento_pagar_regra'   # nome curto: o da convenção passa de 63 caracteres


def upgrade() -> None:
    op.create_table(
        'flc_regra_classe_obrigacao',
        sa.Column('seq_regra_classificacao', sa.Integer(), primary_key=True),
        sa.Column('dsc_regra', sa.String(300), nullable=False),
        sa.Column('cod_classe_prioridade', sa.String(20)),
        sa.Column('txt_mascara_natureza', sa.String(20)),
        sa.Column('cod_tipo_obrigacao', sa.String(1), nullable=False),
        sa.Column('dsc_classe_obrigacao', sa.String(30), nullable=False),
        sa.Column('num_prioridade', sa.Integer(), nullable=False),
        sa.Column('num_ordem_avaliacao', sa.Integer(), nullable=False),
        sa.Column('dat_inicio_vigencia', sa.Date(), nullable=False),
        sa.Column('dat_fim_vigencia', sa.Date()),
        sa.Column('ind_status', sa.String(1), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.Column('dat_alteracao', sa.Date()),
        sa.Column('cod_pessoa_alteracao', sa.Integer()),
        sa.CheckConstraint("cod_tipo_obrigacao IN ('O', 'D')", name='tipo_obrigacao'),
    )
    op.create_index('ix_flc_regra_classe_obrigacao_ordem', 'flc_regra_classe_obrigacao',
                    ['ind_status', 'num_ordem_avaliacao'])
    with op.batch_alter_table('flc_documento_pagar') as batch:
        batch.create_foreign_key(FK, 'flc_regra_classe_obrigacao', ['seq_regra_classificacao'],
                                 ['seq_regra_classificacao'])


def downgrade() -> None:
    with op.batch_alter_table('flc_documento_pagar') as batch:
        batch.drop_constraint(FK, type_='foreignkey')
    op.drop_index('ix_flc_regra_classe_obrigacao_ordem', table_name='flc_regra_classe_obrigacao')
    op.drop_table('flc_regra_classe_obrigacao')
