# language: pt
Funcionalidade: Posição diária de documentos a pagar pela extração (desembolso R27–R29, extracao R40)
  Como tesouraria
  Quero receber do sistema contábil a fila completa de documentos de pagamento pendentes
  Para decidir o que liberar a partir de um retrato fiel do dia

  Contexto:
    Dado hoje é 20/03/2102 para os documentos a pagar
    E o órgão 974411 cadastrado
    E o banco SQL externo de documentos a pagar

  Cenário: Layout sem a data de programação é recusado
    Então criar a fonte de documentos sem mapear a programação é recusado com "Fonte de documentos a pagar exige o layout mapeando programação."

  Cenário: Execução grava a posição e o cabeçalho
    Dado os documentos externos
      | orgao  | documento | natureza  | emissao    | programacao | valor  |
      | 974411 | NP1       | 3.3.90.39 | 2102-03-01 | 2102-03-15  | 100.00 |
      | 974411 | NP2       | 3.3.90.39 | 2102-03-02 |             | 50.00  |
    E a fonte de documentos "DP-SQL"
    Quando executo a fonte de documentos "DP-SQL" em 2102-03-20
    Então a execução de documentos termina em "SUCESSO"
    E a posição de 2102-03-20 tem 1 documento ativo de 100,00 e 1 sem programação
    E a saúde da fonte "DP-SQL" mostra a última data 2102-03-20

  Cenário: Resposta vazia zera a fila da data
    Dado os documentos externos
      | orgao  | documento | natureza  | emissao    | programacao | valor  |
      | 974411 | NP1       | 3.3.90.39 | 2102-03-01 | 2102-03-15  | 100.00 |
    E a fonte de documentos "DP-SQL"
    E executei a fonte de documentos "DP-SQL" em 2102-03-20
    E os documentos externos foram retirados
    Quando executo a fonte de documentos "DP-SQL" em 2102-03-20
    Então a execução de documentos termina em "SUCESSO"
    E a posição de 2102-03-20 tem 0 documento ativo de 0,00 e 0 sem programação

  Cenário: Órgão inexistente recusa o lote
    Dado os documentos externos
      | orgao  | documento | natureza  | emissao    | programacao | valor  |
      | 974411 | NP1       | 3.3.90.39 | 2102-03-01 | 2102-03-15  | 100.00 |
      | 999998 | NP9       | 3.3.90.39 | 2102-03-01 | 2102-03-15  | 10.00  |
    E a fonte de documentos "DP-SQL"
    Quando executo a fonte de documentos "DP-SQL" em 2102-03-20
    Então a execução de documentos termina em "ERRO" citando "O órgão 999998 não existe no cadastro"
    E não há posição de 2102-03-20

  Cenário: Data antiga não reescreve a posição histórica
    Dado a fonte de documentos "DP-SQL"
    Então executar a fonte de documentos "DP-SQL" em 2102-03-19 é recusado com "A posição de documentos a pagar é um retrato do momento: execute sem datas ou com a data de hoje."

  Cenário: Erro da origem mantém a fila anterior
    Dado os documentos externos
      | orgao  | documento | natureza  | emissao    | programacao | valor  |
      | 974411 | NP1       | 3.3.90.39 | 2102-03-01 | 2102-03-15  | 100.00 |
    E a fonte de documentos "DP-SQL"
    E executei a fonte de documentos "DP-SQL" em 2102-03-20
    E a consulta da fonte "DP-SQL" perdeu a coluna da programação
    Quando executo a fonte de documentos "DP-SQL" em 2102-03-20
    Então a execução de documentos termina em "ERRO" citando "a fila anterior foi mantida"
    E a posição de 2102-03-20 tem 1 documento ativo de 100,00 e 0 sem programação

  Cenário: Uma fonte ativa de documentos por vez
    Dado a fonte de documentos "DP-SQL"
    Então criar outra fonte de documentos é recusado com "Já existe uma fonte ativa de documentos a pagar: DP-SQL. Inative-a antes."

  Cenário: Defasagem de um dia grava a posição de ontem
    Dado os documentos externos
      | orgao  | documento | natureza  | emissao    | programacao | valor  |
      | 974411 | NP1       | 3.3.90.39 | 2102-03-01 | 2102-03-15  | 100.00 |
    E a fonte de documentos "DP-SQL" com defasagem de 1 dia
    Quando executo a fonte de documentos "DP-SQL" sem datas
    Então a execução de documentos termina em "SUCESSO"
    E a posição de 2102-03-19 tem 1 documento ativo de 100,00 e 0 sem programação
