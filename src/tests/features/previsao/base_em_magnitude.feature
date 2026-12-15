# language: pt
Funcionalidade: A base da fórmula entra em magnitude (previsao R36)
  A fórmula não tem sinal; o sinal é da perna (regra da implementação de
  referência). Ilhas 2179/2180, ramo 2.979, despesa.

  Cenário: Fórmula com soma projeta a despesa pela magnitude da base
    Dado a folha de despesa "2.979.1" de 2180 com 1000.00 de despesa em janeiro de 2179
    E a fórmula de biblioteca "base + 100" na folha "2.979.1"
    E um cenário "Cenário BDD79" com a folha "2.979.1" marcada com fórmula e base de 2179
    Quando executo o cenário "Cenário BDD79"
    Então a folha "2.979.1" é projetada em 1100.00 em janeiro
