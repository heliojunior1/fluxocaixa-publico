# language: pt
@relatorios @dfc
Funcionalidade: Filtro do saldo inicial do DFC por grupo de contas (relatorios R26)
  O DFC escolhe de quais contas vem o saldo inicial bancário: um grupo de
  contas (o padrão do DFC quando nada é informado), "todas as contas" ou só
  algumas contas marcadas. Receitas e despesas continuam com todos os
  lançamentos.

  Contexto:
    Dado as contas da ilha "A" com "100.00", "B" com "20.00" e "C" com "3.00" em 02/03/2196
    E o grupo ativo "ILHA_G" com as contas "A" e "B"
    E o grupo ativo "ILHA_VAZIO" sem contas
    E o grupo inativo "ILHA_INATIVO" com a conta "C"

  Cenário: o grupo escolhido soma só as suas contas
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G"
    Então o saldo inicial da coluna do dia 3 é "120.00"
    E o grupo selecionado na tela é "ILHA_G"

  Cenário: as contas marcadas restringem o grupo
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G" e as contas "A"
    Então o saldo inicial da coluna do dia 3 é "100.00"

  Cenário: a conta marcada fora do grupo é descartada
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G" e as contas "A,C"
    Então o saldo inicial da coluna do dia 3 é "100.00"

  Cenário: sem grupo informado vale o grupo padrão do DFC
    Dado o grupo "ILHA_G" é o padrão do DFC
    Quando consulto o DFC de março de 2196 sem informar o grupo
    Então o saldo inicial da coluna do dia 3 é "120.00"
    E o grupo selecionado na tela é "ILHA_G"

  Cenário: todas as contas com contas marcadas soma as marcadas
    Quando consulto o DFC de março de 2196 com o grupo "todas-as-contas" e as contas "B,C"
    Então o saldo inicial da coluna do dia 3 é "23.00"
    E o grupo selecionado na tela é "todas-as-contas"

  Cenário: grupo sem contas não soma nada
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_VAZIO"
    Então o saldo inicial da coluna do dia 3 é ausente
    E a tela oferece nenhuma conta para o grupo "ILHA_VAZIO"

  Cenário: receitas e despesas não são filtradas
    Dado um lançamento de entrada de "7.00" na conta da ilha "C" em 03/03/2196
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G"
    Então o total da coluna do dia 3 é "7.00"
    E o saldo inicial da coluna do dia 3 é "120.00"

  Esquema do Cenário: grupo inválido mostra o erro e mantém o período
    Quando consulto o DFC de março de 2196 com o grupo "<grupo>"
    Então a resposta é 400 com a mensagem "Grupo de contas inválido: <grupo>."
    E o período da tela continua "2196-03"

    Exemplos:
      | grupo        |
      | NAO_EXISTE   |
      | ILHA_INATIVO |
      | ilha_g       |

  Cenário: conta não numérica é recusada
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G" e as contas "A,xyz"
    Então a resposta é 400 com a mensagem "Valor inválido para 'contas'."

  Cenário: as opções oferecem as contas do grupo com as inativas por último
    Dado a conta da ilha "A" inativa
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G"
    Então a tela oferece para o grupo "ILHA_G" as contas "ILHA-B" e "ILHA-A (inativa)" nessa ordem

  Cenário: só contas de fora do grupo não somam nada
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G" e as contas "C"
    Então o saldo inicial da coluna do dia 3 é ausente

  Cenário: id de conta vazio é ignorado e vale o grupo inteiro
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G" e as contas "vazio"
    Então o saldo inicial da coluna do dia 3 é "120.00"

  Cenário: id de conta fora da faixa é recusado
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G" e as contas "99999999999999999999"
    Então a resposta é 400 com a mensagem "Valor inválido para 'contas'."

  Cenário: abrir o DFC sem enviar o formulário aplica o grupo padrão
    Dado o grupo "ILHA_G" é o padrão do DFC
    Quando abro o DFC sem enviar o formulário
    Então o grupo selecionado na tela é "ILHA_G"

  Cenário: depois do erro a tela volta ao grupo padrão e sem contas marcadas
    Dado o grupo "ILHA_G" é o padrão do DFC
    Quando consulto o DFC de março de 2196 com o grupo "NAO_EXISTE" e as contas "A"
    Então a resposta é 400 com a mensagem "Grupo de contas inválido: NAO_EXISTE."
    E o grupo selecionado na tela é "ILHA_G"
    E a tela não traz contas marcadas

  Cenário: as opções trazem só grupos ativos, e todas as contas inclui as inativas com a descrição
    Dado a conta da ilha "A" inativa
    E a conta da ilha "C" com a descrição "Conta <b>C</b>"
    Quando consulto o DFC de março de 2196 com o grupo "ILHA_G"
    Então o seletor não oferece o grupo "ILHA_INATIVO"
    E a tela oferece em todas as contas "996/0001/ILHA-A (inativa)" e "996/0001/ILHA-C — Conta <b>C</b>"
