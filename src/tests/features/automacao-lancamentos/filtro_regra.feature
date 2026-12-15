# language: pt
Funcionalidade: Filtros reutilizáveis de regra (automacao-lancamentos R23–R28)
  Regras da implementação de referência (change
  criar-filtros-reutilizaveis-de-regra), com a expansão como subexpressão
  atômica. Mapeamento-ilha 2206 (sistema SIS15), filtros "BDD15 …".

  Contexto:
    Dado os termos padrão de regra e a folha "1.206.1" de 2206

  Cenário: Cadastro valida campos e descrição única sem caixa
    Quando cadastro o filtro "" com a regra "Natureza = '1'"
    Então recebo a mensagem "O campo descrição filtro é obrigatório."
    Quando cadastro o filtro "BDD15 A" com a regra ""
    Então recebo a mensagem "O campo nome filtro é obrigatório."
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    Quando cadastro o filtro "bdd15 a" com a regra "Natureza = '2'"
    Então recebo a mensagem "Não é possível salvar este filtro pois já existe outro filtro com a descrição: bdd15 a"

  Cenário: A marcação vira subexpressão atômica com o texto vigente
    Dado o filtro "BDD15 UG" com a regra "Unidade Gestora = 'A' ou Unidade Gestora = 'B'"
    Quando traduzo a regra "Natureza = '1' e <F>BDD15 UG</F>"
    Então a árvore é um "e" entre a natureza e um "ou" das duas unidades
    Quando altero a regra do filtro "BDD15 UG" para "Unidade Gestora = 'C'" confirmando
    E traduzo a regra "Natureza = '1' e <F>BDD15 UG</F>"
    Então a árvore é um "e" entre a natureza e a unidade "C"

  Cenário: Marcação malformada, filtro inexistente, inativo e ciclo são recusados
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    E o filtro "BDD15 B" com a regra "<F>BDD15 A</F> ou Natureza = '2'"
    Quando valido a regra "Natureza = '1' e <F>abc</F>"
    Então a validação diz "A regra tem marcação de filtro malformada: a referência a filtro é <F>id</F>, com o número do filtro."
    Quando valido a regra "<F>999999</F>"
    Então a validação diz "A regra referencia o filtro 999999, inexistente ou inativo."
    Quando altero a regra do filtro "BDD15 A" para "<F>BDD15 B</F>" confirmando
    Então recebo a mensagem "Referência circular encontrada no filtro"
    Quando altero a regra do filtro "BDD15 A" para "<F>BDD15 A</F>" confirmando
    Então recebo a mensagem "O filtro não pode referenciar a si próprio."

  Cenário: Limite de referências contando as internas
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    Quando valido uma regra que cita o filtro "BDD15 A" 201 vezes
    Então a validação diz "A regra usa filtros demais: passa de 200 referências a filtro, contando as que estão dentro dos filtros. Reduza a regra ou os filtros."

  Cenário: Alterar a regra pede confirmação do impacto e refaz os itens; só a descrição não
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    E um mapeamento de 2206 com um item já executado com a regra "<F>BDD15 A</F>"
    Quando altero a regra do filtro "BDD15 A" para "Natureza = '2'" sem confirmar
    Então recebo um pedido de confirmação dizendo "A alteração da regra afeta 1 item de mapeamento do exercício 2206. Esse item será refeito na próxima carga."
    Quando altero a regra do filtro "BDD15 A" para "Natureza = '2'" confirmando
    Então o item fica sujo e a versão do filtro "BDD15 A" é 2
    Quando o item é executado de novo e altero só a descrição do filtro "BDD15 A" para "BDD15 A2"
    Então o item continua executado e a versão do filtro "BDD15 A2" é 2

  Cenário: Alteração que invalida um item é recusada
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    E um mapeamento de 2206 com um item já executado que cita o filtro "BDD15 A" 11 vezes
    Quando altero a regra do filtro "BDD15 A" para uma natureza de 1900 caracteres confirmando
    Então recebo a mensagem "A alteração invalida a regra do item"
    E a regra do filtro "BDD15 A" continua "Natureza = '1'"

  Cenário: Controle otimista da edição
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    Quando altero a regra do filtro "BDD15 A" para "Natureza = '3'" lendo a versão 7
    Então recebo a mensagem "O filtro foi alterado por outro usuário depois que você o abriu. Recarregue a tela e refaça a alteração."

  Cenário: Inativar e reativar
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    E o filtro "BDD15 B" com a regra "<F>BDD15 A</F>"
    Quando inativo o filtro "BDD15 A"
    Então recebo a mensagem "Não é possível desativar este filtro pois está sendo utilizado por outros Filtros ativos."
    Quando inativo o filtro "BDD15 B"
    E inativo o filtro "BDD15 B"
    Então recebo a mensagem "O filtro já está inativo."
    Quando reativo o filtro "BDD15 B"
    Então o filtro "BDD15 B" está ativo
    Dado um mapeamento de 2206 com um item já executado com a regra "<F>BDD15 B</F>"
    Quando inativo o filtro "BDD15 B"
    Então recebo a mensagem "Não é possível desativar este filtro pois está sendo utilizado em Itens de Mapeamento ativos."

  Cenário: Item com filtro inativo é recusado
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    E o filtro "BDD15 A" inativado
    Quando cadastro um mapeamento de 2206 com um item com a regra "<F>BDD15 A</F>"
    Então recebo a mensagem "inexistente ou inativo"

  Cenário: A tela lista a regra traduzida e confirma o impacto
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    E o filtro "BDD15 B" com a regra "<F>BDD15 A</F> e Natureza = '2'"
    E um mapeamento de 2206 com um item já executado com a regra "<F>BDD15 B</F>"
    Quando abro a tela de filtros
    Então a lista mostra "[filtro: BDD15 A] e Natureza = '2'"
    Quando altero pela tela a regra do filtro "BDD15 B" para "Natureza = '3'"
    Então a tela mostra a faixa de confirmação com o impacto
    Quando confirmo pela tela
    Então o filtro "BDD15 B" tem a regra "Natureza = '3'"

  Cenário: A prévia de reabertura vê termos dentro de filtros e conta filtros alterados
    Dado o filtro "BDD15 A" com a regra "Unidade Gestora = '9'"
    E um mapeamento de 2206 com um item já executado com a regra "<F>BDD15 A</F>"
    E o exercício 2206 fechado
    Quando altero a regra do filtro "BDD15 A" para "Unidade Gestora = '8'" confirmando
    E peço a prévia de reabertura de 2206
    Então a prévia lista o filtro "BDD15 A" alterado usado por 1 item

  Cenário: Processamento real usa o texto vigente do filtro e refaz o item
    Dado o filtro "BDD15 P" com a regra "Natureza = 'N15'"
    E um mapeamento de 2141 do SIS84 com um item que cita o filtro "BDD15 P" e uma linha de natureza "N15"
    Quando processo o mapeamento de 2141
    Então há 1 lançamento automático ativo do mapeamento de 2141
    Quando altero a regra do filtro "BDD15 P" para "Natureza = 'OUTRA'" confirmando
    E processo o mapeamento de 2141
    Então há 0 lançamento automático ativo do mapeamento de 2141

  Cenário: Item sujo por citação indireta e aviso único dos exercícios fechados
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    E o filtro "BDD15 B" com a regra "<F>BDD15 A</F> ou Natureza = '2'"
    E um mapeamento de 2206 com um item já executado com a regra "<F>BDD15 B</F>"
    E o exercício 2206 fechado
    Quando altero a regra do filtro "BDD15 A" para "Natureza = '3'" sem confirmar
    Então a alteração é aceita sem confirmação e o item fica sujo
    E o aviso de exercícios fechados do filtro "BDD15 A" diz "O exercício fechado 2206 usa este filtro."

  Cenário: Revalidação tolera regra já inválida e alcança filtro dependente
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    E o filtro "BDD15 B" com a regra "<F>BDD15 A</F> ou <F>BDD15 A</F> ou <F>BDD15 A</F> ou <F>BDD15 A</F> ou <F>BDD15 A</F> ou <F>BDD15 A</F> ou <F>BDD15 A</F> ou <F>BDD15 A</F> ou <F>BDD15 A</F> ou <F>BDD15 A</F> ou <F>BDD15 A</F>"
    Quando altero a regra do filtro "BDD15 A" para uma natureza de 1900 caracteres confirmando
    Então recebo a mensagem "A alteração invalida a regra do filtro BDD15 B:"

  Cenário: Reativar recusa o ativo, revalida e suja os itens
    Dado o filtro "BDD15 A" com a regra "Natureza = '1'"
    Quando reativo o filtro "BDD15 A"
    Então recebo a mensagem "O filtro já está ativo."
    Dado um mapeamento de 2206 com um item já executado com a regra "Natureza = '9'"
    E o filtro "BDD15 A" inativado
    E a regra do item passa a citar o filtro "BDD15 A" diretamente no banco
    Quando reativo o filtro "BDD15 A"
    Então o filtro "BDD15 A" está ativo
    E o item fica sujo

  Cenário: Termo dentro do filtro aparece na prévia de reabertura
    Dado o filtro "BDD15 T" com a regra "Fonte Detalhada = '1'"
    E um mapeamento de 2206 com um item já executado com a regra "<F>BDD15 T</F>"
    E o exercício 2206 fechado
    Quando altero o termo "Fonte Detalhada" e peço a prévia de reabertura de 2206
    Então a prévia lista o termo "Fonte Detalhada" usado por 1 item

  Cenário: Limites de tamanho do cadastro e profundidade da cadeia
    Quando cadastro um filtro com descrição de 256 caracteres
    Então recebo a mensagem "O campo descrição filtro deve ter no máximo 255 caracteres."
    Quando cadastro um filtro com regra de 2001 caracteres
    Então recebo a mensagem "O campo nome filtro deve ter no máximo 2000 caracteres."
    Dado uma cadeia de 51 filtros, cada um citando o anterior
    Quando valido a regra que cita o último da cadeia
    Então a validação diz "A regra encadeia filtros demais: passa de 50 filtros um dentro do outro. Reduza o encadeamento."
