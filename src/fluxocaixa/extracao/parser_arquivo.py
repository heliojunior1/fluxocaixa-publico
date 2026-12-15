"""Motor de parsing de arquivo texto dirigido por layout (spec R14/R16).

Genérico e parametrizável por `json_layout` — o extrato bancário em arquivo texto é apenas uma
configuração de referência, nada é fixo por banco. Puro (sem I/O): recebe
`bytes` e o layout, devolve `LinhaExtraida | ErroLinha`. Header divergente
(quando há `header_esperado`) rejeita o arquivo inteiro (`ParserArquivoError`);
erro de conteúdo em uma linha vira `ErroLinha` pontual, sem abortar as demais.

Layout de RELATÓRIO (extracao-configuravel R33, change
`layout-de-relatorio-no-motor-de-arquivo`): preâmbulo `Rótulo:;Valor` até o
cabeçalho exato, data de referência e total de controle por rótulo, valor
constante, de-para de produto sem código, conta composta e código sem zeros à
esquerda. Com total de controle, o arquivo é tudo ou nada: qualquer erro de
linha recusa o arquivo, e a soma (inclusive das linhas puladas) tem de bater
EXATAMENTE com o total declarado.
"""
import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .conector import ErroLinha, LinhaExtraida

# Campos de destino válidos de LinhaExtraida (o composto trata 1 col → 2 campos)
_DESTINOS_SIMPLES = {
    "cod_banco", "num_agencia", "num_conta", "cod_fundo", "dsc_fundo",
    "val_saldo", "val_aplicacoes", "val_resgates", "dat_saldo",
    # extracao R24: exercício da linha e data de registro na origem
    "num_ano_exercicio", "dat_registro",
}
_DESTINO_COMPOSTO = "cod_fundo+dsc_fundo"
# extracao R33: agência e conta numa célula só ("<agência> <grupos de dígitos>")
_DESTINO_CONTA_COMPOSTA = "num_agencia+num_conta"
_DESTINOS_COMPOSTOS = {
    _DESTINO_COMPOSTO: ("cod_fundo", "dsc_fundo"),
    _DESTINO_CONTA_COMPOSTA: ("num_agencia", "num_conta"),
}


class ParserArquivoError(Exception):
    """Arquivo inteiro rejeitado (ex.: header divergente do esperado)."""


class LinhaPulada(ValueError):
    """Linha deixada de fora COM AVISO (ex.: produto sem código fora do de-para)."""


def normalizar_produto(texto: str) -> str:
    """Chave do de-para: maiúsculas e espaços colapsados (como a referência —
    acentos são mantidos)."""
    return " ".join((texto or "").upper().split())


