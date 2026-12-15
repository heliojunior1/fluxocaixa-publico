"""Nós da AST da regra de classificação (spec automacao-lancamentos R7).

A AST é o **contrato** entre o parser e o renderer: o parser só produz nós
validados e o renderer é o único ponto que fala com o banco. Nenhum estágio
constrói texto SQL — é isso que fecha, por construção, a injeção de SQL: o
texto da regra nunca é concatenado em comando.
"""
from dataclasses import dataclass
from typing import Union

# Operadores de comparação da gramática (rótulo em pt-BR → chave interna)
OP_IGUAL = 'IGUAL'
OP_DIFERENTE = 'DIFERENTE'
OP_COMECA_COM = 'COMECA_COM'
OP_MAIOR = 'MAIOR'
OP_MENOR = 'MENOR'
OP_MAIOR_IGUAL = 'MAIOR_IGUAL'
OP_MENOR_IGUAL = 'MENOR_IGUAL'
OP_EM = 'EM'
# change ampliar-operadores-da-regra: textuais e o teste de vazio
OP_CONTEM = 'CONTEM'
OP_TERMINA_COM = 'TERMINA_COM'
OP_NULO = 'NULO'          # unário: não leva valor

# Rótulo pt-BR de cada operador, para mensagens de erro
ROTULO_OP = {
    OP_IGUAL: '=',
    OP_DIFERENTE: '<>',
    OP_COMECA_COM: 'começa com',
    OP_MAIOR: '>',
    OP_MENOR: '<',
    OP_MAIOR_IGUAL: '>=',
    OP_MENOR_IGUAL: '<=',
    OP_EM: 'em',
    OP_CONTEM: 'contém',
    OP_TERMINA_COM: 'termina com',
    OP_NULO: 'é nulo',
}

OPS_SEM_VALOR = {OP_NULO}
# operadores de texto: o valor é sempre literal de texto (zero à esquerda conta)
OPS_TEXTUAIS = {OP_COMECA_COM, OP_CONTEM, OP_TERMINA_COM}

# Operadores aceitos por tipo de termo (TermoRegra.cod_tipo).
# `começa com` é textual; comparadores de ordem não fazem sentido em TEXTO.
OPS_POR_TIPO = {
    'TEXTO': {OP_IGUAL, OP_DIFERENTE, OP_COMECA_COM, OP_EM,
              OP_CONTEM, OP_TERMINA_COM, OP_NULO},
    'NUMERO': {OP_IGUAL, OP_DIFERENTE, OP_MAIOR, OP_MENOR,
               OP_MAIOR_IGUAL, OP_MENOR_IGUAL, OP_EM, OP_NULO},
    'DATA': {OP_IGUAL, OP_DIFERENTE, OP_MAIOR, OP_MENOR,
             OP_MAIOR_IGUAL, OP_MENOR_IGUAL, OP_NULO},
}


@dataclass(frozen=True)
class Campo:
    """Referência resolvida a um campo da staging (via `fluxo_termo_regra`)."""

    nom_termo: str        # rótulo original, para mensagens
    cod_origem_campo: str  # COLUNA | ATRIBUTO
    nom_campo: str        # coluna (whitelist) ou chave do json_atributos
    cod_tipo: str         # TEXTO | NUMERO | DATA


@dataclass(frozen=True)
class Comparacao:
    campo: Campo
    operador: str
    valor: str | int | float | list | None   # None em `é nulo`


@dataclass(frozen=True)
class E:
    esquerda: 'No'
    direita: 'No'


@dataclass(frozen=True)
class Ou:
    esquerda: 'No'
    direita: 'No'


@dataclass(frozen=True)
class Nao:
    operando: 'No'


No = Union[Comparacao, E, Ou, Nao]
