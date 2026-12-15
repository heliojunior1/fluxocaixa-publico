# language: pt
Funcionalidade: Versão lida pelo DFC e lista de cenários (R50, R51)
  Como analista do Tesouro
  Quero saber qual versão o DFC projetado está lendo e achar os cenários inativos
  Para publicar com consciência e reativar o que precisar

  Contexto:
    Dado o plano de 2230 com a despesa "2.959.1"
    E um cenário "Cenário VL40 base" de 2230

  Cenário: Sem versão publicada o DFC calcula ao vivo
    Quando abro a tela do cenário
    Então a faixa está no estado "AO_VIVO" e diz "Previsão não publicada"

  Cenário: A última publicada é a lida pelo DFC
    Dado as versões "v1" e "v2" publicadas nessa ordem
    Quando abro a tela do cenário
    Então a faixa está no estado "PUBLICADA" e cita a versão "v2"
    E na lista de versões só "v2" tem a marca "Lida pelo DFC"

  Cenário: Cenário inativo não é lido
    Dado a versão "v1" publicada
    E o cenário inativado
    Quando abro a tela do cenário
    Então a faixa está no estado "INATIVO" e diz "Cenário inativo: o DFC projetado não lê este cenário."
    E na lista de versões nenhuma tem a marca "Lida pelo DFC"

  Cenário: Ressalva por extenso e insumos da versão
    Dado a folha "2.959.1" marcada com a programação sem cronograma
    E a folha "2.959.2" marcada como sem projeção
    E a versão "v1" publicada com a justificativa "Cronograma sai em janeiro"
    Quando abro o histórico do cenário
    Então a versão "v1" mostra "Publicada com ressalva (1 rubrica(s) com lacuna, 0 com distribuição pendente)"
    E a versão "v1" mostra "Cronograma sai em janeiro"
    Quando abro o detalhe da versão "v1"
    Então os insumos mostram a rubrica "2.959.2" com o método "SEM_PROJECAO"
    E os insumos mostram a ressalva

  Cenário: Reativar pela lista
    Dado o cenário inativado
    Quando listo os cenários "inativo"
    Então o cenário aparece com o botão de reativar
    Quando reativo o cenário pela lista
    Então volto para a lista com "Cenário de previsão reativado com sucesso."
    E o cenário aparece entre os ativos

  Cenário: Reativar cenário já ativo é recusado
    Quando reativo o cenário pela lista
    Então a recusa diz "O cenário já está ativo."

  Cenário: Situação inválida cai em ativo e "todos" mostra a coluna
    Quando listo os cenários "xyz"
    Então o filtro está em "ativo"
    Quando listo os cenários "todos"
    Então a lista tem a coluna Situação
