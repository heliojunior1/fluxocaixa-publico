# language: pt
Funcionalidade: Correspondência natureza da despesa → rubrica (desembolso R47–R48, controle-acesso R22)
  Como gestor
  Quero dizer qual rubrica recebe cada natureza de despesa
  Para que a aprovação do lote gere liberações com rubrica

  Contexto:
    Dado hoje é 20/03/2110 com o plano de rubricas da correspondência
    E o órgão 974611 para a correspondência

  Cenário: A primeira correspondência pela ordem vence
    Dado a correspondência "3" para a rubrica "2.948.2" com ordem 20
    E a correspondência "3190" para a rubrica "2.948.1" com ordem 10
    Quando resolvo a natureza "31901100"
    Então a rubrica resolvida é "2.948.1"

  Cenário: Rubrica que não é folha é recusada
    Quando cadastro a correspondência "3190" para a rubrica "2.948"
    Então o cadastro é recusado com "A rubrica 2.948 precisa ser folha ativa de despesa."

  Cenário: Documento sem rubrica aparece no lote pendente
    Dado a correspondência "3190" para a rubrica "2.948.1" com ordem 10
    E a posição de 10/03/2110 traz os documentos com natureza:
      | documento | natureza |
      | NE1       | 31901100 |
      | NE2       | 44905200 |
    Quando registro um lote com os documentos "NE1, NE2"
    Então o detalhe do lote marca sem rubrica só o documento "NE2"
