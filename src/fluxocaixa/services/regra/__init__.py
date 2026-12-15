"""Motor de regras de classificação (spec automacao-lancamentos R7/R8).

Pipeline em três estágios, cada um testável isolado:

    txt_regra (pt-BR)
        │  substituicao.py  termos ATIVOS do cadastro, fronteira de palavra,
        │                   mais longo vence (resolvidos no lexer)
        │  parser.py        gramática fechada → AST validada
        ▼
    ast.py (o contrato)
        │  renderer.py      único ponto que fala com o banco
        ▼
    expressão SQLAlchemy   (nunca texto SQL → injeção impossível por construção)

Uso:
    traduzir_regra(txt) -> expressão SQLAlchemy   (levanta RegraNegocioError)
    validar_regra(txt)  -> (ok: bool, erro: str | None)
    conferencia.conferir_regra(itens, posicao, sistema, ano, mes) -> resultado do mês
"""
from ..validacao import RegraNegocioError
from .parser import parsear
from .renderer import renderizar


def traduzir_regra(txt_regra: str, filtros: dict | None = None, termos=None):
    """Regra em pt-BR → expressão SQLAlchemy sobre `fluxo_etl_staging`.
    `filtros`/`termos` carregados uma vez por quem avalia várias regras."""
    return renderizar(parsear(txt_regra, filtros, termos=termos))


def validar_regra(txt_regra: str) -> tuple[bool, str | None]:
    """`(ok, erro)` — no espírito de `formula_engine.validar_formula`."""
    try:
        traduzir_regra(txt_regra)
        return True, None
    except RegraNegocioError as exc:
        return False, exc.mensagem


__all__ = ['parsear', 'renderizar', 'traduzir_regra', 'validar_regra']
