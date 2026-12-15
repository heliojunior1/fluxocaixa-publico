# language: pt
Funcionalidade: Relatório de saldos diários por período
  Saldos diários por período (spec relatorios R14–R16, change
  relatorio-de-saldos-diarios-por-periodo): período obrigatório até 366 dias,
  filtros de conta, fundo, tipo de instrumento, origem, bancos e tipos de
  conta; saldo inicial do par (conta, fundo) pelo saldo anterior de qualquer
  data e origem; rendimento; totais da primeira e da última posição; gráfico
  por série; divergência com os lançamentos no agregado.

  # Isolamento: ilha de datas 2037 e contas fictícias próprias. Ataque na
  # camada de serviço (get_saldos_diarios_data); a página é coberta pelo E2E.

  # ------------------------------------------------------------------ R14

  Cenário: Saldo inicial derivado, rendimento e origem consolidada
    Dado uma conta diária "001/0001/SD-1" com saldo por fundo de "1000.00" em "2037-07-10"
    E a conta diária "001/0001/SD-1" com saldo por fundo de "1012.34" em "2037-07-15"
    Quando consulto os saldos diários de "2037-07-15" a "2037-07-15" no modo "agregado"
    Então a linha da conta "001/0001/SD-1" em "2037-07-15" tem saldo inicial "1000.00"
    E a linha da conta "001/0001/SD-1" em "2037-07-15" tem rendimento "12.34"
    E a linha da conta "001/0001/SD-1" em "2037-07-15" tem saldo "1012.34"
    E a linha da conta "001/0001/SD-1" em "2037-07-15" tem origem "Manual"

  Cenário: Divergência vs saldo registrado do dia seguinte
    Dado uma conta diária "001/0001/SD-2" com saldo por fundo de "1450.00" em "2037-08-09"
    E a conta diária "001/0001/SD-2" com saldo por fundo de "1450.00" em "2037-08-10"
    E um lançamento de entrada de "50.00" para a conta "001/0001/SD-2" em "2037-08-10"
    E um lançamento de saída de "10.00" para a conta "001/0001/SD-2" em "2037-08-10"
    E a conta diária "001/0001/SD-2" com saldo por fundo de "1480.00" em "2037-08-11"
    Quando consulto os saldos diários de "2037-08-10" a "2037-08-10" no modo "agregado"
    Então a linha da conta "001/0001/SD-2" em "2037-08-10" tem saldo final calculado "1490.00"
    E a linha da conta "001/0001/SD-2" em "2037-08-10" tem divergência "-10.00"

  Cenário: Sem saldo registrado no dia seguinte não há divergência
    Dado uma conta diária "001/0001/SD-3" com saldo por fundo de "700.00" em "2037-07-15"
    Quando consulto os saldos diários de "2037-07-15" a "2037-07-15" no modo "agregado"
    Então a linha da conta "001/0001/SD-3" em "2037-07-15" tem divergência nula

  Cenário: Primeiro dia da série sem saldo inicial nem rendimento, fora do total
    Dado uma conta diária "001/0001/SD-4" com saldo por fundo de "900.00" em "2037-09-15"
    Quando consulto os saldos diários de "2037-09-15" a "2037-09-15" no modo "agregado" filtrando pela conta "001/0001/SD-4"
    Então a linha da conta "001/0001/SD-4" em "2037-09-15" tem saldo inicial nulo
    E a linha da conta "001/0001/SD-4" em "2037-09-15" tem rendimento nulo
    E os totais são inicial "0.00", aplicações "0.00", resgates "0.00", rendimento "0.00" e saldo "900.00"

  Cenário: Dia sem saldo não gera linha, mesmo com lançamento
    Dado uma conta diária "001/0001/SD-10" com saldo por fundo de "100.00" em "2037-09-20"
    E um lançamento de entrada de "10.00" para a conta "001/0001/SD-10" em "2037-09-21"
    Quando consulto os saldos diários de "2037-09-20" a "2037-09-22" no modo "agregado" filtrando pela conta "001/0001/SD-10"
    Então as datas das linhas são "2037-09-20"

  # ------------------------------------------------------------------ período

  Cenário: Período obrigatório, ordenado e de no máximo 366 dias
    Então consultar sem data de início é recusado com "A data de início é obrigatória."
    E consultar sem data de fim é recusado com "A data de fim é obrigatória."
    E consultar de "2037-02-02" a "2037-02-01" é recusado com "A data de início não pode ser posterior à data de fim."
    E consultar de "2037-01-01" a "2038-01-02" é recusado com "O período não pode passar de 366 dias."
    E consultar de "2036-01-01" a "2036-12-31" é aceito

  Cenário: Totais pela primeira e pela última posição de cada série
    Dado uma conta diária "001/0001/SD-11" com saldo por fundo de "90.00" em "2037-01-31"
    E a conta diária "001/0001/SD-11" com saldo por fundo de "100.00" em "2037-02-01"
    E a conta diária "001/0001/SD-11" com saldo "120.00", aplicações "20.00" e resgates "5.00" em "2037-02-02"
    Quando consulto os saldos diários de "2037-02-01" a "2037-02-02" no modo "fundo" filtrando pela conta "001/0001/SD-11"
    Então os totais são inicial "90.00", aplicações "20.00", resgates "5.00", rendimento "15.00" e saldo "120.00"
    E as datas das linhas são "2037-02-02, 2037-02-01"

  # ------------------------------------------------------------------ R15

  Cenário: Linha por fundo com rendimento calculado
    Dado uma conta diária "104/0001/SD-5" com saldo do fundo "9903" de "100.00" em "2037-07-14"
    E a conta diária "104/0001/SD-5" com saldo do fundo "9903" de "112.34" em "2037-07-15"
    Quando consulto os saldos diários de "2037-07-15" a "2037-07-15" no modo "fundo"
    Então a linha do fundo "9903" da conta "104/0001/SD-5" tem saldo inicial "100.00"
    E a linha do fundo "9903" da conta "104/0001/SD-5" tem rendimento "12.34"
    E a linha do fundo "9903" da conta "104/0001/SD-5" tem saldo "112.34"

  Cenário: Fundo sem saldo na data não gera linha
    Dado uma conta diária "104/0001/SD-6" com saldo do fundo "9904" de "300.00" em "2037-10-14"
    Quando consulto os saldos diários de "2037-10-15" a "2037-10-15" no modo "fundo"
    Então não há linha do fundo "9904" para a conta "104/0001/SD-6"

  Cenário: Totais coincidem entre os modos e o agregado soma os fundos
    Dado uma conta diária "104/0001/SD-7" com saldo do fundo "9905" de "300.00" em "2037-11-15"
    E a conta diária "104/0001/SD-7" com saldo do fundo "9906" de "200.00" em "2037-11-15"
    Quando consulto os saldos diários de "2037-11-15" a "2037-11-15" no modo "fundo" filtrando pela conta "104/0001/SD-7"
    Então o total de saldo é "500.00"
    Quando consulto os saldos diários de "2037-11-15" a "2037-11-15" no modo "agregado" filtrando pela conta "104/0001/SD-7"
    Então a linha da conta "104/0001/SD-7" em "2037-11-15" tem saldo "500.00"
    E o total de saldo é "500.00"

  # ------------------------------------------------------------------ R16

  Cenário: Filtro por conta nos dois modos
    Dado uma conta diária "001/0001/SD-8" com saldo por fundo de "800.00" em "2037-12-15"
    E uma conta diária "104/0001/SD-9" com saldo por fundo de "600.00" em "2037-12-15"
    Quando consulto os saldos diários de "2037-12-15" a "2037-12-15" no modo "agregado" filtrando pela conta "001/0001/SD-8"
    Então todas as linhas são da conta "001/0001/SD-8"
    Quando consulto os saldos diários de "2037-12-15" a "2037-12-15" no modo "fundo" filtrando pela conta "001/0001/SD-8"
    Então todas as linhas são da conta "001/0001/SD-8"

  Cenário: Origem filtrada antes do agrupamento, sem mudar o saldo inicial
    Dado uma conta diária "001/0001/SD-12" com saldo do fundo "9907" de "50.00" importado em "2037-03-01"
    E a conta diária "001/0001/SD-12" com saldo do fundo "9907" de "70.00" em "2037-03-02"
    E a conta diária "001/0001/SD-12" com saldo do fundo "9908" de "30.00" importado em "2037-03-02"
    E a conta diária "001/0001/SD-12" com saldo por fundo de "999.00" em "2037-03-03"
    Quando consulto os saldos diários de "2037-03-02" a "2037-03-02" no modo "agregado" da origem "MANUAL" filtrando pela conta "001/0001/SD-12"
    Então a linha da conta "001/0001/SD-12" em "2037-03-02" tem saldo "70.00"
    E a linha da conta "001/0001/SD-12" em "2037-03-02" tem saldo inicial "50.00"
    E a linha da conta "001/0001/SD-12" em "2037-03-02" tem origem "Manual"
    E a linha da conta "001/0001/SD-12" em "2037-03-02" tem divergência nula
    Quando consulto os saldos diários de "2037-03-01" a "2037-03-02" no modo "agregado" da origem "MANUAL" filtrando pela conta "001/0001/SD-12"
    Então a linha da conta "001/0001/SD-12" em "2037-03-02" tem saldo inicial "50.00"
    E as datas das linhas são "2037-03-02"
    Quando consulto os saldos diários de "2037-03-02" a "2037-03-02" no modo "agregado" filtrando pela conta "001/0001/SD-12"
    Então a linha da conta "001/0001/SD-12" em "2037-03-02" tem saldo "100.00"
    E a linha da conta "001/0001/SD-12" em "2037-03-02" tem origem em branco

  Cenário: Conta inativa vale até a véspera da inativação
    Dado uma conta diária "001/0001/SD-13" com saldo por fundo de "10.00" em "2037-04-01"
    E a conta diária "001/0001/SD-13" com saldo por fundo de "20.00" em "2037-04-02"
    E a conta "001/0001/SD-13" inativa desde "2037-04-02"
    Quando consulto os saldos diários de "2037-04-01" a "2037-04-02" no modo "fundo" filtrando pela conta "001/0001/SD-13"
    Então as datas das linhas são "2037-04-01"
    Quando consulto os saldos diários de "2037-04-01" a "2037-04-02" no modo "agregado" filtrando pela conta "001/0001/SD-13"
    Então as datas das linhas são "2037-04-01"

  Cenário: Bancos, tipos de conta e fundo só na visão por fundo
    Dado uma conta diária "938/0001/SD-14" com saldo do fundo "9909" de "40.00" em "2037-05-01"
    E a conta diária "938/0001/SD-14" com saldo do fundo "9910" de "60.00" em "2037-05-01"
    E uma conta diária "939/0001/SD-15" com saldo por fundo de "5.00" em "2037-05-01"
    Quando consulto os saldos diários de "2037-05-01" a "2037-05-01" no modo "agregado" dos bancos "938"
    Então todas as linhas são da conta "938/0001/SD-14"
    E o total de saldo é "100.00"
    Quando consulto os saldos diários de "2037-05-01" a "2037-05-01" no modo "agregado" dos bancos "938" e do fundo "9909"
    Então o total de saldo é "100.00"
    Quando consulto os saldos diários de "2037-05-01" a "2037-05-01" no modo "fundo" dos bancos "938" e do fundo "9909"
    Então o total de saldo é "40.00"
    Quando consulto os saldos diários de "2037-05-01" a "2037-05-01" no modo "agregado" dos bancos "938, 939" sem tipo de conta
    Então o total de saldo é "105.00"
    Quando consulto os saldos diários de "2037-05-01" a "2037-05-01" no modo "agregado" dos bancos "938, 939" de um tipo de conta sem contas
    Então não há linhas

  Cenário: Gráfico com uma série por conta, lacunas e até 10 séries
    Dado 11 contas do banco "937" com saldos crescentes em "2037-06-01" e "2037-06-03"
    Quando consulto os saldos diários de "2037-06-01" a "2037-06-03" no modo "agregado" dos bancos "937"
    Então o gráfico tem 3 dias, exibe 10 de 11 séries e a maior série tem "1100.00" e "1110.00" com lacuna no meio
    E a página tem 20 linhas de 22 em 2 páginas

  # ------------------------------------------------------------------ revisão

  Cenário: Totais coincidem entre os modos também em vários dias
    Dado uma conta diária "104/0001/SD-16" com saldo do fundo "9911" de "100.00" em "2037-10-01"
    E a conta diária "104/0001/SD-16" com saldo do fundo "9911" de "110.00" em "2037-10-02"
    E a conta diária "104/0001/SD-16" com saldo do fundo "9912" de "50.00" em "2037-10-01"
    Quando consulto os saldos diários de "2037-10-01" a "2037-10-02" no modo "agregado" filtrando pela conta "104/0001/SD-16"
    Então o total de saldo é "160.00"
    Quando consulto os saldos diários de "2037-10-01" a "2037-10-02" no modo "fundo" filtrando pela conta "104/0001/SD-16"
    Então o total de saldo é "160.00"

  Cenário: Saldo substituído não aparece nem serve de saldo inicial
    Dado uma conta diária "001/0001/SD-17" com saldo por fundo de "50.00" em "2037-10-02"
    E a conta diária "001/0001/SD-17" com saldo por fundo de "70.00" em "2037-10-02"
    E a conta diária "001/0001/SD-17" com saldo por fundo de "10.00" em "2037-10-03"
    E a conta diária "001/0001/SD-17" com saldo por fundo de "20.00" em "2037-10-03"
    Quando consulto os saldos diários de "2037-10-03" a "2037-10-03" no modo "fundo" filtrando pela conta "001/0001/SD-17"
    Então as datas das linhas são "2037-10-03"
    E a linha do fundo "9900" da conta "001/0001/SD-17" tem saldo "20.00"
    E a linha do fundo "9900" da conta "001/0001/SD-17" tem saldo inicial "70.00"

  Cenário: Lançamento inativo não entra nas entradas
    Dado uma conta diária "001/0001/SD-18" com saldo por fundo de "10.00" em "2037-10-04"
    E um lançamento inativo de entrada de "99.00" para a conta "001/0001/SD-18" em "2037-10-04"
    Quando consulto os saldos diários de "2037-10-04" a "2037-10-04" no modo "agregado" filtrando pela conta "001/0001/SD-18"
    Então a linha da conta "001/0001/SD-18" em "2037-10-04" tem entradas "0.00"

  Cenário: Tipo de instrumento só na visão por fundo
    Dado uma conta diária "104/0001/SD-21" com saldo do fundo "9913" de "30.00" em "2037-10-05"
    E a conta diária "104/0001/SD-21" com saldo do fundo "9914" de "40.00" em "2037-10-05"
    E o fundo "9913" é do tipo de instrumento "CDB"
    Quando consulto os saldos diários de "2037-10-05" a "2037-10-05" no modo "fundo" do tipo "CDB" filtrando pela conta "104/0001/SD-21"
    Então o total de saldo é "30.00"
    Quando consulto os saldos diários de "2037-10-05" a "2037-10-05" no modo "agregado" do tipo "CDB" filtrando pela conta "104/0001/SD-21"
    Então o total de saldo é "70.00"

  Cenário: Origem automatizada filtra pelo sistema
    Dado a conta diária "104/0001/SD-22" com saldo do fundo "9915" de "11.00" automatizado pelo sistema "SISD1" em "2037-10-06"
    E a conta diária "104/0001/SD-22" com saldo do fundo "9916" de "22.00" automatizado pelo sistema "SISD2" em "2037-10-06"
    Quando consulto os saldos diários de "2037-10-06" a "2037-10-06" no modo "fundo" da origem "AUTOMATIZADO:SISD1" filtrando pela conta "104/0001/SD-22"
    Então o total de saldo é "11.00"

  Cenário: Agregado soma aplicações dos fundos; divergência com os mesmos fundos do dia seguinte
    Dado a conta diária "104/0001/SD-19" com saldo do fundo "9917" de "100.00" em "2037-11-01"
    E a conta diária "104/0001/SD-19" com saldo do fundo "9918" de "50.00" em "2037-11-01"
    E a conta diária "104/0001/SD-19" com saldo "100.00", aplicações "5.00" e resgates "0.00" no fundo "9917" em "2037-11-02"
    E a conta diária "104/0001/SD-19" com saldo "50.00", aplicações "7.00" e resgates "0.00" no fundo "9918" em "2037-11-02"
    E a conta diária "104/0001/SD-19" com saldo do fundo "9917" de "100.00" em "2037-11-03"
    E a conta diária "104/0001/SD-19" com saldo do fundo "9918" de "50.00" em "2037-11-03"
    E a conta diária "104/0001/SD-19" com saldo do fundo "9919" de "500.00" em "2037-11-03"
    Quando consulto os saldos diários de "2037-11-01" a "2037-11-03" no modo "agregado" filtrando pela conta "104/0001/SD-19"
    Então a linha da conta "104/0001/SD-19" em "2037-11-02" tem aplicações "12.00"
    E a linha da conta "104/0001/SD-19" em "2037-11-02" tem divergência "0.00"
    E a linha da conta "104/0001/SD-19" em "2037-11-01" tem divergência nula
    E a linha da conta "104/0001/SD-19" em "2037-11-03" tem saldo inicial "150.00"
    E a linha da conta "104/0001/SD-19" em "2037-11-03" tem divergência nula

  Cenário: Divergência ignora saldo do dia seguinte de conta já inativa
    Dado uma conta diária "001/0001/SD-20" com saldo por fundo de "90.00" em "2037-11-30"
    E a conta diária "001/0001/SD-20" com saldo por fundo de "100.00" em "2037-12-01"
    E a conta diária "001/0001/SD-20" com saldo por fundo de "130.00" em "2037-12-02"
    E a conta "001/0001/SD-20" inativa desde "2037-12-02"
    Quando consulto os saldos diários de "2037-12-01" a "2037-12-02" no modo "agregado" filtrando pela conta "001/0001/SD-20"
    Então a linha da conta "001/0001/SD-20" em "2037-12-01" tem divergência nula

  Cenário: Séries do gráfico pelo último saldo, página e visão padrão
    Dado uma conta diária "936/0001/SDH-1" com saldo por fundo de "1000.00" em "2037-12-10"
    E a conta diária "936/0001/SDH-1" com saldo por fundo de "1.00" em "2037-12-11"
    E uma conta diária "936/0001/SDH-2" com saldo por fundo de "10.00" em "2037-12-10"
    E a conta diária "936/0001/SDH-2" com saldo por fundo de "20.00" em "2037-12-11"
    Quando consulto os saldos diários de "2037-12-10" a "2037-12-11" no modo "xyz" dos bancos "936"
    Então a visão é "agregado"
    E a primeira série do gráfico começa por "936/0001/SDH-2"
    E a página 99 cai na última página

  Cenário: Entradas extremas
    Então consultar a conta 99999999999999999999 é recusado com "Identificador de conta inválido: 99999999999999999999."
    E consultar de "9999-12-31" a "9999-12-31" no agregado não falha

  Cenário: A página do relatório
    Quando abro a página "/relatorios/saldos-diarios?data_inicio=2037-01-01&data_fim=2037-01-02&seq_conta=abc"
    Então a página mostra o erro "conta"
    Quando abro a página "/relatorios/saldos-diarios?data_inicio=2037-01-01&data_fim=2037-01-02&banco=abc"
    Então a página mostra o erro "Código de banco inválido: abc."
    Quando abro a página "/relatorios/saldos-diarios?data_inicio=2037-05-01&data_fim=2037-05-01&banco=938&banco=939&tipo_conta=sem&pagina=2"
    Então o link da visão por fundo leva "banco=938&banco=939&tipo_conta=sem" sem "pagina"
    E o POST na página responde 405
