"""execução de mapeamento: tipo INCREMENTAL e exercício na execução

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-11 10:00:00.000000

Change `enriquecer-rastro-e-filtrar-execucoes` (automacao-lancamentos R50/R51):
o tipo PROCESSAMENTO passa a se chamar INCREMENTAL (vocabulário da referência) e
a execução guarda o exercício (filtro da tela e rastro que sobrevive ao cadastro).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0052'
down_revision: Union[str, None] = '0051'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conexao = op.get_bind()
    colunas = {c['name'] for c in sa.inspect(conexao).get_columns('flc_execucao_mapeamento')}
    if 'num_ano_exercicio' not in colunas:  # reexecutável depois de falha parcial
        with op.batch_alter_table('flc_execucao_mapeamento') as batch:
            batch.add_column(sa.Column('num_ano_exercicio', sa.Integer(), nullable=True))
    op.execute("""
        UPDATE flc_execucao_mapeamento SET num_ano_exercicio = (
            SELECT m.num_ano_exercicio FROM flc_mapeamento m
             WHERE m.seq_mapeamento = flc_execucao_mapeamento.seq_mapeamento)
         WHERE num_ano_exercicio IS NULL""")
    # execução sem mapeamento (no SQLite a FK não é imposta e o seed de
    # demonstração apaga mapeamentos): o ano da própria execução
    tabela = sa.table('flc_execucao_mapeamento',
                      sa.column('seq_execucao_mapeamento', sa.Integer),
                      sa.column('dat_inicio_execucao', sa.DateTime),
                      sa.column('num_ano_exercicio', sa.Integer))
    orfas = conexao.execute(sa.select(tabela.c.seq_execucao_mapeamento,
                                      tabela.c.dat_inicio_execucao)
                            .where(tabela.c.num_ano_exercicio.is_(None))).all()
    for seq, inicio in orfas:
        ano = inicio.year if hasattr(inicio, 'year') else int(str(inicio)[:4])
        conexao.execute(tabela.update().where(tabela.c.seq_execucao_mapeamento == seq)
                        .values(num_ano_exercicio=ano))
    op.execute("UPDATE flc_execucao_mapeamento SET cod_tipo_execucao = 'INCREMENTAL' "
               "WHERE cod_tipo_execucao = 'PROCESSAMENTO'")
    with op.batch_alter_table('flc_execucao_mapeamento') as batch:
        batch.alter_column('num_ano_exercicio', existing_type=sa.Integer(), nullable=False)
        batch.alter_column('cod_tipo_execucao', existing_type=sa.String(length=20),
                           server_default='INCREMENTAL')
        batch.create_index('ix_flc_execucao_mapeamento_ano_data',
                           ['num_ano_exercicio', 'dat_inicio_execucao'])


def downgrade() -> None:
    with op.batch_alter_table('flc_execucao_mapeamento') as batch:
        batch.drop_index('ix_flc_execucao_mapeamento_ano_data')
        batch.alter_column('cod_tipo_execucao', existing_type=sa.String(length=20),
                           server_default='PROCESSAMENTO')
    op.execute("UPDATE flc_execucao_mapeamento SET cod_tipo_execucao = 'PROCESSAMENTO' "
               "WHERE cod_tipo_execucao = 'INCREMENTAL'")
    with op.batch_alter_table('flc_execucao_mapeamento') as batch:
        batch.drop_column('num_ano_exercicio')
