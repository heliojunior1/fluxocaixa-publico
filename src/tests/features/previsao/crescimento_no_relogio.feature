# language: pt
Funcionalidade: Crescimento ancorado no relógio e configuração validada (previsao R41)
  O mês de referência do crescimento é limitado aos meses encerrados do ano
  projetado; sem mês informado vale o último encerrado; ano sem mês encerrado
  é lacuna. Ilhas 2233–2235, ramo 1.984 (receita), cenários "Cenário CR55 …".

  Cenário: Mês de referência ainda não encerrado é limitado com aviso
    Dado a folha "1.984.1" com 100.00 por mês de janeiro a dezembro de 2234
    E a folha "1.984.1" com 100.00 por mês de janeiro a março de 2235
    E o último mês encerrado é março de 2235
    E um cenário "Cenário CR55 A" com a folha "1.984.1" marcada com o crescimento do ano no mês 6
    Quando executo o cenário "Cenário CR55 A"
    Então a folha "1.984.1" é projetada em 100.00 em abril
    E a execução avisa "Crescimento do ano: o mês de referência 6 ainda não está encerrado em 2235; usado o mês 3."

  Cenário: Sem mês informado vale o último mês encerrado
    Dado a folha "1.984.1" com 100.00 por mês de janeiro a dezembro de 2234
    E a folha "1.984.1" com 200.00 por mês de janeiro a abril de 2235
    E o último mês encerrado é abril de 2235
    E um cenário "Cenário CR55 B" com a folha "1.984.1" marcada com o crescimento do ano sem mês
    Quando executo o cenário "Cenário CR55 B"
    Então a folha "1.984.1" é projetada em 200.00 em janeiro
    E a folha "1.984.1" é projetada em 200.00 em abril
    E a folha "1.984.1" é projetada em 200.00 em maio
    E a folha "1.984.1" é projetada em 200.00 em dezembro

  Cenário: Ano projetado sem mês encerrado é lacuna
    Dado a folha "1.984.1" com 100.00 por mês de janeiro a dezembro de 2234
    E o último mês encerrado é maio de 2234
    E um cenário "Cenário CR55 C" com a folha "1.984.1" marcada com o crescimento do ano sem mês
    Quando executo o cenário "Cenário CR55 C"
    Então a folha "1.984.1" fica em lacuna "Crescimento do ano: o ano projetado 2235 ainda não tem mês encerrado com realizado (último mês encerrado: 2234-05)."

  Cenário: Na perna, ano sem mês encerrado vira aviso e projeção vazia
    Dado a folha "1.984.1" com 100.00 por mês de janeiro a dezembro de 2234
    E o último mês encerrado é maio de 2234
    E um cenário "Cenário CR55 D" com crescimento do ano na receita para "1.984.1"
    Quando executo o cenário "Cenário CR55 D"
    Então a receita não é projetada e a degradação diz "Crescimento do ano: o ano projetado 2235 ainda não tem mês encerrado com realizado (último mês encerrado: 2234-05)."

  Cenário: Média de crescimento sem anos é recusada
    Dado a folha "1.984.1" com 100.00 por mês de janeiro a dezembro de 2234
    E um cenário "Cenário CR55 E" sem marcação
    Quando marco a folha "1.984.1" com a média de crescimento sem anos
    Então a marcação é recusada com "Escolha pelo menos um ano de referência para a média de crescimento."

  Cenário: Anos de referência fora da janela são recusados
    Dado a folha "1.984.1" com 100.00 por mês de janeiro a dezembro de 2234
    E um cenário "Cenário CR55 F" sem marcação
    Quando marco a folha "1.984.1" com a média de crescimento dos anos 2220 e 2234
    Então a marcação é recusada com "Os anos de referência do crescimento devem estar entre 2225 e 2234."

  Cenário: Ordem ARIMA fora da faixa é recusada
    Quando crio o cenário "Cenário CR55 G" com ARIMA na receita e p 5
    Então a criação é recusada com "O campo p (ordem autorregressiva) deve estar entre 0 e 3."
