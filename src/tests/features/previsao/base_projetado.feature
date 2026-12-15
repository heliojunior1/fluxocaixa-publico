# language: pt
Funcionalidade: Base × projetado na tela do cenário (R49)
  Como analista do Tesouro
  Quero ver, por rubrica e período, se o projetado ficou acima ou abaixo da base do cenário
  Para enxergar o efeito no caixa antes de publicar

  Contexto:
    Dado o plano de 2261 com as receitas "1.961.1" e "1.961.2" e as despesas "2.961.1" e "2.961.2"
    E realizado de 100.00 em janeiro de 2260 em "1.961.1", "1.961.2" e "2.961.1"
    E realizado de 30.00 em janeiro de 2259 em "2.961.2", fora dos anos da base
    E um cenário "Cenário BP40 base" de 2261 com a base nos anos 2260

  Cenário: Cor pelo efeito no caixa
    Dado o projetado de janeiro de "1.961.1" em 120.00, de "1.961.2" em 100.00, de "2.961.1" em 120.00 e de "2.961.2" em 50.00
    Quando abro a tela do cenário
    Então janeiro de "1.961.1" é "FAVORAVEL"
    E janeiro de "1.961.2" é "IGUAL"
    E janeiro de "2.961.1" é "DESFAVORAVEL"
    E janeiro de "2.961.2" fica sem cor

  Cenário: Despesa abaixo da base é favorável
    Dado o projetado de janeiro de "1.961.1" em 120.00, de "1.961.2" em 100.00, de "2.961.1" em 80.00 e de "2.961.2" em 50.00
    Quando abro a tela do cenário
    Então janeiro de "2.961.1" é "FAVORAVEL"

  Cenário: O gráfico soma só as rubricas com base
    Dado o projetado de janeiro de "1.961.1" em 120.00, de "1.961.2" em 100.00, de "2.961.1" em 120.00 e de "2.961.2" em 50.00
    Quando abro a tela do cenário
    Então o gráfico da despesa tem base 100.00 e projetado 120.00 em janeiro
    E o gráfico da receita se chama "Base × Projetado de Receita por período"

  Cenário: Cenário anual não mostra o gráfico
    Dado o cenário é anual
    E o projetado de janeiro de "1.961.1" em 120.00, de "1.961.2" em 100.00, de "2.961.1" em 120.00 e de "2.961.2" em 50.00
    Quando abro a tela do cenário
    Então não há gráfico base × projetado
    E a grade da receita tem a coluna "2261"
