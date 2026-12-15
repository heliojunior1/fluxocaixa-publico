# language: pt
Funcionalidade: Catálogo de métodos com situação e planilha de previsão estrita (previsao R45)
  Método inativo no catálogo é recusado ao gravar e some das opções; a
  planilha de previsão recusa valor ambíguo, inválido, com mais de duas casas
  e rubrica sem natureza. Ilha: plano de 2240, ramos 1.973/2.973 e 9.973,
  cenários "Cenário CM38 …". O catálogo volta ao estado original no fim.

  Contexto:
    Dado as folhas "1.973.1" e "9.973.1" no plano de 2240
    E um cenário "Cenário CM38 A" de 2240

  Cenário: Método inativo é recusado na marcação e some das opções
    Dado o método "VALOR_FIXO" inativo no catálogo
    Quando marco a folha "1.973.1" com valor fixo anual de 1200
    Então a gravação é recusada com "O método de previsão VALOR_FIXO está inativo e não pode ser usado no cenário."
    E o formulário rápido da receita não oferece "VALOR_FIXO"

  Cenário: Modelo inativo é recusado na marcação por modelo e no padrão da perna
    Dado o método "ARIMA" inativo no catálogo
    Quando marco a folha "1.973.1" com o modelo "ARIMA"
    Então a gravação é recusada com "O método de previsão ARIMA está inativo e não pode ser usado no cenário."
    Quando crio o cenário "Cenário CM38 B" com ARIMA na receita
    Então a gravação é recusada com "O método de previsão ARIMA está inativo e não pode ser usado no cenário."
    E o formulário rápido da receita não oferece "MODELO:ARIMA"

  Cenário: Planilha de previsão recusa valores e rubrica sem natureza
    Quando importo a planilha de previsão com as linhas
      | codigo  | mes | valor     |
      | 1.973.1 | 1   | 1.000     |
      | 1.973.1 | 2   | 10,005    |
      | 1.973.1 | 3   | 1E3       |
      | 1.973.1 | 4   | 1.000,50  |
      | 1.973.1 | 5   | 250       |
      | 9.973.1 | 1   | 10,00     |
    Então a linha 1 é recusada com "Valor ambíguo '1.000': use 1000 ou 1.000,00."
    E a linha 2 é recusada com "Valor com mais de duas casas decimais '10,005'."
    E a linha 3 é recusada com "Valor inválido '1E3'."
    E a linha 4 é aceita com o valor 1000.50
    E a linha 5 é aceita com o valor 250
    E a linha 6 é recusada com "9.973.1 não é rubrica de receita nem de despesa."

  Cenário: Marcação já gravada com método que fica inativo continua calculando e não some ao editar
    Dado a folha "1.973.1" com 100.00 de realizado em janeiro de 2239
    E a folha "1.973.1" marcada com valor fixo anual de 1200
    E o método "VALOR_FIXO" inativo no catálogo
    Quando executo o cenário
    Então a folha "1.973.1" é projetada em 1200.00 no ano
    E o formulário por qualificador mantém a marcação de "1.973.1" como "Valor fixo · 1.200,00/ano (inativo)"
    Quando salvo o formulário por qualificador sem mudar nada
    Então a folha "1.973.1" continua marcada com "VALOR_FIXO"

  Cenário: Ordem das recusas: perna, situação e só depois a configuração
    Dado o método "VALOR_FIXO" inativo no catálogo
    Quando marco a folha "1.973.1" com valor fixo sem valor
    Então a gravação é recusada com "O método de previsão VALOR_FIXO está inativo e não pode ser usado no cenário."
    Quando marco a folha "1.973.1" com o método "LOA"
    Então a gravação é recusada com "LOA não se aplica a receita"

  Cenário: Recomendação de modelo inativo não é oferecida e aplicar é tudo ou nada
    Dado recomendações de backtest de "ARIMA" para "1.973.1" e "LIGHTGBM" para "1.973.2"
    E o método "LIGHTGBM" inativo no catálogo
    Então a tela de métodos oferece "ARIMA" para "1.973.1" e não oferece "LIGHTGBM"

  Cenário: Planilha de previsão com valor fixo inativo é recusada na prévia
    Dado o método "VALOR_FIXO" inativo no catálogo
    Quando importo a planilha de previsão com as linhas
      | codigo  | mes | valor |
      | 1.973.1 | 1   | 10,00 |
    Então a linha 1 é recusada com "O método de previsão VALOR_FIXO está inativo e não pode ser usado no cenário."

  Cenário: Duplicar copia o cenário como está, inclusive método inativo
    Dado a folha "1.973.1" marcada com valor fixo anual de 1200
    E o método "VALOR_FIXO" inativo no catálogo
    Quando duplico o cenário como "Cenário CM38 Cópia"
    Então a cópia tem a folha "1.973.1" marcada com "VALOR_FIXO"
