# language: pt
Funcionalidade: Relógio único no fuso da aplicação
  Spec infraestrutura-banco R16 e R17 (change centralizar-relogio-e-fuso)

  "Hoje" e "agora" eram perguntados direto ao sistema operacional, sem fuso.
  Em servidor em UTC, entre 21h e 0h de Brasília o sistema já vivia no dia
  seguinte: DFC no dia errado, relatório no ano seguinte, registro com data de
  inclusão de amanhã. O fuso passa a ser da aplicação, e não do servidor.

  Cenário: Servidor em UTC não adianta o dia
    Dado o fuso da aplicação "America/Sao_Paulo"
    E o instante corrente "11/03/2026 01:30" em UTC
    Quando consulto a data corrente da aplicação
    Então a data corrente é "10/03/2026"

  Cenário: O dia vira à meia-noite do fuso da aplicação
    Dado o fuso da aplicação "America/Sao_Paulo"
    E o instante corrente "11/03/2026 03:00" em UTC
    Quando consulto a data corrente da aplicação
    Então a data corrente é "11/03/2026"

  Cenário: Fuso padrão quando a variável não é informada
    Dado que a variável de fuso não está definida
    Quando consulto o fuso da aplicação
    Então o fuso da aplicação é "America/Sao_Paulo"

  Cenário: Ente em outro fuso
    Dado o fuso da aplicação "America/Manaus"
    E o instante corrente "11/03/2026 03:30" em UTC
    Quando consulto a data corrente da aplicação
    Então a data corrente é "10/03/2026"

  Cenário: Virada de ano não antecipa o exercício
    Dado que estou autenticado como administrador
    E o fuso da aplicação "America/Sao_Paulo"
    E o instante corrente "01/01/2031 02:00" em UTC
    Quando abro o relatório de previsão de receita sem informar o ano
    Então o ano assumido é 2030

  Cenário: Último mês encerrado na virada do mês
    Dado o fuso da aplicação "America/Sao_Paulo"
    E o instante corrente "01/04/2026 01:00" em UTC
    Quando consulto o último mês encerrado
    Então o último mês encerrado é 2 de 2026

  Cenário: Registro novo nasce com a data do fuso da aplicação
    Dado que estou autenticado como administrador
    E o fuso da aplicação "America/Sao_Paulo"
    E o instante corrente "11/03/2026 01:30" em UTC
    Quando cadastro uma conta bancária do banco "997", agência "0001" e número "12345-6"
    Então a data de inclusão gravada é "10/03/2026"

  Cenário: Painel inicial mostra a data do fuso da aplicação
    Dado que estou autenticado como administrador
    E o fuso da aplicação "America/Sao_Paulo"
    E o instante corrente "11/03/2026 01:30" em UTC
    Quando abro o painel inicial
    Então a data exibida no painel é "10/03/2026"

  Cenário: Fuso inexistente não sobe
    Dado o ambiente de configuração com "APP_TIMEZONE" igual a "Brasil/Capital"
    Quando valido a configuração do ambiente
    Então o boot é recusado citando "Brasil/Capital" e "America/Sao_Paulo"

  Cenário: Fuso vazio usa o padrão
    Dado o ambiente de configuração com "APP_TIMEZONE" igual a ""
    Quando valido a configuração do ambiente
    Então o boot é permitido com o fuso "America/Sao_Paulo"

  Cenário: Exemplo de ambiente declara o fuso
    Quando inspeciono o arquivo de exemplo de ambiente
    Então a variável "APP_TIMEZONE" está declarada com o valor "America/Sao_Paulo"
