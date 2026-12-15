# language: pt
Funcionalidade: Repescagem da fonte sem carga no dia (extracao-configuravel R32)
  Change repescar-fonte-sem-carga-no-dia — horários extras por fonte: a fonte
  roda de novo só se o dia ficou sem carga. Fonte FAKE "Fonte repescagem",
  sistema SIS26. Quarta 16/07/2031 e sábado 19/07/2031 (relógio fixo).

  Contexto:
    Dado que estou autenticado como administrador para a repescagem
    E a fonte "Fonte repescagem" com cron "0 6 * * *" e repescagem "10:00, 8:00"

  Cenário: Os horários são normalizados e validados
    Então a repescagem da fonte é "08:00,10:00"
    Quando altero a repescagem da fonte para "05:30"
    Então a alteração é recusada com "O horário de repescagem 05:30 tem de ser depois do horário da agenda (06:00), no mesmo dia."
    Quando altero a repescagem da fonte para "08:00,08:00"
    Então a alteração é recusada com "Horário de repescagem repetido ('08:00')."
    Quando altero a repescagem da fonte para "07:00,08:00,09:00,10:00,11:00"
    Então a alteração é recusada com "Informe no máximo 4 horários de repescagem."
    Quando altero a repescagem da fonte para "8h"
    Então a alteração é recusada com "Horário de repescagem inválido ('8h'): use HH:MM."
    Quando altero o cron da fonte para "*/30 * * * *"
    Então a alteração é recusada com "A repescagem exige agenda cron com hora e minuto fixos"
    Quando altero o cron da fonte para "0 */2 * * *"
    Então a alteração é recusada com "A repescagem exige agenda cron com hora e minuto fixos"
    Quando altero o cron da fonte para "*/5 6 * * *"
    Então a alteração é recusada com "A repescagem exige agenda cron com hora e minuto fixos"
    E o cron da fonte continua "0 6 * * *"
    Quando altero a repescagem da fonte para "06:00"
    Então a alteração é recusada com "O horário de repescagem 06:00 tem de ser depois"
    Quando altero a repescagem da fonte para "23:00"
    Então a alteração é recusada com "O horário de repescagem 23:00 passa do limite (22:59)."
    Quando altero a repescagem da fonte para ""
    Então a repescagem da fonte é vazia

  Cenário: O agendador cria um job por horário e os retira com a repescagem
    Dado o agendador de extração iniciado
    Então a fonte tem 2 jobs de repescagem, às 08:00 e às 10:00 no fuso da aplicação
    Quando altero a repescagem da fonte para "09:15"
    Então a fonte tem 1 job de repescagem
    Quando inativo a fonte da repescagem
    Então a fonte tem 0 job de repescagem

  Cenário: Sem execução hoje, num dia útil, repesca
    Dado hoje é 16/07/2031
    Quando chega o horário de repescagem
    Então a fonte é executada com o disparo "REPESCAGEM"

  Cenário: Carga de hoje já feita dispensa a repescagem
    Dado hoje é 16/07/2031
    E uma execução de hoje "SUCESSO" com janela até hoje
    Quando chega o horário de repescagem
    Então a fonte não é executada

  Cenário: Execução de hoje que não cobre hoje (backfill) não dispensa
    Dado hoje é 16/07/2031
    E uma execução de hoje "SUCESSO" com janela até ontem
    Quando chega o horário de repescagem
    Então a fonte é executada com o disparo "REPESCAGEM"

  Cenário: Sucesso de ontem não conta
    Dado hoje é 16/07/2031
    E uma execução de ontem "SUCESSO" com janela até ontem
    Quando chega o horário de repescagem
    Então a fonte é executada com o disparo "REPESCAGEM"

  Cenário: Sem dados num dia sem dia útil na janela dispensa; erro repesca sempre
    Dado hoje é 19/07/2031
    E uma execução de hoje "SEM_DADOS" com janela até hoje
    Quando chega o horário de repescagem
    Então a fonte não é executada
    Dado uma execução de hoje "ERRO" com janela até hoje
    Quando chega o horário de repescagem
    Então a fonte é executada com o disparo "REPESCAGEM"

  Cenário: Sem dados num dia útil repesca
    Dado hoje é 16/07/2031
    E uma execução de hoje "SEM_DADOS" com janela até hoje
    Quando chega o horário de repescagem
    Então a fonte é executada com o disparo "REPESCAGEM"

  Cenário: A repescagem espera a execução em curso da fonte e enxerga o resultado
    Dado hoje é 16/07/2031
    Quando a execução principal está em curso e a repescagem dispara
    E a execução principal termina "SUCESSO"
    Então a fonte não é executada

  Cenário: Pela tela, o campo grava e a lista mostra os horários
    Quando gravo pela tela a repescagem "09:00" da fonte
    Então a lista de fontes mostra "repescagem 09:00"

  # --- cenários da revisão -------------------------------------------------------

  Cenário: O job extra respeita os dias do cron
    Dado o cron da fonte "0 6 * * 1-5" com repescagem "08:00"
    E o agendador de extração iniciado
    Então o job de repescagem roda às 08:00 só nos dias do cron "0 6 * * 1-5"

  Cenário: Parcial de hoje dispensa; sucesso seguido de erro também
    Dado hoje é 16/07/2031
    E uma execução de hoje "PARCIAL" com janela até hoje
    Quando chega o horário de repescagem
    Então a fonte não é executada
    Dado uma execução de hoje "ERRO" com janela até hoje
    Quando chega o horário de repescagem
    Então a fonte não é executada

  Cenário: Erro de ontem não conta como erro de hoje
    Dado hoje é 19/07/2031
    E uma execução de ontem "ERRO" com janela até ontem
    Quando chega o horário de repescagem
    Então a fonte não é executada

  Cenário: Feriado bancário em dia de semana conta como dia não útil
    Dado hoje é 16/07/2031
    E 16/07/2031 é feriado bancário
    E uma execução de hoje "SEM_DADOS" com janela até hoje
    Quando chega o horário de repescagem
    Então a fonte não é executada

  Cenário: O job principal também espera a trava da fonte
    Quando a repescagem está em curso e o job principal dispara
    Então o job principal só executa depois de a trava ser solta

  Cenário: Repescagem inválida gravada fora do serviço não derruba o agendador
    Dado a repescagem da fonte gravada direto no banco como "<i>08:00</i>"
    E o agendador de extração iniciado
    Então a fonte tem 0 job de repescagem
