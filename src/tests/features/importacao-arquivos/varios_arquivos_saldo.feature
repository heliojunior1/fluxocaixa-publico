# language: pt
Funcionalidade: Vários arquivos de saldo pela tela (importacao-arquivos R16)
  Change importar-varios-arquivos-de-saldo — porte da leitura de arquivos de
  saldo da referência. Conta fictícia 993/0001/VA-1, fundo VAF1, ano 2161.

  Contexto:
    Dado a conta e o fundo dos vários arquivos de saldo

  Cenário: Arquivo com erro de estrutura é recusado sozinho; os outros seguem
    Quando envio pela tela os arquivos de saldo:
      | nome    | conteudo                                                                                  |
      | a.csv   | Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo\n01/03/2161;993;0001;VA-1;VAF1;;;1.234,56 |
      | b.csv   | Foo;Bar\n1;2                                                                              |
      | c.pdf   | qualquer                                                                                  |
    Então o resumo mostra "a.csv" aceito com 1 válida e soma "1234.56"
    E o resumo mostra "b.csv" recusado com "Layout de arquivo inválido"
    E o resumo mostra "c.pdf" recusado com "Formato de arquivo não suportado"
    Quando confirmo a importação pela tela
    Então a tela informa "Importação concluída: 1 registro(s) gravado(s)."
    E a tela informa "a.csv: 1 gravado(s); b.csv: recusado (Layout de arquivo inválido"
    E o saldo de 01/03/2161 é "1234.56"

  Cenário: Validações de linha estritas, com os erros acumulados
    Quando analiso o arquivo de saldo:
      """
      Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo
      01/03/2161;993;0001;VA-1;VAF1;;;1234.56
      31/02/2161;993;0001;VA-1;VAF1;;;10,00
      02/03/2161;993;0001;VA-1;VAF1;;;12345678901234567,00
      03/03/2161;993;0001;VA-1;FUNDOLONGO11;abc;;
      04/03/2161;993;0001;VA-1;;;;1,00

      05/03/2161;993;0001;VA-1;VAF1;1.000;;1.000,00
      """
    Então a linha 2 do arquivo tem o erro 'Saldo: Valor "1234.56" em formato inválido: use vírgula decimal e, se houver ponto de milhar, duas casas decimais (ex.: 1234,56 ou 1.234,56).'
    E a linha 3 do arquivo tem o erro 'Data "31/02/2161" inválida: use uma data existente no formato dd/MM/aaaa.'
    E a linha 4 do arquivo tem o erro "O valor do saldo deve ter no máximo 16 algarismos antes da vírgula."
    E a linha 5 do arquivo tem o erro "O código do fundo deve ter no máximo 10 caracteres.; Saldo não informado.; Valor de aplicações inválido."
    E a linha 6 do arquivo tem o erro "Fundo não informado."
    E a linha 8 do arquivo tem o erro "Valor de aplicações inválido."

  Cenário: Arquivo vazio, ilegível ou com aspas sem fechar é recusado
    Quando envio pela tela os arquivos de saldo:
      | nome    | conteudo                                                     |
      | v.csv   | Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo |
      | a.csv   | Data;Conta;Valor\n"01/03/2161;993/0001/VA-1;1,00          |
    E envio também um arquivo em Latin-1 "l.csv"
    Então o resumo mostra "v.csv" recusado com "O arquivo está vazio."
    E o resumo mostra "a.csv" recusado com "aspas sem fechar"
    E o resumo mostra "l.csv" recusado com "Não foi possível ler o arquivo: use a codificação UTF-8."

  Cenário: Mais de 10 arquivos recusa o envio
    Quando envio pela tela 11 arquivos de saldo
    Então a importação é recusada com "Envie no máximo 10 arquivos por importação."

  Cenário: O modelo baixável usa data dd/mm/aaaa e vírgula decimal
    Quando baixo o modelo de saldos
    Então o modelo traz "11/07/2026;104;0001;12345-6;GERAL;0,00;0,00;1.000.000,00"

  # --- revisão de importar-varios-arquivos-de-saldo -------------------------------

  Cenário: Conta de transição com uma barra só é erro da linha, não do envio
    Quando analiso os arquivos de saldo pelo serviço:
      | nome  | conteudo                                              |
      | t.csv | Data;Conta;Valor\n01/03/2161;993/0001;1,00            |
      | o.csv | Data;Conta;Valor\n01/03/2161;993/0001/VA-1;1,00       |
    Então o arquivo "t.csv" está aceito com 0 válidas e 1 com erro, formato "TRANSICAO"
    E o arquivo "o.csv" está aceito com 1 válidas e 0 com erro, formato "TRANSICAO"
    E há uma linha com o erro "Conta deve ser Banco/Agência/Número"

  Cenário: Regras finas da linha
    Quando analiso o arquivo de saldo:
      """
      Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo
      31/02/2161;;0001;VA-1;;abc;;x
      01/03/2161;;0001;VA-1;VAF1;;;1,00
      02/03/2161;993;0001;VA-1;VAF1;12345678901234567,00;abc;1,00
      03/03/2161;993;0001;VA-1;VAF1;;;１２,００
      04/03/2161;993;0001;VA-1;VAF1;;;1,00 
      "05/03/2161";993;0001;VA-1;"FUNDOLONGO
      11";;;1,00
      """
    Então a linha 2 do arquivo tem o erro 'Data "31/02/2161" inválida: use uma data existente no formato dd/MM/aaaa.'
    E a linha 3 do arquivo tem o erro "Dados de conta incompletos."
    E a linha 4 do arquivo tem o erro "Valor de aplicações inválido.; Valor de resgates inválido."
    E a linha 5 do arquivo tem o erro 'Saldo: Valor "１２,００" em formato inválido: use vírgula decimal e, se houver ponto de milhar, duas casas decimais (ex.: 1234,56 ou 1.234,56).'
    E a linha 6 do arquivo tem o erro 'Saldo: Valor "1,00 " em formato inválido: use vírgula decimal e, se houver ponto de milhar, duas casas decimais (ex.: 1234,56 ou 1.234,56).'
    E a linha 7 do arquivo tem o erro "O código do fundo deve ter no máximo 10 caracteres."

  Cenário: Fundo inativo é acusado na prévia
    Dado o fundo "VAF1" inativo
    Quando analiso o arquivo de saldo:
      """
      Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo
      01/03/2161;993;0001;VA-1;VAF1;;;1,00
      """
    Então a linha 2 do arquivo tem o erro "O fundo informado está inativo."

  Cenário: Erro na gravação cita o arquivo e a linha física; o último arquivo vence
    Quando analiso os arquivos de saldo pelo serviço:
      | nome  | conteudo                                                                                                           |
      | a.csv | Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo\n\n02/03/2161;993;0001;VA-1;VAF1;;;1,00\n01/03/2161;993;0001;VA-1;VAF1;;;5,00 |
      | b.csv | Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo\n01/03/2161;993;0001;VA-1;VAF1;;;7,00               |
    E o fundo "VAF1" é inativado antes da confirmação só para 02/03/2161
    E confirmo pelo serviço
    Então a gravação tem o erro "a.csv, linha 3: Conta bancária inativa desde 02/03/2161."
    E o saldo de 01/03/2161 é "7.00"
    E o resultado soma 2 gravada(s) e 1 com erro

  Cenário: Confirmação sem nada a gravar é erro, com o resultado por arquivo
    Quando envio pela tela os arquivos de saldo:
      | nome  | conteudo      |
      | b.csv | Foo;Bar\n1;2  |
    E confirmo a importação pela tela
    Então a tela mostra o erro "Importação não concluída: nenhuma linha a gravar Por arquivo — b.csv: recusado (Layout de arquivo inválido"

  Cenário: Planilha xlsx é recusada pela extensão e o total de linhas tem limite
    Quando envio pela tela os arquivos de saldo:
      | nome   | conteudo |
      | p.xlsx | x        |
    Então o resumo mostra "p.xlsx" recusado com "Formato de arquivo não suportado. Envie um destes: .csv, .txt."
    Quando analiso pelo serviço arquivos acima do limite total de linhas
    Então a análise é recusada com "A importação excede o limite de"
