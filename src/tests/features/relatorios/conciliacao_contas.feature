# language: pt
Funcionalidade: Conciliação contábil × bancária por conta
  Posição contábil (total da conta: conta corrente + aplicação de todas as
  fontes) × soma dos saldos bancários dos fundos no mesmo dia (change
  conciliar-posicao-contabil-e-bancaria-por-conta, relatorios R23).

  # Massa fictícia: bancos 960/961, datas de 2170 (serviço).

  Cenário: Conciliado abaixo da tolerância, comparando o total da conta
    Dado a conta cadastrada "960/0001/12345-6"
    E o saldo bancário da conta "960/0001/12345-6" de "600.00" no fundo "9601" em 2170-01-10
    E o saldo bancário da conta "960/0001/12345-6" de "400.50" no fundo "9602" em 2170-01-10
    E a posição contábil de 2170-01-10
      | banco | agencia | conta   | fonte | ug | cc     | apl    |
      | 960   | 1       | 0123456 | 500   | 7  | 500,00 | 0,00   |
      | 960   | 1       | 0123456 | 501   |    | 0,00   | 500,00 |
    Quando concilio de 2170-01-10 a 2170-01-10
    Então a linha da conta "0123456" em 2170-01-10 é "CONCILIADO" com contábil "1000.00", banco "1000.50" e diferença "0.50"
    E a linha da conta "0123456" em 2170-01-10 tem as fontes "500, 501"

  Cenário: Diferença igual à tolerância diverge; tolerância zero só aceita a exata
    Dado a conta cadastrada "960/0001/200"
    E o saldo bancário da conta "960/0001/200" de "101.00" no fundo "9601" em 2170-01-11
    E a posição contábil de 2170-01-11
      | banco | agencia | conta | fonte | ug | cc     | apl  |
      | 960   | 0001    | 200   | 500   |    | 100,00 | 0,00 |
    Quando concilio de 2170-01-11 a 2170-01-11
    Então a linha da conta "200" em 2170-01-11 é "DIVERGENTE" com contábil "100.00", banco "101.00" e diferença "1.00"
    Dado a tolerância da conciliação é "0"
    E o saldo bancário da conta "960/0001/200" de "100.00" no fundo "9601" em 2170-01-11
    Quando concilio de 2170-01-11 a 2170-01-11
    Então a linha da conta "200" em 2170-01-11 é "CONCILIADO" com contábil "100.00", banco "100.00" e diferença "0.00"

  Cenário: Casa pelo número anterior; a mesma conta por duas chaves é uma linha
    Dado a conta cadastrada "960/0001/444" com número anterior "555"
    E o saldo bancário da conta "960/0001/444" de "30.00" no fundo "9601" em 2170-01-12
    E a posição contábil de 2170-01-12
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 555   | 500   |    | 10,00 | 0,00 |
      | 960   | 0001    | 444   | 501   |    | 20,00 | 0,00 |
    Quando concilio de 2170-01-12 a 2170-01-12
    Então há 1 linha em 2170-01-12
    E a linha da conta "444" em 2170-01-12 é "CONCILIADO" com contábil "30.00", banco "30.00" e diferença "0.00"

  Cenário: Chave ambígua usa a conta de menor código e avisa; a outra fica só no banco
    Dado a conta cadastrada "960/0001/333"
    E a conta cadastrada "960/0001/0333"
    E o saldo bancário da conta "960/0001/333" de "50.00" no fundo "9601" em 2170-01-13
    E o saldo bancário da conta "960/0001/0333" de "70.00" no fundo "9601" em 2170-01-13
    E a posição contábil de 2170-01-13
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 333   | 500   |    | 50,00 | 0,00 |
    Quando concilio de 2170-01-13 a 2170-01-13 sem somente contas em comum
    Então a linha da conta "333" em 2170-01-13 é "CONCILIADO" com contábil "50.00", banco "50.00" e diferença "0.00"
    E a linha da conta "333" em 2170-01-13 tem o aviso de ambiguidade
    E a linha da conta "0333" em 2170-01-13 é "SO_BANCO" com contábil "-", banco "70.00" e diferença "-"

  Cenário: Só no contábil, só no banco e "somente contas em comum"
    Dado a conta cadastrada "960/0001/600"
    E a conta cadastrada "960/0001/601"
    E o saldo bancário da conta "960/0001/601" de "80.00" no fundo "9601" em 2170-01-14
    E o saldo bancário da conta "960/0001/600" de "5.00" no fundo "9601" em 2170-01-13
    E a posição contábil de 2170-01-14
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 600   | 500   |    | 10,00 | 0,00 |
      | 960   | 0001    | 699   | 500   |    | 20,00 | 0,00 |
    Quando concilio de 2170-01-14 a 2170-01-14
    Então não há linha em 2170-01-14
    Quando concilio de 2170-01-14 a 2170-01-14 sem somente contas em comum
    Então a linha da conta "600" em 2170-01-14 é "SO_CONTABIL" com contábil "10.00", banco "-" e diferença "-"
    E a linha da conta "600" em 2170-01-14 tem a dica "Conta cadastrada sem saldo bancário no dia."
    E a linha da conta "699" em 2170-01-14 tem a dica "Conta fora do cadastro."
    E a linha da conta "601" em 2170-01-14 é "SO_BANCO" com contábil "-", banco "80.00" e diferença "-"

  Cenário: Conta inativa vale até a véspera
    Dado a conta cadastrada "960/0001/700"
    E o saldo bancário da conta "960/0001/700" de "10.00" no fundo "9601" em 2170-01-15
    E o saldo bancário da conta "960/0001/700" de "10.00" no fundo "9601" em 2170-01-16
    E a conta "960/0001/700" inativa desde 2170-01-16
    E a posição contábil de 2170-01-15
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 700   | 500   |    | 10,00 | 0,00 |
    E a posição contábil de 2170-01-16
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 700   | 500   |    | 10,00 | 0,00 |
    Quando concilio de 2170-01-15 a 2170-01-16 sem somente contas em comum
    Então a linha da conta "700" em 2170-01-15 é "CONCILIADO" com contábil "10.00", banco "10.00" e diferença "0.00"
    E a linha da conta "700" em 2170-01-16 é "SO_CONTABIL" com contábil "10.00", banco "-" e diferença "-"

  Cenário: Totais da data mais recente, geral e conciliável, e contagem
    Dado a conta cadastrada "961/0001/800"
    E a conta cadastrada "961/0001/801"
    E o saldo bancário da conta "961/0001/800" de "100.00" no fundo "9601" em 2170-01-20
    E o saldo bancário da conta "961/0001/800" de "110.00" no fundo "9601" em 2170-01-21
    E o saldo bancário da conta "961/0001/801" de "40.00" no fundo "9601" em 2170-01-21
    E a posição contábil de 2170-01-20
      | banco | agencia | conta | fonte | ug | cc     | apl  |
      | 961   | 0001    | 800   | 500   |    | 100,00 | 0,00 |
    E a posição contábil de 2170-01-21
      | banco | agencia | conta | fonte | ug | cc     | apl  |
      | 0961  | 0001    | 800   | 500   |    | 100,00 | 0,00 |
      | 0961  | 0001    | 899   | 500   |    | 7,00   | 0,00 |
    Quando concilio de 2170-01-20 a 2170-01-21 do banco "961" sem somente contas em comum
    Então os totais são de 2170-01-21: contábil "100.00", banco "110.00" e diferença "10.00"
    E o total geral é contábil "107.00" e banco "150.00"
    E a contagem é conciliados 0, divergentes 1, só no contábil 1 e só no banco 1

  Cenário: Fonte e unidade selecionam a conta preservando todas as fontes
    Dado a conta cadastrada "960/0001/900"
    E a conta cadastrada "960/0001/902"
    E o saldo bancário da conta "960/0001/900" de "30.00" no fundo "9601" em 2170-01-22
    E o saldo bancário da conta "960/0001/902" de "3.00" no fundo "9601" em 2170-01-22
    E a posição contábil de 2170-01-22
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 900   | 500   | 1  | 10,00 | 0,00 |
      | 960   | 0001    | 900   | 501   | 2  | 20,00 | 0,00 |
      | 960   | 0001    | 901   | 502   | 2  | 5,00  | 0,00 |
    Quando concilio de 2170-01-22 a 2170-01-22 da fonte "500" sem somente contas em comum
    Então a linha da conta "900" em 2170-01-22 é "CONCILIADO" com contábil "30.00", banco "30.00" e diferença "0.00"
    E não há linha da conta "901" em 2170-01-22
    E não há linha da conta "902" em 2170-01-22
    Quando concilio de 2170-01-22 a 2170-01-22 da unidade "2" sem somente contas em comum
    Então a linha da conta "900" em 2170-01-22 tem as fontes "500, 501"
    E a linha da conta "901" em 2170-01-22 é "SO_CONTABIL" com contábil "5.00", banco "-" e diferença "-"

  Cenário: Tipo de conta tira o que está fora do cadastro
    Dado a conta cadastrada "960/0001/910"
    E o saldo bancário da conta "960/0001/910" de "10.00" no fundo "9601" em 2170-01-23
    E a posição contábil de 2170-01-23
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 910   | 500   |    | 10,00 | 0,00 |
      | 960   | 0001    | 919   | 500   |    | 1,00  | 0,00 |
    Quando concilio de 2170-01-23 a 2170-01-23 do tipo "sem" sem somente contas em comum
    Então a linha da conta "910" em 2170-01-23 é "CONCILIADO" com contábil "10.00", banco "10.00" e diferença "0.00"
    E não há linha da conta "919" em 2170-01-23

  Cenário: Situação filtra a tabela, não os totais; período inválido é recusado
    Dado a conta cadastrada "960/0001/920"
    E a conta cadastrada "960/0001/921"
    E o saldo bancário da conta "960/0001/920" de "10.00" no fundo "9601" em 2170-01-24
    E o saldo bancário da conta "960/0001/921" de "99.00" no fundo "9601" em 2170-01-24
    E a posição contábil de 2170-01-24
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 920   | 500   |    | 10,00 | 0,00 |
      | 960   | 0001    | 921   | 500   |    | 10,00 | 0,00 |
    Quando concilio de 2170-01-24 a 2170-01-24 com a situação "divergentes"
    Então há 1 linha em 2170-01-24
    E a contagem é conciliados 1, divergentes 1, só no contábil 0 e só no banco 0
    E conciliar de 2170-02-02 a 2170-02-01 é recusado com "A data de início não pode ser posterior à data de fim."
    E conciliar de 2170-01-01 a 2171-01-02 é recusado com "O período não pode passar de 366 dias."

  Cenário: Sem posição no período, o modo só banco mostra a data mais recente
    Dado a conta cadastrada "961/0001/950"
    E o saldo bancário da conta "961/0001/950" de "5.00" no fundo "9601" em 2170-03-01
    E o saldo bancário da conta "961/0001/950" de "6.00" no fundo "9601" em 2170-03-02
    Quando concilio de 2170-03-01 a 2170-03-03 do banco "961" sem somente contas em comum
    Então há 1 linha em 2170-03-02
    E não há linha em 2170-03-01
    Quando concilio de 2170-03-01 a 2170-03-03 do banco "961"
    Então não há linha em 2170-03-02

  Cenário: A página do relatório
    Dado a conta cadastrada "960/0001/990"
    E o saldo bancário da conta "960/0001/990" de "10.00" no fundo "9601" em 2170-01-25
    E a posição contábil de 2170-01-25
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 990   | 500   |    | 10,00 | 0,00 |
    Quando abro a conciliação "/relatorios/conciliacao-contas?data_inicio=2170-01-25&data_fim=2170-01-25"
    Então a página mostra a linha "990" de 2170-01-25 e "diferença inferior a R$ 1.00"
    Quando abro a conciliação "/relatorios/conciliacao-contas?data_inicio=2170-01-25&data_fim=2170-01-24"
    Então a página mostra o erro "A data de início não pode ser posterior à data de fim."

  # --- revisão ----------------------------------------------------------------

  Cenário: Filtro de fonte preserva as duas chaves da mesma conta
    Dado a conta cadastrada "960/0001/444" com número anterior "555"
    E o saldo bancário da conta "960/0001/444" de "30.00" no fundo "9601" em 2170-02-01
    E a posição contábil de 2170-02-01
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 555   | 500   |    | 10,00 | 0,00 |
      | 960   | 0001    | 444   | 501   |    | 20,00 | 0,00 |
    Quando concilio de 2170-02-01 a 2170-02-01 da fonte "500"
    Então a linha da conta "444" em 2170-02-01 é "CONCILIADO" com contábil "30.00", banco "30.00" e diferença "0.00"
    E a linha da conta "444" em 2170-02-01 tem as fontes "500, 501"

  Cenário: Fonte e unidade se cruzam pela conta; unidade sozinha seleciona
    Dado a conta cadastrada "960/0001/460"
    E a conta cadastrada "960/0001/461"
    E o saldo bancário da conta "960/0001/460" de "3.00" no fundo "9601" em 2170-02-02
    E o saldo bancário da conta "960/0001/461" de "1.00" no fundo "9601" em 2170-02-02
    E a posição contábil de 2170-02-02
      | banco | agencia | conta | fonte | ug | cc   | apl  |
      | 960   | 0001    | 460   | 500   | 1  | 1,00 | 0,00 |
      | 960   | 0001    | 460   | 501   | 2  | 2,00 | 0,00 |
      | 960   | 0001    | 461   | 500   | 3  | 1,00 | 0,00 |
    Quando concilio de 2170-02-02 a 2170-02-02 da fonte "500" da unidade "2"
    Então a linha da conta "460" em 2170-02-02 é "CONCILIADO" com contábil "3.00", banco "3.00" e diferença "0.00"
    E não há linha da conta "461" em 2170-02-02
    Quando concilio de 2170-02-02 a 2170-02-02 da unidade "3"
    Então há 1 linha em 2170-02-02
    E a linha da conta "461" em 2170-02-02 é "CONCILIADO" com contábil "1.00", banco "1.00" e diferença "0.00"

  Cenário: No empate, a conta ativa vence a inativa; o número atual vence o anterior
    Dado a conta cadastrada "960/0001/0777"
    E a conta "960/0001/0777" inativa desde 2100-01-01
    E a conta cadastrada "960/0001/777"
    E o saldo bancário da conta "960/0001/777" de "50.00" no fundo "9601" em 2170-02-03
    E a conta cadastrada "960/0001/470" com número anterior "471"
    E a conta cadastrada "960/0001/471"
    E o saldo bancário da conta "960/0001/471" de "9.00" no fundo "9601" em 2170-02-03
    E a posição contábil de 2170-02-03
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 777   | 500   |    | 50,00 | 0,00 |
      | 960   | 0001    | 471   | 500   |    | 9,00  | 0,00 |
    Quando concilio de 2170-02-03 a 2170-02-03
    Então a linha da conta "777" em 2170-02-03 é "CONCILIADO" com contábil "50.00", banco "50.00" e diferença "0.00"
    E a linha da conta "471" em 2170-02-03 é "CONCILIADO" com contábil "9.00", banco "9.00" e diferença "0.00"
    E a linha da conta "471" em 2170-02-03 tem o aviso de ambiguidade

  Cenário: Posição inativa não entra
    Dado a conta cadastrada "960/0001/480"
    E o saldo bancário da conta "960/0001/480" de "10.00" no fundo "9601" em 2170-02-04
    E a posição contábil de 2170-02-04
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 480   | 500   |    | 10,00 | 0,00 |
      | 960   | 0001    | 480   | 501   |    | 99,00 | 0,00 |
    E a posição contábil de 2170-02-04
      | banco | agencia | conta | fonte | ug | cc    | apl  |
      | 960   | 0001    | 480   | 500   |    | 10,00 | 0,00 |
    Quando concilio de 2170-02-04 a 2170-02-04
    Então a linha da conta "480" em 2170-02-04 é "CONCILIADO" com contábil "10.00", banco "10.00" e diferença "0.00"
    E a linha da conta "480" em 2170-02-04 tem as fontes "500"

  Cenário: Tipo de conta por código, agência e conta normalizadas, situação e ordem
    Dado a conta cadastrada "960/0001/490" do tipo "TIPO_CC27"
    E a conta cadastrada "960/0002/491"
    E a conta cadastrada "960/0001/492" do tipo "TIPO_OUTRO27"
    E o saldo bancário da conta "960/0001/492" de "8.00" no fundo "9601" em 2170-02-05
    E o saldo bancário da conta "960/0001/490" de "1.00" no fundo "9601" em 2170-02-05
    E o saldo bancário da conta "960/0002/491" de "5.00" no fundo "9601" em 2170-02-05
    E a posição contábil de 2170-02-05
      | banco | agencia | conta | fonte | ug | cc   | apl  |
      | 960   | 0001    | 490   | 500   |    | 1,00 | 0,00 |
      | 960   | 0002    | 491   | 500   |    | 2,00 | 0,00 |
      | 960   | 0001    | 492   | 500   |    | 8,00 | 0,00 |
    Quando concilio de 2170-02-05 a 2170-02-05 do tipo de conta "TIPO_CC27"
    Então há 1 linha em 2170-02-05
    E a linha da conta "490" em 2170-02-05 é "CONCILIADO" com contábil "1.00", banco "1.00" e diferença "0.00"
    Quando concilio de 2170-02-05 a 2170-02-05 da agência "2"
    Então há 1 linha em 2170-02-05
    E a linha da conta "491" em 2170-02-05 é "DIVERGENTE" com contábil "2.00", banco "5.00" e diferença "3.00"
    Quando concilio de 2170-02-05 a 2170-02-05 da conta "0490"
    Então há 1 linha em 2170-02-05
    Quando concilio de 2170-02-05 a 2170-02-05 com a situação "conciliados"
    Então as contas das linhas são "490, 492"
    Quando concilio de 2170-02-05 a 2170-02-05
    Então as contas das linhas são "490, 492, 491"

  Cenário: Não casados, só no banco por último e página além da última
    Dado a conta cadastrada "960/0001/495"
    E a conta cadastrada "960/0001/494"
    E o saldo bancário da conta "960/0001/495" de "4.00" no fundo "9601" em 2170-02-06
    E o saldo bancário da conta "960/0001/494" de "1.00" no fundo "9601" em 2170-02-06
    E a posição contábil de 2170-02-06
      | banco | agencia | conta | fonte | ug | cc   | apl  |
      | 960   | 0001    | 494   | 500   |    | 1,00 | 0,00 |
      | 960   | 0001    | 499   | 500   |    | 1,00 | 0,00 |
      | 960   | 0001    | 498   | 500   |    | 1,00 | 0,00 |
    Quando concilio de 2170-02-06 a 2170-02-06 sem somente contas em comum com a situação "nao_casados" na página 9
    Então as contas das linhas são "498, 499, 495"

  Cenário: O modo só banco usa as datas do recorte filtrado
    Dado a conta cadastrada "961/0001/970"
    E a conta cadastrada "960/0001/971"
    E o saldo bancário da conta "961/0001/970" de "2.00" no fundo "9601" em 2170-04-02
    E o saldo bancário da conta "961/0001/970" de "3.00" no fundo "9601" em 2170-04-03
    E o saldo bancário da conta "960/0001/971" de "1.00" no fundo "9601" em 2170-04-02
    E a posição contábil de 2170-04-02
      | banco | agencia | conta | fonte | ug | cc   | apl  |
      | 960   | 0001    | 971   | 500   |    | 1,00 | 0,00 |
    Quando concilio de 2170-04-01 a 2170-04-03 do banco "961" sem somente contas em comum
    Então há 1 linha em 2170-04-03
    E não há linha em 2170-04-02

  Cenário: A página guarda o estado de "somente contas em comum"
    Dado a conta cadastrada "960/0001/996"
    E a conta cadastrada "960/0001/998"
    E o saldo bancário da conta "960/0001/996" de "7.00" no fundo "9601" em 2170-01-26
    E o saldo bancário da conta "960/0001/998" de "2.00" no fundo "9601" em 2170-01-26
    E a posição contábil de 2170-01-26
      | banco | agencia | conta | fonte | ug | cc   | apl  |
      | 960   | 0001    | 998   | 500   |    | 2,00 | 0,00 |
      | 960   | 0001    | 997   | 500   |    | 1,00 | 0,00 |
    Quando abro a conciliação "/relatorios/conciliacao-contas?data_inicio=2170-01-26&data_fim=2170-01-26"
    Então a página não mostra "total-geral"
    Quando abro a conciliação "/relatorios/conciliacao-contas?data_inicio=2170-01-26&data_fim=2170-01-26&filtrado=1"
    Então a página mostra "total-geral"
    E a página mostra a linha "997" de 2170-01-26 e "Só no contábil"
