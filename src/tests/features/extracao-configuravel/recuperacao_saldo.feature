# language: pt
Funcionalidade: Recuperar dias sem saldo e defasagem por fonte (extracao-configuravel R35)
  Change recuperar-dias-sem-saldo-e-defasagem-por-fonte — porte da consulta de
  situação e da janela de recuperação da referência. Fonte FAKE de saldos
  "Saldos R35" (sistema SIS35), conta 935/0001/R35-1, fundo R35F, março de 2164
  (01 quinta, 02 sexta, 03 sábado, 04 domingo, 05 segunda).

  Contexto:
    Dado a fonte de saldos "Saldos R35" do sistema "SIS35" com a conta e o fundo

  Cenário: Situação por dia e origem
    Dado um saldo do sistema "SIS35" em 02/03/2164
    E um saldo INATIVO do sistema "SIS35" em 01/03/2164
    Quando consulto a situação do "SIS35" de 01/03/2164 a 03/03/2164
    Então a situação é "2164-03-01 não carregado útil; 2164-03-02 carregado útil; 2164-03-03 não carregado não útil"

  Cenário: Validações da consulta de situação
    Então a situação de 01/03/2164 a 01/04/2164 é recusada com "O intervalo não pode passar de 31 dias."
    E a situação de 02/03/2164 a 01/03/2164 é recusada com "A data de início não pode ser posterior à data de fim."
    E a situação sem início é recusada com "A data de início é obrigatória."
    E a situação do sistema "NAO_EXISTE" é recusada com "Sistema de origem desconhecido: NAO_EXISTE"

  Cenário: Só dias sem saldo: o dia já carregado não é regravado
    Dado a fonte "Saldos R35" com só dias sem saldo
    E um saldo do sistema "SIS35" em 01/03/2164 de "999.00" ajustado pela tela
    E hoje é 02/03/2164 e a fonte tem 1 dia retroativo
    Quando a fonte é executada pelo agendador com saldos de 01/03/2164 e 02/03/2164
    Então o saldo de 01/03/2164 continua "999.00"
    E o saldo de 02/03/2164 é "200.00"
    E o detalhe da execução cita "1 dia(s) com saldo desta origem não regravado(s): 01/03/2164"

  Cenário: A execução com datas sobrescreve
    Dado a fonte "Saldos R35" com só dias sem saldo
    E um saldo do sistema "SIS35" em 01/03/2164 de "999.00" ajustado pela tela
    Quando a fonte é executada manualmente de 01/03/2164 a 01/03/2164 com saldo de 01/03/2164
    Então o saldo de 01/03/2164 é "100.00"

  Cenário: Dia útil que sai da janela sem saldo gera alerta; fim de semana não
    Dado a fonte "Saldos R35" com só dias sem saldo
    E hoje é 02/03/2164 e a fonte tem 1 dia retroativo
    Quando a fonte é executada pelo agendador com saldos de 02/03/2164
    Então a execução termina "PARCIAL" com o alerta do dia útil 01/03/2164
    Dado hoje é 05/03/2164 e a fonte tem 1 dia retroativo
    Quando a fonte é executada pelo agendador com saldos de 05/03/2164
    Então a execução termina "SUCESSO" sem alerta

  Cenário: Defasagem: linha sem data grava o dia do fechamento representado
    Dado a fonte "Saldos R35" com defasagem de 1 dia
    E hoje é 02/03/2164 e a fonte tem 0 dia retroativo
    Quando a fonte é executada pelo agendador com um saldo sem data
    Então o saldo de 01/03/2164 é "50.00"
    E não há saldo em 02/03/2164

  Cenário: Validações da fonte
    Então a defasagem de 8 dias é recusada com "A defasagem deve ficar entre 0 e 7 dias."
    E a opção numa fonte de lançamentos é recusada com "vale só para fonte de saldos"

  Cenário: Com só dias sem saldo, a repescagem não dá por feita uma carga que não gravou nada
    Dado a fonte "Saldos R35" com só dias sem saldo
    E hoje é 02/03/2164 e a fonte tem 0 dia retroativo
    E uma execução de hoje "SUCESSO" sem linhas gravadas
    Então a repescagem não é dispensada
    Dado um saldo do sistema "SIS35" em 02/03/2164
    Então a repescagem é dispensada

  Cenário: A consulta pela API devolve JSON e exige a permissão de importar
    Dado um saldo do sistema "SIS35" em 02/03/2164
    Quando consulto pela API a situação do "SIS35" de 02/03/2164 a 02/03/2164
    Então a API devolve '[{"data": "2164-03-02", "carregado": true, "diaUtil": true}]'
    E quem só consulta não acessa a situação

  Cenário: O arquivo do dia carimba o dia nas linhas sem data
    Então o conector de arquivo data cada linha sem data pelo dia do arquivo

  # --- revisão de recuperar-dias-sem-saldo-e-defasagem-por-fonte ------------------

  Cenário: Alerta com detalhe longo não derruba a carga; o alerta vem à frente
    Dado a fonte "Saldos R35" com só dias sem saldo
    E hoje é 02/03/2164 e a fonte tem 1 dia retroativo
    Quando a fonte é executada pelo agendador com saldo de 02/03/2164 e 80 erros de linha longos
    Então a execução termina "PARCIAL" com 1 linha gravada e o alerta à frente do detalhe

  Cenário: Alerta também quando a execução falha
    Dado a fonte "Saldos R35" com só dias sem saldo
    E hoje é 02/03/2164 e a fonte tem 1 dia retroativo
    Quando a fonte é executada pelo agendador e o conector falha
    Então a execução termina "ERRO" com o alerta do dia útil 01/03/2164

  Cenário: Sem alerta com janela de um dia, sem a opção ou com conector sem histórico
    Dado a fonte "Saldos R35" com só dias sem saldo
    E hoje é 02/03/2164 e a fonte tem 0 dia retroativo
    Quando a fonte é executada pelo agendador com saldos de 02/03/2164
    Então a execução termina "SUCESSO" sem alerta
    Dado hoje é 02/03/2164 e a fonte tem 1 dia retroativo
    Quando a fonte é executada pelo agendador por um conector sem histórico com saldo de 02/03/2164
    Então a execução termina "SEM_DADOS" sem alerta

  Cenário: Carregado é só o saldo ativo desta origem
    Dado um saldo de outro sistema em 01/03/2164
    E um saldo manual sem sistema em 02/03/2164
    Quando consulto a situação do "SIS35" de 01/03/2164 a 02/03/2164
    Então a situação é "2164-03-01 não carregado útil; 2164-03-02 não carregado útil"

  Cenário: Conector sem histórico e defasagem: a posição é do dia anterior, mesmo com data na linha
    Dado a fonte "Saldos R35" com defasagem de 1 dia
    E hoje é 02/03/2164 e a fonte tem 0 dia retroativo
    Quando a fonte é executada pelo agendador por um conector sem histórico com saldo de 02/03/2164
    Então o saldo de 01/03/2164 é "100.00"

  Cenário: Com defasagem, o filtro e a repescagem olham o dia do fechamento
    Dado a fonte "Saldos R35" com só dias sem saldo
    E a fonte "Saldos R35" com defasagem de 1 dia
    E um saldo do sistema "SIS35" em 01/03/2164 de "999.00" ajustado pela tela
    E hoje é 02/03/2164 e a fonte tem 0 dia retroativo
    Quando a fonte é executada pelo agendador com um saldo sem data
    Então o saldo de 01/03/2164 continua "999.00"
    E a repescagem é dispensada

  Cenário: Arquivo de nome fixo numa janela de um dia recebe a defasagem
    Então o arquivo de nome fixo numa janela de um dia sai sem data na linha

  Cenário: Entradas extremas na consulta de situação
    Então a situação sem origem é recusada com "O sistema de origem é obrigatório."
    E a situação de 30/12/9999 a 31/12/9999 do "SIS35" responde dois dias

  Cenário: Janela de um dia sem saldo não alerta
    Dado a fonte "Saldos R35" com só dias sem saldo
    E hoje é 02/03/2164 e a fonte tem 0 dia retroativo
    Quando a fonte é executada pelo agendador sem linhas
    Então a execução termina "SEM_DADOS" sem alerta
