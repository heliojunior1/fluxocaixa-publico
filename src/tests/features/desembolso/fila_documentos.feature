# language: pt
Funcionalidade: Fila de documentos a pagar (desembolso R32–R37, controle-acesso R19)
  Como tesouraria
  Quero consultar a fila de documentos da última posição importada
  Para escolher o que pagar com os filtros da programação financeira

  Contexto:
    Dado hoje é 20/03/2106 para a fila
    E o órgão 974451 para a fila
    E a Conta Única fictícia é a agência "0001" conta "99999"
    E a posição de 10/03/2106 tem os itens:
      | documento | fonte | natureza | valor | conta |
      | NE1       | 500   | 339039   | 10.00 | 99999 |
      | NE1       | 501   | 319011   | 5.50  | 99999 |
      | NE2       | 501   | 339039   | 7.00  | 99999 |
      | NE3       | 500   | 339039   | 4.00  | 12345 |

  Cenário: Um item casando traz o documento inteiro
    Quando consulto a fila filtrando a fonte "500"
    Então a fila mostra só os documentos "NE1"
    E o documento "NE1" da fila vale 15.50 com 2 itens

  Cenário: Documento de outra conta fica fora da fila e entra na lista própria
    Quando consulto a fila sem filtro
    Então a fila mostra só os documentos "NE1, NE2"
    E a lista de outra conta mostra a conta "12345" com 1 documento de 4.00

  Cenário: Período de programação invertido é recusado
    Quando consulto a fila com a programação de 15/03/2106 a 01/03/2106
    Então a consulta é recusada com "A data de início da programação não pode ser posterior à data de fim."

  Cenário: Consultar sem permissão
    Quando um usuário sem "documento_pagar.consultar" abre a fila
    Então a resposta da fila é 403
