"""Avaliador próprio de fórmulas de previsão (spec previsao R35).

Porte da implementação de referência (change
`alinhar-avaliador-e-cadastro-de-formula-a-referencia`): descida recursiva
por caractere, sem `eval` nem biblioteca de expressões. Gramática::

    expressao := termo (('+' | '-') termo)*
    termo     := unario (('*' | '/') unario)*
    unario    := ('-' | '+') unario | potencia
    potencia  := primario ('^' unario)?   -- associativa à direita: 2^3^2 = 2^9; -2^2 = -4
    primario  := numero | variavel | '(' expressao ')'
    numero    := digitos ('.' digitos)?   -- ponto decimal; vírgula é recusada; "5." é recusado
    variavel  := letra (letra | digito | '_')*

Qualquer outro símbolo — chamada de função, acesso a membro, vírgula, aspas —
é recusado com a posição (1 = primeiro caractere). Cálculo em `Decimal` com o
contexto do DECIMAL128 (34 dígitos, meio-para-par) e SEM arredondar: os
centavos (meio para cima) saem só na saída (`em_centavos`). Expoente inteiro
com módulo até 999 é exato; fracionário ou maior passa por `math.pow` (pela
representação decimal do float, como na referência).
Divisão por zero é erro, nunca zero.
"""
from __future__ import annotations

import math
from decimal import (
    ROUND_HALF_EVEN, ROUND_HALF_UP, Context, Decimal, DecimalException, InvalidOperation,
)

from .validacao import RegraNegocioError

VARIAVEL_BASE = "base"
LIMITE_TAMANHO = 4000
LIMITE_PROFUNDIDADE = 50
LIMITE_EXPOENTE = 999
# 34 dígitos, meio par: a mesma precisão decimal da referência
_CONTEXTO = Context(prec=34, rounding=ROUND_HALF_EVEN, Emax=6144, Emin=-6143)
# só para os centavos: precisão larga, para valor grande não virar InvalidOperation
_CONTEXTO_CENTAVOS = Context(prec=80, rounding=ROUND_HALF_UP, Emax=999999, Emin=-999999)
_CENTAVO = Decimal("0.01")


class ErroFormula(RegraNegocioError, ValueError):
    """Erro de sintaxe ou de avaliação de fórmula. É `ValueError` também:
    quem trata o erro de avaliação como `ValueError` (lacuna da previsão por
    qualificador) continua tratando."""


class DivisaoPorZeroError(ErroFormula):
    pass


def _erro(posicao: int, motivo: str) -> ErroFormula:
    return ErroFormula(f"Expressão inválida na posição {posicao + 1}: {motivo}.")


def _digito(c: str) -> bool:
    # só 0-9: dígito de outro alfabeto não é número da fórmula
    return "0" <= c <= "9"


def _letra(c: str) -> bool:
    return c.isalpha()


def _espaco(c: str) -> bool:
    # só os brancos ASCII (o NBSP não é branco)
    return c in " \t\n\r\f\v\x1c\x1d\x1e\x1f"


