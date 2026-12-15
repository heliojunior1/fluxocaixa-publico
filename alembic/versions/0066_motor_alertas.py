"""motor de regras de alerta — regras e indicadores

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-14 01:00:00.000000

Change `criar-regras-e-indicadores-de-alerta` (alertas R1–R9): tabelas do
motor, catálogo de indicadores do sistema e conversão dos alertas antigos que
têm equivalente exato (`meta_lrf` → PESSOAL_RCL; `saldo` → SALDO_CONTA no
grupo padrão do DFC). As demais métricas antigas só existiam como opção de
tela, sem cálculo: são aposentadas (registradas no log). `flc_alerta` e
`flc_alerta_gerado` ficam até a 41b.
"""
import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from fluxocaixa.utils import relogio

revision: str = '0066'
down_revision: Union[str, None] = '0065'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

log = logging.getLogger('alembic.runtime.migration')

CALCULADOS = (
    ('SALDO_CONTA', 'Saldo de conta', 'CAIXA', 'REAIS'),
    ('SALDO_FUNDO', 'Saldo de fundo', 'CAIXA', 'REAIS'),
    ('FUNDO_PEND', 'Fundos pendentes de aprovação', 'OPERACIONAL', 'QUANTIDADE'),
)
INFORMADOS = (
    ('MIN_SAUDE', 'Aplicação mínima em saúde', 'LIMITES', 'PERCENTUAL'),
    ('MIN_EDUC', 'Aplicação mínima em educação', 'LIMITES', 'PERCENTUAL'),
    ('PESSOAL_RCL', 'Despesa com pessoal sobre a receita corrente líquida', 'LIMITES', 'PERCENTUAL'),
    ('REGRA_OURO', 'Regra de ouro (operações de crédito sobre despesas de capital)', 'LIMITES', 'PERCENTUAL'),
    ('ART42', 'Obrigações sem disponibilidade no fim do mandato', 'LIMITES', 'REAIS'),
    ('META_FISCAL', 'Cumprimento da meta fiscal', 'LIMITES', 'PERCENTUAL'),
    ('IPCA_12M', 'IPCA acumulado em 12 meses', 'PARAMETROS', 'PERCENTUAL'),
)
OPERADOR_ANTIGO = {'<': 'MENOR', '<=': 'MENOR_IGUAL', '>': 'MAIOR', '>=': 'MAIOR_IGUAL',
                   'menor': 'MENOR', 'menor_igual': 'MENOR_IGUAL', 'maior': 'MAIOR',
                   'maior_igual': 'MAIOR_IGUAL', 'lt': 'MENOR', 'lte': 'MENOR_IGUAL',
                   'gt': 'MAIOR', 'gte': 'MAIOR_IGUAL'}
PERIODO_ANTIGO = {'dia': ('D', None), 'diario': ('D', None), 'mes': ('M', 1), 'mensal': ('M', 1),
                  'ano': ('Q', None), 'anual': ('Q', None)}


def _auditoria():
    return [sa.Column('dat_inclusao', sa.Date(), nullable=False),
            sa.Column('cod_pessoa_inclusao', sa.Integer()),
            sa.Column('dat_alteracao', sa.Date()),
            sa.Column('cod_pessoa_alteracao', sa.Integer())]


