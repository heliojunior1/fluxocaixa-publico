# language: pt
Funcionalidade: Painel da programação financeira (desembolso R78–R82)
  Como tesouraria
  Quero ver caixa, fila, liberado e projeção do mês num painel
  Para decidir quanto liberar

  Cenário: Previsto maior que o pago
    Dado caixa de 1000.00, previsto de 800.00, pago de 300.00 e atrasadas de 100.00
    Quando calculo a projeção do mês
    Então o a pagar do previsto é 500.00 e a projeção é 400.00

  Cenário: Pago maior que o previsto
    Dado caixa de 1000.00, previsto de 300.00, pago de 800.00 e atrasadas de 100.00
    Quando calculo a projeção do mês
    Então o a pagar do previsto é 0.00 e a projeção é 900.00

  Cenário: Cobertura e restos a pagar no painel
    Dado hoje é 20/03/2110 com caixa de 500.00 e a fila com "NE1" obrigatório de 1500.00 e "NE2" discricionário de restos a pagar de 500.00
    Quando abro o painel de 2110-03
    Então a cobertura é 25,0%
    E o grupo "Restos a pagar" tem 500.00

  Cenário: Sem posição da fila
    Dado hoje é 20/03/2110 com caixa de 500.00 e a fila com "NE1" obrigatório de 1500.00 e "NE2" discricionário de restos a pagar de 500.00
    Quando abro o painel de 2110-01
    Então o total programado é "—"

  Cenário: Dia 30 em fevereiro
    Dado o dia de pagamento 30 e um documento programado para 28/02/2109 na posição de 20/02/2109
    Quando consulto o painel de fevereiro de 2109
    Então o documento cai na faixa "Dia 30"

  Cenário: Restos a pagar processados na dívida
    Dado uma liquidação de 100.00 do exercício anterior com 30.00 pagos e uma de 50.00 do exercício sem pagamento
    Quando consulto a dívida de 2110 com corte em 19/03/2110
    Então o liquidado a pagar é 50.00, os restos a pagar processados 70.00 e a dívida total 120.00

  Cenário: Onze credores
    Dado hoje é 20/03/2110 com onze credores na fila
    Quando abro o painel de 2110-03
    Então vejo os dez credores de maior valor

  Cenário: Liberar da linha
    Dado hoje é 20/03/2110 com caixa de 500.00 e a fila com "NE1" obrigatório de 1500.00 e "NE2" discricionário de restos a pagar de 500.00
    Quando abro o painel de 2110-03
    Então vejo "Liberar (2)" com o link da fila filtrada pelo órgão e pela fonte "500"

  Cenário: Conciliação com linha em erro
    Dado hoje é 20/03/2110 com caixa de 500.00 e a fila com "NE1" obrigatório de 1500.00 e "NE2" discricionário de restos a pagar de 500.00
    E a posição registrou 3 itens importados e 2 gravados
    Quando abro o painel de 2110-03
    Então o cartão da conciliação mostra "fila divergente"

  Cenário: Diferença dentro da tolerância
    Dado hoje é 20/03/2110 com caixa de 500.00 e a fila com "NE1" obrigatório de 1500.00 e "NE2" discricionário de restos a pagar de 500.00
    E a tolerância de 1,00 e a diferença de 0.50 na posição
    Quando abro o painel de 2110-03
    Então o cartão da conciliação não mostra "fila divergente"
