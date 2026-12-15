"""Formatação dos números do motor de alertas (porte da referência)."""
from decimal import ROUND_HALF_UP, Decimal

TRACO = '—'


def _br(valor: Decimal, casas: int = 2) -> str:
    """Número pt-BR com milhar; zero negativo vira zero."""
    q = Decimal(1).scaleb(-casas)
    arredondado = Decimal(valor).quantize(q, rounding=ROUND_HALF_UP)
    if arredondado == 0:
        arredondado = abs(arredondado)
    texto = f"{arredondado:,.{casas}f}"
    return texto.replace(',', 'X').replace('.', ',').replace('X', '.')


def formatar(valor, unidade: str) -> str:
    """"R$ 1.234,56" / "R$ -1.234,50", "12,34%", "1 dia"/"N dias" (também
    "-1 dia"), inteiro com milhar para quantidade, "—" para nulo."""
    if valor is None:
        return TRACO
    valor = Decimal(str(valor))
    if unidade == 'REAIS':
        return f"R$ {_br(valor)}"
    if unidade == 'PERCENTUAL':
        return f"{_br(valor)}%"
    inteiro = valor.to_integral_value(rounding=ROUND_HALF_UP)
    texto = _br(inteiro, 0)
    if unidade == 'DIAS':
        return f"{texto} dia" if abs(inteiro) == 1 else f"{texto} dias"
    return texto
