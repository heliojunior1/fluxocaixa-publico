"""fila de documentos a pagar: posição diária e cabeçalho

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-14 01:00:00.000000

Change `importar-posicao-de-documentos-a-pagar` (desembolso R27–R29,
extracao R40).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0072'
down_revision: Union[str, None] = '0071'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _auditoria():
    return [sa.Column('ind_status', sa.String(1), nullable=False),
            sa.Column('dat_inclusao', sa.Date(), nullable=False),
            sa.Column('cod_pessoa_inclusao', sa.Integer()),
            sa.Column('dat_alteracao', sa.Date()),
            sa.Column('cod_pessoa_alteracao', sa.Integer())]


def upgrade() -> None:
    op.create_table(
        'flc_posicao_documento',
        sa.Column('seq_posicao_documento', sa.Integer(), primary_key=True),
        sa.Column('dat_posicao', sa.Date(), nullable=False),
        sa.Column('num_ano_exercicio', sa.Integer(), nullable=False),
        sa.Column('qtd_importada', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('val_importada', sa.Numeric(18, 2), nullable=False, server_default='0'),
        sa.Column('qtd_ativa', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('val_ativa', sa.Numeric(18, 2), nullable=False, server_default='0'),
        sa.Column('qtd_sem_programacao', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('seq_fonte_extracao', sa.Integer(), sa.ForeignKey('flc_fonte_extracao.seq_fonte_extracao')),
        *_auditoria(),
    )
    op.create_index('ux_flc_posicao_documento_data', 'flc_posicao_documento', ['dat_posicao'], unique=True)
    op.create_table(
        'flc_documento_pagar',
        sa.Column('seq_documento_pagar', sa.Integer(), primary_key=True),
        sa.Column('dat_posicao', sa.Date(), nullable=False),
        sa.Column('num_ano_exercicio', sa.Integer(), nullable=False),
        sa.Column('cod_orgao', sa.Integer(), sa.ForeignKey('flc_orgao.cod_orgao'), nullable=False),
        sa.Column('cod_documento', sa.String(60), nullable=False),
        sa.Column('cod_fonte', sa.String(20), nullable=False, server_default=''),
        sa.Column('cod_natureza', sa.String(20), nullable=False, server_default=''),
        sa.Column('cod_credor', sa.String(20), nullable=False, server_default=''),
        sa.Column('cod_complemento', sa.String(60), nullable=False, server_default=''),
        sa.Column('nom_credor', sa.String(150)),
        sa.Column('dsc_item', sa.String(255)),
        sa.Column('dat_emissao', sa.Date(), nullable=False),
        sa.Column('dat_programacao', sa.Date(), nullable=False),
        sa.Column('num_ano_competencia', sa.Integer()),
        sa.Column('num_mes_competencia', sa.Integer()),
        sa.Column('cod_classe_prioridade', sa.String(20)),
        sa.Column('cod_situacao', sa.String(1), nullable=False, server_default='D'),
        sa.Column('ind_restos_a_pagar', sa.String(1), nullable=False, server_default='N'),
        sa.Column('cod_tipo_documento', sa.String(10)),
        sa.Column('val_documento', sa.Numeric(18, 2), nullable=False),
        sa.Column('val_retencao', sa.Numeric(18, 2), nullable=False, server_default='0'),
        sa.Column('cod_banco', sa.String(10)),
        sa.Column('num_agencia', sa.String(20)),
        sa.Column('num_conta', sa.String(30)),
        sa.Column('ind_outra_conta', sa.String(1), nullable=False, server_default='N'),
        sa.Column('seq_regra_classificacao', sa.Integer()),
        sa.Column('cod_tipo_obrigacao', sa.String(1), nullable=False, server_default='O'),
        sa.Column('dsc_classe_obrigacao', sa.String(30), nullable=False, server_default='NAO_CLASSIFICADA'),
        sa.Column('seq_fonte_extracao', sa.Integer(), sa.ForeignKey('flc_fonte_extracao.seq_fonte_extracao')),
        *_auditoria(),
        sa.CheckConstraint("cod_situacao IN ('D', 'E')", name='situacao'),
        sa.CheckConstraint("ind_restos_a_pagar IN ('S', 'N')", name='restos'),
        sa.CheckConstraint("ind_outra_conta IN ('S', 'N')", name='outra_conta'),
        sa.CheckConstraint("cod_tipo_obrigacao IN ('O', 'D')", name='tipo_obrigacao'),
        sa.CheckConstraint("num_mes_competencia IS NULL OR num_mes_competencia BETWEEN 1 AND 12",
                           name='mes_competencia'),
        sa.CheckConstraint("(num_ano_competencia IS NULL) = (num_mes_competencia IS NULL)", name='competencia'),
    )
    op.create_index('ux_flc_documento_pagar_chave', 'flc_documento_pagar',
                    ['dat_posicao', 'cod_orgao', 'cod_documento', 'cod_fonte', 'cod_natureza', 'cod_credor',
                     'cod_complemento'], unique=True)
    op.create_index('ix_flc_documento_pagar_posicao', 'flc_documento_pagar', ['dat_posicao', 'ind_status'])
    op.create_index('ix_flc_documento_pagar_documento', 'flc_documento_pagar',
                    ['cod_orgao', 'cod_documento', 'dat_posicao'])


def downgrade() -> None:
    op.drop_index('ix_flc_documento_pagar_documento', table_name='flc_documento_pagar')
    op.drop_index('ix_flc_documento_pagar_posicao', table_name='flc_documento_pagar')
    op.drop_index('ux_flc_documento_pagar_chave', table_name='flc_documento_pagar')
    op.drop_table('flc_documento_pagar')
    op.drop_index('ux_flc_posicao_documento_data', table_name='flc_posicao_documento')
    op.drop_table('flc_posicao_documento')
