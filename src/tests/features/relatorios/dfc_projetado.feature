# language: pt
Funcionalidade: DFC com estratégia Projetado
  Estratégia REALIZADO|PROJETADO no DFC (spec relatorios R9–R13): mês fechado
  sempre realizado; mês aberto recebe a projeção do cenário — da última versão
  publicada quando existir, senão cálculo ao vivo sinalizado. Cenário ANUAL é
  redistribuído pelo perfil mensal histórico do ano anterior ao ano-base (o
  primeiro ano projetado), fechando no centavo pelo acumulado (sem histórico, 1/12)
  excluindo qualificadores inativos da base. Projeção agregada vira linha
  sintética sob a raiz do tipo.

  # Isolamento: anos 2034+ para projeção (ilhas 2031–2033 são dos KPIs e o
  # seed demo vive em 2022–2026); cada cenário usa qualificadores próprios.
  # Ataque na camada de serviço (get_dfc_data / get_dfc_eventos); a página é
  # coberta pelo E2E.

  # ------------------------------------------------------------------ R9

  Cenário: Estratégia default é realizado, sem células projetadas
    Dado um qualificador folha de receita "1.93.1" com lançamento de "150.00" em "2034-05-10"
    Quando consulto o DFC de "2034" na visão anual com estratégia "realizado"
    Então nenhuma célula do DFC está marcada como projetada
    E o DFC não informa origem de projeção

  Cenário: Projetado sem cenário é rejeitado
    Quando consulto o DFC projetado de "2034" sem cenário
    Então recebo erro de negócio do DFC mencionando "cenário"

  Cenário: Mês fechado ignora a projeção
    # Mês fechado = passado de verdade (2025); as asserções são na linha do
    # nosso qualificador, imunes ao seed demo de 2022–2026.
    Dado um qualificador folha de receita "1.93.2" com lançamento de "150.00" em "2025-03-10"
    E um cenário "CEN_FECHADO" com versão publicada projetando "900.00" por mês para "1.93.2" em "2025"
    Quando consulto o DFC projetado do mês "2025-03" com o cenário "CEN_FECHADO"
    Então a folha "1.93.2" soma "150.00" nas colunas do mês
    E nenhuma célula do DFC está marcada como projetada

  # ------------------------------------------------------------------ R10

  Cenário: Versão publicada alimenta o relatório sem aviso
    Dado um qualificador folha de receita "1.93.3" ativo
    E um cenário "CEN_PUB" com versão publicada projetando "200.00" por mês para "1.93.3" em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_PUB"
    Então a folha "1.93.3" exibe "200.00" na coluna do mês "1" marcada como projetada
    E a origem da projeção é a versão publicada, sem cálculo ao vivo

  Cenário: Rascunho não alimenta e cai no cálculo ao vivo
    Dado um cenário manual "CEN_RASCUNHO" com ano-base "2033" e apenas versão rascunho
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_RASCUNHO"
    Então a origem da projeção é cálculo ao vivo

  Cenário: Publicada mais recente vence
    Dado um qualificador folha de receita "1.93.4" ativo
    E um cenário "CEN_DUAS" com versão publicada projetando "100.00" por mês para "1.93.4" em "2034"
    E o cenário "CEN_DUAS" ganha nova versão publicada projetando "300.00" por mês para "1.93.4" em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_DUAS"
    Então a folha "1.93.4" exibe "300.00" na coluna do mês "1" marcada como projetada

  # ------------------------------------------------------------------ R11

  Cenário: Mês aberto na visão mensal é previsão pura
    Dado um qualificador folha de receita "1.93.5" com lançamento de "111.00" em "2034-05-10"
    E um cenário "CEN_MES" com versão publicada projetando "900.00" por mês para "1.93.5" em "2034"
    Quando consulto o DFC projetado do mês "2034-05" com o cenário "CEN_MES"
    Então as colunas de dia da folha "1.93.5" estão zeradas
    E a coluna TOTAIS da folha "1.93.5" exibe "900.00" marcada como projetada

  Cenário: Visão anual mistura mês fechado e aberto
    Dado um qualificador folha de receita "1.93.6" com lançamento de "50.00" no mês anterior ao corrente
    E um cenário "CEN_MISTO" com versão publicada projetando "200.00" por mês para "1.93.6" no ano corrente
    Quando consulto o DFC projetado do ano corrente na visão anual com o cenário "CEN_MISTO"
    Então a folha "1.93.6" exibe "50.00" na coluna do mês anterior sem marcação
    E a folha "1.93.6" exibe "200.00" na coluna do mês corrente marcada como projetada

  Cenário: Pais, totais e saldos recompostos
    Dado um qualificador folha de receita "1.94.1" ativo
    E um qualificador folha de receita "1.94.2" ativo
    E um cenário "CEN_PAIS" com versão publicada projetando "100.00" por mês para "1.94.1" em "2034"
    E a versão publicada do cenário "CEN_PAIS" também projeta "200.00" por mês para "1.94.2" em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_PAIS"
    Então o nó pai "1.94" exibe "300.00" na coluna do mês "1"
    E o total do DFC na coluna do mês "1" é "300.00"
    E o saldo final do DFC na coluna do mês "1" reflete o projetado

  Cenário: Drill-down de célula projetada informa a origem
    Dado um qualificador folha de receita "1.93.7" ativo
    E um cenário "CEN_DRILL" com versão publicada projetando "400.00" por mês para "1.93.7" em "2034"
    Quando abro os eventos projetados da folha "1.93.7" no mês "1" de "2034" com o cenário "CEN_DRILL"
    Então os eventos informam a origem da projeção citando a versão publicada
    E nenhum lançamento é listado

  # ------------------------------------------------------------------ R12

  Cenário: Cenário ANUAL redistribui pelo perfil do ano-base
    Dado um qualificador folha de receita "1.95.1" com lançamento de "900.00" em "2033-01-10"
    E o qualificador "1.95.1" com lançamento de "300.00" em "2033-02-10"
    E um cenário ANUAL "CEN_PERFIL" com ano-base "2034" e versão publicada projetando o total anual "1200.00" para "1.95.1" em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_PERFIL"
    Então a folha "1.95.1" exibe "900.00" na coluna do mês "1" marcada como projetada
    E a folha "1.95.1" exibe "300.00" na coluna do mês "2" marcada como projetada

  Cenário: Sem histórico no ano-base distribui um doze avos
    Dado um qualificador folha de receita "1.95.2" ativo
    E um cenário ANUAL "CEN_UNIFORME" com ano-base "2034" e versão publicada projetando o total anual "1200.00" para "1.95.2" em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_UNIFORME"
    Então a folha "1.95.2" exibe "100.00" na coluna do mês "1" marcada como projetada
    E a folha "1.95.2" exibe "100.00" na coluna do mês "12" marcada como projetada

  Cenário: Um doze avos que não divide exato fecha no total pelo acumulado
    Dado um qualificador folha de receita "1.95.3" ativo
    E um cenário ANUAL "CEN_ACUM" com ano-base "2034" e versão publicada projetando o total anual "1000.00" para "1.95.3" em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_ACUM"
    Então a folha "1.95.3" exibe "83.33" na coluna do mês "1" marcada como projetada
    E a folha "1.95.3" exibe "83.34" na coluna do mês "2" marcada como projetada
    E a folha "1.95.3" soma "1000.00" nas colunas do mês

  Cenário: Empate no centavo do acumulado arredonda para cima
    Dado um qualificador folha de receita "1.95.5" ativo
    E um cenário ANUAL "CEN_EMPATE" com ano-base "2034" e versão publicada projetando o total anual "1714.26" para "1.95.5" em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_EMPATE"
    Então a folha "1.95.5" exibe "142.86" na coluna do mês "7" marcada como projetada
    E a folha "1.95.5" exibe "142.85" na coluna do mês "8" marcada como projetada
    E a folha "1.95.5" soma "1714.26" nas colunas do mês

  Cenário: Perfil em terços fecha no centavo
    Dado um qualificador folha de receita "1.95.4" com lançamento de "100.00" em "2033-01-10"
    E o qualificador "1.95.4" com lançamento de "100.00" em "2033-02-10"
    E o qualificador "1.95.4" com lançamento de "100.00" em "2033-03-10"
    E o qualificador "1.95.4" com lançamento de "999.00" em "2034-12-10"
    E um cenário ANUAL "CEN_TERCOS" com ano-base "2034" e versão publicada projetando o total anual "100.00" para "1.95.4" em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_TERCOS"
    Então a folha "1.95.4" exibe "33.33" na coluna do mês "1" marcada como projetada
    E a folha "1.95.4" exibe "33.34" na coluna do mês "2" marcada como projetada
    E a folha "1.95.4" exibe "33.33" na coluna do mês "3" marcada como projetada
    E a folha "1.95.4" soma "100.00" nas colunas do mês

  Cenário: Qualificador inativo fica fora da base histórica do perfil
    Dado um qualificador folha de receita "1.96.1" com lançamento de "500.00" em "2035-01-10"
    E um qualificador folha de receita "1.96.2" inativado com lançamento de "500.00" em "2035-02-10"
    E um cenário ANUAL "CEN_INATIVO" com ano-base "2036" e versão publicada projetando o total anual agregado "1200.00" de receita em "2036"
    Quando consulto o DFC projetado de "2036" na visão anual com o cenário "CEN_INATIVO"
    Então a linha sintética de receita exibe "1200.00" na coluna do mês "1" marcada como projetada
    E a linha sintética de receita exibe "0.00" na coluna do mês "2"

  # ------------------------------------------------------------------ R13

  Cenário: Projeção agregada vira linha sintética
    Dado um cenário "CEN_AGREGADO" com versão publicada projetando "500.00" por mês agregado de receita em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_AGREGADO"
    Então a raiz Receita tem a linha sintética "Projeção do cenário (não detalhada)"
    E a linha sintética de receita exibe "500.00" na coluna do mês "1" marcada como projetada
    E o total do DFC na coluna do mês "1" inclui os "500.00"

  Cenário: Detalhe parcial convive com agregado
    Dado um qualificador folha de receita "1.97.1" ativo
    E um cenário "CEN_PARCIAL" com versão publicada projetando "250.00" por mês para "1.97.1" em "2034"
    E a versão publicada do cenário "CEN_PARCIAL" também projeta "500.00" por mês agregado de despesa em "2034"
    Quando consulto o DFC projetado de "2034" na visão anual com o cenário "CEN_PARCIAL"
    Então a folha "1.97.1" exibe "250.00" na coluna do mês "1" marcada como projetada
    E a raiz Despesa tem a linha sintética "Projeção do cenário (não detalhada)"
    E a linha sintética de despesa exibe "-500.00" na coluna do mês "1" marcada como projetada

  Cenário: Colunas futuras encadeiam o saldo final da anterior
    Dado um qualificador folha de receita "1.94.3" ativo
    E um cenário "CEN_ENC" com versão publicada projetando "100.00" por mês para "1.94.3" em "2034"
    E a conta "997/0001/ENC-1" com posição de "1000.00" em 31/12/2033
    E hoje é 20/01/2034
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/ENC-1" com o cenário "CEN_ENC"
    Então a coluna do mês 1 tem saldo inicial 1000.00 da posição própria
    E a coluna do mês 2 encadeia o saldo final do mês 1
    E a coluna TOTAIS parte do saldo inicial do mês 1 e termina no saldo final de dezembro

  # ------------------------------------------------------------------ R27

  Cenário: Primeira coluna futura parte da posição bancária de ontem
    Dado um qualificador folha de receita "1.94.6" ativo
    E um cenário "CEN_ANC" com versão publicada projetando "100.00" por mês para "1.94.6" em "2034"
    E a conta "997/0001/ENC-4" com posição de "800.00" em 16/12/2033
    E hoje é 19/12/2033
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/ENC-4" com o cenário "CEN_ANC"
    Então a coluna 1 tem saldo inicial "800.00" do tipo "PROJETADO_ENCADEADO" com referência 18/12/2033
    E a coluna 2 encadeia o saldo final da coluna 1
    E o DFC avisa "Saldo inicial de JAN/2034 usa a posição bancária de 18/12/2033: não há posição real para o início do período consultado."
    E a coluna TOTAIS parte do saldo inicial do mês 1 e termina no saldo final de dezembro

  Cenário: Primeira coluna futura sem nenhuma posição parte de zero
    Dado um qualificador folha de receita "1.94.7" ativo
    E um cenário "CEN_ZERO" com versão publicada projetando "100.00" por mês para "1.94.7" em "2034"
    E a conta "997/0001/ENC-5" sem posição
    E hoje é 19/12/2033
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/ENC-5" com o cenário "CEN_ZERO"
    Então a coluna 1 tem saldo inicial "0.00" do tipo "SEM_POSICAO" com referência nula
    E a coluna 2 encadeia o saldo final da coluna 1
    E o DFC avisa "Saldo inicial de JAN/2034 parte de zero: nenhuma conta do filtro de saldo tem posição bancária até 18/12/2033."

  Cenário: Na visão mensal, o mês futuro parte da posição de ontem
    Dado um qualificador folha de receita "1.94.8" ativo
    E um cenário "CEN_ANC_M" com versão publicada projetando "100.00" por mês para "1.94.8" em "2034"
    E a conta "997/0001/ENC-6" com posição de "300.00" em 19/01/2034
    E hoje é 20/01/2034
    Quando consulto o DFC projetado do mês "2034-02" só da conta "997/0001/ENC-6" com o cenário "CEN_ANC_M"
    Então a coluna 1 tem saldo inicial "300.00" do tipo "PROJETADO_ENCADEADO" com referência 19/01/2034
    E o DFC avisa "Saldo inicial do dia 01/02/2034 usa a posição bancária de 19/01/2034: não há posição real para o início do período consultado."

  Cenário: Na visão mensal, o mês futuro sem posição parte de zero
    Dado um qualificador folha de receita "1.94.13" ativo
    E um cenário "CEN_ZERO_M" com versão publicada projetando "100.00" por mês para "1.94.13" em "2034"
    E a conta "997/0001/ENC-9" sem posição
    E hoje é 20/01/2034
    Quando consulto o DFC projetado do mês "2034-02" só da conta "997/0001/ENC-9" com o cenário "CEN_ZERO_M"
    Então a coluna 1 tem saldo inicial "0.00" do tipo "SEM_POSICAO" com referência nula
    E o DFC avisa "Saldo inicial do dia 01/02/2034 parte de zero: nenhuma conta do filtro de saldo tem posição bancária até 19/01/2034."

  Cenário: Coluna futura depois de uma coluna sem saldo encadeia a partir de zero
    Dado um qualificador folha de receita "1.94.9" ativo
    E um cenário "CEN_NULO" com versão publicada projetando "100.00" por mês para "1.94.9" em "2034"
    E a conta "997/0001/ENC-7" sem posição
    E hoje é 20/03/2034
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/ENC-7" com o cenário "CEN_NULO"
    Então a coluna 3 tem saldo inicial ausente
    E a coluna 4 tem saldo inicial "0.00" do tipo "PROJETADO_ENCADEADO" com referência nula
    E o DFC avisa "Revisão de saldo: nenhuma conta do filtro de saldo tem posição bancária até a base da projeção; a trajetória parte de zero."

  Cenário: Ano consultado fora do horizonte do cenário é avisado
    Dado um qualificador folha de receita "1.94.11" ativo
    E um cenário "CEN_OUTRO_ANO" com versão publicada projetando "100.00" por mês para "1.94.11" em "2034"
    Quando consulto o DFC projetado de "2035" na visão anual com o cenário "CEN_OUTRO_ANO"
    Então o DFC avisa "O cenário projeta 2034; o DFC consultado é de 2035."
    E o primeiro aviso do DFC é o do ano do cenário

  Cenário: Ano dentro de um horizonte de 24 meses não é avisado
    Dado um qualificador folha de receita "1.94.12" ativo
    E um cenário "CEN_24M" de 24 meses a partir de "2034" com versão publicada projetando "100.00" por mês para "1.94.12" em "2035"
    Quando consulto o DFC projetado de "2035" na visão anual com o cenário "CEN_24M"
    Então o DFC não avisa o ano do cenário
    E a folha "1.94.12" exibe "100.00" na coluna do mês "1" marcada como projetada

  Cenário: Período fechado no projetado deixa o saldo de TOTAIS em branco
    Dado um qualificador folha de receita "1.94.10" ativo
    E um cenário "CEN_FECH" com versão publicada projetando "100.00" por mês para "1.94.10" em "2034"
    E a conta "997/0001/ENC-8" com posição de "400.00" em 30/12/2033
    E a conta "997/0001/ENC-8" também tem posição de "450.00" em 30/11/2034
    E hoje é 20/01/2035
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/ENC-8" com o cenário "CEN_FECH"
    Então a coluna TOTAIS do saldo fica em branco
    E o DFC não tem avisos

  Cenário: Na visão anual, o mês corrente usa a posição real
    Dado um qualificador folha de receita "1.94.5" ativo
    E um cenário "CEN_ENC_C" com versão publicada projetando "100.00" por mês para "1.94.5" em "2034"
    E a conta "997/0001/ENC-3" com posição de "700.00" em 28/02/2034
    E hoje é 20/03/2034
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/ENC-3" com o cenário "CEN_ENC_C"
    Então a coluna 3 tem saldo inicial 700.00 da posição própria
    E a coluna 4 encadeia o saldo final da coluna 3
    E a coluna TOTAIS termina no saldo final de dezembro
    E o extrato da coluna 3 é o saldo do extrato de 19/03/2034 e a coluna TOTAIS do extrato fica em branco
    E a linha do extrato é igual à do DFC realizado com a mesma conta

  Cenário: Na visão mensal, a coluna de hoje é real e a seguinte encadeia
    Dado um qualificador folha de receita "1.94.4" ativo
    E um cenário "CEN_ENC_M" com versão publicada projetando "100.00" por mês para "1.94.4" em "2034"
    E a conta "997/0001/ENC-2" com posição de "500.00" em 09/01/2034
    E a conta "997/0001/ENC-2" também tem posição de "300.00" em 31/12/2033
    E hoje é 10/01/2034
    Quando consulto o DFC projetado do mês "2034-01" só da conta "997/0001/ENC-2" com o cenário "CEN_ENC_M"
    Então a coluna 10 tem saldo inicial 500.00 da posição própria
    E a coluna 11 encadeia o saldo final da coluna 10
    E a coluna 11 encadeada não traz referência nem contas sem posição
    E a coluna TOTAIS mensal parte do saldo inicial do dia 1 e soma o previsto do mês


  # ------------------------------------------------------------------ CH-34b

  Cenário: No realizado a coluna TOTAIS soma os fluxos e deixa os saldos em branco
    Dado um qualificador folha de receita "1.91.1" com lançamento de "300.00" em "2037-02-10"
    E o qualificador "1.91.1" com lançamento de "200.00" em "2037-05-10"
    E a conta "997/0001/TOT-1" com posição de "800.00" em 31/12/2036
    E a conta "997/0001/TOT-1" também tem posição de "900.00" em 30/11/2037
    E a conta "997/0001/TOT-1" também tem posição de "950.00" em 31/12/2037
    E hoje é 20/01/2038
    Quando consulto o DFC realizado de "2037" só da conta "997/0001/TOT-1"
    Então a folha "1.91.1" tem TOTAIS "500.00" igual à soma dos meses
    E a coluna TOTAIS dos saldos fica em branco no realizado, com janeiro e dezembro preenchidos