def upgrade() -> None:
    indicador = op.create_table(
        'flc_indicador_alerta',
        sa.Column('seq_indicador_alerta', sa.Integer(), primary_key=True),
        sa.Column('cod_indicador', sa.String(30), nullable=False, unique=True),
        sa.Column('nom_indicador', sa.String(100), nullable=False),
        sa.Column('dsc_indicador', sa.String(500)),
        sa.Column('cod_categoria', sa.String(12), nullable=False),
        sa.Column('cod_unidade', sa.String(12), nullable=False),
        sa.Column('cod_origem_valor', sa.String(1), nullable=False),
        sa.Column('ind_sistema', sa.String(1), nullable=False),
        sa.Column('ind_status', sa.String(1), nullable=False),
        *_auditoria(),
        sa.CheckConstraint("cod_categoria IN ('CAIXA', 'RECEITA', 'DESPESA', 'LIMITES', 'OPERACIONAL', 'PARAMETROS')",
                           name='categoria'),
        sa.CheckConstraint("cod_unidade IN ('REAIS', 'PERCENTUAL', 'DIAS', 'QUANTIDADE')", name='unidade'),
        sa.CheckConstraint("cod_origem_valor IN ('C', 'I')", name='origem'),
        sa.CheckConstraint("ind_sistema IN ('S', 'N')", name='sistema'),
        sa.CheckConstraint("ind_status IN ('A', 'I')", name='status'),
    )
    op.create_table(
        'flc_indicador_valor',
        sa.Column('seq_indicador_valor', sa.Integer(), primary_key=True),
        sa.Column('seq_indicador_alerta', sa.Integer(),
                  sa.ForeignKey('flc_indicador_alerta.seq_indicador_alerta'), nullable=False),
        sa.Column('dat_referencia', sa.Date(), nullable=False),
        sa.Column('val_informado', sa.Numeric(18, 2), nullable=False),
        sa.Column('dat_inclusao', sa.Date(), nullable=False),
        sa.Column('cod_pessoa_inclusao', sa.Integer()),
        sa.UniqueConstraint('seq_indicador_alerta', 'dat_referencia', name='ux_indicador_data'),
    )
    op.create_table(
        'flc_regra_alerta',
        sa.Column('seq_regra_alerta', sa.Integer(), primary_key=True),
        sa.Column('nom_regra', sa.String(100), nullable=False),
        sa.Column('seq_indicador_alerta', sa.Integer(),
                  sa.ForeignKey('flc_indicador_alerta.seq_indicador_alerta'), nullable=False),
        sa.Column('seq_conta', sa.Integer(), sa.ForeignKey('flc_conta_bancaria.seq_conta')),
        sa.Column('seq_grupo_conta', sa.Integer(), sa.ForeignKey('flc_grupo_conta.seq_grupo_conta')),
        sa.Column('seq_fundo', sa.Integer(), sa.ForeignKey('flc_fundo.seq_fundo')),
        sa.Column('cod_rubrica_raiz', sa.Integer()),
        sa.Column('seq_fonte_extracao', sa.Integer()),
        sa.Column('cod_operador', sa.String(12), nullable=False),
        sa.Column('cod_forma_comparacao', sa.String(1), nullable=False),
        sa.Column('val_referencia', sa.Numeric(18, 2)),
        sa.Column('cod_periodicidade', sa.String(1), nullable=False),
        sa.Column('num_dia_periodicidade', sa.Integer()),
        sa.Column('dat_inicio_vigencia', sa.Date()),
        sa.Column('dat_fim_vigencia', sa.Date()),
        sa.Column('num_severidade', sa.Integer(), nullable=False),
        sa.Column('cod_repeticao_aviso', sa.String(1), nullable=False),
        sa.Column('ind_avisa_normalizacao', sa.String(1), nullable=False),
        sa.Column('seq_simulador_cenario', sa.Integer(),
                  sa.ForeignKey('flc_simulador_cenario.seq_simulador_cenario')),
        sa.Column('cod_versao_cenario', sa.String(1)),
        sa.Column('dat_proxima_conferencia', sa.Date()),
        sa.Column('dat_ultima_conferencia', sa.Date()),
        sa.Column('ind_status', sa.String(1), nullable=False),
        sa.Column('dsc_justificativa_inativacao', sa.String(500)),
        *_auditoria(),
        sa.CheckConstraint(
            "(CASE WHEN seq_conta IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN seq_grupo_conta IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN seq_fundo IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN cod_rubrica_raiz IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN seq_fonte_extracao IS NULL THEN 0 ELSE 1 END) <= 1", name='um_alvo'),
        sa.CheckConstraint("cod_operador IN ('MENOR', 'MENOR_IGUAL', 'MAIOR', 'MAIOR_IGUAL')", name='operador'),
        sa.CheckConstraint("cod_forma_comparacao IN ('V', 'I', 'M')", name='forma'),
        sa.CheckConstraint("cod_periodicidade IN ('D', 'S', 'M', 'Q')", name='periodicidade'),
        sa.CheckConstraint('num_severidade BETWEEN 1 AND 3', name='severidade'),
        sa.CheckConstraint("cod_repeticao_aviso IN ('P', '7', 'S')", name='repeticao'),
        sa.CheckConstraint("cod_versao_cenario IS NULL OR cod_versao_cenario IN ('U', 'P')", name='versao'),
        sa.CheckConstraint("ind_avisa_normalizacao IN ('S', 'N')", name='avisa_normalizacao'),
        sa.CheckConstraint("ind_status IN ('A', 'I')", name='status'),
    )
    op.create_index('ix_flc_regra_alerta_agenda', 'flc_regra_alerta', ['ind_status', 'dat_proxima_conferencia'])
    op.create_table(
        'flc_regra_alerta_meta',
        sa.Column('seq_regra_alerta_meta', sa.Integer(), primary_key=True),
        sa.Column('seq_regra_alerta', sa.Integer(), sa.ForeignKey('flc_regra_alerta.seq_regra_alerta'),
                  nullable=False),
        sa.Column('dat_meta', sa.Date(), nullable=False),
        sa.Column('val_meta', sa.Numeric(18, 2), nullable=False),
        sa.UniqueConstraint('seq_regra_alerta', 'dat_meta', name='ux_regra_meta_data'),
    )
    op.create_table(
        'flc_regra_alerta_destino',
        sa.Column('seq_regra_alerta_destino', sa.Integer(), primary_key=True),
        sa.Column('seq_regra_alerta', sa.Integer(), sa.ForeignKey('flc_regra_alerta.seq_regra_alerta'),
                  nullable=False),
        sa.Column('txt_email', sa.String(254), nullable=False),
        sa.UniqueConstraint('seq_regra_alerta', 'txt_email', name='ux_regra_destino'),
    )
    hoje = relogio.hoje()   # relógio da aplicação, não CURRENT_DATE (padrão da 0006)
    op.bulk_insert(indicador, [
        {'cod_indicador': c, 'nom_indicador': n, 'cod_categoria': cat, 'cod_unidade': u,
         'cod_origem_valor': 'C', 'ind_sistema': 'S', 'ind_status': 'A', 'dat_inclusao': hoje}
        for c, n, cat, u in CALCULADOS
    ] + [
        {'cod_indicador': c, 'nom_indicador': n, 'cod_categoria': cat, 'cod_unidade': u,
         'cod_origem_valor': 'I', 'ind_sistema': 'S', 'ind_status': 'A', 'dat_inclusao': hoje}
        for c, n, cat, u in INFORMADOS
    ])
    _converter_alertas_antigos()


