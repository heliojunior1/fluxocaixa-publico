# language: pt
Funcionalidade: Saúde das cargas pela data do dado (extracao R38–R39, alertas R27)
  Como responsável pelas cargas
  Quero saber se chegou o dado esperado, respeitando dia útil
  Para não confundir "rodou" com "trouxe o D-1"

  Cenário: Execução diária que não traz o D-1
    Dado hoje é 16/12/2026 para a saúde das cargas
    E a fonte de saldo "S43B saldo" executou hoje e o último saldo gravado é de 14/12/2026
    Quando consulto a saúde das cargas
    Então a fonte "S43B saldo" espera 15/12/2026, tem 1 dia útil de atraso e está "AMARELO"

  Cenário: Fim de semana não é atraso
    Dado hoje é 14/12/2026 para a saúde das cargas
    E a fonte de saldo "S43B saldo" executou hoje e o último saldo gravado é de 11/12/2026
    Quando consulto a saúde das cargas
    Então a fonte "S43B saldo" espera 11/12/2026, tem 0 dia útil de atraso e está "OK"

  Cenário: Regra padrão criada uma vez
    Dado hoje é 16/12/2026 para a saúde das cargas
    E a fonte de saldo "S43B saldo" executou hoje e o último saldo gravado é de 14/12/2026
    Quando o seed de domínio roda duas vezes
    Então existe 1 regra "Dias desde a última carga — S43B saldo" sobre a fonte
