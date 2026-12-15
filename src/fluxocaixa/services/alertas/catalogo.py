"""Catálogo de indicadores do motor de alertas (alertas R1, CH-41a).

Cada item: (código, nome, categoria, unidade, origem C/I, alvo aceito).
O alvo aceito diz que tipo de alvo a regra precisa: None (nenhum), 'CONTA'
(conta ou grupo de contas), 'FUNDO', 'RUBRICA' ou 'CARGA'.

Os informados padrão sugerem limite, operador e texto legal pela esfera do
ente (`ESFERA_ENTE`: estadual — padrão —, municipal ou outro); a sugestão é
editável na regra. Números de legislação pública; "outro" não sugere.
"""
import os

CALCULADOS = (
    ('SALDO_CONTA', 'Saldo de conta', 'CAIXA', 'REAIS', 'CONTA'),
    ('SALDO_FUNDO', 'Saldo de fundo', 'CAIXA', 'REAIS', 'FUNDO'),
    ('FUNDO_PEND', 'Fundos pendentes de aprovação', 'OPERACIONAL', 'QUANTIDADE', None),
    # execução orçamentária (R10, CH-41a2) — alvo pela raiz da rubrica
    ('REC_PREV_REAL', 'Receita realizada sobre a prevista', 'RECEITA', 'PERCENTUAL', 'RUBRICA'),
    ('EST_REC_ANO', 'Estimativa de fechamento da receita no exercício', 'RECEITA', 'REAIS', 'RUBRICA'),
    ('REC_VAR_ANO', 'Variação da receita sobre o ano anterior', 'RECEITA', 'PERCENTUAL', 'RUBRICA'),
    ('DESP_VAR_ANO', 'Crescimento da despesa sobre o ano anterior', 'DESPESA', 'PERCENTUAL', 'RUBRICA'),
    ('DESP_PREV_REAL', 'Despesa realizada sobre a prevista', 'DESPESA', 'PERCENTUAL', 'RUBRICA'),
    ('EST_DESP_ANO', 'Estimativa de fechamento da despesa no exercício', 'DESPESA', 'REAIS', 'RUBRICA'),
    ('DESP_MEDIA', 'Desvio da despesa do mês sobre a média histórica', 'DESPESA', 'PERCENTUAL', 'RUBRICA'),
    # caixa projetado (R25–R26, CH-42) — sem alvo, pelo cenário da regra
    ('CAIXA_MIN_PROJ', 'Menor disponibilidade de caixa projetada no exercício', 'CAIXA', 'REAIS', None),
    ('FOLGA_COLCHAO_PROJ', 'Folga do caixa projetado sobre o colchão mínimo', 'CAIXA', 'REAIS', None),
    # saúde das cargas (R27, CH-43) — alvo: a fonte de extração
    ('DEFASAGEM', 'Dias desde a última carga', 'OPERACIONAL', 'DIAS', 'CARGA'),
)

#: natureza da rubrica que o indicador aceita: o código do nó começa por
#: "1" (receita) ou "2" (despesa), como na referência
NATUREZA_DO_ALVO = {'REC_PREV_REAL': '1', 'EST_REC_ANO': '1', 'REC_VAR_ANO': '1',
                    'DESP_VAR_ANO': '2', 'DESP_PREV_REAL': '2', 'EST_DESP_ANO': '2', 'DESP_MEDIA': '2'}

INFORMADOS = (
    ('MIN_SAUDE', 'Aplicação mínima em saúde', 'LIMITES', 'PERCENTUAL'),
    ('MIN_EDUC', 'Aplicação mínima em educação', 'LIMITES', 'PERCENTUAL'),
    ('PESSOAL_RCL', 'Despesa com pessoal sobre a receita corrente líquida', 'LIMITES', 'PERCENTUAL'),
    ('REGRA_OURO', 'Regra de ouro (operações de crédito sobre despesas de capital)', 'LIMITES', 'PERCENTUAL'),
    ('ART42', 'Obrigações sem disponibilidade no fim do mandato', 'LIMITES', 'REAIS'),
    ('META_FISCAL', 'Cumprimento da meta fiscal', 'LIMITES', 'PERCENTUAL'),
    ('IPCA_12M', 'IPCA acumulado em 12 meses', 'PARAMETROS', 'PERCENTUAL'),
)