def _converter_alertas_antigos() -> None:
    from fluxocaixa.services.alertas.calendario import primeira_a_partir_de

    conn = op.get_bind()
    tabelas = sa.inspect(conn).get_table_names()
    if 'flc_alerta' not in tabelas:
        return
    ids = {c: s for s, c in conn.execute(sa.text(
        "SELECT seq_indicador_alerta, cod_indicador FROM flc_indicador_alerta"))}
    grupo = conn.execute(sa.text(
        "SELECT seq_grupo_conta FROM flc_grupo_conta WHERE ind_padrao_dfc = 'S'")).scalar() \
        if 'flc_grupo_conta' in tabelas else None
    hoje = relogio.hoje()
    ativos: set = set()
    for seq, nome, metric, logic, valor, period, status in conn.execute(sa.text(
            "SELECT seq_alerta, nom_alerta, metric, logic, valor, period, ind_status FROM flc_alerta "
            "ORDER BY seq_alerta")).fetchall():
        operador = OPERADOR_ANTIGO.get((logic or '').strip().lower())
        motivo = None
        if metric not in ('meta_lrf', 'saldo'):
            motivo = f"a métrica {metric!r} só existia como opção de tela, sem cálculo"
        elif operador is None:
            motivo = f"operador {logic!r} desconhecido"
        elif valor is None:
            motivo = "sem valor de referência"
        elif metric == 'saldo' and grupo is None:
            motivo = "sem grupo de contas padrão do DFC para o saldo"
        if motivo:
            log.info("alerta antigo %s (%s) aposentado: %s", seq, nome, motivo)
            continue
        indicador, alvo = (ids['PESSOAL_RCL'], None) if metric == 'meta_lrf' else (ids['SALDO_CONTA'], grupo)
        chave_periodo = (period or '').strip().lower()
        if chave_periodo not in PERIODO_ANTIGO:
            log.info("alerta antigo %s (%s): período %r desconhecido — conferência diária", seq, nome, period)
        periodicidade, dia = PERIODO_ANTIGO.get(chave_periodo, ('D', None))
        ativa = status == 'A'
        nome_regra = ((nome or '').strip() or f'Alerta {seq}')[:100]
        if ativa:   # R4: nome único entre as ativas (sem diferenciar maiúsculas)
            base, n = nome_regra, 2
            while nome_regra.lower() in ativos:
                sufixo = f" ({n})"
                nome_regra, n = base[:100 - len(sufixo)] + sufixo, n + 1
            ativos.add(nome_regra.lower())
        conn.execute(sa.text(
            "INSERT INTO flc_regra_alerta (nom_regra, seq_indicador_alerta, seq_grupo_conta, cod_operador, "
            "cod_forma_comparacao, val_referencia, cod_periodicidade, num_dia_periodicidade, num_severidade, "
            "cod_repeticao_aviso, ind_avisa_normalizacao, dat_proxima_conferencia, ind_status, "
            "dsc_justificativa_inativacao, dat_inclusao) VALUES "
            "(:nome, :ind, :grupo, :op, 'V', :valor, :per, :dia, 2, '7', 'S', :proxima, :status, :just, :hoje)"),
            {'nome': nome_regra, 'ind': indicador, 'grupo': alvo, 'op': operador, 'valor': valor,
             'per': periodicidade, 'dia': dia, 'proxima': primeira_a_partir_de(periodicidade, dia, hoje),
             'status': 'A' if ativa else 'I', 'just': None if ativa else 'Alerta antigo já inativo',
             'hoje': hoje})
        log.info("alerta antigo %s (%s) convertido em regra do motor", seq, nome)


def downgrade() -> None:
    op.drop_table('flc_regra_alerta_destino')
    op.drop_table('flc_regra_alerta_meta')
    op.drop_index('ix_flc_regra_alerta_agenda', table_name='flc_regra_alerta')
    op.drop_table('flc_regra_alerta')
    op.drop_table('flc_indicador_valor')
    op.drop_table('flc_indicador_alerta')