class _Analisador:
    def __init__(self, texto: str):
        self.texto = texto
        self.pos = 0
        self.profundidade = 0
        self.variaveis: dict[str, None] = {}  # ordem de aparição

    # ------------------------------------------------------------ gramática
    # Somas e produtos viram CADEIA (primeiro, [(op, termo), ...]), avaliada em
    # laço: a árvore binária à esquerda de 2000 termos estourava a recursão do
    # Python (a cadeia é lida em laço, sem contar profundidade)
    def expressao(self):
        primeiro, resto = self._termo(), []
        while self._proximo_e("+") or self._proximo_e("-"):
            op = self._consumir()
            resto.append((op, self._termo()))
        return ("cadeia", primeiro, resto) if resto else primeiro

    def _termo(self):
        primeiro, resto = self._unario(), []
        while self._proximo_e("*") or self._proximo_e("/"):
            op = self._consumir()
            resto.append((op, self._unario()))
        return ("cadeia", primeiro, resto) if resto else primeiro

    def _unario(self):
        if self._proximo_e("-") or self._proximo_e("+"):
            negativo = self._consumir() == "-"
            self._entrar()
            operando = self._unario()
            self.profundidade -= 1
            return ("neg", operando) if negativo else operando
        return self._potencia()

    def _potencia(self):
        base = self._primario()
        if self._proximo_e("^"):
            self._consumir()
            self._entrar()
            expoente = self._unario()
            self.profundidade -= 1
            return ("op", "^", base, expoente)
        return base

    def _primario(self):
        self._pular_espacos()
        if self.pos >= len(self.texto):
            raise _erro(self.pos, "a expressão terminou antes do esperado")
        c = self.texto[self.pos]
        if c == "(":
            abertura = self.pos
            self.pos += 1
            self._entrar()
            interno = self.expressao()
            self.profundidade -= 1
            self._pular_espacos()
            if self.pos >= len(self.texto) or self.texto[self.pos] != ")":
                raise _erro(abertura, "parêntese aberto sem fechamento")
            self.pos += 1
            return interno
        if _digito(c) or c == ".":
            return self._numero()
        if _letra(c) or c == "_":
            return self._variavel()
        raise self._simbolo_invalido(self.pos)

    def _numero(self):
        t, inicio = self.texto, self.pos
        while self.pos < len(t) and _digito(t[self.pos]):
            self.pos += 1
        if self.pos < len(t) and t[self.pos] == ".":
            self.pos += 1
            decimais = self.pos
            while self.pos < len(t) and _digito(t[self.pos]):
                self.pos += 1
            if decimais == self.pos:
                raise _erro(inicio, f"número inválido '{t[inicio:self.pos]}'")
        if self.pos == inicio:
            raise self._simbolo_invalido(inicio)
        if self.pos < len(t) and (_letra(t[self.pos]) or t[self.pos] in ",."):
            raise self._simbolo_invalido(self.pos)
        return ("num", Decimal(t[inicio:self.pos]))

    def _variavel(self):
        t, inicio = self.texto, self.pos
        while self.pos < len(t) and (_letra(t[self.pos]) or _digito(t[self.pos]) or t[self.pos] == "_"):
            self.pos += 1
        nome = t[inicio:self.pos]
        depois = self._sem_espaco(self.pos)
        if depois < len(t) and t[depois] in "(.":
            raise _erro(inicio, "chamada de função ou acesso a membro não é permitido: "
                                f"'{self._trecho_de(inicio)}'")
        self.variaveis[nome] = None
        return ("var", nome)

    # ------------------------------------------------------------ apoio
    def _entrar(self):
        self.profundidade += 1
        if self.profundidade > LIMITE_PROFUNDIDADE:
            raise _erro(self.pos - 1, "a expressão tem aninhamento demais "
                                      f"(máximo {LIMITE_PROFUNDIDADE} níveis)")

    def exigir_fim(self):
        self._pular_espacos()
        if self.pos < len(self.texto):
            if self.texto[self.pos] == ")":
                raise _erro(self.pos, "parêntese fechado sem abertura")
            raise self._simbolo_invalido(self.pos)

    def _proximo_e(self, c: str) -> bool:
        self._pular_espacos()
        return self.pos < len(self.texto) and self.texto[self.pos] == c

    def _consumir(self) -> str:
        c = self.texto[self.pos]
        self.pos += 1
        return c

    def _pular_espacos(self):
        self.pos = self._sem_espaco(self.pos)

    def _sem_espaco(self, desde: int) -> int:
        i = desde
        while i < len(self.texto) and _espaco(self.texto[i]):
            i += 1
        return i

    def _trecho_de(self, inicio: int) -> str:
        """O nome e, se houver, o acesso/chamada até o parêntese que fecha."""
        t, i, nivel, fim = self.texto, inicio, 0, False
        while not fim and i < len(t):
            c = t[i]
            if c == "(":
                nivel += 1
                i += 1
            elif c == ")":
                fim = nivel == 0
                if not fim:
                    nivel -= 1
                    i += 1
                    fim = nivel == 0
            elif nivel == 0 and not (_letra(c) or _digito(c) or c in "_."):
                fim = True
            else:
                i += 1
        return t[inicio:i].strip()

    def _simbolo_invalido(self, posicao: int) -> ErroFormula:
        c = self.texto[posicao]
        dica = " (use ponto como separador decimal)" if c == "," else ""
        return _erro(posicao, f"símbolo '{c}' não permitido{dica}; a expressão aceita números, "
                              "+ - * / ^, parênteses e variáveis")


def analisar(expressao: str):
    """Árvore da expressão; `ErroFormula` com a posição se inválida."""
    if expressao is None or all(_espaco(c) for c in expressao):
        raise ErroFormula("A expressão da fórmula é obrigatória.")
    if len(expressao) > LIMITE_TAMANHO:
        raise ErroFormula(f"A expressão da fórmula deve ter no máximo {LIMITE_TAMANHO} caracteres.")
    analisador = _Analisador(expressao)
    raiz = analisador.expressao()
    analisador.exigir_fim()
    return raiz


def variaveis(arvore) -> list[str]:
    """Variáveis usadas, na ordem em que aparecem."""
    vistas: dict[str, None] = {}

    # pilha explícita: nada de recursão proporcional ao tamanho da expressão
    pilha = [arvore]
    ordem = []
    while pilha:
        no = pilha.pop()
        if no[0] == "var":
            ordem.append(no[1])
        elif no[0] == "neg":
            pilha.append(no[1])
        elif no[0] == "op":
            pilha.extend((no[3], no[2]))
        elif no[0] == "cadeia":
            pilha.extend(termo for _, termo in reversed(no[2]))
            pilha.append(no[1])
    for nome in ordem:
        vistas[nome] = None
    return list(vistas)


