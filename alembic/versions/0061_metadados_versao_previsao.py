"""metadados de interpretação e publicação da versão da previsão

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-12 21:00:00.000000

Change `fixar-metadados-da-versao-e-travar-cenario` (previsao R37): a versão
guarda o ano-base e a periodicidade DO CÁLCULO, e quem a publicou e quando.
O backfill lê só o `json_inputs` gravado no cálculo — nunca o cenário atual,
que pode ter mudado depois. Sem a chave, fica nulo ("sem metadados").
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0061'
down_revision: Union[str, None] = '0060'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PERIODICIDADES = {'MENSAL', 'QUINZENAL', 'SEMANAL', 'ANUAL'}


def _interpretacao(json_inputs):
    try:
        dados = json.loads(json_inputs or '{}') or {}
        simulador = dados.get('simulador') if isinstance(dados, dict) else None
    except (ValueError, TypeError):
        return None, None
    if not isinstance(simulador, dict):
        return None, None
    ano = simulador.get('ano_base')
    if not isinstance(ano, int) or isinstance(ano, bool):
        return None, None
    # o cálculo usava MENSAL quando a periodicidade vinha nula
    bruta = simulador.get('cod_periodicidade') or 'MENSAL'
    if not isinstance(bruta, str):
        return None, None
    periodicidade = bruta.strip().upper()
    if periodicidade not in _PERIODICIDADES:
        return None, None
    return ano, periodicidade


def upgrade() -> None:
    with op.batch_alter_table('flc_projecao_versao') as batch:
        batch.add_column(sa.Column('num_ano_base', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('cod_periodicidade', sa.String(length=15), nullable=True))
        batch.add_column(sa.Column('dat_publicacao', sa.DateTime(), nullable=True))
        batch.add_column(sa.Column('cod_pessoa_publicacao', sa.Integer(), nullable=True))

    conexao = op.get_bind()
    tabela = sa.table('flc_projecao_versao',
                      sa.column('seq_projecao_versao', sa.Integer), sa.column('json_inputs', sa.Text),
                      sa.column('ind_publicado', sa.String), sa.column('dat_versao', sa.DateTime),
                      sa.column('cod_pessoa', sa.Integer),
                      sa.column('num_ano_base', sa.Integer), sa.column('cod_periodicidade', sa.String),
                      sa.column('dat_publicacao', sa.DateTime), sa.column('cod_pessoa_publicacao', sa.Integer))
    linhas = conexao.execute(sa.select(tabela.c.seq_projecao_versao, tabela.c.json_inputs,
                                       tabela.c.ind_publicado, tabela.c.dat_versao,
                                       tabela.c.cod_pessoa)).fetchall()
    for seq, json_inputs, publicado, dat_versao, pessoa in linhas:
        ano, periodicidade = _interpretacao(json_inputs)
        valores = {'num_ano_base': ano, 'cod_periodicidade': periodicidade}
        if publicado == 'S':
            valores.update(dat_publicacao=dat_versao, cod_pessoa_publicacao=pessoa)
        conexao.execute(tabela.update().where(tabela.c.seq_projecao_versao == seq).values(**valores))


def downgrade() -> None:
    with op.batch_alter_table('flc_projecao_versao') as batch:
        batch.drop_column('cod_pessoa_publicacao')
        batch.drop_column('dat_publicacao')
        batch.drop_column('cod_periodicidade')
        batch.drop_column('num_ano_base')
