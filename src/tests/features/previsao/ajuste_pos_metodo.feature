# language: pt
Funcionalidade: Ajuste aplicado depois de qualquer método (previsao R43)
  O ajuste da perna (percentual ou valor, por mês) vale sobre o que o método
  da folha projetou — não só no Manual. Ilhas 2246–2249, ramo 2.976
  (despesa), cenários "Cenário AJ55 …".

  Contexto:
    Dado a folha de despesa "2.976.1" com 1000.00 por mês de 2246 a 2248

  Cenário: Ajuste percentual sobre a média histórica
    Dado um cenário "Cenário AJ55 A" com média histórica na despesa para "2.976.1" e ajuste "P" de 10 em janeiro
    Quando executo o cenário "Cenário AJ55 A"
    Então a folha "2.976.1" é projetada em 1100.00 em janeiro
    E a folha "2.976.1" é projetada em 1000.00 em fevereiro
    E a despesa do cenário soma 12100.00
    E a degradação da despesa diz "Ajustes da despesa aplicados sobre o método MEDIA_HISTORICA."

  Cenário: Ajuste de valor soma ao método
    Dado um cenário "Cenário AJ55 B" com média histórica na despesa para "2.976.1" e ajuste "V" de 50 em março
    Quando executo o cenário "Cenário AJ55 B"
    Então a folha "2.976.1" é projetada em 1050.00 em março

  Cenário: Folha marcada também recebe o ajuste da perna
    Dado um cenário "Cenário AJ55 C" com média histórica na despesa sem rubricas e ajuste "P" de 10 em janeiro para "2.976.1"
    E a folha "2.976.1" marcada com valor fixo anual de 12000
    Quando executo o cenário "Cenário AJ55 C"
    Então a folha "2.976.1" é projetada em 1100.00 em janeiro
    E a despesa do cenário soma 12100.00
    E a degradação da despesa diz "Ajustes da despesa aplicados sobre o método VALOR_FIXO."

  Cenário: Sem projeção declarada não recebe ajuste
    Dado um cenário "Cenário AJ55 D" com média histórica na despesa sem rubricas e ajuste "V" de 300 em janeiro para "2.976.1"
    E a folha "2.976.1" marcada sem projeção
    Quando executo o cenário "Cenário AJ55 D"
    Então a folha "2.976.1" é projetada em 0.00 em janeiro
    E a folha "2.976.1" tem linha declarada sem projeção em janeiro

  Cenário: Quinzenal rateia o ajuste de valor pelos períodos do mês
    Dado um cenário quinzenal "Cenário AJ55 E" com média histórica na despesa para "2.976.1" e ajuste "V" de 100 em janeiro
    Quando executo o cenário "Cenário AJ55 E"
    Então a folha "2.976.1" é projetada em 1100.00 em janeiro, em 2 períodos

  Cenário: O Manual não recebe o ajuste duas vezes
    Dado um cenário "Cenário AJ55 F" manual na despesa com ajuste "V" de 120 em janeiro para "2.976.1"
    Quando executo o cenário "Cenário AJ55 F"
    Então a folha "2.976.1" é projetada em 120.00 em janeiro

  Cenário: Criar grava o ajuste com qualquer método
    Dado um cenário "Cenário AJ55 G" com média histórica na despesa para "2.976.1" e ajuste "V" de 50 em março
    Então o cenário "Cenário AJ55 G" tem 1 ajuste gravado na despesa: "V" de 50.00 em março de 2249

  Cenário: Receita manual e despesa ajustada no mesmo cenário
    Dado a folha de receita "1.976.1" no plano
    E um cenário "Cenário AJ55 H" com receita manual de 100 em janeiro para "1.976.1" e média histórica na despesa para "2.976.1" com ajuste "P" de 10 em janeiro
    Quando executo o cenário "Cenário AJ55 H"
    Então a folha "2.976.1" é projetada em 1100.00 em janeiro
    E o saldo do cenário em janeiro é -1000.00

  Cenário: Folha em lacuna que ganha valor só pelo ajuste passa a projetada
    Dado um cenário "Cenário AJ55 I" com média histórica na despesa sem rubricas e ajuste "V" de 300 em janeiro para "2.976.2"
    E a folha "2.976.2" marcada com percentual de 10 sobre 1 ano
    Quando executo o cenário "Cenário AJ55 I"
    Então a folha "2.976.2" é projetada em 300.00 em janeiro
    E a folha "2.976.2" está projetada com a nota "Valor vem do ajuste da perna."
