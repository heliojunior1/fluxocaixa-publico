# language: pt
Funcionalidade: Aprovação e anulação do lote de documentos (desembolso R49–R53, controle-acesso R23)
  Como gestor
  Quero aprovar o lote conferindo cada documento com a posição
  Para gerar as liberações e poder anulá-las pelo lote

  Contexto:
    Dado hoje é 20/03/2110 com rubricas para aprovar
    E a posição de 10/03/2110 do órgão 974711 tem:
      | documento | fonte | natureza | valor |
      | NE1       | 500   | 31901100 | 100   |
      | NE1       | 501   | 31901100 | 50    |
      | NE2       | 500   | 31901100 | 30    |

  Cenário: Aprovar gera uma liberação por documento e fonte
    Dado um lote pendente com "NE1, NE2"
    Quando aprovo o lote
    Então o lote fica liberado com 3 liberações confirmadas somando 180.00

  Cenário: Segregação ligada impede quem registrou de aprovar
    Dado a segregação entre registrar e aprovar ligada
    E um lote pendente com "NE1"
    Quando aprovo o lote
    Então a aprovação é recusada com "O aprovador deve ser diferente de quem registrou ou alterou o lote."

  Cenário: Quem incluiu documento no lote não o aprova
    Dado a segregação entre registrar e aprovar ligada
    E um lote pendente com "NE1"
    E o documento "NE2" incluído no lote pela pessoa 2
    Quando a pessoa 2 aprova o lote
    Então a aprovação é recusada com "O aprovador deve ser diferente de quem registrou ou alterou o lote."

  Cenário: Quem retirou documento do lote não o aprova
    Dado a segregação entre registrar e aprovar ligada
    E um lote pendente com "NE1, NE2"
    E o documento "NE2" retirado do lote pela pessoa 2
    Quando a pessoa 2 aprova o lote
    Então a aprovação é recusada com "O aprovador deve ser diferente de quem registrou ou alterou o lote."

  Cenário: Um terceiro aprova o lote alterado por outra pessoa
    Dado a segregação entre registrar e aprovar ligada
    E um lote pendente com "NE1"
    E o documento "NE2" incluído no lote pela pessoa 2
    Quando a pessoa 3 aprova o lote
    Então o lote fica liberado com 3 liberações confirmadas somando 180.00

  Cenário: Sem parâmetro gravado a segregação vale
    Dado nenhum parâmetro de segregação gravado
    E um lote pendente com "NE1"
    Quando aprovo o lote
    Então a aprovação é recusada com "O aprovador deve ser diferente de quem registrou ou alterou o lote."

  Cenário: Gestor não altera a segregação
    Dado que estou autenticado na programação financeira com o perfil "GESTOR_FINANCEIRO"
    Quando tento ligar a segregação pela tela
    Então a resposta da segregação é 403

  Cenário: Anular um documento cancela só as liberações dele
    Dado um lote pendente com "NE1, NE2"
    E o lote aprovado
    Quando anulo o documento "NE1" com a justificativa "Erro"
    Então o lote continua liberado com 1 liberação confirmada

  Cenário: Cancelar pela tela de liberações é recusado
    Dado um lote pendente com "NE2"
    E o lote aprovado
    Quando cancelo a liberação pela tela de liberações
    Então a aprovação é recusada com "anule o documento pelo lote"
