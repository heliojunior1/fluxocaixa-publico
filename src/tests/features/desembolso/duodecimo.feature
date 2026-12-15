# language: pt
Funcionalidade: Painel do duodécimo (desembolso R97–R100)
  Como tesouraria
  Quero comparar o repasse com um doze avos da dotação
  Para saber se o acumulado do ano passou do esperado

  Cenário: Acima do esperado
    Dado a referência anual de 1000000.00, o mês 11 e o acumulado de 950000.00
    Quando calculo o duodécimo
    Então um doze avos é 83333.33, o esperado 916666.67, o desvio acumulado 33333.33, o percentual 95.00 e a situação "ACIMA DO ESPERADO"

  Cenário: Em dia no limite
    Dado a referência anual de 1200000.00, o mês 11 e o acumulado de 1100000.00
    Quando calculo o duodécimo
    Então o desvio acumulado é 0.00 e a situação "EM DIA"

  Cenário: Arredondamento meio para cima
    Dado a referência anual de 0.06, o mês 1 e o acumulado de 0
    Quando calculo o duodécimo
    Então um doze avos é 0.01
