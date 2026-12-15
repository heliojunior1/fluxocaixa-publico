# language: pt
Funcionalidade: Quem executa o backtest e com que limites (previsao R52, controle-acesso R28)
  Change exigir-permissao-para-executar-backtest (CH-58). Executar grava a
  recomendação e ocupa o trabalhador único da fila: exige a permissão de
  execução, com cota por pessoa. Consultar segue com a permissão de relatório.
  Nos cenários a fila não roda o cálculo (executor parado).

  Contexto:
    Dado a fila do backtest parada

  Cenário: Perfil de consulta vê a tela e as execuções mas não executa
    Dado que estou autenticado no backtest com o perfil "CONSULTA"
    Quando peço um backtest pela rota
    Então a resposta do pedido é 403
    E a tela do backtest abre sem o botão de executar
    E a lista de execuções do backtest responde 200

  Cenário: Operador não executa
    Dado que estou autenticado no backtest com o perfil "OPERADOR"
    Quando peço um backtest pela rota
    Então a resposta do pedido é 403

  Cenário: Gestor executa
    Dado que estou autenticado no backtest com o perfil "GESTOR_FINANCEIRO"
    Quando peço um backtest pela rota
    Então a resposta do pedido é 202
    E a tela do backtest abre com o botão de executar

  Cenário: Terceiro pedido da mesma pessoa é recusado e outra pessoa ainda pede
    Dado a pessoa 9581 com 2 backtests pendentes
    Quando a pessoa 9581 pede outro backtest
    Então o pedido do backtest é recusado com "Você já tem 2 backtests na fila; aguarde um terminar."
    E a pessoa 9582 consegue pedir um backtest

  Cenário: A cota chega ao usuário pela rota
    Dado que estou autenticado no backtest com o perfil "GESTOR_FINANCEIRO"
    E esse usuário com 2 backtests pendentes
    Quando peço um backtest pela rota
    Então a resposta do pedido é 400 com "Você já tem 2 backtests na fila; aguarde um terminar."

  Cenário: Treino antigo demais é recusado
    Dado que estou autenticado no backtest com o perfil "GESTOR_FINANCEIRO"
    Quando peço pela rota um backtest testando 2025 com treino desde 2004
    Então a resposta do pedido é 400 com "O histórico de treino deve começar entre 2005 e 2024."
