# language: pt
Funcionalidade: Lote de documentos a pagar (desembolso R38–R46, controle-acesso R20–R21)
  Como tesouraria
  Quero juntar documentos da fila num lote com finalidade
  Para pedir a liberação deles de uma vez

  Contexto:
    Dado hoje é 20/03/2108 para o lote
    E o órgão 974511 para o lote
    E a posição de 10/03/2108 tem os documentos do lote:
      | documento | fonte | valor  |
      | NE1       | 500   | 100.00 |
      | NE1       | 501   | 50.00  |
      | NE2       | 501   | 30.00  |
      | NE3       | 500   | 12.00  |

  Cenário: Registrar guarda o retrato do documento
    Quando registro um lote com "NE1, NE2" e a finalidade "Folha da semana"
    Então o lote fica pendente com 2 documentos e valor 180.00
    E o documento "NE1" do lote guarda o valor 150.00 e a fonte "500"

  Cenário: Documento em lote vivo é recusado
    Dado um lote registrado com "NE1"
    Quando tento registrar um lote com "NE1, NE3"
    Então o registro é recusado com "já está no lote"

  Cenário: Recusar devolve os documentos à fila
    Dado um lote registrado com "NE1"
    Quando o lote é recusado com a justificativa "Sem caixa"
    Então posso registrar um lote com "NE1"

  Cenário: O lote não fica vazio
    Dado um lote registrado com "NE3"
    Quando tento retirar "NE3" do lote
    Então o registro é recusado com "O lote não pode ficar vazio: para desistir de todos os documentos, recuse o lote."

  Cenário: Retirar e incluir no pendente
    Dado um lote registrado com "NE1, NE2"
    Quando retiro "NE2" do lote
    E incluo "NE3" no lote
    Então o lote fica pendente com 2 documentos e valor 162.00

  Cenário: Recusar sem permissão
    Dado um lote registrado com "NE1"
    Quando um usuário sem "lote_documento.aprovar" recusa o lote
    Então a resposta do lote é 403