# ------------------------------------------------------------------ avaliação

def _potencia(base: Decimal, expoente: Decimal) -> Decimal:
    inteiro = expoente == expoente.to_integral_value()
    if inteiro and abs(expoente) <= LIMITE_EXPOENTE:
        n = int(expoente)
        if n < 0 and base == 0:
            raise DivisaoPorZeroError("divisão por zero ao avaliar a fórmula")
        if n == 0:
            return Decimal(1)  # 0^0 = 1, como na referência (o decimal do Python recusa)
        if n > 0:
            return _CONTEXTO.power(base, n)
        return _CONTEXTO.divide(Decimal(1), _CONTEXTO.power(base, -n))
    try:
        resultado = math.pow(float(base), float(expoente))
    except (ValueError, OverflowError):
        resultado = math.nan
    if math.isnan(resultado) or math.isinf(resultado):
        raise ErroFormula("potência sem resultado real ao avaliar a fórmula")
    # pela representação decimal do float, como na referência
    return _CONTEXTO.create_decimal(repr(resultado))


def _avaliar(no, valores: dict) -> Decimal:
    tipo = no[0]
    if tipo == "num":
        return no[1]
    if tipo == "var":
        return valores[no[1]]
    if tipo == "neg":
        return _avaliar(no[1], valores).copy_negate()  # exato, como negate()
    if tipo == "cadeia":
        acumulado = _avaliar(no[1], valores)
        for op, termo in no[2]:
            acumulado = _operar(op, acumulado, _avaliar(termo, valores))
        return acumulado
    _, op, a, b = no
    return _operar(op, _avaliar(a, valores), _avaliar(b, valores))


def _operar(op: str, x: Decimal, y: Decimal) -> Decimal:
    if op == "+":
        return _CONTEXTO.add(x, y)
    if op == "-":
        return _CONTEXTO.subtract(x, y)
    if op == "*":
        return _CONTEXTO.multiply(x, y)
    if op == "/":
        if y == 0:
            raise DivisaoPorZeroError("divisão por zero ao avaliar a fórmula")
        return _CONTEXTO.divide(x, y)
    return _potencia(x, y)


def _como_decimal(nome: str, bruto) -> Decimal:
    try:
        # float vai pelo texto: Decimal(0.1) traria o erro binário inteiro
        valor = bruto if isinstance(bruto, Decimal) else Decimal(str(bruto))
    except (InvalidOperation, ValueError, TypeError):
        raise ErroFormula(f"Valor inválido para \"{nome}\": {bruto!r}") from None
    if not valor.is_finite():  # NaN/inf vindos de pipeline em float
        raise ErroFormula(f"Valor inválido para \"{nome}\": {bruto!r}")
    return valor


def avaliar(expressao: str, valores: dict) -> Decimal:
    """Avalia SEM arredondar (centavos só na saída — `em_centavos`).
    Variável sem valor: "Sem base para a variável base." ou "parâmetro X sem
    valor no cenário" (a primeira na ordem de aparição)."""
    arvore = analisar(expressao)
    convertidos = {}
    for nome in variaveis(arvore):
        if valores.get(nome) is None:
            raise ErroFormula("Sem base para a variável base." if nome == VARIAVEL_BASE
                              else f"parâmetro {nome} sem valor no cenário")
        convertidos[nome] = _como_decimal(nome, valores[nome])
    try:
        resultado = _avaliar(arvore, convertidos)
    except ErroFormula:
        raise
    except (DecimalException, ArithmeticError):
        raise ErroFormula("valor fora do limite numérico ao avaliar a fórmula") from None
    if not resultado.is_finite():
        raise ErroFormula("valor fora do limite numérico ao avaliar a fórmula")
    return resultado


def em_centavos(valor: Decimal) -> Decimal:
    """Centavos pelo arredondamento comercial (meio para cima) — a saída."""
    try:
        centavos = valor.quantize(_CENTAVO, rounding=ROUND_HALF_UP, context=_CONTEXTO_CENTAVOS)
        # Decimal tem zero com sinal (o decimal da referência não): -0.00 vira 0.00
        return centavos.copy_abs() if centavos.is_zero() else centavos
    except DecimalException:
        raise ErroFormula("valor fora do limite numérico ao avaliar a fórmula") from None


def avaliar_em_centavos(expressao: str, valores: dict) -> Decimal:
    return em_centavos(avaliar(expressao, valores))
