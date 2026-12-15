# language: pt
Funcionalidade: Backtest agendado, por execução, com todos os candidatos (previsao R44)
  O pedido agenda a execução (nos testes, o executor roda na hora); a
  execução guarda todos os candidatos com o motivo de quem não foi
  escolhido. Ilhas 2216–2218, ramo 1.975, relógio em fevereiro de 2218.

  Contexto:
    Dado a folha "1.975.1" com 100.00 por mês em 2216 e 150.00 por mês em 2217
    E o relógio em fevereiro de 2218

  Cenário: Pedido agenda e a execução conclui com todos os candidatos
    Quando peço o backtest da receita da folha "1.975.1" testando 2217 com média histórica e XGBoost
    Então a execução fica concluída com o resumo "Backtest concluído: 1 folha(s)"
    E o candidato "MEDIA_HISTORICA" da folha "1.975.1" é o recomendado
    E o candidato "XGBOOST" da folha "1.975.1" traz o motivo "sem medida nos anos de teste"
    E a última execução recomenda "MEDIA_HISTORICA" para a folha "1.975.1"
    E o nó "1.975" também tem o candidato "MEDIA_HISTORICA"
    E a recomendação da última execução não inclui o nó "1.975"

  Cenário: Ano de teste sem mês encerrado é recusado
    Quando peço o backtest da receita da folha "1.975.1" testando 2219 com média histórica e XGBoost
    Então o pedido é recusado com "O ano de teste 2219 ainda não tem mês encerrado (último mês encerrado: 01/2218)."

  Cenário: Fila cheia recusa o pedido
    Dado 20 execuções de backtest pendentes
    Quando peço o backtest da receita da folha "1.975.1" testando 2217 com média histórica e XGBoost
    Então o pedido é recusado com "Há backtests demais na fila; tente de novo quando algum terminar."

  Cenário: Execução interrompida pelo reinício vira erro
    Dado 1 execução de backtest em execução
    E 1 execução de backtest pendente
    Quando o servidor sobe
    Então as execuções da ilha ficam em erro com "Execução interrompida pelo reinício do servidor: peça o backtest de novo."

  Cenário: Pedido da despesa não avalia folha de receita
    Quando peço o backtest da despesa da folha "1.975.1" testando 2217 só com média histórica
    Então a execução fica concluída com o resumo "Backtest concluído sem rubrica medida: nenhuma folha da perna tem série e realizado para os anos de teste."

  Cenário: Modelo de receita no pedido da despesa é recusado
    Quando peço o backtest da despesa da folha "1.975.1" testando 2217 com média histórica e XGBoost
    Então o pedido é recusado com "O modelo de previsão XGBOOST não se aplica à perna de despesa."

  Cenário: A data de corte é a do pedido, não a da execução
    Dado o relógio em julho de 2217 só no pedido
    Quando peço o backtest da receita da folha "1.975.1" testando 2217 e a fila o executa depois
    Então a execução mede só os meses 1 a 6 de 2217
