# language: pt
Funcionalidade: Calendário bancário
  Spec cadastros-nucleo R33 (change criar-calendario-bancario)

  "Dia útil" era só "não é sábado nem domingo". O saldo inicial do DFC, a
  recuperação de saldos e os alertas de carga precisam saber em que dias o
  banco não abriu. Dia não útil = fim de semana ou feriado ATIVO marcado como
  bancário; o ente marca como bancário o feriado local em que as agências
  fecham.

  Cenário: Sábado, domingo e feriado bancário não são dias úteis
    Dado o feriado "BDD63 Proclamação" de 15/11/2163, abrangência "N", bancário
    Então 15/11/2163, 12/11/2163 e 13/11/2163 são dias não úteis
    E 14/11/2163 é dia útil

  Cenário: Feriado não bancário e feriado inativo não mudam o dia útil
    Dado o feriado "BDD63 Municipal" de 08/12/2163, abrangência "M", não bancário
    E o feriado "BDD63 Estadual" de 09/12/2163, abrangência "E", bancário
    E o feriado de 09/12/2163 inativado
    Então 08/12/2163 e 09/12/2163 são dias úteis

  Cenário: Feriado local marcado como bancário fecha o dia
    Dado o feriado "BDD63 Padroeiro" de 16/08/2163, abrangência "M", bancário
    Então 16/08/2163 é dia não útil

  Cenário: Dia útil anterior salta fim de semana e feriado
    Dado o feriado "BDD63 Proclamação" de 15/11/2163, abrangência "N", bancário
    Então o dia útil anterior a 16/11/2163 é 14/11/2163
    E o dia útil anterior a 14/11/2163 é 11/11/2163

  Cenário: Só dias não úteis entre duas datas
    Dado o feriado "BDD63 Proclamação" de 15/11/2163, abrangência "N", bancário
    Então só há dias não úteis depois de 14/11/2163 até 15/11/2163
    E não só há dias não úteis depois de 11/11/2163 até 14/11/2163

  Cenário: Carga inicial cria os feriados nacionais e não sobrescreve
    Dado a carga de feriados nacionais feita
    E o feriado de Natal do ano corrente inativado
    Quando a carga de feriados nacionais roda de novo
    Então existem os 13 feriados nacionais bancários do ano corrente
    E o Natal do ano corrente continua inativo

  Cenário: Feriado duplicado na mesma data e abrangência é recusado
    Dado o feriado "BDD63 Proclamação" de 15/11/2163, abrangência "N", bancário
    Quando cadastro o feriado "BDD63 Outro" de 15/11/2163, abrangência "N", bancário
    Então o cadastro é recusado com mensagem contendo "15/11/2163"

  Cenário: Reativar feriado inativo
    Dado o feriado "BDD63 Padroeiro" de 16/08/2163, abrangência "M", bancário
    E o feriado de 16/08/2163 inativado
    Quando reativo o feriado de 16/08/2163
    Então 16/08/2163 é dia não útil

  Cenário: Reativação que criaria duplicidade é recusada
    Dado o feriado "BDD63 Padroeiro" de 16/08/2163, abrangência "M", bancário
    E o feriado de 16/08/2163 inativado
    E o feriado "BDD63 Outro municipal" de 16/08/2163, abrangência "M", bancário
    Quando reativo o feriado inativo de 16/08/2163
    Então o cadastro é recusado com mensagem contendo "16/08/2163"

  Cenário: Importação de feriados por planilha
    Quando gero a prévia de feriados com as linhas:
      | linha                                      |
      | 20/01/2164;BDD63 Aniversário da cidade;M;S |
      | 21/01/2164;BDD63 Inválido;X;S              |
      | 20/01/2164;BDD63 Repetido;M;S              |
      | 22/01/2164;BDD63 Bancário inválido;M;T     |
    Então a prévia de feriados tem 1 linha válida e 3 com erro contendo "Abrangência"
    E a prévia de feriados também aponta "repetido" e "Bancário"
    E ao confirmar, o feriado de 20/01/2164 está gravado
