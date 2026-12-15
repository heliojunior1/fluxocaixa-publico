# language: pt
Funcionalidade: Edição de mapeamento — permissão, exercício e sistema de origem
  Spec automacao-lancamentos R11 e R22
  (change corrigir-permissao-e-exercicio-na-edicao-de-mapeamento)

  A gravação exigia a permissão de INCLUIR também para alterar; a edição
  oferecia as folhas do exercício corrente em vez das do mapeamento; e deixava
  trocar o exercício e o sistema de origem, que são a chave do mapeamento.

  Contexto:
    Dado um mapeamento ativo do exercício 2151 para o sistema "SIS51" com um item na folha "1.951.1"

  # --- R11: permissão por operação ---

  Cenário: Quem só altera consegue gravar a alteração
    Dado um usuário com as permissões "mapeamento.consultar,mapeamento.alterar"
    Quando altero a descrição do mapeamento para "Mapeamento BDD51 revisto" e salvo
    Então a gravação é aceita
    E a descrição do mapeamento é "Mapeamento BDD51 revisto"

  Cenário: Quem só inclui não altera
    Dado um usuário com as permissões "mapeamento.consultar,mapeamento.incluir"
    Quando altero a descrição do mapeamento para "Alteração indevida" e salvo
    Então a gravação é recusada por falta de permissão
    E a descrição do mapeamento é "Mapeamento BDD51"

  Cenário: Quem só inclui não altera pela rota de inclusão
    Dado um usuário com as permissões "mapeamento.consultar,mapeamento.incluir"
    Quando envio pela rota de inclusão a alteração da descrição para "Alteração indevida"
    Então a gravação é recusada
    E a descrição do mapeamento é "Mapeamento BDD51"

  Cenário: Quem só altera não inclui
    Dado um usuário com as permissões "mapeamento.consultar,mapeamento.alterar"
    Quando envio um mapeamento novo do exercício 2152 para o sistema "SIS51"
    Então a gravação é recusada por falta de permissão

  # --- R22: exercício e sistema fixos na edição ---

  Cenário: Trocar o exercício na edição é recusado
    Dado que estou autenticado como administrador
    Quando envio a alteração do mapeamento com o exercício 2152
    Então a gravação é recusada com mensagem contendo "exercício"
    E o mapeamento continua no exercício 2151 e no sistema "SIS51"

  Cenário: Trocar o sistema de origem na edição é recusado
    Dado que estou autenticado como administrador
    E um sistema de origem "SIS51B" cadastrado
    Quando envio a alteração do mapeamento com o sistema "SIS51B"
    Então a gravação é recusada com mensagem contendo "sistema de origem"
    E o mapeamento continua no exercício 2151 e no sistema "SIS51"

  Cenário: Edição oferece os qualificadores do exercício do mapeamento
    Dado que estou autenticado como administrador
    E a folha "1.951.2" no plano do exercício corrente
    Quando abro a edição do mapeamento
    Então a lista de qualificadores dos itens oferece a folha "1.951.1" do exercício 2151
    E a lista não oferece a folha "1.951.2" do exercício corrente

  Cenário: Sistema de origem inativado continua exibido na edição
    Dado que estou autenticado como administrador
    E o sistema de origem "SIS51" inativado
    Quando abro a edição do mapeamento
    Então o sistema de origem exibido é "SIS51"

  Cenário: Formulário de edição não permite trocar exercício nem sistema
    Dado que estou autenticado como administrador
    Quando abro a edição do mapeamento
    Então os campos de exercício e de sistema de origem aparecem somente para leitura
