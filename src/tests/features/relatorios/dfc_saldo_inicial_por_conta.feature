# language: pt
Funcionalidade: Saldo inicial bancário do DFC por conta
  Cada coluna do DFC realizado usa a posição bancária REAL da véspera, somada
  por conta (relatorios R24, change calcular-saldo-inicial-do-dfc-por-conta).
  Conta sem posição na véspera entra com a última posição + os lançamentos
  desde então só se todos os dias no meio forem não úteis; havendo dia útil
  sem posição, fica fora da soma.

  # Ilha 2198 (março: 01 quinta, 02 sexta, 03 sábado, 04 domingo, 05 segunda).
  # Relógio fixo em 2199 (salvo indicação) e só as contas da ilha.

  Cenário: Posição própria e saldo final = inicial + saldo do dia
    Dado a conta da ilha "A" com posição de "100.00" em 01/03/2198
    E um lançamento de entrada de "10.00" na conta "A" em 02/03/2198
    Quando consulto o DFC de março de 2198
    Então a coluna do dia 2 tem saldo inicial "100.00" do tipo "POSICAO_PROPRIA" com referência 01/03/2198
    E a coluna do dia 2 tem saldo final "110.00"

  Cenário: Fim de semana encadeia com os lançamentos de sábado e domingo
    Dado a conta da ilha "A" com posição de "100.00" em 02/03/2198
    E um lançamento de entrada de "5.00" na conta "A" em 03/03/2198
    E um lançamento de entrada de "7.00" na conta "A" em 04/03/2198
    E um lançamento inativo de entrada de "900.00" na conta "A" em 04/03/2198
    Quando consulto o DFC de março de 2198
    Então a coluna do dia 4 tem saldo inicial "105.00" do tipo "CALCULADO_DIA_NAO_UTIL" com referência 02/03/2198
    E a coluna do dia 5 tem saldo inicial "112.00" do tipo "CALCULADO_DIA_NAO_UTIL" com referência 02/03/2198
    E a coluna do dia 5 lista a conta "A" como "DIA_NAO_UTIL" com última posição 02/03/2198

  Cenário: Dia útil sem posição deixa a conta fora da soma
    Dado a conta da ilha "A" com posição de "100.00" em 02/03/2198
    E a conta da ilha "B" com posição de "40.00" em 05/03/2198
    Quando consulto o DFC de março de 2198
    Então a coluna do dia 6 tem saldo inicial "40.00" do tipo "POSICAO_INCOMPLETA" com referência 05/03/2198
    E a coluna do dia 6 lista a conta "A" como "SEM_ARQUIVO" com última posição 02/03/2198
    E a coluna do dia 7 tem saldo inicial ausente do tipo "POSICAO_INCOMPLETA"
    E a coluna do dia 7 tem saldo final ausente

  Cenário: Feriado bancário cadastrado é dia não útil
    Dado a conta da ilha "A" com posição de "100.00" em 02/03/2198
    E o feriado bancário de 05/03/2198
    Quando consulto o DFC de março de 2198
    Então a coluna do dia 6 tem saldo inicial "100.00" do tipo "CALCULADO_DIA_NAO_UTIL" com referência 02/03/2198

  Cenário: O dia 1 usa o último dia do mês anterior; conta inativa sai na data
    Dado a conta da ilha "A" com posição de "100.00" em 28/02/2198
    E a conta da ilha "A" com posição de "100.00" em 01/03/2198
    E a conta da ilha "A" inativa desde 02/03/2198
    Quando consulto o DFC de março de 2198
    Então a coluna do dia 1 tem saldo inicial "100.00" do tipo "POSICAO_PROPRIA" com referência 28/02/2198
    E a coluna do dia 2 tem saldo inicial "100.00" do tipo "POSICAO_PROPRIA" com referência 01/03/2198
    E a coluna do dia 3 tem saldo inicial ausente do tipo "SEM_POSICAO"

  Cenário: Visão anual usa o último dia do mês anterior
    Dado a conta da ilha "A" com posição de "300.00" em 31/01/2198
    Quando consulto o DFC anual de 2198
    Então a coluna do mês 2 tem saldo inicial "300.00" do tipo "POSICAO_PROPRIA" com referência 31/01/2198
    E a coluna do mês 3 tem saldo inicial ausente do tipo "POSICAO_INCOMPLETA"
    E a coluna do mês 1 tem saldo inicial ausente do tipo "SEM_POSICAO"

  Cenário: Véspera futura fica sem posição; a coluna de amanhã fica incompleta
    Dado a conta da ilha "A" com posição de "100.00" em 02/03/2198
    E hoje é 05/03/2198
    Quando consulto o DFC de março de 2198
    Então a coluna do dia 6 tem saldo inicial ausente do tipo "POSICAO_INCOMPLETA"
    E a coluna do dia 7 tem saldo inicial ausente do tipo "SEM_POSICAO"
    E a coluna do dia 5 tem saldo inicial "100.00" do tipo "CALCULADO_DIA_NAO_UTIL" com referência 02/03/2198

  Cenário: A lista traz o nome do banco e vai à tela
    Dado a conta da ilha "A" com posição de "100.00" em 02/03/2198
    Quando consulto o DFC de março de 2198
    Então a coluna do dia 6 lista a conta "A" do banco "Banco 998"
    E a página do DFC de março de 2198 mostra a indicação na coluna 5 como "POSICAO_INCOMPLETA"

  Cenário: A última posição antes da janela é a mais recente
    Dado a conta da ilha "A" com posição de "50.00" em 22/02/2198
    E a conta da ilha "A" com posição de "80.00" em 23/02/2198
    Quando consulto o DFC de março de 2198
    Então a coluna do dia 1 lista a conta "A" como "SEM_ARQUIVO" com última posição 23/02/2198

  Cenário: Saída no fim de semana e lançamento na última véspera do mês
    Dado a conta da ilha "A" com posição de "100.00" em 27/04/2198
    E um lançamento de saída de "10.00" na conta "A" em 28/04/2198
    E um lançamento de entrada de "3.00" na conta "A" em 29/04/2198
    Quando consulto o DFC de abril de 2198
    Então a coluna do dia 30 tem saldo inicial "93.00" do tipo "CALCULADO_DIA_NAO_UTIL" com referência 27/04/2198

  Cenário: Saldo substituído na véspera não entra
    Dado a conta da ilha "A" com posição de "100.00" em 01/03/2198
    E a conta da ilha "A" com posição de "120.00" em 01/03/2198
    Quando consulto o DFC de março de 2198
    Então a coluna do dia 2 tem saldo inicial "120.00" do tipo "POSICAO_PROPRIA" com referência 01/03/2198

  # --- saldo final bancário (extrato) — relatorios R25 ------------------------

  Cenário: Extrato do próprio dia, igual ao saldo inicial do dia seguinte
    Dado a conta da ilha "A" com posição de "100.00" em 01/03/2198
    Quando consulto o DFC de março de 2198
    Então o extrato do dia 1 é "100.00" do tipo "POSICAO_PROPRIA" em 2198-03-01
    E o extrato do dia 1 é igual ao saldo inicial do dia 2
    E o extrato do dia 2 é ausente do tipo "POSICAO_INCOMPLETA"
    E o extrato do dia 2 lista a conta "A" como "SEM_ARQUIVO"

  Cenário: Extrato de hoje fica sem posição; o fim de semana é calculado
    Dado a conta da ilha "A" com posição de "100.00" em 02/03/2198
    E hoje é 05/03/2198
    Quando consulto o DFC de março de 2198
    Então o extrato do dia 4 é "100.00" do tipo "CALCULADO_DIA_NAO_UTIL" em 2198-03-04
    E o extrato do dia 5 é ausente do tipo "SEM_POSICAO" sem data

  Cenário: Extrato na visão anual: fim do mês fechado, ontem no mês corrente, futuro sem posição
    Dado a conta da ilha "A" com posição de "300.00" em 31/01/2198
    E a conta da ilha "A" com posição de "350.00" em 19/03/2198
    E hoje é 20/03/2198
    Quando consulto o DFC anual de 2198
    Então o extrato do mês 1 é "300.00" do tipo "POSICAO_PROPRIA" em 2198-01-31
    E o extrato do mês 3 é "350.00" do tipo "POSICAO_PROPRIA" em 2198-03-19
    E o extrato do mês 4 é ausente do tipo "SEM_POSICAO" sem data
