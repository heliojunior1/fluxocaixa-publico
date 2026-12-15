# language: pt
Funcionalidade: Conta inativa vale até a véspera da inativação
  Spec cadastros-nucleo R22 (modificado) e R34
  (change inativar-conta-com-data-preservando-historico)

  Inativar conta era bloqueado por qualquer saldo ativo — toda conta encerrada
  tem — e, quando inativa, os relatórios apagavam o histórico dela enquanto a
  importação continuava gravando saldo novo nela. A data de inativação resolve
  os dois: a conta vale até a véspera.

  Contexto:
    Dado a conta "993/0001/12345-6" da ilha de inativação

  # --- R22: inativar com data e confirmação ---

  Cenário: Inativação com saldo a partir da data pede confirmação
    Dado saldos ativos da conta em 10/03/2167 de "100.00" e em 20/03/2167 de "200.00"
    Quando inativo a conta em 15/03/2167 sem confirmar
    Então recebo um pedido de confirmação com 1 saldo a partir da data
    E a conta continua ativa

  Cenário: Inativação confirmada preserva os saldos
    Dado saldos ativos da conta em 10/03/2167 de "100.00" e em 20/03/2167 de "200.00"
    Quando inativo a conta em 15/03/2167 confirmando
    Então a conta está inativa desde 15/03/2167
    E os 2 saldos da conta continuam ativos

  Cenário: Reativar limpa a data de inativação
    Dado a conta inativa desde 15/03/2167
    Quando reativo a conta
    Então a conta está ativa e sem data de inativação

  Cenário: Data de inativação futura é recusada
    Quando inativo a conta numa data futura confirmando
    Então a operação é recusada com mensagem contendo "futura"

  # --- R34: movimento só antes da data ---

  Cenário: Saldo manual antes da inativação é aceito, depois é recusado
    Dado a conta inativa desde 15/03/2167
    Quando gravo um saldo da conta em 14/03/2167
    Então o saldo é gravado
    Quando gravo um saldo da conta em 15/03/2167
    Então a operação é recusada com mensagem contendo "Conta bancária inativa desde 15/03/2167."

  Cenário: Importação de saldos respeita a data de inativação
    Dado a conta inativa desde 15/03/2167
    Quando importo em lote saldos da conta em 14/03/2167 e em 16/03/2167
    Então 1 linha é gravada e a outra tem erro contendo "inativa desde 15/03/2167"

  Cenário: Lançamento manual respeita a data de inativação
    Dado a conta inativa desde 15/03/2167
    Quando lanço manualmente na conta em 15/03/2167
    Então a operação é recusada com mensagem contendo "Conta bancária inativa desde 15/03/2167."

  Cenário: Importação não cadastra conta (como a referência)
    Quando gero a prévia de lançamentos com uma linha na conta "9X3/0001/99999-9" em 10/03/2167
    Então a linha da prévia tem erro contendo "Conta não encontrada."

  Cenário: Importação de lançamentos respeita a data já na prévia
    Dado a conta inativa desde 15/03/2167
    Quando gero a prévia de lançamentos com uma linha na conta em 16/03/2167
    Então a linha da prévia tem erro contendo "inativa desde 15/03/2167"

  Cenário: Saldo agregado inclui a conta até a véspera
    Dado saldos ativos da conta em 10/03/2167 de "100.00" e em 20/03/2167 de "200.00"
    E a conta inativada em 15/03/2167 confirmando
    Então o saldo total de 10/03/2167 é "100.00"
    E o saldo total de 20/03/2167 não existe

  Cenário: Saldo carregado não traz a conta no próprio dia da inativação
    Dado saldos ativos da conta em 10/03/2167 de "100.00" e em 20/03/2167 de "200.00"
    E a conta inativada em 15/03/2167 confirmando
    Então o saldo carregado para 15/03/2167 não inclui a conta
    E o saldo carregado para 14/03/2167 inclui os "100.00" da conta

  Cenário: Disponibilidade corrente não soma conta encerrada
    Dado saldos ativos da conta em 10/03/2167 de "100.00" e em 20/03/2167 de "200.00"
    Quando inativo a conta em 15/03/2167 confirmando
    Então a disponibilidade corrente diminui em "200.00"

  Cenário: Relatório por fundo e KPIs não mostram a conta depois da data
    Dado saldos ativos da conta em 10/03/2167 de "100.00" e em 20/03/2167 de "200.00"
    E a conta inativada em 15/03/2167 confirmando
    Então o relatório de saldos diários por fundo de 20/03/2167 não traz a conta
    E os KPIs de saldo de 20/03/2167 não trazem a conta
    E o relatório de saldos diários por fundo de 10/03/2167 traz a conta

  # --- R34: cadastro ---

  Cenário: Cadastro exige descrição e dígitos no banco e na agência
    Então cadastrar a conta "993/0002/22222-2" sem descrição é recusado com mensagem contendo "descrição"
    E cadastrar a conta "99A/0002/22222-2" com descrição é recusado com mensagem contendo "banco"
    E cadastrar a conta "993/00-2/22222-2" com descrição é recusado com mensagem contendo "agência"

  Cenário: Número anterior é cadastrado e filtrável
    Quando cadastro a conta "993/0002/12345-6" com número anterior "99999-0"
    Então a listagem filtrada pelo número anterior "99999-0" traz a conta "993/0002/12345-6"
