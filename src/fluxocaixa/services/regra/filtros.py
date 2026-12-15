"""Filtros reutilizáveis na regra (spec automacao-lancamentos R24).

A marcação é `<F>id</F>` (identificador numérico do filtro). O parser troca
cada marcação pela ÁRVORE do texto vigente do filtro (subexpressão atômica —
substituir texto deixaria a precedência vazar: `X e <F>1</F>` com o filtro
`A ou B` viraria `X e A ou B`).
Dentro de aspas a marcação é literal (o lexer lê o literal antes).

Aqui: mensagens literais da referência, o catálogo de filtros ativos, as
citações de um texto, a medição dos limites (tamanho expandido e número de
referências, contando as internas) e o fecho dos dependentes.
"""
from __future__ import annotations

import re

from ..validacao import RegraNegocioError

MARCA = re.compile(r"<F>([0-9]+)</F>")
_FRAGMENTO = re.compile(r"</?f>", re.IGNORECASE)
# 19 dígitos ou mais não é identificador: tratado como inexistente
MAX_DIGITOS_ID = 18
LIMITE_TAMANHO_EXPANDIDO = 20000
LIMITE_REFERENCIAS = 200
# público: filtros encadeados demais estouravam a recursão (500)
MAX_PROFUNDIDADE = 50

MARCACAO_MALFORMADA = ("A regra tem marcação de filtro malformada: a referência a filtro é "
                       "<F>id</F>, com o número do filtro.")


def mensagem_inexistente(seq) -> str:
    return f"A regra referencia o filtro {seq}, inexistente ou inativo."


def mensagem_profundidade() -> str:
    return (f"A regra encadeia filtros demais: passa de {MAX_PROFUNDIDADE} filtros um dentro "
            "do outro. Reduza o encadeamento.")


def mensagem_ciclo(seq) -> str:
    return f"Referência circular encontrada no filtro {seq}."


def mensagem_tamanho() -> str:
    return (f"A regra, com os filtros que ela usa, fica grande demais: passa de "
            f"{LIMITE_TAMANHO_EXPANDIDO} caracteres. Reduza a regra ou os filtros.")


def mensagem_referencias() -> str:
    return (f"A regra usa filtros demais: passa de {LIMITE_REFERENCIAS} referências a filtro, "
            "contando as que estão dentro dos filtros. Reduza a regra ou os filtros.")


def carregar_filtros() -> dict[int, str]:
    """`{seq: texto vigente}` dos filtros ATIVOS (só eles entram na regra)."""
    from ...models import FiltroRegra

    return {f.seq_filtro_regra: f.txt_filtro
            for f in FiltroRegra.query.filter_by(ind_status='A').all()}


def _fora_de_aspas(texto: str) -> str:
    """O texto com os literais entre aspas simples apagados (mesma regra do
    lexer: aspas sem fechar deixam o resto como está — o parser acusa)."""
    partes, i = [], 0
    while True:
        ini = texto.find("'", i)
        if ini == -1:
            partes.append(texto[i:])
            break
        fim = texto.find("'", ini + 1)
        if fim == -1:
            partes.append(texto[i:])
            break
        partes.append(texto[i:ini] + " " * (fim - ini + 1))
        i = fim + 1
    return "".join(partes)


def citacoes(texto: str) -> list[int]:
    """Identificadores citados (fora de aspas), na ordem e com repetição.
    Marcação malformada é recusada."""
    limpo = _fora_de_aspas(texto or "")
    if _FRAGMENTO.search(MARCA.sub("", limpo)):
        raise RegraNegocioError(MARCACAO_MALFORMADA)
    return [int(m.group(1)) if len(m.group(1)) <= MAX_DIGITOS_ID else m.group(1)
            for m in MARCA.finditer(limpo)]


def medir(texto: str, filtros: dict[int, str]) -> None:
    """Recusa a regra cujo tamanho expandido passa de 20.000 caracteres ou
    que cita mais de 200 filtros (contando os internos). Ciclo e inexistente
    são do parser; aqui só se evita contar sem fim."""
    memo: dict[int, tuple[int, int]] = {}

    def medida(seq: int, pilha: tuple) -> tuple[int, int]:
        if seq in memo:
            return memo[seq]
        if seq in pilha or seq not in filtros or len(pilha) >= MAX_PROFUNDIDADE:
            return (0, 0)  # o parser recusa com a mensagem própria
        tamanho, refs = _medida_do_texto(filtros[seq], pilha + (seq,))
        memo[seq] = (tamanho, refs)
        return memo[seq]

    def _medida_do_texto(txt: str, pilha: tuple) -> tuple[int, int]:
        tamanho = len(MARCA.sub("", txt))
        refs = 0
        for citado in citacoes(txt):
            t, r = medida(citado, pilha)
            tamanho += t
            refs += 1 + r
            if refs > LIMITE_REFERENCIAS:
                raise RegraNegocioError(mensagem_referencias())
            if tamanho > LIMITE_TAMANHO_EXPANDIDO:
                raise RegraNegocioError(mensagem_tamanho())
        return tamanho, refs

    tamanho, refs = _medida_do_texto(texto, ())
    if refs > LIMITE_REFERENCIAS:
        raise RegraNegocioError(mensagem_referencias())
    if tamanho > LIMITE_TAMANHO_EXPANDIDO:
        raise RegraNegocioError(mensagem_tamanho())


def alcancados(texto: str, filtros: dict[int, str]) -> set[int]:
    """Filtros que a regra alcança, direta ou indiretamente."""
    vistos: set[int] = set()
    pilha = [c for c in _citacoes_toleradas(texto)]
    while pilha:
        seq = pilha.pop()
        if seq in vistos or seq not in filtros:
            continue
        vistos.add(seq)
        pilha.extend(_citacoes_toleradas(filtros[seq]))
    return vistos


def _citacoes_toleradas(texto: str) -> list[int]:
    try:
        return citacoes(texto)
    except RegraNegocioError:
        return [int(m.group(1)) for m in MARCA.finditer(_fora_de_aspas(texto or ""))
                if len(m.group(1)) <= MAX_DIGITOS_ID]
