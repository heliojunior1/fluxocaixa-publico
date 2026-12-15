# language: pt
Funcionalidade: Gravações serializadas por exercício (cadastros-nucleo R36)
  Em PostgreSQL, quem grava segura a trava compartilhada do ano até o commit;
  fechar, reabrir e abrir seguram a exclusiva. Anos-ilha 2171–2173.

  Cenário: Fechar espera a gravação em andamento
    Dado uma gravação em 2171 que passou pela guarda e ainda não terminou
    Quando outro processo fecha 2171
    Então o fechamento fica esperando enquanto a gravação não termina
    E depois que a gravação termina o fechamento conclui
    E a gravação foi confirmada com 2171 ainda aberto

  Cenário: Gravação durante o fechamento é recusada
    Dado um fechamento de 2171 em andamento com a trava exclusiva
    Quando outro processo tenta gravar em 2171
    Então a gravação fica esperando enquanto o fechamento não termina
    E depois que o fechamento termina a gravação é recusada citando o exercício fechado

  Cenário: Duas aberturas do mesmo ano
    Dado o plano de 2172 com 3 qualificadores
    Quando dois processos abrem 2173 a partir de 2172 ao mesmo tempo
    Então exatamente uma abertura copia os 3 qualificadores
    E a outra é recusada porque 2173 já possui plano

  Cenário: Leitura fresca da situação
    Dado uma sessão que leu 2171 aberto
    Quando outro processo fecha 2171
    E essa sessão passa de novo pela guarda
    Então a gravação dessa sessão é recusada citando o exercício fechado

  # cadastros-nucleo R37 (change reabrir-exercicio-com-previa-e-recuperacao)
  Cenário: Duas execuções da mesma recuperação
    Dado uma recuperação pendente de 2174
    Quando um processo executa a recuperação e fica reexecutando as fontes
    E outro processo tenta executar a mesma recuperação
    Então o segundo é recusado porque a recuperação já está em execução
    E o primeiro conclui a recuperação
