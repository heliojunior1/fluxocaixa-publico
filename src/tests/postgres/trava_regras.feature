# language: pt
Funcionalidade: Alteração de filtro espera o processamento em curso (automacao-lancamentos R27)

  Cenário: A alteração do filtro espera a trava compartilhada do processamento
    Dado um filtro de regra "PG15 A" com a regra "Natureza = '1'"
    E um processamento em curso segurando a trava das regras
    Quando outro processo altera a regra do filtro "PG15 A"
    Então a alteração fica esperando enquanto o processamento não termina
    E depois que o processamento termina a alteração conclui
