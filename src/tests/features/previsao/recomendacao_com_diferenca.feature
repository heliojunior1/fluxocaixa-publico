# language: pt
Funcionalidade: Aplicar recomendações do backtest mostrando a diferença (R46)
  Como analista do Tesouro
  Quero ver o método atual da rubrica ao lado da sugestão do backtest
  Para aplicar só o que muda, sabendo de onde vem o método de hoje

  Contexto:
    Dado as folhas "1.972.1", "1.972.2" e "1.972.3" no plano de 2244
    E um cenário "Cenário RD37 base" de 2244 com padrão "ARIMA" na receita

  Cenário: Recomendação mostra o método atual herdado e marca a mudança
    Dado o bloco "1.972" marcado com valor fixo anual de 1200
    E uma execução concluída que recomenda "MEDIA_HISTORICA" para "1.972.1"
    Quando a tela de métodos lista as recomendações
    Então "1.972.1" aparece com método atual "VALOR_FIXO", origem "HERDADA" e muda o método

  Cenário: Mesmo método herdado vira próprio, sem mudança
    Dado o bloco "1.972" marcado com o modelo "MEDIA_HISTORICA"
    E uma execução concluída que recomenda "MEDIA_HISTORICA" para "1.972.1"
    Quando a tela de métodos lista as recomendações
    Então "1.972.1" aparece com método atual "MEDIA_HISTORICA", origem "HERDADA" e não muda o método

  Cenário: Sem marcação vale o padrão da perna
    Dado uma execução concluída que recomenda "ARIMA" para "1.972.2" e "HOLT_WINTERS" para "1.972.3"
    Quando a tela de métodos lista as recomendações
    Então "1.972.2" aparece com método atual "ARIMA", origem "PADRAO" e não muda o método
    E "1.972.3" aparece com método atual "ARIMA", origem "PADRAO" e muda o método

  Cenário: Marcação própria aparece como própria
    Dado a folha "1.972.1" marcada com o modelo "SARIMA"
    E uma execução concluída que recomenda "ARIMA" para "1.972.1"
    Quando a tela de métodos lista as recomendações
    Então "1.972.1" aparece com método atual "SARIMA", origem "PROPRIA" e muda o método

  Cenário: A execução escolhida é a única fonte
    Dado uma execução concluída que recomenda "SARIMA" para "1.972.1"
    E uma execução concluída que recomenda "HOLT_WINTERS" para "1.972.2"
    Quando a tela de métodos lista as recomendações da primeira execução
    Então a lista tem só "1.972.1" com "SARIMA"

  Cenário: Execução não concluída é recusada como fonte
    Dado uma execução em erro
    Quando a tela de métodos lista as recomendações dessa execução
    Então a recusa diz "A execução de backtest {n} não está concluída (Erro)."

  Cenário: Execução inexistente é recusada como fonte
    Quando a tela de métodos lista as recomendações da execução 999999
    Então a recusa diz "Execução de backtest não encontrada."

  Cenário: Aplicar sem marcar nada é recusado
    Dado uma execução concluída que recomenda "SARIMA" para "1.972.1"
    Quando aplico as recomendações sem marcar nenhuma
    Então a recusa diz "Informe ao menos uma recomendação aceita."
    E nenhuma marcação é gravada no cenário

  Cenário: Aplicar grava como próprias e informa quantas
    Dado o bloco "1.972" marcado com o modelo "MEDIA_HISTORICA"
    E uma execução concluída que recomenda "MEDIA_HISTORICA" para "1.972.1" e "SARIMA" para "1.972.2"
    Quando aplico pela tela as recomendações de "1.972.1" e "1.972.2"
    Então a tela informa "2 recomendação(ões) aplicada(s) ao cenário."
    E a folha "1.972.1" fica com marcação própria do modelo "MEDIA_HISTORICA"
    E a folha "1.972.2" fica com marcação própria do modelo "SARIMA"
