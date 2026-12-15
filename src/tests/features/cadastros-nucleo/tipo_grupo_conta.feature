# language: pt
Funcionalidade: Tipo e grupo de conta bancária (cadastros-nucleo R35)
  Contas são classificadas por um tipo opcional e reunidas em grupos (N:N);
  um grupo ativo pode ser o padrão do DFC. Banco fictício 990.

  Cenário: Carga inicial dos tipos não sobrescreve
    Dado o tipo "MOVIMENTO" com a descrição alterada para "Movimento do ente BDD69"
    Quando a carga de domínio roda de novo
    Então existem os tipos "CONTA_UNICA", "MOVIMENTO" e "VINCULADA"
    E a descrição do tipo "MOVIMENTO" é "Movimento do ente BDD69"

  Cenário: Carga inicial não reativa tipo inativado pelo ente
    Dado o tipo "VINCULADA" inativado
    Quando a carga de domínio roda de novo
    Então o tipo "VINCULADA" continua inativo

  Cenário: Conta com tipo e conta não classificada
    Dado a conta "990/0001/12345-6" do tipo "CONTA_UNICA"
    E a conta "990/0002/12345-6" sem tipo
    Quando filtro as contas do banco 990 pelo tipo "CONTA_UNICA"
    Então a listagem traz só a conta "990/0001/12345-6"
    Quando filtro as contas do banco 990 sem tipo
    Então a listagem traz só a conta "990/0002/12345-6"
    E as contas ativas do tipo "CONTA_UNICA" incluem "990/0001/12345-6"

  Cenário: Tipo inativo é recusado, salvo o atual
    Dado o tipo "TIPO_BDD69" cadastrado
    E a conta "990/0001/12345-6" do tipo "TIPO_BDD69"
    E o tipo "TIPO_BDD69" inativado
    Quando cadastro a conta "990/0003/12345-6" com o tipo "TIPO_BDD69"
    Então a operação é recusada com mensagem contendo "TIPO_BDD69"
    Quando altero a descrição da conta "990/0001/12345-6" mantendo o tipo
    Então a operação é aceita
    E a conta "990/0001/12345-6" continua do tipo "TIPO_BDD69"

  Cenário: Conta em vários grupos
    Dado os grupos "GRUPO_BDD69_A" e "GRUPO_BDD69_B"
    E a conta "990/0001/12345-6" sem tipo
    Quando associo a conta "990/0001/12345-6" aos grupos "GRUPO_BDD69_A" e "GRUPO_BDD69_B"
    Então a conta "990/0001/12345-6" aparece nas contas dos grupos "GRUPO_BDD69_A" e "GRUPO_BDD69_B"
    E a listagem filtrada pelo grupo "GRUPO_BDD69_A" traz a conta "990/0001/12345-6"

  Cenário: Um só grupo padrão do DFC
    Dado os grupos "GRUPO_BDD69_A" e "GRUPO_BDD69_B"
    E o grupo "GRUPO_BDD69_A" marcado como padrão do DFC
    Quando marco o grupo "GRUPO_BDD69_B" como padrão do DFC
    Então o grupo padrão do DFC é "GRUPO_BDD69_B"
    E o grupo "GRUPO_BDD69_A" não é padrão do DFC

  Cenário: Inativar o grupo padrão deixa a instalação sem padrão
    Dado os grupos "GRUPO_BDD69_A" e "GRUPO_BDD69_B"
    E o grupo "GRUPO_BDD69_A" marcado como padrão do DFC
    Quando inativo o grupo "GRUPO_BDD69_A"
    Então não há grupo padrão do DFC

  Cenário: Sigla repetida é recusada
    Dado os grupos "GRUPO_BDD69_A" e "GRUPO_BDD69_B"
    Quando cadastro outro grupo com a sigla "GRUPO_BDD69_A"
    Então a operação é recusada com mensagem contendo "GRUPO_BDD69_A"