class ColunaLayout(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origem: int | str            # índice (int) ou nome de header (str)
    destino: str
    transformacao: str | None = None

    @field_validator("destino")
    @classmethod
    def _destino_valido(cls, v: str) -> str:
        if v not in _DESTINOS_COMPOSTOS and v not in _DESTINOS_SIMPLES:
            raise ValueError(
                f"destino inválido: '{v}' "
                f"(válidos: {', '.join(sorted(_DESTINOS_SIMPLES))}, "
                f"'{_DESTINO_COMPOSTO}' ou '{_DESTINO_CONTA_COMPOSTA}')"
            )
        return v


class ValorConstante(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destino: str
    valor: str


class LayoutArquivo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    separador: str = ";"
    encoding: str = "utf-8-sig"
    tem_header: bool = True
    header_esperado: list[str] | None = None
    formato_data: str = "%d/%m/%Y"
    formato_decimal: str = "PT_BR"       # PT_BR | US
    colunas: list[ColunaLayout]
    # --- layout de relatório (extracao R33) — todos opcionais ---
    cabecalho_apos_preambulo: bool = False
    rotulo_data_referencia: str | None = None
    rotulo_total_controle: str | None = None
    valor_constante: ValorConstante | None = None
    de_para_produto: dict[str, str] | None = None

    @field_validator("formato_decimal")
    @classmethod
    def _decimal_valido(cls, v: str) -> str:
        if v not in ("PT_BR", "US"):
            raise ValueError("formato_decimal deve ser 'PT_BR' ou 'US'")
        return v

    @field_validator("colunas")
    @classmethod
    def _transformacoes_conhecidas(cls, cols: list[ColunaLayout]) -> list[ColunaLayout]:
        for c in cols:
            if c.transformacao is not None and c.transformacao not in TRANSFORMACOES:
                raise ValueError(
                    f"transformação desconhecida: '{c.transformacao}' "
                    f"(disponíveis: {', '.join(sorted(TRANSFORMACOES))})"
                )
        return cols

    @field_validator("de_para_produto")
    @classmethod
    def _de_para_normalizado(cls, mapa):
        if mapa is None:
            return None
        normalizado = {}
        for chave, codigo in mapa.items():
            nova = normalizar_produto(chave)
            if not nova or not str(codigo).strip():
                raise ValueError("de-para de produto com descrição ou código vazio")
            if nova in normalizado:
                raise ValueError(f"de-para de produto repetido: '{nova}'")
            normalizado[nova] = str(codigo).strip()
        return normalizado

    @model_validator(mode="after")
    def _coerencia_relatorio(self):
        if self.cabecalho_apos_preambulo and not (self.tem_header and self.header_esperado):
            raise ValueError("o preâmbulo exige header com 'header_esperado'")
        if (self.rotulo_data_referencia or self.rotulo_total_controle) and not self.cabecalho_apos_preambulo:
            raise ValueError("data de referência e total de controle exigem o preâmbulo")
        if self.valor_constante and self.valor_constante.destino not in _DESTINOS_SIMPLES:
            raise ValueError(f"valor constante com destino inválido: '{self.valor_constante.destino}'")
        return self


# --------------------------------------------------------------------------
# Transformações declarativas — registro extensível (R16)
# --------------------------------------------------------------------------

def _somente_digitos(valor: str, layout: LayoutArquivo):
    return re.sub(r"[^0-9]", "", valor)


def _sem_zeros(codigo: str) -> str:
    """Sem zeros à esquerda; tudo zero vira "0" (como a referência)."""
    sem = codigo.lstrip("0")
    return sem or "0"


def _sem_zeros_a_esquerda(valor: str, layout: LayoutArquivo):
    return _sem_zeros(valor.strip())


def _codigo_antes_hifen(valor: str, layout: LayoutArquivo):
    """Uma coluna → (cod_fundo, dsc_fundo). Parte esquerda deve ser numérica."""
    if "-" not in valor:
        raise ValueError(f"descrição sem '-' separando o código do fundo: '{valor}'")
    cod, _, dsc = valor.partition("-")
    cod, dsc = cod.strip(), dsc.strip()
    if not re.fullmatch(r"\d+", cod):
        raise ValueError(f"código de fundo não numérico: '{cod}'")
    return cod, dsc


def _codigo_antes_hifen_sem_zeros(valor: str, layout: LayoutArquivo):
    """Como `codigo_antes_hifen`, com o código sem zeros à esquerda; produto
    SEM código numérico antes do hífen vai ao de-para do layout (descrição
    inteira); fora do de-para, a linha é pulada com aviso (extracao R33)."""
    cod, _, dsc = valor.partition("-")
    if "-" in valor and re.fullmatch(r"\d+", cod.strip()):
        return _sem_zeros(cod.strip()), dsc.strip()
    # de-para ausente = vazio: produto sem código é pulado com aviso (como a
    # referência), nunca recusa o arquivo
    codigo = (layout.de_para_produto or {}).get(normalizar_produto(valor))
    if codigo is None:
        raise LinhaPulada(f"produto sem código fora do de-para: '{valor.strip()}' — linha pulada")
    return codigo, valor.strip()


def _conta_composta(valor: str, layout: LayoutArquivo):
    """"<agência> <grupos>" → (agência, dígitos dos demais grupos)."""
    grupos = valor.split()
    if len(grupos) < 2 or not re.fullmatch(r"[0-9]+", grupos[0]):
        raise ValueError(f'conta "{valor}" fora do padrão "<agência> <conta>"')
    conta = "".join(re.sub(r"[^0-9]", "", g) for g in grupos[1:])
    if not conta:
        raise ValueError(f'conta "{valor}" sem os dígitos da conta')
    return grupos[0], conta


def _data(valor: str, layout: LayoutArquivo) -> date:
    return datetime.strptime(valor, layout.formato_data).date()


def _decimal(valor: str, layout: LayoutArquivo) -> Decimal:
    if not valor or not any(c.isdigit() for c in valor):
        raise ValueError(f"valor decimal inválido: '{valor}'")
    if layout.formato_decimal == "PT_BR":
        normalizado = valor.replace(".", "").replace(",", ".")
    else:  # US
        normalizado = valor.replace(",", "")
    try:
        return Decimal(normalizado).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"valor decimal inválido: '{valor}'")


# nome → callable(valor:str, layout) -> valor transformado (ou tupla no composto)
TRANSFORMACOES = {
    "somente_digitos": _somente_digitos,
    "codigo_antes_hifen": _codigo_antes_hifen,
    "codigo_antes_hifen_sem_zeros": _codigo_antes_hifen_sem_zeros,
    "sem_zeros_a_esquerda": _sem_zeros_a_esquerda,
    "conta_composta": _conta_composta,
    "data": _data,
    "decimal": _decimal,
}


# --------------------------------------------------------------------------
# Motor
# --------------------------------------------------------------------------

def _indice(coluna: ColunaLayout, header: list[str] | None, nome_arquivo: str) -> int:
    if isinstance(coluna.origem, int):
        return coluna.origem
    if header is None:
        raise ParserArquivoError(
            f"{nome_arquivo}: coluna por nome '{coluna.origem}' exige header"
        )
    try:
        return header.index(coluna.origem)
    except ValueError:
        raise ParserArquivoError(
            f"{nome_arquivo}: coluna '{coluna.origem}' ausente no header"
        )


def _aplicar_coluna(coluna: ColunaLayout, valor: str, layout: LayoutArquivo, destino: dict):
    valor = valor.strip()
    if coluna.destino in ("val_aplicacoes", "val_resgates") and valor == "":
        destino[coluna.destino] = None  # saldo-por-fundo R26: não informado
        return
    if coluna.transformacao:
        resultado = TRANSFORMACOES[coluna.transformacao](valor, layout)
    else:
        resultado = valor
    if coluna.destino in _DESTINOS_COMPOSTOS:
        primeiro, segundo = _DESTINOS_COMPOSTOS[coluna.destino]
        destino[primeiro], destino[segundo] = resultado
    else:
        destino[coluna.destino] = resultado


def _e_rotulo(celulas: list[str]) -> bool:
    return len(celulas) >= 2 and celulas[0].endswith(":")


def _ler_preambulo(linhas: list, cfg: LayoutArquivo) -> tuple[dict, int]:
    """`(rótulos, índice da 1ª linha depois do cabeçalho)` — pula o preâmbulo
    até o cabeçalho EXATO (células aparadas)."""
    rotulos, candidato = {}, None
    for i, (_, row) in enumerate(linhas):
        celulas = [c.strip() for c in row]
        if celulas == cfg.header_esperado:
            return rotulos, i + 1
        if _e_rotulo(celulas):
            rotulos[celulas[0]] = celulas[1]  # o último vale (como a referência)
        elif any(celulas):
            # provável cabeçalho alterado: a linha que começa como o esperado
            # (a referência cita a linha "Conta…"); senão, a 1ª não-rótulo
            prioridade = 0 if celulas[0].lower() == cfg.header_esperado[0].lower() else 1
            if candidato is None or prioridade < candidato[1]:
                candidato = (";".join(celulas), prioridade)
    esperado = ";".join(cfg.header_esperado)
    raise ParserArquivoError(
        f'Cabeçalho da tabela do arquivo não encontrado: esperado "{esperado}"'
        + (f', recebido "{candidato[0]}".' if candidato else "."))


def _data_referencia(rotulos: dict, cfg: LayoutArquivo) -> date | None:
    rotulo = cfg.rotulo_data_referencia
    if not rotulo:
        return None
    texto = rotulos.get(rotulo)
    if not texto:
        raise ParserArquivoError(f'O arquivo não traz a "{rotulo}".')
    formato = "dd/mm/aaaa" if cfg.formato_data == "%d/%m/%Y" else cfg.formato_data
    try:
        if cfg.formato_data == "%d/%m/%Y" and not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", texto):
            raise ValueError  # strptime aceitaria "1/9/2026"
        return datetime.strptime(texto, cfg.formato_data).date()
    except ValueError:
        raise ParserArquivoError(
            f'A "{rotulo}" do arquivo ("{texto}") não está no formato {formato}.') from None


def _total_controle(rotulos: dict, cfg: LayoutArquivo) -> Decimal | None:
    rotulo = cfg.rotulo_total_controle
    if not rotulo:
        return None
    texto = rotulos.get(rotulo)
    if not texto:
        raise ParserArquivoError(f'O arquivo não traz o "{rotulo}".')
    # leitura ESTRITA do total (como a referência): "1.500,004" ou "1500.00"
    # em PT_BR não são arredondados nem reinterpretados
    padroes = ((r"-?[0-9]+(,[0-9]{1,2})?", r"-?[0-9]{1,3}(\.[0-9]{3})+,[0-9]{2}")
               if cfg.formato_decimal == "PT_BR"
               else (r"-?[0-9]+(\.[0-9]{1,2})?", r"-?[0-9]{1,3}(,[0-9]{3})+\.[0-9]{2}"))
    if not any(re.fullmatch(p, texto) for p in padroes):
        raise ParserArquivoError(f'O "{rotulo}" do arquivo ("{texto}") não é um valor válido.')
    return _decimal(texto, cfg)


def _moeda(valor: Decimal) -> str:
    inteiro, _, centavos = f"{abs(valor):,.2f}".partition(".")
    return f"{'-' if valor < 0 else ''}R$ {inteiro.replace(',', '.')},{centavos}"


def parsear(conteudo: bytes, layout: dict, nome_arquivo: str, dia_esperado: date | None = None,
            periodo: tuple[date, date] | None = None):
    """Gera `LinhaExtraida | ErroLinha` a partir do conteúdo bruto e do layout.

    `ParserArquivoError` (arquivo inteiro rejeitado) para header divergente e,
    no layout de relatório, para preâmbulo, data de referência (diferente do
    `dia_esperado`), total de controle, valor constante e — com total —
    qualquer erro de linha. Valida o arquivo INTEIRO antes de emitir.
    """
    cfg = LayoutArquivo.model_validate(layout)
    texto = io.TextIOWrapper(io.BytesIO(conteudo), encoding=cfg.encoding, newline="")
    reader = csv.reader(texto, delimiter=cfg.separador)
    linhas = []
    try:
        for row in reader:
            linhas.append((reader.line_num, row))
    except UnicodeDecodeError:
        raise ParserArquivoError(
            f"Não foi possível ler o arquivo com a codificação {cfg.encoding}.") from None
    except csv.Error as exc:
        raise ParserArquivoError(f"Não foi possível ler o arquivo: {exc}.") from None

    header, inicio, rotulos = None, 0, {}
    if cfg.tem_header and cfg.cabecalho_apos_preambulo:
        rotulos, inicio = _ler_preambulo(linhas, cfg)
        header = list(cfg.header_esperado)
    elif cfg.tem_header:
        header = [c.strip() for c in linhas[0][1]] if linhas else []
        inicio = 1
        if cfg.header_esperado is not None and header != cfg.header_esperado:
            raise ParserArquivoError(
                f"{nome_arquivo}: header {header} diverge do esperado "
                f"{cfg.header_esperado} — arquivo rejeitado"
            )
    data_ref = _data_referencia(rotulos, cfg)
    if data_ref is not None and dia_esperado is not None and data_ref != dia_esperado:
        raise ParserArquivoError(
            f'O dia esperado ({dia_esperado:%d/%m/%Y}) é diferente da '
            f'"{cfg.rotulo_data_referencia}" do arquivo ({data_ref:%d/%m/%Y}).')
    if data_ref is not None and periodo is not None and not periodo[0] <= data_ref <= periodo[1]:
        raise ParserArquivoError(
            f'A "{cfg.rotulo_data_referencia}" do arquivo ({data_ref:%d/%m/%Y}) está fora da '
            f'janela ({periodo[0]:%d/%m/%Y} a {periodo[1]:%d/%m/%Y}).')
    total = _total_controle(rotulos, cfg)
    tudo_ou_nada = total is not None
    mapeia_data = any(c.destino == "dat_saldo" for c in cfg.colunas)
    mapeados = set()
    for c in cfg.colunas:
        mapeados.update(_DESTINOS_COMPOSTOS.get(c.destino, (c.destino,)))
    constante = cfg.valor_constante
    # valor constante em destino SEM coluna PREENCHE (ex.: o banco do extrato,
    # que o relatório não traz); em destino mapeado, CONFERE (ex.: a agência)
    preenche = constante is not None and constante.destino not in mapeados
    n_header = len(cfg.header_esperado) if cfg.cabecalho_apos_preambulo else None

    n_colunas = len(cfg.colunas)
    indices = [_indice(c, header, nome_arquivo) for c in cfg.colunas]
    max_idx = max(indices) if indices else -1
    emitidos, soma = [], Decimal(0)
    for i, row in linhas[inicio:]:
        if not row or all(not c.strip() for c in row):
            continue  # linha em branco
        if n_header is not None and len(row) != n_header:
            # relatório: número EXATO de colunas do cabeçalho (como a referência)
            mensagem = f"a linha tem {len(row)} colunas; o arquivo tem {n_header}"
            if tudo_ou_nada:
                raise ParserArquivoError(f"Linha {i}: {mensagem}")
            emitidos.append(ErroLinha(numero=i, arquivo=nome_arquivo, mensagem=mensagem))
            continue
        if len(row) <= max_idx:
            mensagem = f"linha com {len(row)} colunas, insuficiente para o layout ({n_colunas})"
            if tudo_ou_nada:
                raise ParserArquivoError(f"Linha {i}: {mensagem}")
            emitidos.append(ErroLinha(numero=i, arquivo=nome_arquivo, mensagem=mensagem))
            continue
        destino: dict = {}
        pulada = None
        try:
            for coluna, idx in zip(cfg.colunas, indices):
                try:
                    _aplicar_coluna(coluna, row[idx], cfg, destino)
                except LinhaPulada as exc:
                    pulada = str(exc)  # segue para somar o valor da linha
        except ValueError as exc:
            if tudo_ou_nada:
                raise ParserArquivoError(f"Linha {i}: {exc}") from None
            emitidos.append(ErroLinha(numero=i, arquivo=nome_arquivo, mensagem=str(exc)))
            continue
        if preenche:
            destino[constante.destino] = constante.valor
        elif constante and str(destino.get(constante.destino, "")) != constante.valor:
            raise ParserArquivoError(
                f'A linha {i} tem {constante.destino} "{destino.get(constante.destino, "")}"; '
                f'o arquivo é de {constante.destino} "{constante.valor}".')
        if tudo_ou_nada:
            valor = destino.get("val_saldo")
            if not isinstance(valor, Decimal):
                # sem a transformação `decimal` o valor é texto: não há soma
                raise ParserArquivoError(
                    f"Linha {i}: o valor da linha não é um número (use a transformação 'decimal').")
            soma += valor
        if pulada:
            emitidos.append(ErroLinha(numero=i, arquivo=nome_arquivo, mensagem=pulada, aviso=True))
            continue
        if data_ref is not None and not mapeia_data:
            # relatório não tem data por linha: vale a data de referência (sem
            # ela, todos os dias de uma janela cairiam no último)
            destino["dat_saldo"] = data_ref
        emitidos.append(LinhaExtraida(
            cod_banco=destino.get("cod_banco", ""),
            num_agencia=destino.get("num_agencia", ""),
            num_conta=destino.get("num_conta", ""),
            cod_fundo=destino.get("cod_fundo", ""),
            dsc_fundo=destino.get("dsc_fundo", ""),
            val_saldo=destino.get("val_saldo", Decimal(0)),
            val_aplicacoes=destino.get("val_aplicacoes"),
            val_resgates=destino.get("val_resgates"),
            dat_saldo=destino.get("dat_saldo"),
            num_ano_exercicio=destino.get("num_ano_exercicio"),
            dat_registro=destino.get("dat_registro"),
            numero_linha=i,
        ))
    if total is not None and soma != total:
        # comparação EXATA, como a referência (não há ruído: Decimal de 2 casas)
        raise ParserArquivoError(
            f"A soma dos valores das linhas ({_moeda(soma)}) é diferente do "
            f'"{cfg.rotulo_total_controle}" do arquivo ({_moeda(total)}).')
    yield from emitidos


def reconhece(conteudo: bytes, layout: dict) -> bool:
    """O layout RECONHECE o arquivo? (importacao-arquivos R17) — só layout com
    `header_esperado`: o cabeçalho exato na 1ª linha ou, com preâmbulo, em
    qualquer linha. Nunca levanta (arquivo ilegível = não reconhece)."""
    try:
        cfg = LayoutArquivo.model_validate(layout)
        if not cfg.tem_header or not cfg.header_esperado:
            return False
        texto = conteudo.decode(cfg.encoding)
        for numero, row in enumerate(csv.reader(io.StringIO(texto), delimiter=cfg.separador)):
            if [c.strip() for c in row] == cfg.header_esperado:
                return True
            if not cfg.cabecalho_apos_preambulo and numero == 0:
                return False
        return False
    except Exception:
        return False
