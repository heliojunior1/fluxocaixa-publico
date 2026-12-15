# language: pt
Funcionalidade: Classificação obrigatória × discricionária dos documentos a pagar (desembolso R30–R31, controle-acesso R18)
  Como tesouraria
  Quero que cada documento da fila saia classificado pela regra vigente
  Para separar as despesas obrigatórias das discricionárias na liberação

  Contexto:
    Dado hoje é 20/03/2104 para a classificação
    E o órgão 974431 para a classificação
    E a regra "AL44C pessoal" com máscara "____11", tipo "O", classe "PESSOAL" e ordem 10

  Cenário: Máscara pelo elemento
    Quando a posição de 10/03/2104 traz o documento "D1" de natureza "3.1.90.11"
    Então o documento "D1" de 10/03/2104 tem a classe "PESSOAL" e o tipo "O"

  Cenário: Sem regra fica não classificado e obrigatório
    Quando a posição de 10/03/2104 traz o documento "D2" de natureza "4.4.90.52"
    Então o documento "D2" de 10/03/2104 tem a classe "NAO_CLASSIFICADA" e o tipo "O"

  Cenário: Mudar a regra não reescreve o histórico
    Dado a posição de 10/03/2104 traz o documento "D1" de natureza "3.1.90.11"
    Quando a regra "AL44C pessoal" é inativada
    E a posição de 11/03/2104 traz o documento "D1" de natureza "3.1.90.11"
    Então o documento "D1" de 10/03/2104 tem a classe "PESSOAL" e o tipo "O"
    E o documento "D1" de 11/03/2104 tem a classe "NAO_CLASSIFICADA" e o tipo "O"

  Cenário: Manter sem permissão
    Quando um usuário só com "regra_obrigacao.consultar" inclui uma regra
    Então a resposta da inclusão é 403
