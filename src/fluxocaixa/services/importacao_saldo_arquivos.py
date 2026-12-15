"""Leitura estrita dos arquivos de saldo da tela (importacao-arquivos R16).

Change `importar-varios-arquivos-de-saldo` (porte da leitura de arquivos de
saldo da referência — mensagens literais). Cada arquivo é lido sozinho: erro
de ESTRUTURA (formato, codificação, aspas sem fechar, cabeçalho, vazio) recusa
só aquele arquivo, com o motivo; os demais seguem.

Número brasileiro ESTRITO (o `_dec` antigo lia "1234.56" como 123456 em
silêncio): `1234,56` ou `1.234,56`; data só dd/mm/aaaa existente.
"""
import csv
import re
import unicodedata
from datetime import date
from decimal import Decimal
from io import StringIO

from .importacao_lancamento_service import (
    ARQUIVO_COM_ASPAS_SEM_FECHAR,
    ARQUIVO_ILEGIVEL,
    ARQUIVO_MAL_FORMADO,
)
from .validacao import RegraNegocioError

ARQUIVO_VAZIO = "O arquivo está vazio."
LAYOUT_INVALIDO = ("Layout de arquivo inválido — use 'Data;Conta;Valor' ou "
                   "'Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo'")
VALOR_NAO_INFORMADO = "Valor não informado."
SALDO_NAO_INFORMADO = "Saldo não informado."
DATA_NAO_INFORMADA = "Data não informada."
FUNDO_NAO_INFORMADO = "Fundo não informado."
CODIGO_FUNDO_LONGO = "O código do fundo deve ter no máximo 10 caracteres."
SALDO_GRANDE = "O valor do saldo deve ter no máximo 16 algarismos antes da vírgula."
APLICACOES_INVALIDAS = "Valor de aplicações inválido."
RESGATES_INVALIDOS = "Valor de resgates inválido."
CONTA_INCOMPLETA = "Dados de conta incompletos."

# só algarismos ASCII: "１２３" ou "٠١" não são números
_NUMERO_SIMPLES = re.compile(r"-?[0-9]+(,[0-9]{1,2})?")
_NUMERO_MILHAR = re.compile(r"-?[0-9]{1,3}(\.[0-9]{3})+,[0-9]{2}")
_DATA = re.compile(r"([0-9]{2})/([0-9]{2})/([0-9]{4})")
_ESPACOS = " \t"  # como o trim() da referência: NBSP não é aparado

LAYOUT_MODELO = ["data", "banco", "agencia", "conta", "codfundo", "aplicacoes", "resgates", "saldo"]
LAYOUT_MODELO_MIN = ["data", "banco", "agencia", "conta", "codfundo", "saldo"]
LAYOUT_TRANSICAO = ["data", "conta", "valor"]


def mensagem_formato(valor: str) -> str:
    return (f'Valor "{valor}" em formato inválido: use vírgula decimal e, se houver ponto de '
            "milhar, duas casas decimais (ex.: 1234,56 ou 1.234,56).")


def numero_br(texto: str | None) -> Decimal:
    """Número brasileiro estrito (como a referência)."""
    valor = (texto or "").strip(_ESPACOS)
    if not valor:
        raise RegraNegocioError(VALOR_NAO_INFORMADO)
    if not (_NUMERO_SIMPLES.fullmatch(valor) or _NUMERO_MILHAR.fullmatch(valor)):
        raise RegraNegocioError(mensagem_formato(valor))
    return Decimal(valor.replace(".", "").replace(",", "."))


def cabe_na_coluna(valor: Decimal, inteiros: int = 16) -> bool:
    """`Numeric(18,2)`: até 16 algarismos antes da vírgula."""
    return len(str(abs(int(valor)))) <= inteiros


def data_br(texto: str | None) -> date:
    valor = (texto or "").strip(_ESPACOS)
    if not valor:
        raise RegraNegocioError(DATA_NAO_INFORMADA)
    casado = _DATA.fullmatch(valor)
    try:
        if not casado:
            raise ValueError
        return date(int(casado.group(3)), int(casado.group(2)), int(casado.group(1)))
    except ValueError:
        raise RegraNegocioError(
            f'Data "{valor}" inválida: use uma data existente no formato dd/MM/aaaa.') from None


def _norm(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return texto.strip().lower()


def ler_arquivo(conteudo: bytes) -> tuple[str, list[tuple[int, dict]]]:
    """`(layout, [(linha do arquivo, campos)])` — `RegraNegocioError` recusa o
    arquivo inteiro. Separador `;` fixo (vírgula é a decimal); linha em branco
    é pulada sem renumerar (a primeira de dados é a linha 2)."""
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise RegraNegocioError(ARQUIVO_ILEGIVEL) from None
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    linhas = []
    try:
        leitor = csv.reader(StringIO(texto), delimiter=";", quotechar='"', strict=True)
        inicio = 1
        for row in leitor:
            # linha física onde o registro COMEÇA (campo entre aspas pode
            # ocupar várias)
            if any(c.strip(_ESPACOS) for c in row):
                linhas.append((inicio, row))
            inicio = leitor.line_num + 1
    except csv.Error as exc:
        aspas = "unexpected end of data" in str(exc) or "EOF" in str(exc)
        raise RegraNegocioError(ARQUIVO_COM_ASPAS_SEM_FECHAR if aspas
                                else ARQUIVO_MAL_FORMADO) from None
    if len(linhas) < 2:
        raise RegraNegocioError(ARQUIVO_VAZIO)
    cabecalho = [_norm(c) for c in linhas[0][1]]
    if cabecalho == LAYOUT_TRANSICAO:
        layout = "transicao"
    elif cabecalho in (LAYOUT_MODELO, LAYOUT_MODELO_MIN):
        layout = "modelo"
    else:
        raise RegraNegocioError(LAYOUT_INVALIDO)
    dados = []
    for numero, row in linhas[1:]:
        campos = {cabecalho[i]: (row[i].strip(_ESPACOS) if i < len(row) else "")
                  for i in range(len(cabecalho))}
        dados.append((numero, campos))
    return layout, dados


def validar_valores(campos: dict, layout: str) -> tuple[dict, list[str]]:
    """Valores da linha `(saldo, aplicações, resgates)` e os erros ACUMULADOS
    (como a referência, juntados com "; "). Aplicações/resgates vazios = não
    informado (None)."""
    erros, valores = [], {}
    bruto = campos.get("valor" if layout == "transicao" else "saldo")
    if not (bruto or "").strip():
        erros.append(SALDO_NAO_INFORMADO)
    else:
        try:
            saldo = numero_br(bruto)
            if cabe_na_coluna(saldo):
                valores["saldo"] = saldo
            else:
                erros.append(SALDO_GRANDE)
        except RegraNegocioError as exc:
            erros.append(f"Saldo: {exc.mensagem}")
    for chave, mensagem in (("aplicacoes", APLICACOES_INVALIDAS), ("resgates", RESGATES_INVALIDOS)):
        bruto = (campos.get(chave) or "").strip()
        if not bruto:
            valores[chave] = None  # saldo-por-fundo R26: não informado
            continue
        try:
            valor = numero_br(bruto)
            if not cabe_na_coluna(valor):
                raise RegraNegocioError(mensagem)
            valores[chave] = valor
        except RegraNegocioError:
            erros.append(mensagem)
    return valores, erros