ESFERAS_TODAS = ('estadual', 'municipal', 'outro')

#: sugestão por esfera: código → {esfera: (limite, operador, texto legal)}
SUGESTOES = {
    'MIN_SAUDE': {'estadual': ('12.00', 'MENOR', 'Aplicação mínima em ações de saúde (12% para estados).'),
                  'municipal': ('15.00', 'MENOR', 'Aplicação mínima em ações de saúde (15% para municípios).')},
    'MIN_EDUC': {'estadual': ('25.00', 'MENOR', 'Aplicação mínima em manutenção e desenvolvimento do ensino (25%).'),
                 'municipal': ('25.00', 'MENOR', 'Aplicação mínima em manutenção e desenvolvimento do ensino (25%).')},
    'PESSOAL_RCL': {'estadual': ('46.55', 'MAIOR_IGUAL', 'Limite prudencial da despesa com pessoal do Executivo estadual.'),
                    'municipal': ('51.30', 'MAIOR_IGUAL', 'Limite prudencial da despesa com pessoal do Executivo municipal.')},
    'REGRA_OURO': {'estadual': ('100.00', 'MAIOR', 'Operações de crédito não podem exceder as despesas de capital.'),
                   'municipal': ('100.00', 'MAIOR', 'Operações de crédito não podem exceder as despesas de capital.')},
    'ART42': {'estadual': ('0.00', 'MAIOR', 'Obrigações contraídas nos dois últimos quadrimestres do mandato sem disponibilidade.'),
              'municipal': ('0.00', 'MAIOR', 'Obrigações contraídas nos dois últimos quadrimestres do mandato sem disponibilidade.')},
    'META_FISCAL': {'estadual': ('100.00', 'MENOR', 'Cumprimento da meta de resultado da LDO.'),
                    'municipal': ('100.00', 'MENOR', 'Cumprimento da meta de resultado da LDO.')},
    # limite gerencial, não legal: vale em qualquer esfera (texto legal vazio, como a referência)
    'CAIXA_MIN_PROJ': {e: ('0.00', 'MENOR', '') for e in ESFERAS_TODAS},
    'FOLGA_COLCHAO_PROJ': {e: ('0.00', 'MENOR', '') for e in ESFERAS_TODAS},
}

ESFERAS = ('estadual', 'municipal', 'outro')

#: indicadores de limite: o número oficial é o publicado pela contabilidade
AVISO_GERENCIAL = ("Indicador gerencial, calculado ou informado no Fluxo de Caixa para antecipar. "
                   "O número oficial é o publicado pela Contabilidade.")


def esfera_do_ente() -> str:
    esfera = (os.environ.get('ESFERA_ENTE') or 'estadual').strip().lower()
    return esfera if esfera in ESFERAS else 'estadual'


def sugestao(codigo: str, esfera: str | None = None) -> dict | None:
    """{'limite', 'operador', 'texto_legal'} sugeridos para o indicador na
    esfera, ou None (indicador sem sugestão ou esfera "outro")."""
    por_esfera = SUGESTOES.get(codigo) or {}
    item = por_esfera.get(esfera or esfera_do_ente())
    if item is None:
        return None
    limite, operador, texto = item
    return {'limite': limite, 'operador': operador, 'texto_legal': texto}


def alvo_do_indicador(codigo: str) -> str | None:
    for cod, _nome, _cat, _un, alvo in CALCULADOS:
        if cod == codigo:
            return alvo
    return None
