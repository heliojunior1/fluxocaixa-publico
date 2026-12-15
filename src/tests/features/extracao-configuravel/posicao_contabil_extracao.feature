# language: pt
Funcionalidade: Posição contábil pela extração
  Fonte de extração com destino POSICAO_CONTABIL (extracao R36): conector
  com mapeamento (banco SQL/API), uma carga por dia que veio na resposta,
  com a fonte como origem (change extrair-posicao-contabil-por-conta).

  # Massa fictícia: banco 966, datas de 2169, banco SQL externo em SQLite.

  Contexto:
    Dado o banco SQL externo de posições contábeis

  Cenário: Exige conector com mapeamento e o layout da posição
    Então criar uma fonte de posição com o conector de arquivo é recusado com "Fonte de posição contábil exige conector com mapeamento de campos (API ou banco SQL)."
    E criar uma fonte de posição sem mapear a fonte é recusado com "Fonte de posição contábil exige o layout mapeando cod_fonte (data da posição, fonte, conta corrente e aplicação)"
    E criar uma fonte de posição com só dias sem saldo é recusado com "só para fonte de saldos"

  Cenário: Carrega cada dia da resposta com a fonte como origem
    Dado as posições externas
      | conta | fonte | ug | cc     | apl   | data       |
      | 101   | 500   | 7  | 100.00 | 50.00 | 2169-04-01 |
      | 101   | 501   |    | 10.00  | 0     | 2169-04-01 |
      | 101   | 500   | 7  | 110.00 | 50.00 | 2169-04-02 |
    E a fonte de posição "POS-SQL-1"
    Quando executo a fonte "POS-SQL-1" de 2169-04-01 a 2169-04-02
    Então a execução termina "SUCESSO" com 3 linhas gravadas
    E a posição "966/0001/101/500/7" de 2169-04-01 está ativa com total "150.00" pela fonte "POS-SQL-1"
    E a posição "966/0001/101/500/7" de 2169-04-02 está ativa com total "160.00" pela fonte "POS-SQL-1"

  Cenário: Recarga inativa só a posição ausente desta fonte; dia sem resposta fica intocado
    Dado a posição "966/0001/102/900/" de 2169-04-03 carregada pela planilha
    E as posições externas
      | conta | fonte | ug | cc    | apl | data       |
      | 102   | 500   |    | 10.00 | 0   | 2169-04-03 |
      | 102   | 501   |    | 20.00 | 0   | 2169-04-03 |
      | 102   | 500   |    | 30.00 | 0   | 2169-04-04 |
    E a fonte de posição "POS-SQL-2"
    E executei a fonte "POS-SQL-2" de 2169-04-03 a 2169-04-04
    E a posição externa da conta "102" fonte "501" em 2169-04-03 foi retirada
    E as posições externas de 2169-04-04 foram retiradas
    Quando executo a fonte "POS-SQL-2" de 2169-04-03 a 2169-04-04
    Então a execução termina "SUCESSO" com 1 linhas gravadas
    E o detalhe da execução cita "03/04/2169: 1 posição(ões) ausente(s) da resposta inativada(s)"
    E a posição "966/0001/102/501/" de 2169-04-03 está inativa
    E a posição "966/0001/102/900/" de 2169-04-03 está ativa
    E a posição "966/0001/102/500/" de 2169-04-04 está ativa

  Cenário: Linha com erro deixa a execução parcial e protege a posição
    Dado as posições externas
      | conta | fonte | ug | cc     | apl | data       |
      | 103   | 500   |    | 10.00  | 0   | 2169-04-05 |
      | 103   | 501   |    | 10.00  | 0   | 2169-04-05 |
    E a fonte de posição "POS-SQL-3"
    E executei a fonte "POS-SQL-3" de 2169-04-05 a 2169-04-05
    E a posição externa da conta "103" fonte "501" em 2169-04-05 passou a ter conta corrente ""
    E a posição externa da conta "103" fonte "500" em 2169-04-05 passou a ter conta corrente "1.234"
    Quando executo a fonte "POS-SQL-3" de 2169-04-05 a 2169-04-05
    Então a execução termina "ERRO" com 0 linhas gravadas
    E o detalhe da execução cita "966/0001/103/501/: O valor de conta corrente é obrigatório."
    E o detalhe da execução cita "966/0001/103/500/: O valor de conta corrente deve ter no máximo 2 casas decimais."
    E a posição "966/0001/103/501/" de 2169-04-05 está ativa

  Cenário: Exercício da linha diferente do ano da data é erro da linha
    Dado as posições externas
      | conta | fonte | ug | cc    | apl | data       | ano  |
      | 104   | 500   |    | 10.00 | 0   | 2169-04-06 | 2168 |
      | 104   | 501   |    | 10.00 | 0   | 2169-04-06 | 2169 |
    E a fonte de posição "POS-SQL-4" com o exercício mapeado
    Quando executo a fonte "POS-SQL-4" de 2169-04-06 a 2169-04-06
    Então a execução termina "PARCIAL" com 1 linhas gravadas
    E o detalhe da execução cita "O ano de exercício deve ser o ano da data da posição."

  Cenário: Resposta vazia não apaga nada
    Dado a fonte de posição "POS-SQL-5"
    E a posição "966/0001/105/500/" de 2169-04-07 carregada pela fonte "POS-SQL-5"
    Quando executo a fonte "POS-SQL-5" de 2169-04-07 a 2169-04-07
    Então a execução termina "SEM_DADOS" com 0 linhas gravadas
    E a posição "966/0001/105/500/" de 2169-04-07 está ativa

  Cenário: O formulário de criação oferece o destino
    Então a tela de nova fonte oferece "Posição contábil por conta"

  # --- revisão ---------------------------------------------------------------

  Cenário: O layout exige os quatro campos, também na edição
    Então criar uma fonte de posição sem mapear "dat_saldo" é recusado
    E criar uma fonte de posição sem mapear "val_conta_corrente" é recusado
    E criar uma fonte de posição sem mapear "val_aplicacao" é recusado
    Dado a fonte de posição "POS-SQL-6"
    Então alterar o layout da fonte "POS-SQL-6" sem "cod_fonte" é recusado

  Cenário: Só conector de mapeamento, sem :ano na consulta
    Então criar uma fonte de posição com o conector "FAKE" é recusado com "Fonte de posição contábil exige conector com mapeamento de campos (API ou banco SQL)."
    E criar uma fonte de posição com :ano na consulta é recusado com "Fonte de posição contábil não usa :ano na consulta: a data da posição define o exercício."

  Cenário: Erro de mapeamento protege a posição gravada e cita a chave
    Dado as posições externas
      | conta | fonte | ug | cc    | apl | data       |
      | 106   | 500   |    | 10.00 | 0   | 2169-04-08 |
      | 106   | 501   |    | 10.00 | 0   | 2169-04-08 |
    E a fonte de posição "POS-SQL-7"
    E executei a fonte "POS-SQL-7" de 2169-04-08 a 2169-04-08
    E a posição externa da conta "106" fonte "501" em 2169-04-08 passou a ter conta corrente "1.234,56"
    Quando executo a fonte "POS-SQL-7" de 2169-04-08 a 2169-04-08
    Então a execução termina "PARCIAL" com 1 linhas gravadas
    E o detalhe da execução cita "966/0001/106/501/: valor monetário inválido"
    E a posição "966/0001/106/501/" de 2169-04-08 está ativa

  Cenário: Exercício nulo ou decimal inteiro é aceito
    Dado as posições externas
      | conta | fonte | ug | cc    | apl | data       | ano    |
      | 107   | 500   |    | 10.00 | 0   | 2169-04-09 |        |
      | 107   | 501   |    | 10.00 | 0   | 2169-04-09 | 2169.0 |
    E a fonte de posição "POS-SQL-8" com o exercício mapeado
    E o exercício vazio das posições externas é nulo
    Quando executo a fonte "POS-SQL-8" de 2169-04-09 a 2169-04-09
    Então a execução termina "SUCESSO" com 2 linhas gravadas

  Cenário: Falha num dia desfaz a carga inteira e não expõe o banco
    Dado as posições externas
      | conta | fonte | ug | cc    | apl | data       |
      | 108   | 500   |    | 10.00 | 0   | 2169-04-10 |
      | 108   | 500   |    | 10.00 | 0   | 2169-04-11 |
    E a fonte de posição "POS-SQL-9"
    E a carga do segundo dia falha no banco
    Quando executo a fonte "POS-SQL-9" de 2169-04-10 a 2169-04-11
    Então a execução termina "ERRO" com 0 linhas gravadas
    E o detalhe da execução cita "Falha ao gravar a carga no banco da aplicação (detalhe no log do servidor)."
    E não há posição da conta "108"

  Cenário: API REST de posição mantém a data de cada linha
    Dado uma fonte de posição pela API REST com posições de 2169-05-01 e 2169-05-02
    Quando executo a fonte "POS-API-1" de 2169-05-01 a 2169-05-10
    Então a execução termina "SUCESSO" com 2 linhas gravadas
    E a posição "966/0001/201/500/" de 2169-05-01 está ativa
    E a posição "966/0001/201/500/" de 2169-05-02 está ativa

  Cenário: A tela só cria fonte de saldo ou de posição
    Então criar pela tela uma fonte com o destino "LANCAMENTO" informa "não pode ser escolhido pela tela"

  # --- 26c: reprocessamento pelo período contábil aberto (extracao R37) -------

  Cenário: A janela padrão recua até o início do período aberto
    Dado as posições externas
      | conta | fonte | ug | cc    | apl | data       |
      | 301   | 500   |    | 10.00 | 0   | 2169-03-01 |
      | 301   | 500   |    | 20.00 | 0   | 2169-03-20 |
    E a fonte de posição "POS-SQL-P1" com o período aberto desde "2169-03-01"
    E hoje é 2169-03-20
    Quando executo a fonte "POS-SQL-P1" pela agenda
    Então a execução termina "SUCESSO" com 2 linhas gravadas
    E a janela da execução começa em 2169-03-01
    E o detalhe da execução não cita "Reprocessamento"

  Cenário: Mais de 60 datas avisa sem cortar
    Dado as posições externas
      | conta | fonte | ug | cc    | apl | data       |
      | 302   | 500   |    | 10.00 | 0   | 2169-01-01 |
    E a fonte de posição "POS-SQL-P2" com o período aberto desde "2169-01-01"
    E hoje é 2169-03-20
    Quando executo a fonte "POS-SQL-P2" pela agenda
    Então a execução termina "SUCESSO" com 1 linhas gravadas
    E o detalhe da execução cita "Reprocessamento de 79 datas desde 01/01/2169 (período contábil aberto)."

  Cenário: Consulta que falha, data futura ou antiga demais deixam a execução em erro
    Dado a fonte de posição "POS-SQL-P3" com o período aberto pela consulta "SELECT x FROM tabela_inexistente"
    E hoje é 2169-03-20
    Quando executo a fonte "POS-SQL-P3" pela agenda
    Então a execução termina "ERRO" com 0 linhas gravadas
    Dado a fonte de posição "POS-SQL-P4" com o período aberto desde "2169-03-21"
    Quando executo a fonte "POS-SQL-P4" pela agenda
    Então a execução termina "ERRO" com 0 linhas gravadas
    E o detalhe da execução cita "A consulta do período aberto devolveu data futura: 21/03/2169."
    Dado a fonte de posição "POS-SQL-P5" com o período aberto desde "2168-03-18"
    Quando executo a fonte "POS-SQL-P5" pela agenda
    Então a execução termina "ERRO" com 0 linhas gravadas
    E o detalhe da execução cita "mais de 366 dias atrás"

  Cenário: Execução com datas e consulta sem resposta usam a janela informada
    Dado a fonte de posição "POS-SQL-P6" com o período aberto desde "2169-03-01"
    E hoje é 2169-03-20
    Quando executo a fonte "POS-SQL-P6" de 2169-03-19 a 2169-03-20
    Então a janela da execução começa em 2169-03-19
    Dado a fonte de posição "POS-SQL-P7" com o período aberto pela consulta "SELECT NULL"
    Quando executo a fonte "POS-SQL-P7" pela agenda
    Então a janela da execução começa em 2169-03-20
    E a execução termina "SEM_DADOS" com 0 linhas gravadas

  Cenário: A data do período aberto vem em formato brasileiro
    Dado a fonte de posição "POS-SQL-P8" com o período aberto pela consulta "SELECT '05/03/2169'"
    E hoje é 2169-03-20
    Quando executo a fonte "POS-SQL-P8" pela agenda
    Então a janela da execução começa em 2169-03-05

  Cenário: A consulta do período aberto vale só para a posição
    Então criar uma fonte de saldo com a consulta do período aberto é recusado com "A consulta do período aberto vale só para fonte de posição contábil."

  Cenário: Erro da consulta na origem aparece no detalhe
    Dado a fonte de posição "POS-SQL-P9" com o período aberto pela consulta "SELECT x FROM tabela_inexistente"
    E hoje é 2169-03-20
    Quando executo a fonte "POS-SQL-P9" pela agenda
    Então o detalhe da execução cita "tabela_inexistente"

  # --- revisão da 26c ---------------------------------------------------------

  Cenário: Os dias retroativos vencem quando recuam mais que a consulta
    Dado a fonte de posição "POS-SQL-Q1" com o período aberto desde "2169-03-15" e 30 dias retroativos
    E hoje é 2169-03-20
    Quando executo a fonte "POS-SQL-Q1" pela agenda
    Então a janela da execução começa em 2169-02-18

  Cenário: Limites do aviso e das datas
    Dado hoje é 2169-03-20
    E a fonte de posição "POS-SQL-Q2" com o período aberto desde "2169-01-20"
    Quando executo a fonte "POS-SQL-Q2" pela agenda
    Então o detalhe da execução não cita "Reprocessamento"
    Dado a fonte de posição "POS-SQL-Q3" com o período aberto desde "2169-01-19"
    Quando executo a fonte "POS-SQL-Q3" pela agenda
    Então o detalhe da execução cita "Reprocessamento de 61 datas desde 19/01/2169 (período contábil aberto)."
    Dado a fonte de posição "POS-SQL-Q4" com o período aberto desde "2169-03-20"
    Quando executo a fonte "POS-SQL-Q4" pela agenda
    Então a janela da execução começa em 2169-03-20
    E a execução termina "SEM_DADOS" com 0 linhas gravadas
    Dado a fonte de posição "POS-SQL-Q5" com o período aberto desde "2168-03-19"
    Quando executo a fonte "POS-SQL-Q5" pela agenda
    Então a janela da execução começa em 2168-03-19

  Cenário: A consulta usa a menor data, sem linhas é a janela padrão e texto inválido é erro
    Dado hoje é 2169-03-20
    E a fonte de posição "POS-SQL-Q6" com o período aberto pela consulta "SELECT '2169-03-01' UNION ALL SELECT '2169-02-01'"
    Quando executo a fonte "POS-SQL-Q6" pela agenda
    Então a janela da execução começa em 2169-02-01
    Dado a fonte de posição "POS-SQL-Q7" com o período aberto pela consulta "SELECT 1 WHERE 1 = 0"
    Quando executo a fonte "POS-SQL-Q7" pela agenda
    Então a execução termina "SEM_DADOS" com 0 linhas gravadas
    Dado a fonte de posição "POS-SQL-Q8" com o período aberto pela consulta "SELECT '2169-03-01xyz'"
    Quando executo a fonte "POS-SQL-Q8" pela agenda
    Então a execução termina "ERRO" com 0 linhas gravadas
    E o detalhe da execução cita "data inválida na consulta do período aberto"

  Cenário: O aviso vem à frente mesmo com muitos erros e diz de onde veio o recuo
    Dado 120 posições externas inválidas em 2169-03-19
    E hoje é 2169-03-20
    E a fonte de posição "POS-SQL-Q9" com o período aberto desde "2169-01-01"
    Quando executo a fonte "POS-SQL-Q9" pela agenda
    Então o detalhe da execução começa com "Reprocessamento de 79 datas"
    Dado a fonte de posição "POS-SQL-QA" com o período aberto desde "2169-03-19" e 80 dias retroativos
    Quando executo a fonte "POS-SQL-QA" pela agenda
    Então o detalhe da execução cita "(dias retroativos)."

  Cenário: Consulta só de leitura, recusada na edição de fonte de saldo e sem dispensa de repescagem
    Então criar uma fonte de posição com a consulta do período "DELETE FROM posicao_ext" é recusado
    E alterar uma fonte de saldo para ter a consulta do período é recusado com "A consulta do período aberto vale só para fonte de posição contábil."
    # 25/03/2169 é sábado: sem a consulta, a janela de um dia não teria dia útil
    Dado hoje é 2169-03-25
    E a fonte de posição "POS-SQL-QB" com o período aberto desde "2169-03-01"
    Então a repescagem da fonte "POS-SQL-QB" não é dispensada
