"""Células de planilha XLSX (relatorios R29, desembolso R68).

Texto de cadastro nunca vira fórmula: o openpyxl transforma em fórmula
qualquer texto que comece com `=`. Toda célula de texto é forçada a texto e,
se começa com `= + - @`, ganha `quotePrefix`. Caractere de controle que o
XLSX não aceita (colagem/importação) sai do texto, em vez de derrubar a
exportação.
"""
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

FORMATO_NUMERO = "#,##0.00;[Red]-#,##0.00"
NEGRITO = Font(bold=True)


def celula_texto(ws, linha: int, coluna: int, valor, negrito: bool = False):
    valor = ILLEGAL_CHARACTERS_RE.sub("", valor) if valor else valor
    cell = ws.cell(linha, coluna)
    cell.value = valor
    cell.data_type = "s"
    if valor and valor[0] in "=+-@":
        cell.quotePrefix = True
    if negrito:
        cell.font = NEGRITO
    return cell


def celula_numero(ws, linha: int, coluna: int, valor, negrito: bool = False, formato: str = FORMATO_NUMERO):
    if valor is None:
        return None
    cell = ws.cell(linha, coluna, valor)
    cell.number_format = formato
    if negrito:
        cell.font = NEGRITO
    return cell
