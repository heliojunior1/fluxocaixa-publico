# language: pt
Funcionalidade: Avisar sobreposição de regras antes de salvar (automacao-lancamentos R34–R37)
  Change avisar-sobreposicao-antes-de-salvar — porte da implementação de referência.
  Os itens alterados são comparados com os demais itens ativos do mapeamento numa
  amostra dos três últimos meses da staging do exercício; havendo registros em comum,
  a tela avisa e pede confirmação. No processamento, essas linhas ficam em erro (D3).

  Contexto:
    Dado que estou autenticado como administrador na tela
    E os termos de regra padrão cadastrados
    E dois qualificadores folha do exercício 2211
    E o sistema "SIS17" com linhas na staging de 2211 em julho e outubro

  Cenário: Inclusão com itens que se sobrepõem pede confirmação e preserva o formulário
    Quando incluo pela tela o mapeamento de 2211 com os itens "Natureza começa com '1112'" e "Unidade Gestora = '999001'"
    Então a tela pede confirmação com 1 par de sobreposição
    E o aviso diz "7.17.1 Receita BDD17 A: Esta regra pega 1 lançamentos que já estão em '7.17.2 Receita BDD17 B' (R$ 100,00)."
    E o aviso diz "Confira antes de salvar."
    E o aviso diz "Amostra: 01/08/2211 a 10/10/2211."
    E o aviso diz "Deseja continuar?"
    E o aviso explica que no processamento essas linhas ficam em erro
    E o formulário reaparece com os 2 itens preenchidos
    E o mapeamento de 2211 não existe
    Quando confirmo a inclusão
    Então o mapeamento de 2211 existe com 2 itens

  Cenário: Itens de sinais opostos também são avisados
    Quando incluo pela tela o mapeamento de 2211 com os itens "Natureza começa com '1112'" e "Unidade Gestora = '999001'" com o segundo invertido
    Então a tela pede confirmação com 1 par de sobreposição

  Cenário: A amostra é dos três últimos meses
    Quando incluo pela tela o mapeamento de 2211 com os itens "Natureza começa com '5555'" e "Unidade Gestora = '999005'"
    Então o mapeamento de 2211 existe com 2 itens

  Cenário: Na edição, só os itens alterados são comparados
    Dado o mapeamento de 2211 gravado com os itens "Natureza começa com '1112'" e "Unidade Gestora = '999001'"
    Quando altero pela tela só a descrição do mapeamento de 2211
    Então a alteração é gravada sem pedir confirmação
    Quando altero pela tela a regra do segundo item para "Unidade Gestora = '999002'"
    Então a tela pede confirmação com 1 par de sobreposição
    E o formulário reaparece com os identificadores dos itens gravados

  Cenário: Exercício sem dados na staging grava sem aviso
    Quando incluo pela tela o mapeamento de 2212 com os itens "Natureza começa com '1112'" e "Unidade Gestora = '999001'"
    Então o mapeamento de 2212 existe com 2 itens

  Cenário: Verificação indisponível não impede salvar
    Dado que a verificação de sobreposição estoura o tempo
    Quando incluo pela tela o mapeamento de 2211 com os itens "Natureza começa com '1112'" e "Unidade Gestora = '999001'"
    Então a tela avisa "Não foi possível verificar a sobreposição de regras. Deseja salvar mesmo assim?"
    Quando confirmo a inclusão
    Então o mapeamento de 2211 existe com 2 itens

  Cenário: Erro do dado na regra alterada recusa e banco fora pergunta
    Dado que a regra do item falha nos dados da staging
    Quando incluo pela tela o mapeamento de 2211 com os itens "Natureza começa com '1112'" e "Unidade Gestora = '999001'"
    Então a tela recusa com "A regra não pôde ser aplicada aos dados da staging"
    Dado que o banco fica indisponível na verificação
    Quando incluo pela tela o mapeamento de 2211 com os itens "Natureza começa com '1112'" e "Unidade Gestora = '999001'"
    Então a tela avisa "Não foi possível verificar a sobreposição de regras. Deseja salvar mesmo assim?"

  Cenário: Alteração de mapeamento inexistente e ano fora da faixa são recusados sem erro interno
    Quando altero pela tela o mapeamento inexistente 999999
    Então a tela recusa com "Mapeamento inexistente ou inativo"
    Quando incluo pela tela o mapeamento de 99999 com os itens "Natureza começa com '1112'" e "Unidade Gestora = '999001'"
    Então a resposta não é erro interno
