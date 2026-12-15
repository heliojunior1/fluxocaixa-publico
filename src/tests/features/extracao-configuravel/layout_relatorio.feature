# language: pt
Funcionalidade: Layout de arquivo em formato de relatório (extracao-configuravel R33)
  Change layout-de-relatorio-no-motor-de-arquivo — porte da leitura de extrato
  em formato de relatório da referência, de forma genérica. Relatório fictício:
  preâmbulo com data de referência e total, tabela Conta;Produto;Valor Líquido,
  agência 0001, de-para "PRODUTO SEM CODIGO" → 95.

  Cenário: Relatório válido: preâmbulo, conta composta, código sem zeros, de-para e data de referência
    Quando leio o relatório do dia 01/03/2161 com o total "1.500,00"
    Então saem 2 linhas e 1 aviso
    E a linha do fundo "55" tem agência "0001", conta "01000123456", saldo "1000.00" e data 01/03/2161
    E a linha do fundo "95" tem a descrição "PRODUTO SEM CODIGO"
    E o aviso diz "produto sem código fora do de-para: 'OUTRO SEM CODIGO' — linha pulada"

  Cenário: Total de controle exato, inclusive a linha pulada
    Quando leio o relatório do dia 01/03/2161 com o total "1.499,99"
    Então o arquivo é recusado com "A soma dos valores das linhas (R$ 1.500,00) é diferente do \"Total:\" do arquivo (R$ 1.499,99)."

  Cenário: Data de referência diferente do dia esperado
    Quando leio o relatório do dia 02/03/2161 com o total "1.500,00"
    Então o arquivo é recusado com "O dia esperado (02/03/2161) é diferente da \"Data de Referência:\" do arquivo (01/03/2161)."

  Cenário: Agência diferente da constante recusa o arquivo
    Quando leio o relatório com uma linha da agência "0002"
    Então o arquivo é recusado com "A linha 7 tem num_agencia \"0002\"; o arquivo é de num_agencia \"0001\"."

  Cenário: Estrutura do relatório
    Quando leio o relatório sem a linha da data de referência
    Então o arquivo é recusado com "O arquivo não traz a \"Data de Referência:\"."
    Quando leio o relatório com a data de referência "1/3/2161"
    Então o arquivo é recusado com "A \"Data de Referência:\" do arquivo (\"1/3/2161\") não está no formato dd/mm/aaaa."
    Quando leio o relatório sem a linha do total
    Então o arquivo é recusado com "O arquivo não traz o \"Total:\"."
    Quando leio o relatório com o cabeçalho "Conta;Produto;Valor"
    Então o arquivo é recusado com "Cabeçalho da tabela do arquivo não encontrado: esperado \"Conta;Produto;Valor Líquido\", recebido \"Conta;Produto;Valor\"."
    Quando leio o relatório com uma conta "ABC"
    Então o arquivo é recusado com "Linha 5: conta \"ABC\" fora do padrão \"<agência> <conta>\""

  Cenário: Arquivo recusado não derruba os outros dias da janela
    Dado na pasta de extração o relatório de 01/03/2161 com o total "1.500,00" e o de 02/03/2161 com o total "1,00"
    Quando o conector lê a janela de 01/03/2161 a 02/03/2161
    Então o conector entrega 2 linhas de 01/03/2161 e um erro do arquivo de 02/03/2161

  Cenário: Validação do layout e a transformação antiga intacta
    Então o layout com preâmbulo sem header esperado é recusado
    E o layout com de-para repetido depois de normalizar é recusado
    E a transformação "codigo_antes_hifen" mantém os zeros de "0055 - FUNDO ALFA"

  # --- revisão de layout-de-relatorio-no-motor-de-arquivo -------------------------

  Cenário: Layout existente com valor sem a transformação decimal continua funcionando
    Então um layout antigo com o valor em texto lê "1234.56" sem erro

  Cenário: Execução completa: o banco constante preenche a linha e o saldo é gravado automatizado
    Dado a conta "999/0001/01000123456" cadastrada e o sistema "SISREL"
    E uma fonte de saldos do relatório com o banco constante "999" e a pasta com o relatório de 01/03/2161
    Quando executo a fonte para 01/03/2161
    Então a execução termina "SUCESSO" com 2 linhas inseridas
    E a conta tem o saldo "1000.00" no fundo "55" em 01/03/2161 com origem automatizada

  Cenário: Regras finas do relatório
    Então sem de-para configurado o produto sem código é pulado com aviso
    E com rótulo repetido vale o último e rótulo vazio "não traz"
    E o total "1.500,004" é recusado como valor inválido
    E uma linha com uma coluna a mais recusa o arquivo
    E uma coluna de data no layout não é sobrescrita pela data de referência
    E um arquivo em Latin-1 com layout UTF-8 vira recusa do arquivo
    E o layout com rótulos sem preâmbulo é recusado

  Cenário: O conector confere o dia de cada arquivo; nome fixo é lido uma vez na janela
    Dado na pasta de extração o relatório de 02/03/2161 com a data de 01/03/2161
    Quando o conector lê a janela de 02/03/2161 a 02/03/2161
    Então o conector entrega só um erro "O dia esperado (02/03/2161) é diferente"
    Dado na pasta de extração o relatório de nome fixo com a data de 01/03/2161
    Quando o conector lê o nome fixo na janela de 27/02/2161 a 02/03/2161
    Então o conector entrega 2 linhas de 01/03/2161 e nenhum erro

  Cenário: Arquivo de hoje recusado não conta como carga do dia para a repescagem
    Então uma execução PARCIAL de hoje com o arquivo de hoje recusado não dispensa a repescagem
