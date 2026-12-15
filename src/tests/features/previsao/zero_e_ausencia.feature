# language: pt
Funcionalidade: Zero × ausência na série de previsão (previsao R40)
  Dentro do período carregado da perna, mês sem lançamento vale zero; fora
  dele, é ausência e não entra em média, perfil nem treino. Ilhas 2225–2228,
  ramos 1.985 (receita) e 2.985 (despesa), cenários "Cenário ZA55 …".

  Contexto:
    Dado as duas pernas têm carga desde janeiro de 2224

  Cenário: Mês zerado dentro do período entra na média da base
    Dado a folha de despesa "2.985.1" com 1000.00 em fevereiro de 2227
    E um cenário "Cenário ZA55 A" com base 2226 e 2227 e a folha "2.985.1" marcada com a fórmula "base"
    Quando executo o cenário "Cenário ZA55 A"
    Então a folha "2.985.1" é projetada em 500.00 em fevereiro

  Cenário: Ano sem série carregada fica fora da média, com aviso
    Dado a folha de despesa "2.985.1" com 300.00 em janeiro de 2226
    E o último mês encerrado é novembro de 2226
    E um cenário "Cenário ZA55 B" com base 2226 e 2227 e a folha "2.985.1" marcada com a fórmula "base"
    Quando executo o cenário "Cenário ZA55 B"
    Então a folha "2.985.1" é projetada em 300.00 em janeiro
    E a folha "2.985.1" não tem projeção em dezembro
    E a execução avisa "Base do cenário na despesa: o ano 2227 não tem série carregada e ficou fora da média (anos usados: 2226)."

  Cenário: Rubrica sem realizado na base é lacuna, não base zero
    Dado a folha de despesa "2.985.1" com 0.00 em janeiro de 2226
    E a folha de despesa "2.985.2" com 700.00 em janeiro de 2226
    E um cenário "Cenário ZA55 C" com base 2226 e 2227 e o bloco "2.985" marcado com a fórmula "base * 1.05 + 100" nas folhas "2.985.1" e "2.985.2"
    Quando executo o cenário "Cenário ZA55 C"
    Então a folha "2.985.1" fica em lacuna "Fórmula não pôde ser avaliada: sem série nos anos da base para a variável base."
    E a folha "2.985.2" é projetada em 835.00 em janeiro

  Cenário: Percentual divide pelos anos presentes no mês
    Dado a folha de despesa "2.985.1" com 600.00 em junho de 2225
    E a folha de despesa "2.985.1" com 90.00 em janeiro de 2227
    E o último mês encerrado é fevereiro de 2227
    E um cenário "Cenário ZA55 D" com a folha "2.985.1" marcada com percentual de 10 sobre 3 anos
    Quando executo o cenário "Cenário ZA55 D"
    Então a folha "2.985.1" é projetada em 330.00 em junho
    E a folha "2.985.1" é projetada em 33.00 em janeiro

  Cenário: Percentual sem anos próprios usa a base do cenário
    Dado a folha de despesa "2.985.1" com 100.00 em janeiro de 2226
    E a folha de despesa "2.985.1" com 300.00 em janeiro de 2227
    E um cenário "Cenário ZA55 E" com base 2226 e 2227 e a folha "2.985.1" marcada com percentual de 10 sobre a base do cenário
    Quando executo o cenário "Cenário ZA55 E"
    Então a folha "2.985.1" é projetada em 220.00 em janeiro

  Cenário: Valor fixo anual usa o perfil do último ano completo
    Dado a folha de despesa "2.985.1" com 50.00 em março de 2226
    E a folha de despesa "2.985.1" com 80.00 em janeiro de 2227
    E o último mês encerrado é setembro de 2227
    E um cenário "Cenário ZA55 F" com a folha "2.985.1" marcada com valor fixo anual de 1200
    Quando executo o cenário "Cenário ZA55 F"
    Então a folha "2.985.1" é projetada em 1200.00 em março
    E a folha "2.985.1" é projetada em 0.00 em janeiro

  Cenário: Rubrica nova mantém os zeros quando cortar deixaria abaixo do mínimo
    Dado a folha de receita "1.985.1" com 100.00 por mês de maio a dezembro de 2227
    E um cenário "Cenário ZA55 G" com a folha "1.985.1" marcada com o modelo "HOLT_WINTERS"
    Quando executo o cenário "Cenário ZA55 G"
    Então a folha "1.985.1" não fica em lacuna

  Cenário: LOA distribuída pelo perfil do último ano completo
    Dado a folha de despesa "2.985.1" com 50.00 em março de 2226
    E a folha de despesa "2.985.1" com 80.00 em janeiro de 2227
    E a LOA de 2228 de 1200.00 para "2.985.1"
    E o último mês encerrado é setembro de 2227
    E um cenário "Cenário ZA55 H" com a folha "2.985.1" marcada com LOA
    Quando executo o cenário "Cenário ZA55 H"
    Então a folha "2.985.1" é projetada em 1200.00 em março
    E a folha "2.985.1" é projetada em 0.00 em janeiro

  Cenário: Nenhum ano da base carregado na perna é lacuna da fórmula
    Dado a folha de despesa "2.985.1" com 100.00 em janeiro de 2226
    E a despesa só tem carga a partir de janeiro de 2227
    E um cenário "Cenário ZA55 I" com base 2225 e 2226 e a folha "2.985.1" marcada com a fórmula "base * 1.05 + 100"
    Quando executo o cenário "Cenário ZA55 I"
    Então a folha "2.985.1" fica em lacuna "Fórmula não pôde ser avaliada: Nenhum ano da base (2225, 2226) tem série carregada de despesa: sem base para projetar."

  Cenário: A base do percentual usa o período da própria perna
    Dado a folha de despesa "2.985.1" com 100.00 em janeiro de 2226
    E a folha de despesa "2.985.1" com 300.00 em janeiro de 2227
    E a despesa só tem carga a partir de janeiro de 2227
    E um cenário "Cenário ZA55 J" com base 2226 e 2227 e a folha "2.985.1" marcada com percentual de 10 sobre a base do cenário
    Quando executo o cenário "Cenário ZA55 J"
    Então a folha "2.985.1" é projetada em 330.00 em janeiro
    E a execução avisa "Base do cenário na despesa: o ano 2226 não tem série carregada e ficou fora da média (anos usados: 2227)."

  Cenário: Fórmula sem a variável base projeta mesmo sem base configurada
    Dado a folha de despesa "2.985.1" com 100.00 em janeiro de 2226
    E um cenário "Cenário ZA55 K" sem base e a folha "2.985.1" marcada com a fórmula "100"
    Quando executo o cenário "Cenário ZA55 K"
    Então a folha "2.985.1" é projetada em 100.00 em janeiro

  Cenário: Fórmula anual soma as bases mensais presentes
    Dado a folha de despesa "2.985.1" com 100.00 em janeiro de 2226
    E a folha de despesa "2.985.1" com 300.00 em janeiro de 2227
    E a folha de despesa "2.985.1" com 60.00 em março de 2227
    E um cenário ANUAL "Cenário ZA55 L" com base 2226 e 2227 e a folha "2.985.1" marcada com a fórmula "base"
    Quando executo o cenário "Cenário ZA55 L"
    Então a folha "2.985.1" é projetada em 230.00 no ano
