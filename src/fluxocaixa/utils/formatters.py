
def format_currency(value):
    """Format numbers to currency string using Bi/Mi for large numbers."""
    if value is None:
        return "R$ 0"
    value = float(value)
    if abs(value) >= 1_000_000_000:
        return f"R$ {value / 1_000_000_000:.1f} Bi"
    if abs(value) >= 1_000_000:
        return f"R$ {value / 1_000_000:.1f} Mi"
    return f"R$ {value:,.2f}"


def reais(valor) -> str:
    """R$ em pt-BR, EXATO (sem abreviar em Mi/Bi): o texto de aviso mostra o
    valor inteiro, ex. "R$ 80.000.000,00"; negativo sai "R$ -1.234,56"."""
    from decimal import Decimal

    texto = f"{Decimal(valor or 0).quantize(Decimal('0.01')):,.2f}"
    return "R$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")
