# language: pt
Funcionalidade: Posição contábil por conta
  A posição que a contabilidade registra em cada conta bancária por dia,
  fonte e unidade gestora (change registrar-posicao-contabil-por-conta,
  saldo-por-fundo R28): carga idempotente por dia e origem, planilha com
  prévia e consulta.

  # Massa fictícia: banco 968, datas de 2168 (serviço) e de 1997 (tela — a
  # planilha recusa data futura).

  Cenário: Cabeçalho inválido recusa o lote inteiro
    Então carregar sem data é recusado com "A data da posição é obrigatória."
    E carregar sem ano é recusado com "O ano de exercício é obrigatório."
    E carregar com o ano 2167 em 03/03/2168 é recusado com "O ano de exercício deve ser o ano da data da posição."

  Cenário: Inclui, calcula o total e devolve os contadores
    Quando carrego em 03/03/2168 as posições
      | banco | agencia | conta | fonte | ug  | cc     | aplicacao | total  |
      | 968   | 0001    | 111   | 500   | 10  | 100,00 | 50,00     |        |
      | 968   | 0001    | 111   | 501   |     | 10,00  | 0,00      | 10,00  |
    Então o resultado é incluídos 2, atualizados 0, reativados 0, inativados 0, com erro 0
    E a posição "968/0001/111/500/10" de 03/03/2168 está ativa com total "150.00"
    E a posição "968/0001/111/501/" de 03/03/2168 está ativa com total "10.00"

  Cenário: Erros da linha com as mensagens da referência; as demais gravam
    Quando carrego em 04/03/2168 as posições
      | banco       | agencia | conta | fonte | ug | cc     | aplicacao | total  |
      |             | 0001    | 111   | 500   |    | 1,00   | 0,00      |        |
      | 96812345678 | 0001    | 111   | 500   |    | 1,00   | 0,00      |        |
      | 968         | 0001    | 111   | 500   |    |        | 0,00      |        |
      | 968         | 0001    | 111   | 501   |    | 1,00   |           |        |
      | 968         | 0001    | 111   | 502   |    | 1,00   | 1,00      | 3,00   |
      | 968         | 0001    | 111   | 503   |    | 1,00   | 1,00      |        |
    Então o resultado é incluídos 1, atualizados 0, reativados 0, inativados 0, com erro 5
    E os erros são
      | mensagem                                                       |
      | O código do banco é obrigatório.                               |
      | O código do banco excede o tamanho máximo de 10 caracteres.    |
      | O valor de conta corrente é obrigatório.                       |
      | O valor de aplicação é obrigatório.                            |
      | O valor total difere da soma de conta corrente e aplicação.    |

  Cenário: Casas decimais, dígitos inteiros e valores negativos
    Então a linha com conta corrente "1.234" é recusada com "O valor de conta corrente deve ter no máximo 2 casas decimais."
    E a linha com aplicação "12345678901234567" é recusada com "O valor de aplicação excede o limite de 16 dígitos inteiros."
    E a linha com conta corrente "-10.50" é aceita

  Cenário: Linha duplicada no lote é erro em todas as ocorrências
    Quando carrego em 05/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc   | aplicacao | total |
      | 968   | 0001    | 222   | 500   |    | 1,00 | 0,00      |       |
      | 968   | 0001    | 222   | 500   |    | 2,00 | 0,00      |       |
    Então o resultado é incluídos 0, atualizados 0, reativados 0, inativados 0, com erro 2
    E os erros são
      | mensagem                                     |
      | Linha duplicada no lote: 968/0001/222/500/.  |
      | Linha duplicada no lote: 968/0001/222/500/.  |

  Cenário: Recarga do dia atualiza no lugar, inativa a ausente e reativa a que volta
    Dado carreguei em 06/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc     | aplicacao | total |
      | 968   | 0001    | 333   | 500   |    | 100,00 | 0,00      |       |
      | 968   | 0001    | 333   | 501   |    | 200,00 | 0,00      |       |
    Quando carrego em 06/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc     | aplicacao | total |
      | 968   | 0001    | 333   | 500   |    | 110,00 | 0,00      |       |
    Então o resultado é incluídos 0, atualizados 1, reativados 0, inativados 1, com erro 0
    E a posição "968/0001/333/500/" de 06/03/2168 está ativa com total "110.00"
    E a posição "968/0001/333/501/" de 06/03/2168 está inativa
    E há 2 posições de 06/03/2168 para a conta "333"
    Quando carrego em 06/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc     | aplicacao | total |
      | 968   | 0001    | 333   | 500   |    | 110,00 | 0,00      |       |
      | 968   | 0001    | 333   | 501   |    | 250,00 | 0,00      |       |
    Então o resultado é incluídos 0, atualizados 1, reativados 1, inativados 0, com erro 0
    E a posição "968/0001/333/501/" de 06/03/2168 está ativa com total "250.00"

  Cenário: Linha com erro protege a posição gravada; outra data não é tocada
    Dado carreguei em 07/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc     | aplicacao | total |
      | 968   | 0001    | 444   | 500   |    | 100,00 | 0,00      |       |
      | 968   | 0001    | 444   | 501   |    | 100,00 | 0,00      |       |
    E carreguei em 08/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc     | aplicacao | total |
      | 968   | 0001    | 444   | 500   |    | 5,00   | 0,00      |       |
    Quando carrego em 07/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc     | aplicacao | total |
      | 968   | 0001    | 444   | 500   |    |        | 0,00      |       |
    Então o resultado é incluídos 0, atualizados 0, reativados 0, inativados 1, com erro 1
    E a posição "968/0001/444/500/" de 07/03/2168 está ativa com total "100.00"
    E a posição "968/0001/444/501/" de 07/03/2168 está inativa
    E a posição "968/0001/444/500/" de 08/03/2168 está ativa com total "5.00"

  Cenário: Lote vazio não tem efeito
    Dado carreguei em 09/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 555   | 500   |    | 10,00 | 0,00      |       |
    Quando carrego em 09/03/2168 um lote vazio
    Então o resultado é incluídos 0, atualizados 0, reativados 0, inativados 0, com erro 0
    E a posição "968/0001/555/500/" de 09/03/2168 está ativa com total "10.00"

  Cenário: A inativação é por dia e origem; a mesma chave de outra origem troca de dono
    Dado carreguei em 10/03/2168 pela fonte de extração "POS-A" as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 666   | 500   |    | 10,00 | 0,00      |       |
      | 968   | 0001    | 666   | 501   |    | 20,00 | 0,00      |       |
    Quando carrego em 10/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 666   | 502   |    | 30,00 | 0,00      |       |
    Então o resultado é incluídos 1, atualizados 0, reativados 0, inativados 0, com erro 0
    E a posição "968/0001/666/500/" de 10/03/2168 está ativa com total "10.00"
    Quando carrego em 10/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 666   | 500   |    | 11,00 | 0,00      |       |
    Então o resultado é incluídos 0, atualizados 1, reativados 0, inativados 1, com erro 0
    E a posição "968/0001/666/500/" de 10/03/2168 é da planilha
    E a posição "968/0001/666/502/" de 10/03/2168 está inativa
    E a posição "968/0001/666/501/" de 10/03/2168 está ativa com total "20.00"

  Cenário: Recarga igual não carimba alteração
    Dado carreguei em 11/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 777   | 500   |    | 10,00 | 0,00      |       |
    Quando carrego em 11/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 777   | 500   |    | 10,00 | 0,00      | 10,00 |
    Então o resultado é incluídos 0, atualizados 1, reativados 0, inativados 0, com erro 0
    E a posição "968/0001/777/500/" de 11/03/2168 não tem data de alteração

  Cenário: Planilha com prévia do que será inativado e confirmação
    Dado carreguei em 03/03/1997 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 888   | 500   |    | 10,00 | 0,00      |       |
      | 968   | 0001    | 888   | 501   |    | 20,00 | 0,00      |       |
    Quando envio pela tela em 03/03/1997 a planilha
      """
      banco;agencia;conta;fonte;conta_corrente;aplicacao;unidade_gestora;total
      968;0001;888;500;15,00;5,00;;20,00
      968;0001;888;502;1.234,56;0,00;77;
      968;0001;888;503;abc;0,00;;
      """
    Então a prévia mostra incluir 1, atualizar 1, reativar 0, inativar 1 e com erro 1
    E a prévia avisa que "968/0001/888/501/" será inativada
    Quando confirmo a importação da posição
    Então a tela informa "Importação concluída: 2 registro(s) gravado(s). 1 linha(s) com erro"
    E a tela informa "1 posição(ões) ausente(s) do arquivo inativada(s): 968/0001/888/501/."
    E a posição "968/0001/888/502/77" de 03/03/1997 está ativa com total "1234.56"
    E a posição "968/0001/888/501/" de 03/03/1997 está inativa

  Cenário: A planilha exige data passada e cabeçalho conhecido
    Então enviar a planilha sem data informa "A data da posição é obrigatória."
    E enviar a planilha com data futura informa "A data da posição não pode ser futura."
    E enviar a planilha com a coluna "saldo" informa "Cabeçalho inválido"

  Cenário: Consulta por data com totais e filtro
    Dado carreguei em 04/03/1997 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 999   | 500   |    | 10,00 | 5,00      |       |
      | 969   | 0001    | 998   | 500   |    | 1,00  | 0,00      |       |
    Quando consulto a posição contábil de 1997-03-04 do banco "968"
    Então a consulta mostra a linha "968-999-500" e o total "15.00"
    E a consulta não mostra a linha "969-998-500"

  # --- revisão ---------------------------------------------------------------

  Cenário: Agência, conta e fonte são obrigatórias; o total calculado cabe na coluna
    Então a linha sem agência é recusada com "O código da agência é obrigatório."
    E a linha sem conta é recusada com "O número da conta é obrigatório."
    E a linha sem fonte é recusada com "O código da fonte é obrigatório."
    E a linha com conta corrente "9999999999999999.99" e aplicação "9999999999999999.99" sem total é recusada com "O valor total excede o limite de 16 dígitos inteiros."
    E a linha com conta corrente "111111111111111111111111111111.123" é recusada com "O valor de conta corrente excede o limite de 16 dígitos inteiros."

  Cenário: Inativa só a chave ativa e carimba a inativação e a reativação
    Dado carreguei em 12/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 121   | 500   |    | 10,00 | 0,00      |       |
      | 968   | 0001    | 121   | 501   |    | 10,00 | 0,00      |       |
    E carreguei em 12/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 121   | 500   |    | 10,00 | 0,00      |       |
    Então a posição "968/0001/121/501/" de 12/03/2168 foi carimbada com data de alteração
    Quando carrego em 12/03/2168 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 121   | 500   |    | 10,00 | 0,00      |       |
    Então o resultado é incluídos 0, atualizados 1, reativados 0, inativados 0, com erro 0

  Cenário: Descritivos gravados
    Quando carrego em 13/03/2168 a posição "968/0001/131/500/7" com sigla "UGX", nome da conta "Conta X" e nome da fonte "Fonte X"
    Então a posição "968/0001/131/500/7" de 13/03/2168 tem sigla "UGX", nome da conta "Conta X" e nome da fonte "Fonte X"

  Cenário: A planilha aceita a data de hoje, só CSV e exige as colunas obrigatórias
    Então enviar a planilha com a data de hoje gera a prévia
    E enviar a planilha "posicao.txt" informa "Formato de arquivo não suportado. Envie um destes: .csv."
    E enviar a planilha sem a coluna "fonte" informa "Cabeçalho inválido"

  Cenário: Confirmação sem linha válida não inativa nada; zero aparece na prévia
    Dado carreguei em 05/03/1997 as posições
      | banco | agencia | conta | fonte | ug | cc    | aplicacao | total |
      | 968   | 0001    | 141   | 500   |    | 10,00 | 0,00      |       |
      | 968   | 0001    | 141   | 501   |    | 10,00 | 0,00      |       |
    Quando envio pela tela em 05/03/1997 a planilha
      """
      banco;agencia;conta;fonte;conta_corrente;aplicacao
      968;0001;141;500;abc;1,00
      968;0001;141;502;0,00;1,00
      """
    Então a prévia mostra o valor zero da conta corrente
    Quando envio pela tela em 05/03/1997 a planilha
      """
      banco;agencia;conta;fonte;conta_corrente;aplicacao
      968;0001;141;500;abc;0,00
      """
    E confirmo a importação da posição
    Então a tela informa "Nenhuma linha válida para importar"
    E a posição "968/0001/141/501/" de 05/03/1997 está ativa com total "10.00"

  Cenário: Consulta mostra só ativas por padrão e totaliza o filtro inteiro
    Dado 22 posições do banco "969" em 06/03/1997 e uma inativa
    Quando consulto a posição contábil de 1997-03-06 do banco "969"
    Então a consulta tem 2 páginas, total "22.00" e não mostra a linha inativa
