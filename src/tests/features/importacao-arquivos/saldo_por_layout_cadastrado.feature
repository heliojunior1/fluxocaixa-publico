# language: pt
Funcionalidade: Saldo pela tela com layout cadastrado (importacao-arquivos R17)
  Change importar-saldo-por-layout-cadastrado — terceira parte da CH-23. Fonte
  fictícia "Relatório R17" (arquivo, saldo, sistema SISR17, banco constante
  999), conta 999/0001/01000123456, relatório com preâmbulo, 2162.

  Contexto:
    Dado a fonte de layout de relatório "Relatório R17" e a conta do relatório

  Cenário: O layout é detectado, grava AUTOMATIZADO e o modelo do mesmo dia prevalece
    Quando importo pela tela, com o layout detectado, o modelo e o relatório de 01/03/2162
    Então o resumo traz o relatório com o formato "Relatório R17", a data 01/03/2162 e 1 pulada
    Quando confirmo a importação desses arquivos
    Então o fundo "55" em 01/03/2162 tem "1234.00" IMPORTADO
    E o fundo "95" em 01/03/2162 tem "300.00" AUTOMATIZADO do sistema "SISR17"
    E o fundo "95" foi auto-cadastrado com a descrição "PRODUTO SEM CODIGO"

  Cenário: Dois arquivos do mesmo layout para o mesmo dia são recusados os dois
    Quando importo pela tela, com o layout detectado, dois relatórios de 01/03/2162
    Então os dois relatórios estão recusados com "Mais de um arquivo do layout Relatório R17 para o dia 01/03/2162 na mesma importação; envie só um."

  Cenário: Layout escolhido que não reconhece o arquivo recusa o arquivo
    Quando importo pela tela, com o layout "Relatório R17" escolhido, o modelo CSV
    Então o arquivo é recusado com "Cabeçalho da tabela do arquivo não encontrado"

  Cenário: Sem data no conteúdo, o dia vem do nome do arquivo
    Dado o layout "Relatório R17" sem a data de referência e sem o total
    Quando importo pela tela, com o layout detectado, o relatório chamado "rel_21620305.csv"
    Então o resumo traz o relatório com a data 05/03/2162
    Quando confirmo a importação desses arquivos
    Então o fundo "55" em 05/03/2162 tem "1000.00" AUTOMATIZADO do sistema "SISR17"
    Quando importo pela tela, com o layout detectado, o relatório chamado "outro.csv"
    Então o arquivo é recusado com "O arquivo não traz a data do saldo: o nome deve seguir o padrão da fonte"

  Cenário: Data do nome diferente da data de referência recusa o arquivo
    Quando importo pela tela, com o layout detectado, o relatório de 01/03/2162 chamado "rel_21620302.csv"
    Então o arquivo é recusado com "A data do nome do arquivo (02/03/2162) é diferente da \"Data de Referência:\" do arquivo (01/03/2162)."

  Cenário: Dois layouts que reconhecem o arquivo pedem a escolha
    Dado outra fonte "Relatório R17 B" com o mesmo cabeçalho e outro sistema
    Quando importo pela tela, com o layout detectado, o relatório de 01/03/2162
    Então o arquivo é recusado com "O arquivo corresponde a mais de um layout cadastrado"

  Cenário: Layout inativado entre a prévia e a confirmação
    Quando importo pela tela, com o layout detectado, o relatório de 01/03/2162
    E a fonte "Relatório R17" é inativada
    E confirmo a importação desses arquivos
    Então o resultado diz que o relatório foi recusado com "O layout deste arquivo não está mais disponível."

  Cenário: A tela oferece os layouts cadastrados
    Quando abro a tela de saldos
    Então o seletor de layout oferece "Relatório R17"

  Cenário: Layout sem preâmbulo só reconhece o cabeçalho na primeira linha
    Então um layout sem preâmbulo não reconhece o cabeçalho fora da primeira linha

  # --- revisão de importar-saldo-por-layout-cadastrado ----------------------------

  Cenário: A escolha forjada não alcança fonte fora da lista nem responde 500
    Dado uma fonte de arquivo "Relatório R17 Lanc" de lançamentos com o mesmo layout
    Quando importo pela tela, com a fonte "Relatório R17 Lanc" escolhida, o relatório de 01/03/2162
    Então o arquivo é recusado com "O layout escolhido não está disponível."
    Quando envio pela rota o layout "fonte:²"
    Então a rota responde sem erro de servidor

  Cenário: Sistema de origem inativo tira a fonte da lista
    Dado o sistema "SISR17" inativo
    Quando importo pela tela, com o layout detectado, o relatório de 01/03/2162
    Então o arquivo é recusado com "Layout de arquivo inválido"

  Cenário: A linha da prévia é a linha física do relatório
    Quando importo pela tela, com o layout detectado, o relatório de 01/03/2162 com uma conta não cadastrada
    Então a linha com erro de conta aparece como a linha 6 do arquivo

  Cenário: Layouts diferentes no mesmo dia ou o mesmo layout em dias diferentes são aceitos
    Dado outra fonte "Relatório R17 C" com o cabeçalho "Conta;Produto;Valor Final"
    Quando importo pela tela, com o layout detectado, um relatório de cada layout em 01/03/2162
    Então todos os arquivos estão aceitos
    Quando importo pela tela, com o layout detectado, relatórios de 01/03/2162 e 02/03/2162
    Então todos os arquivos estão aceitos

  Cenário: Fonte com o cabeçalho do modelo não transforma o modelo em automatizado
    Dado outra fonte "Relatório R17 M" com o cabeçalho do modelo
    Quando importo pela tela, com o layout detectado, só o modelo
    Então o arquivo está aceito no formato "MODELO"

  Cenário: Data inválida no nome do arquivo
    Quando importo pela tela, com o layout detectado, o relatório de 01/03/2162 chamado "rel_21621345.csv"
    Então o arquivo é recusado com "A data do nome do arquivo (21621345) não é uma data válida."

  Cenário: Erros do motor e linhas válidas saem na ordem do arquivo
    Dado o layout "Relatório R17" sem o total de controle
    Quando importo pela tela, com o layout detectado, o relatório de 01/03/2162 com a primeira conta inválida
    Então as linhas da prévia estão na ordem do arquivo
