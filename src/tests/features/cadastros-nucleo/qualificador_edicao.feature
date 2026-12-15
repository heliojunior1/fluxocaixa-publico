# language: pt
Funcionalidade: Edição de qualificador
  Spec `cadastros-nucleo` R18 (como a referência): a edição grava só a
  descrição e a categoria fiscal; código e pai não mudam dentro do exercício.

  ⚠️ Esta funcionalidade existe porque a suíte inteira — 566 pytest e 48
  Playwright — passou verde com a edição respondendo 500. O único teste que
  chamava `update_qualificador` esperava um erro de negócio levantado ANTES da
  linha quebrada, então o caminho de SUCESSO nunca era executado. Teste que só
  cobre o caminho de erro de uma função não cobre a função.

  Ramo "7.2" — fora das raízes 1/2, para não entrar nas varreduras de relatório
  de outros testes.

  Cenário: Alteração bem-sucedida grava os três campos
    Dado o qualificador "7.2" chamado "Bloco Origem"
    E o qualificador "7.2.1" chamado "Rubrica Editavel" sob "7.2"
    Quando altero "7.2.1" para descrição "Rubrica Renomeada" com categoria "EDUCACAO"
    Então o qualificador "7.2.1" tem descrição "Rubrica Renomeada"
    E o qualificador "7.2.1" tem categoria própria "EDUCACAO"
    E o qualificador "7.2.1" tem pai "7.2"

  Cenário: Remover a marcação de categoria é possível
    Dado o qualificador "7.2" chamado "Bloco Origem"
    E o qualificador "7.2.1" chamado "Rubrica Marcada" sob "7.2" com categoria "SAUDE"
    Quando altero "7.2.1" para descrição "Rubrica Marcada" sem categoria
    Então o qualificador "7.2.1" não tem categoria própria

  Cenário: Código não muda na edição
    Dado o qualificador "7.2" chamado "Bloco Origem"
    E o qualificador "7.2.1" chamado "Rubrica Fixa" sob "7.2"
    Quando edito "7.2.1" informando o código "7.2.2"
    Então recebo a recusa "O código do qualificador não pode ser alterado."
    E o qualificador "7.2.1" tem descrição "Rubrica Fixa"

  Cenário: Pai não muda na edição
    Dado o qualificador "7.2" chamado "Bloco Origem"
    E o qualificador "7.9" chamado "Outro Bloco"
    E o qualificador "7.2.1" chamado "Rubrica Fixa" sob "7.2"
    Quando edito "7.2.1" informando o pai "7.9"
    Então recebo a recusa "O qualificador pai não pode ser alterado."
    E o qualificador "7.2.1" tem pai "7.2"

  Cenário: Descrição em branco mantém a gravada
    Dado o qualificador "7.2" chamado "Bloco Origem"
    E o qualificador "7.2.1" chamado "Rubrica Fixa" sob "7.2"
    Quando altero "7.2.1" com a descrição em branco
    Então o qualificador "7.2.1" tem descrição "Rubrica Fixa"

  Cenário: Descrição duplicada no exercício é recusada
    Dado o qualificador "7.2" chamado "Bloco Origem"
    E o qualificador "7.2.1" chamado "Rubrica Um" sob "7.2"
    E o qualificador "7.2.2" chamado "Rubrica Dois" sob "7.2"
    Quando edito "7.2.2" com a descrição "rubrica um"
    Então recebo a recusa "Já existe qualificador ativo com esta descrição no exercício"

  Cenário: Código e pai em branco contam como não informados
    Dado o qualificador "7.2" chamado "Bloco Origem"
    E o qualificador "7.2.1" chamado "Rubrica Fixa" sob "7.2"
    Quando altero "7.2.1" para "Rubrica Nova" sem informar código nem pai
    Então o qualificador "7.2.1" tem descrição "Rubrica Nova"
    E o qualificador "7.2.1" tem pai "7.2"
