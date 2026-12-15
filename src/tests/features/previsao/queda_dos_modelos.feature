# language: pt
Funcionalidade: Queda dos modelos até a média de 12 meses (previsao R42)
  Modelo que falha recua pela cadeia da referência e declara o recuo: aviso
  com o código da rubrica, folha marcada como projetada por recuo na
  cobertura e, na perna, a degradação. Ilhas 2236–2239, ramo 1.978,
  cenários "Cenário QM55 …".

  Contexto:
    Dado a folha "1.978.1" com 100.00 por mês de 2236 a 2237
    E a folha "1.978.1" com 200.00 por mês de 2238 a 2238

  Cenário: Marcação por modelo que recua aparece na cobertura
    Dado o ajuste do Holt-Winters falha
    E um cenário "Cenário QM55 A" com a folha "1.978.1" marcada com o modelo "HOLT_WINTERS"
    Quando executo o cenário "Cenário QM55 A"
    # média dos ÚLTIMOS 12 meses (200), não a da janela (133,33)
    Então a folha "1.978.1" é projetada em 200.00 em março
    E a cobertura da folha "1.978.1" diz "Projetada por um método mais simples que o pedido, por recuo do modelo (MEDIA_HISTORICA)."
    E a tela de métodos mostra o recuo de "1.978.1"
    E a versão salva guarda a folha "1.978.1" projetada por recuo
    E a execução avisa "1.978.1: Holt-Winters não convergiu (o Holt-Winters não encontrou parâmetros válidos); usada a média dos últimos 12 meses."

  Cenário: Perna por ARIMA que falha usa a média e declara
    Dado o ajuste do ARIMA falha
    E um cenário "Cenário QM55 B" com ARIMA na receita para "1.978.1"
    Quando executo o cenário "Cenário QM55 B"
    Então a receita é projetada em 200.00 em cada mês
    E a degradação da receita diz "ARIMA(1,1,1) não convergiu (o otimizador não encontrou parâmetros válidos); ARIMA(1,1,1) também não (o otimizador não encontrou parâmetros válidos); usada a média dos últimos 12 meses."
    E a tela do cenário mostra o aviso "Receita: ARIMA(1,1,1) não convergiu (o otimizador não encontrou parâmetros válidos); ARIMA(1,1,1) também não (o otimizador não encontrou parâmetros válidos); usada a média dos últimos 12 meses."
    E a versão salva guarda a degradação da receita
