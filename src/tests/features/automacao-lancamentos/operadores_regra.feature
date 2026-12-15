# language: pt
Funcionalidade: Operadores é nulo, contém e termina com (automacao-lancamentos R7, R10, R5)
  Change ampliar-operadores-da-regra — porte dos operadores do construtor de
  regras da referência, em pt-BR.

  Contexto:
    Dado os termos de regra padrão e o termo "Código da Emenda" cadastrados
    E linhas na staging de "SIS16C" em 2213 com emendas preenchida, vazia, nula e ausente

  Esquema do Cenário: Operadores novos selecionam pela regra
    Quando confiro em 2213 a regra "<regra>"
    Então a regra seleciona <n> registros

    Exemplos:
      | regra                                | n |
      | Natureza contém '120'                | 2 |
      | Natureza contem '120'                | 2 |
      | Natureza termina com '01'            | 2 |
      | Código da Emenda é nulo              | 3 |
      | não Código da Emenda é nulo          | 1 |
      | Natureza contém '%'                  | 1 |
      | Natureza começa com '2222%'          | 1 |
      | Natureza começa com'1112'            | 2 |
      | Natureza  termina   com '01'         | 2 |
      | Valor é nulo                         | 0 |
      | Data é nulo                          | 0 |
      | Natureza começa com '%'              | 0 |
      | Natureza termina com '%'             | 0 |
      | Natureza começa com '1112000_'       | 0 |
      | Natureza termina com 01              | 2 |

  Esquema do Cenário: Usos inválidos dos operadores novos
    Quando confiro em 2213 a regra "<regra>"
    Então a regra é inválida com "<trecho>"

    Exemplos:
      | regra                              | trecho                                                            |
      | Valor contém '1'                   | o operador 'contém' não se aplica ao termo 'Valor' (tipo NUMERO)   |
      | Data termina com '1'               | o operador 'termina com' não se aplica ao termo 'Data' (tipo DATA) |
      | Código da Emenda é nulo 'x'        | trecho sobrando                                                    |
      | Natureza contém                    | esperava LITERAL                                                   |
      | Valor termina com '1'              | o operador 'termina com' não se aplica ao termo 'Valor' (tipo NUMERO) |
      | Data contém '1'                    | o operador 'contém' não se aplica ao termo 'Data' (tipo DATA)      |
      | Natureza contém ''                 | informe o valor de 'contém'                                        |
      | Coisa com Algo = '1'               | termo não reconhecido: 'Coisa com Algo'                            |

  Cenário: O builder monta é nulo, a negação e mantém o zero à esquerda
    Quando monto no builder "Código da Emenda" "NULO" sem valor negado e "Natureza" "TERMINA_COM" "00"
    Então a regra montada é "não Código da Emenda é nulo e Natureza termina com '00'"
    E reaberta no builder ela volta com 2 linhas, a primeira negada e sem valor

  Esquema do Cenário: Nome de termo não pode começar por palavra da regra
    Quando cadastro o termo "<nome> Algo"
    Então recebo a recusa do termo "O nome do termo não pode começar por '<nome>'"

    Exemplos:
      | nome    |
      | E       |
      | Ou      |
      | Não     |
      | Nao     |
      | Em      |
      | Começa  |
      | Termina |
      | Contém  |
      | Contem  |
      | É       |
      | Com     |
      | Nulo    |

  Cenário: Termo legado com nome reservado continua editável sem renomear
    Dado um termo legado "Em Aberto" gravado antes da regra
    Quando altero o tipo do termo "Em Aberto" sem mudar o nome
    Então a alteração do termo é aceita

  Cenário: A rota do builder monta é nulo negado sem valor
    Quando peço ao builder da tela "Natureza" "NULO" sem valor com negação
    Então o builder devolve a regra "não Natureza é nulo"
