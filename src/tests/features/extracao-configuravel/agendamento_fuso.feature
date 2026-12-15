# language: pt
Funcionalidade: Agendamento e janela da extração no fuso da aplicação
  Spec extracao-configuravel R26 (change centralizar-relogio-e-fuso)

  O agendador interpretava o cron no fuso do servidor: uma carga cadastrada
  para as 6h rodava às 3h de Brasília num servidor em UTC. E a janela da
  execução partia da data do servidor, que entre 21h e 0h já é o dia seguinte.

  Contexto:
    Dado que estou autenticado como administrador
    E um sistema de origem "SIS_FUSO" cadastrado
    E o conector de teste "FAKE" registrado
    E o fuso da aplicação "America/Sao_Paulo"

  Cenário: Carga das seis roda às seis do fuso da aplicação
    Dado uma fonte ativa "Fuso Agendada" agendada para "0 6 * * *"
    Quando o agendador registra a fonte num servidor cujo fuso é UTC
    Então a próxima execução da fonte "Fuso Agendada" é às 06:00 de "America/Sao_Paulo"

  Cenário: Janela da execução parte da data da aplicação
    Dado uma fonte ativa "Fuso Janela" com 2 dias retroativos
    E o instante corrente "11/03/2026 01:30" em UTC
    Quando a fonte "Fuso Janela" executa sem janela informada
    Então a janela da execução vai de "08/03/2026" a "10/03/2026"

  Cenário: Horário da execução no fuso da aplicação
    Dado uma fonte ativa "Fuso Horario" com 0 dias retroativos
    E o instante corrente "11/03/2026 01:30" em UTC
    Quando a fonte "Fuso Horario" executa sem janela informada
    Então o início registrado da execução é "10/03/2026 22:30"
