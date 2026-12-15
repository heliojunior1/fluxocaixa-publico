# language: pt
Funcionalidade: Conferir a regra de um item num mês (automacao-lancamentos R29–R32)
  Change validar-regra-com-previa-completa — porte da conferência da referência.
  O recorte é o do mapeamento (sistema de origem + exercício), um mês por vez,
  sobre a staging, sem gravar nada.

  Contexto:
    Dado que estou autenticado como administrador
    E os termos de regra padrão cadastrados
    E o sistema de origem "SIS16" com linhas na staging de 2207

  Cenário: Quantidade, valor com inversão, amostra pelos maiores e última carga
    Quando confiro a regra "Natureza começa com '1112'" com inversão no mês "2207-07"
    Então a conferência é válida com 3 registros e valor total "-310.00"
    E a amostra vem ordenada pelos valores "200.00, 100.00, 10.00"
    E a última carga da staging é informada
    E nenhuma linha da staging teve o status alterado
    E nenhum lançamento foi criado

  Cenário: Recorte por sistema de origem, exercício e valor diferente de zero
    Dado uma linha que casa do sistema "SIS16B" em 2207-07
    E uma linha que casa de "SIS16" no exercício 2208 com data em 2207-07
    E uma linha que casa de "SIS16" com valor zero em 2207-07
    Quando confiro a regra "Natureza começa com '1112'" no mês "2207-07"
    Então a conferência é válida com 3 registros e valor total "310.00"

  Cenário: Mês padrão é o último com dados e meses com dados são informados
    Quando confiro a regra "Natureza começa com '1112'" sem mês
    Então o mês conferido é "2207-08"
    E os meses com dados são "7, 8"

  Cenário: Sem dados no mês é diferente de nenhum registro selecionado
    Quando confiro a regra "Natureza começa com '1112'" no mês "2207-03"
    Então a conferência diz sem dados no mês "2207-03"
    Quando confiro a regra "Natureza começa com '9999'" no mês "2207-07"
    Então a conferência é válida com 0 registros e valor total "0.00"

  Cenário: Exercício sem nenhum documento na staging
    Quando confiro a regra "Natureza começa com '1112'" no exercício 2209 sem mês
    Então a conferência diz sem dados sem mês

  Cenário: Sobreposição com os outros itens, mesmo com sinal oposto
    Quando confiro o primeiro de dois itens com "Natureza começa com '1112'" e "Unidade Gestora = '999001'" com inversão no mês "2207-07"
    Então há sobreposição de 2 registros com valor "110.00" com o segundo item

  Cenário: Outro item com regra inválida não acusa o conferido
    Quando confiro o primeiro de dois itens com "Natureza começa com '1112'" e "Coisa = '1'" no mês "2207-07"
    Então não há sobreposição

  Cenário: Regra inválida não lê os dados
    Quando confiro a regra "Coisa Inexistente = '1'" no mês "2207-07"
    Então a conferência é inválida com motivo contendo "Coisa Inexistente"
    E a última carga da staging não é informada

  Cenário: Regra com filtro reutilizável
    Dado o filtro "BDD16 N" com a regra "Natureza começa com '1112'"
    Quando confiro a regra que cita o filtro "BDD16 N" no mês "2207-07"
    Então a conferência é válida com 3 registros e valor total "310.00"

  Cenário: Recusas de formato do pedido
    Quando confiro a regra "Natureza começa com '1112'" no mês "07/2207"
    Então recebo a recusa "O mês deve ser informado no formato aaaa-MM."
    Quando confiro a regra "Natureza começa com '1112'" no mês "2206-07"
    Então recebo a recusa "O mês informado não pertence ao exercício 2207 do mapeamento."
    Quando confiro a regra "" no mês "2207-07"
    Então recebo a recusa "O campo texto da regra do item é obrigatório."
    Quando confiro o item da posição 5
    Então recebo a recusa "O item a conferir não está na lista de itens do mapeamento."

  Cenário: Teto de tempo estourado é indisponibilidade, não regra inválida
    Quando confiro a regra "Natureza começa com '1112'" com o teto de tempo já estourado
    Então a conferência fica indisponível com "Não foi possível conferir a regra agora. Tente de novo."

  Cenário: Pela tela, quem inclui confere e quem só consulta não
    Quando confiro pela tela a regra "Natureza começa com '1112'" no mês "2207-07"
    Então a resposta da tela traz 3 registros
    Dado que estou autenticado como usuário só de consulta na tela
    Quando confiro pela tela a regra "Natureza começa com '1112'" no mês "2207-07"
    Então a tela recusa por permissão

  Cenário: Preview cobre as várias fontes do sistema de origem
    Dado uma segunda fonte de "SIS16" com uma linha que casa em 2207-07
    Quando confiro a regra "Natureza começa com '1112'" no mês "2207-07"
    Então a conferência é válida com 4 registros e valor total "317.00"

  Cenário: Atributo ausente não casa e não quebra
    Quando confiro a regra "Fonte Detalhada = '999'" no mês "2207-07"
    Então a conferência é válida com 0 registros e valor total "0.00"

  Cenário: Amostra limitada pelo tamanho, em ordem do valor em módulo
    Dado uma linha que casa de "SIS16" com valor "-250.00" em 2207-07
    E a amostra limitada a 3 registros
    Quando confiro a regra "Natureza começa com '1112'" no mês "2207-07"
    Então a amostra vem ordenada pelos valores "-250.00, 200.00, 100.00"

  Cenário: A última carga é a do sistema de origem e do exercício
    Dado uma linha do sistema "SIS16B" incluída em 01/01/2300
    Quando confiro a regra "Natureza começa com '1112'" no mês "2207-07"
    Então a última carga é a maior inclusão das linhas de "SIS16" em 2207

  Cenário: Demais recusas do pedido
    Quando confiro sem a lista de itens
    Então recebo a recusa "O mapeamento a conferir é obrigatório."
    Quando confiro com um item vazio na lista
    Então recebo a recusa "A lista de itens do mapeamento tem um item vazio."
    Quando confiro sem o exercício
    Então recebo a recusa "O campo exercício é obrigatório."
    Quando confiro sem o sistema de origem
    Então recebo a recusa "O campo sistema de origem é obrigatório."

  Cenário: Erro de dado na regra é inválida e banco fora é indisponível
    Dado que a leitura da staging falha por tipo de dado
    Quando confiro a regra "Natureza começa com '1112'" no mês "2207-07"
    Então a conferência é inválida com motivo contendo "não pôde ser aplicada aos dados"
    Dado que a leitura da staging falha por banco indisponível
    Quando confiro a regra "Natureza começa com '1112'" no mês "2207-07"
    Então a conferência fica indisponível com "Não foi possível conferir a regra agora. Tente de novo."

  Cenário: Pela tela, a conferência indisponível responde 503
    Dado que a conferência está indisponível
    Quando confiro pela tela a regra "Natureza começa com '1112'" no mês "2207-07"
    Então a tela responde 503 com "Não foi possível conferir a regra agora. Tente de novo."

  Cenário: Exercício fechado esconde Validar e Validar todos
    Dado um mapeamento de "SIS16" em 2207 com o exercício fechado
    Quando abro o formulário de edição desse mapeamento
    Então o formulário não oferece Validar nem Validar todos
