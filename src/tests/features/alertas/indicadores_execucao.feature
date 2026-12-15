# language: pt
Funcionalidade: Indicadores de execução orçamentária (alertas R10)
  Como analista do Tesouro
  Quero regras sobre o realizado e o previsto de uma rubrica
  Para ser avisado quando a arrecadação ou a despesa fugir do previsto

  Contexto:
    Dado o plano de 2214 com a receita "1.947" de folhas "1.947.1" e "1.947.2" e a despesa "2.947" com a folha "2.947.1"

  Cenário: Realizado ÷ previsto só com meses encerrados
    Dado o cenário "AL41E2 cenário" com versão publicada prevendo 100,00 por mês na "1.947.1"
    E lançamentos de 80,00 na "1.947.1" em janeiro e fevereiro de 2214 e de 999,00 em março de 2214
    Quando apuro o indicador "REC_PREV_REAL" da rubrica "1.947" em 15/03/2214
    Então o resultado é 80,00 com referência em 28/02/2214

  Cenário: Cenário sem versão publicada
    Dado o cenário "AL41E2 cenário" sem versão publicada
    Quando apuro o indicador "REC_PREV_REAL" da rubrica "1.947" em 15/03/2214
    Então o resultado é "sem dado" com "o cenário não tem versão publicada"

  Cenário: Estimativa de fechamento soma o previsto dos meses que faltam
    Dado o cenário "AL41E2 cenário" com versão publicada prevendo 100,00 por mês na "1.947.1"
    E lançamentos de 80,00 na "1.947.1" em janeiro e fevereiro de 2214 e de 999,00 em março de 2214
    Quando apuro o indicador "EST_REC_ANO" da rubrica "1.947" em 15/03/2214
    Então o resultado é 1.160,00 com referência em 28/02/2214

  Cenário: Variação sobre o mesmo período do ano anterior
    Dado lançamentos de 50,00 na "1.947.2" em janeiro e fevereiro de 2213 e de 999,00 em março de 2213
    E lançamentos de 40,00 na "1.947.1" em janeiro e fevereiro de 2214 e de 999,00 em março de 2214
    Quando apuro o indicador "REC_VAR_ANO" da rubrica "1.947" em 15/03/2214
    Então o resultado é -20,00 com referência em 28/02/2214

  Cenário: Variação sem valor no período de comparação
    Dado lançamentos de 40,00 na "1.947.1" em janeiro e fevereiro de 2214 e de 999,00 em março de 2214
    Quando apuro o indicador "REC_VAR_ANO" da rubrica "1.947" em 15/03/2214
    Então o resultado é "sem dado" com "sem valor no período de comparação"

  Cenário: Desvio da despesa do mês sobre a média histórica
    Dado pagamentos de 100,00, 200,00 e 300,00 na "2.947.1" em fevereiro de 2211, 2212 e 2213
    E pagamentos de 300,00 na "2.947.1" em fevereiro de 2214
    Quando apuro o indicador "DESP_MEDIA" da rubrica "2.947" em 10/03/2214
    Então o resultado é 50,00 com referência em 28/02/2214

  Cenário: Regra recusa rubrica de outra natureza
    Quando crio a regra "AL41E2 regra" sobre o indicador "REC_VAR_ANO" e a rubrica "2.947"
    Então a recusa diz "Rubrica não encontrada no plano de qualificadores do exercício."

  Cenário: Regra de previsão exige um cenário que exista
    Quando crio a regra "AL41E2 regra" sobre o indicador "REC_PREV_REAL" e a rubrica "1.947" com o cenário "99999999"
    Então a recusa diz "Cenário de previsão não encontrado."
    Quando crio a regra "AL41E2 regra" sobre o indicador "REC_PREV_REAL" e a rubrica "1.947"
    Então a recusa diz "Informe o cenário de previsão."
