# language: pt
Funcionalidade: Conferência de totais da extração (extracao-configuravel R30, automacao-lancamentos R53)
  Change conferir-totais-da-extracao — porte da referência. Depois de uma
  extração de lançamentos, cada mês que recebeu linhas tem o total da origem
  (consulta de totais da fonte, opcional) comparado com o da staging.
  Exercício-ilha 2281, sistema SIS24, banco externo SQLite.

  Contexto:
    Dado um banco externo com lançamentos de junho de 2281 somando 30,00

  Cenário: Totais que conferem
    Dado uma fonte SQL de lançamentos do "SIS24" com a consulta de totais
    Quando extraio junho de 2281
    Então a extração termina em "SUCESSO"
    E há uma conferência de 06/2281 em "SUCESSO" com "Totais conferem."

  Cenário: Divergência vira aviso, sem interromper a carga, e aparece na tela
    Dado um lançamento de 5,00 na origem fora da janela da extração, em junho de 2281
    E uma fonte SQL de lançamentos do "SIS24" com a consulta de totais
    Quando extraio de 01/06/2281 a 20/06/2281
    Então a extração termina em "SUCESSO"
    E há uma conferência de 06/2281 em "AVISO" com "Divergência de 5.00 entre a origem e a staging."
    E a tela de execuções mostra a divergência de 06/2281

  Cenário: Fonte sem consulta de totais não confere
    Dado uma fonte SQL de lançamentos do "SIS24" sem a consulta de totais
    Quando extraio junho de 2281
    Então não há conferência de 2281

  Cenário: Falha da consulta de totais não derruba a extração
    Dado uma fonte SQL de lançamentos do "SIS24" com uma consulta de totais inválida
    Quando extraio junho de 2281
    Então a extração termina em "SUCESSO"
    E não há conferência de 2281

  # --- cenários da revisão -------------------------------------------------------

  Esquema do Cenário: Fronteira de um centavo
    Dado um lançamento de <valor> na origem fora da janela da extração, em junho de 2281
    E uma fonte SQL de lançamentos do "SIS24" com a consulta de totais
    Quando extraio de 01/06/2281 a 20/06/2281
    Então há uma conferência de 06/2281 em "<status>" com "<texto>"

    Exemplos:
      | valor | status  | texto                                            |
      | 0,01  | SUCESSO | Totais conferem.                                 |
      | 0,02  | AVISO   | Divergência de 0.02 entre a origem e a staging.  |

  Cenário: Reextração de parte do mês confere só até o fim da janela
    Dado uma fonte SQL de lançamentos do "SIS24" com a consulta de totais pela janela
    E um lançamento de 5,00 na origem fora da janela da extração, em junho de 2281
    Quando extraio junho de 2281
    E extraio de 01/06/2281 a 20/06/2281
    Então a última conferência de 06/2281 está em "SUCESSO"
    E a tela de execuções não mostra divergência

  Cenário: Só a staging da própria fonte entra na conferência
    Dado outra fonte do "SIS24" com 100,00 de staging em junho de 2281
    E uma fonte SQL de lançamentos do "SIS24" com a consulta de totais
    Quando extraio junho de 2281
    Então há uma conferência de 06/2281 em "SUCESSO" com "Totais conferem."

  Cenário: A tela mostra só a conferência mais recente e filtra por sistema e AVISO
    Dado um lançamento de 5,00 na origem fora da janela da extração, em junho de 2281
    E uma fonte SQL de lançamentos do "SIS24" com a consulta de totais
    Quando extraio de 01/06/2281 a 20/06/2281
    Então a tela filtrada pelo sistema "SIS24" e a situação "AVISO" mostra a conferência da fonte
    Quando extraio junho de 2281
    Então a tela de execuções não mostra divergência

  Cenário: Consulta de totais que não é leitura é recusada
    Quando cadastro uma fonte SQL do "SIS24" com a consulta de totais "DELETE FROM lanc_ext"
    Então o cadastro da fonte é recusado

  Cenário: Linha de exercício diferente do ano do movimento não é conferida
    Dado uma fonte SQL de lançamentos do "SIS24" que informa o exercício 2280 em janeiro de 2281
    Quando extraio janeiro de 2281
    Então não há conferência de 2280
