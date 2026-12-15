# language: pt
@relatorios @dfc
Funcionalidade: Bloco de liquidez do DFC anual projetado (relatorios R28)
  No DFC anual projetado com coluna projetada, o relatório mostra a posição
  real, o menor saldo projetado, o saldo em 31/12, as colunas negativas e,
  com colchão mínimo de liquidez informado, a folga e as colunas abaixo do
  colchão, com avisos. Receita de 100,00 e despesa de 300,00 por mês: o saldo
  cai 200,00 por mês projetado.

  Cenário: Ano futuro com posição e colchão: negativo e abaixo do colchão
    Dado um qualificador folha de receita "1.93.1" ativo
    E um cenário "CEN_LIQ" com versão publicada projetando "100.00" por mês para "1.93.1" em "2034"
    E a versão publicada do cenário "CEN_LIQ" também projeta "300.00" por mês agregado de despesa em "2034"
    E a conta "997/0001/LIQ-1" com posição de "1000.00" em 16/12/2033
    E hoje é 19/12/2033
    E o colchão de liquidez "500.00" informado com referência 10/12/2033
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/LIQ-1" com o cenário "CEN_LIQ"
    Então o bloco de liquidez mostra a posição real "1000.00" do tipo "CALCULADO_DIA_NAO_UTIL" em 18/12/2033
    E o bloco de liquidez tem menor saldo "-1400.00" em "DEZ/2034" e saldo em 31/12 "-1400.00"
    E o bloco de liquidez tem colunas negativas "JUN, JUL, AGO, SET, OUT, NOV, DEZ"
    E o bloco de liquidez tem colchão "500.00" de 10/12/2033, folga "-1900.00" e colunas abaixo "MAR, ABR, MAI, JUN, JUL, AGO, SET, OUT, NOV, DEZ"
    E o DFC avisa "Saldo projetado negativo em JUN/2034, JUL/2034, AGO/2034, SET/2034, OUT/2034, NOV/2034, DEZ/2034 (menor saldo: R$ -1.400,00 em DEZ/2034). A projeção parte da posição bancária de 18/12/2033. Revise a programação financeira."
    E o DFC avisa "Saldo projetado abaixo do colchão mínimo de liquidez (R$ 500,00) em MAR/2034, ABR/2034, MAI/2034, JUN/2034, JUL/2034, AGO/2034, SET/2034, OUT/2034, NOV/2034, DEZ/2034: menor saldo de R$ -1.400,00 em DEZ/2034, déficit de R$ 1.900,00. A projeção parte da posição bancária de 18/12/2033. Revise o cenário ou a programação de desembolsos."
    E o DFC não avisa colchão não informado
    E a planilha do mesmo DFC traz as linhas "Estratégia: Projetado — cenário CEN_LIQ" e "Colchão mínimo de liquidez: R$ 500,00 (posição de 10/12/2033)"
    E a planilha do mesmo DFC só com os meses "1,2,3" traz a linha "Meses para análise: JAN, FEV, MAR"

  Cenário: Vale o colchão de referência mais recente até hoje
    Dado um qualificador folha de receita "1.93.2" ativo
    E um cenário "CEN_LIQ_REF" com versão publicada projetando "100.00" por mês para "1.93.2" em "2034"
    E a conta "997/0001/LIQ-2" com posição de "1000.00" em 16/12/2033
    E hoje é 19/12/2033
    E o colchão de liquidez "700.00" informado com referência 15/12/2033
    E o colchão de liquidez "500.00" informado com referência 10/12/2033
    E um colchão de liquidez "900.00" gravado com referência futura 25/12/2033
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/LIQ-2" com o cenário "CEN_LIQ_REF"
    Então o bloco de liquidez tem colchão "700.00" de 15/12/2033

  Cenário: Sem colchão o bloco avisa e não calcula folga
    Dado um qualificador folha de receita "1.93.3" ativo
    E um cenário "CEN_LIQ_SEM" com versão publicada projetando "100.00" por mês para "1.93.3" em "2034"
    E a conta "997/0001/LIQ-3" com posição de "1000.00" em 16/12/2033
    E hoje é 19/12/2033
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/LIQ-3" com o cenário "CEN_LIQ_SEM"
    Então o bloco de liquidez não tem colchão nem folga
    E o DFC avisa "Colchão mínimo de liquidez não informado: informe o valor em Desembolso › Simulação para comparar a trajetória do caixa com a reserva mínima."
    E a planilha do mesmo DFC traz as linhas "Período: Anual — 2034" e "Colchão mínimo de liquidez: não informado"

  Cenário: Colchão zero é um valor informado também na planilha
    Dado um qualificador folha de receita "1.93.10" ativo
    E um cenário "CEN_LIQ_ZEROC" com versão publicada projetando "100.00" por mês para "1.93.10" em "2034"
    E a conta "997/0001/LIQ-10" com posição de "1000.00" em 16/12/2033
    E hoje é 19/12/2033
    E o colchão de liquidez "0.00" informado com referência 10/12/2033
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/LIQ-10" com o cenário "CEN_LIQ_ZEROC"
    Então a planilha do mesmo DFC traz as linhas "Período: Anual — 2034" e "Colchão mínimo de liquidez: R$ 0,00 (posição de 10/12/2033)"

  Cenário: Ano futuro sem posição parte de zero sem o aviso de revisão
    Dado um qualificador folha de receita "1.93.4" ativo
    E um cenário "CEN_LIQ_ZERO" com versão publicada projetando "100.00" por mês para "1.93.4" em "2034"
    E a versão publicada do cenário "CEN_LIQ_ZERO" também projeta "300.00" por mês agregado de despesa em "2034"
    E a conta "997/0001/LIQ-4" sem posição
    E hoje é 19/12/2033
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/LIQ-4" com o cenário "CEN_LIQ_ZERO"
    Então o bloco de liquidez mostra a posição real ausente do tipo "SEM_POSICAO" em 18/12/2033
    E o DFC avisa "Saldo projetado negativo em JAN/2034, FEV/2034, MAR/2034, ABR/2034, MAI/2034, JUN/2034, JUL/2034, AGO/2034, SET/2034, OUT/2034, NOV/2034, DEZ/2034 (menor saldo: R$ -2.400,00 em DEZ/2034). A projeção parte de zero: nenhuma conta do filtro de saldo tem posição bancária até 18/12/2033. Revise a programação financeira."
    E o DFC não avisa a revisão de saldo sem posição

  Cenário: Ano corrente com o mês corrente sem saldo: trajetória a partir de zero
    Dado um qualificador folha de receita "1.93.5" ativo
    E um cenário "CEN_LIQ_CORR" com versão publicada projetando "100.00" por mês para "1.93.5" em "2034"
    E a versão publicada do cenário "CEN_LIQ_CORR" também projeta "300.00" por mês agregado de despesa em "2034"
    E a conta "997/0001/LIQ-5" com posição de "700.00" em 27/02/2034
    E hoje é 20/03/2034
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/LIQ-5" com o cenário "CEN_LIQ_CORR"
    Então o bloco de liquidez tem menor saldo "-1800.00" em "DEZ/2034" e saldo em 31/12 "-1800.00"
    E o bloco de liquidez tem colunas negativas "ABR, MAI, JUN, JUL, AGO, SET, OUT, NOV, DEZ"
    E o DFC avisa "Saldo projetado negativo em ABR/2034, MAI/2034, JUN/2034, JUL/2034, AGO/2034, SET/2034, OUT/2034, NOV/2034, DEZ/2034 (menor saldo: R$ -1.800,00 em DEZ/2034). A projeção parte de zero: nenhuma conta do filtro de saldo tem posição bancária até 28/02/2034. Revise a programação financeira."
    E o DFC avisa "Revisão de saldo: a posição bancária usada como base da projeção (28/02/2034) tem conta sem extrato. Confira o saldo inicial antes de tomar decisão."
    E o DFC avisa "Revisão de saldo: nenhuma conta do filtro de saldo tem posição bancária até a base da projeção; a trajetória parte de zero."

  Cenário: Ano corrente: a posição real é o extrato de ontem
    Dado um qualificador folha de receita "1.93.6" ativo
    E um cenário "CEN_LIQ_EXT" com versão publicada projetando "100.00" por mês para "1.93.6" em "2034"
    E a conta "997/0001/LIQ-6" com posição de "700.00" em 28/02/2034
    E a versão publicada do cenário "CEN_LIQ_EXT" também projeta "500.00" por mês agregado de despesa em "2034"
    E a conta "997/0001/LIQ-6" também tem posição de "800.00" em 17/03/2034
    E hoje é 20/03/2034
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/LIQ-6" com o cenário "CEN_LIQ_EXT"
    Então o bloco de liquidez mostra a posição real "800.00" do tipo "CALCULADO_DIA_NAO_UTIL" em 19/03/2034
    E o bloco de liquidez considera projetadas as colunas "MAR, ABR, MAI, JUN, JUL, AGO, SET, OUT, NOV, DEZ"
    E o DFC avisa "Saldo projetado negativo em ABR/2034, MAI/2034, JUN/2034, JUL/2034, AGO/2034, SET/2034, OUT/2034, NOV/2034, DEZ/2034 (menor saldo: R$ -3.300,00 em DEZ/2034). A projeção parte do saldo bancário do fim do mês anterior ao mês corrente, com o previsto integral do mês corrente. Revise a programação financeira."
    E o DFC não avisa a revisão de saldo sem posição
    E o DFC não avisa a revisão da base com conta sem extrato

  Cenário: No dia 1 a posição real é o saldo inicial do mês corrente
    Dado um qualificador folha de receita "1.93.7" ativo
    E um cenário "CEN_LIQ_D1" com versão publicada projetando "100.00" por mês para "1.93.7" em "2034"
    E a conta "997/0001/LIQ-7" com posição de "700.00" em 28/02/2034
    E hoje é 01/03/2034
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/LIQ-7" com o cenário "CEN_LIQ_D1"
    Então o bloco de liquidez mostra a posição real "700.00" do tipo "POSICAO_PROPRIA" em 28/02/2034
    E o DFC não avisa a revisão da base com conta sem extrato

  Cenário: Realizado e mensal projetado não têm o bloco
    Dado um qualificador folha de receita "1.93.8" ativo
    E um cenário "CEN_LIQ_MES" com versão publicada projetando "100.00" por mês para "1.93.8" em "2034"
    E a conta "997/0001/LIQ-8" com posição de "300.00" em 19/01/2034
    E hoje é 20/01/2034
    Quando consulto o DFC projetado do mês "2034-02" só da conta "997/0001/LIQ-8" com o cenário "CEN_LIQ_MES"
    Então o DFC não tem bloco de liquidez
    Quando consulto o DFC realizado de "2034" só da conta "997/0001/LIQ-8"
    Então o DFC não tem bloco de liquidez

  Cenário: Ano futuro com âncora incompleta avisa a revisão da base
    Dado um qualificador folha de receita "1.93.9" ativo
    E um cenário "CEN_LIQ_INC" com versão publicada projetando "100.00" por mês para "1.93.9" em "2034"
    E a versão publicada do cenário "CEN_LIQ_INC" também projeta "300.00" por mês agregado de despesa em "2034"
    E a conta "997/0001/LIQ-9" com posição de "1000.00" em 12/12/2033
    E hoje é 19/12/2033
    Quando consulto o DFC projetado de "2034" só da conta "997/0001/LIQ-9" com o cenário "CEN_LIQ_INC"
    Então o bloco de liquidez mostra a posição real ausente do tipo "POSICAO_INCOMPLETA" em 18/12/2033
    E o DFC avisa "Revisão de saldo: a posição bancária usada como base da projeção (18/12/2033) tem conta sem extrato. Confira o saldo inicial antes de tomar decisão."
    E o DFC não avisa a revisão de saldo sem posição
    E o aviso de saldo negativo cita "A projeção parte de zero: nenhuma conta do filtro de saldo tem posição bancária até 18/12/2033."
