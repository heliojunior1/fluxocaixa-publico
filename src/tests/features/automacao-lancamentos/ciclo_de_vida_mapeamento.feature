# language: pt
Funcionalidade: Ciclo de vida do cadastro de mapeamento (automacao-lancamentos R41–R45)
  Change ciclo-de-vida-do-cadastro-de-mapeamento — porte da referência.
  Ilha 2231, sistema SIS19, ramo 1.79.

  Contexto:
    Dado que estou autenticado como administrador na tela de mapeamentos
    E um mapeamento de 2231 do "SIS19" com os itens "1.79.1" "Natureza começa com '1'" e "1.79.2" "Natureza começa com '2'" processado com 2 lançamentos

  Cenário: Prévia e confirmação da inativação do mapeamento, que leva os itens
    Quando abro a prévia de inativação do mapeamento de 2231
    Então a prévia diz "2 lançamentos automáticos de 2231 serão removidos na próxima execução."
    Quando inativo o mapeamento de 2231 sem confirmar
    Então recebo a mensagem "A inativação do mapeamento remove, na próxima execução da carga, 2 lançamentos automáticos de 2231. Confirme a inativação."
    Quando inativo o mapeamento de 2231 confirmando
    Então o mapeamento de 2231 está inativo com 0 item ativo

  Cenário: Mapeamento sem automáticos inativa sem confirmação
    Dado um mapeamento vazio de 2231 do "SIS19B"
    Quando inativo o mapeamento vazio sem confirmar
    Então o mapeamento vazio está inativo

  Cenário: Reativar mapeamento não reativa os itens; reativar item pela edição
    Dado o mapeamento de 2231 inativado
    Quando reativo o mapeamento de 2231
    Então o mapeamento de 2231 está ativo com 0 item ativo
    E a tela mostra "Mapeamento reativado com sucesso."
    Quando reativo pela edição o item "1.79.1"
    Então o mapeamento de 2231 está ativo com 1 item ativo
    E o item "1.79.1" está sujo

  Cenário: Reativação recusada com outro mapeamento ativo da mesma chave
    Dado o mapeamento de 2231 inativado
    E um mapeamento vazio de 2231 do "SIS19"
    Quando reativo o mapeamento de 2231
    Então recebo a mensagem "Já existe um mapeamento ativo para 2231"

  Cenário: Retirar item com automáticos pede confirmação e preserva o formulário
    Quando retiro pela tela o item "1.79.2" sem confirmar
    Então a tela pede a confirmação "A inativação dos itens remove, na próxima execução da carga, 1 lançamentos automáticos de 2231. Confirme a inativação."
    E o item "1.79.2" continua ativo
    Quando retiro pela tela o item "1.79.2" confirmando
    Então o item "1.79.2" está inativo

  Cenário: Incluir item para qualificador com item inativo é recusado
    Dado o item "1.79.2" inativado
    Quando incluo pela edição um item novo para "1.79.2"
    Então recebo a mensagem "O qualificador '1.79.2' já tem item inativo neste mapeamento: reative o item em vez de incluir outro."

  Cenário: Mapeamento inativo é editável e continua inativo
    Dado o mapeamento de 2231 inativado
    Quando altero a descrição do mapeamento de 2231 para "BDD19 nova"
    Então o mapeamento de 2231 está inativo com a descrição "BDD19 nova"

  Cenário: Combo não oferece qualificador com lançamento manual ativo no exercício
    Dado a folha "1.79.3" com um lançamento manual ativo em 2231
    E a folha "1.79.4" sem lançamento
    Quando abro o formulário de edição do mapeamento de 2231
    Então o combo oferece "1.79.4" e "1.79.1"
    E o combo não oferece "1.79.3"

  # --- cenários da revisão -------------------------------------------------------

  Cenário: Sobreposição e item trocado no mesmo salvar gravam com as duas confirmações
    Quando troco pela tela o item "1.79.2" para "1.79.4" com a regra "Natureza começa com '1'" sem confirmar
    Então a tela pede a confirmação da sobreposição
    Quando reenvio confirmando a sobreposição
    Então a tela pede a confirmação dos itens mantendo a da sobreposição
    Quando reenvio com as duas confirmações
    Então o item do qualificador "1.79.4" está ativo

  Cenário: Item inativo de qualificador inativado continua no combo e não é trocado
    Dado o item "1.79.2" inativado
    E o qualificador "1.79.2" inativado
    Quando abro o formulário de edição do mapeamento de 2231
    Então o combo oferece "1.79.2" marcado como inativo
    Quando troco o qualificador do item inativo "1.79.2" para "1.79.1" mantendo-o inativo
    Então recebo a mensagem "O qualificador de um item inativo não pode ser trocado: ative o item antes."

  Cenário: Retirar e incluir o mesmo qualificador reaproveita o item
    Quando reenvio o item "1.79.2" sem identificador com a mesma regra
    Então o mapeamento de 2231 tem 2 itens, todos ativos

  Cenário: Recusas da reativação e da inativação
    Quando reativo o mapeamento de 2231
    Então recebo a mensagem "O mapeamento já está ativo."
    Dado o mapeamento de 2231 inativado
    E o sistema "SIS19" inativado
    Quando reativo o mapeamento de 2231
    Então recebo a mensagem "Sistema de origem inexistente ou inativo"
    Dado o sistema "SIS19" reativado
    E o exercício 2231 fechado
    Quando reativo o mapeamento de 2231
    Então recebo a mensagem "fechado"

  Cenário: Inativar em exercício fechado é recusado e a prévia não aparece
    Dado o exercício 2231 fechado
    Quando abro a prévia de inativação do mapeamento de 2231
    Então a prévia não aparece
    Quando inativo o mapeamento de 2231 confirmando
    Então recebo a mensagem "fechado"

  Cenário: Trocar o qualificador ou inativar o item pedem confirmação; mapeamento inativo não
    Quando troco pela tela o item "1.79.2" para "1.79.4" com a regra "Natureza começa com '2'" sem confirmar
    Então a tela pede a confirmação "A inativação dos itens remove, na próxima execução da carga, 1 lançamentos automáticos de 2231. Confirme a inativação."
    Quando inativo pela tela o item "1.79.2" sem confirmar
    Então a tela pede a confirmação "A inativação dos itens remove, na próxima execução da carga, 1 lançamentos automáticos de 2231. Confirme a inativação."

  Cenário: Prévia conta só os automáticos ativos do exercício, no singular
    Dado os lançamentos automáticos do qualificador "1.79.1" inativados
    Quando abro a prévia de inativação do mapeamento de 2231
    Então a prévia diz "1 lançamento automático de 2231 será removido na próxima execução."

  Cenário: Só quem reativa mapeamento reativa; o formulário do inativo abre
    Dado o mapeamento de 2231 inativado
    Quando abro o formulário de edição do mapeamento de 2231
    Então o formulário abre com os 2 itens inativos
    Quando um usuário só de consulta reativa o mapeamento de 2231
    Então a reativação é recusada por permissão

  Cenário: Combo mantém a folha do item e ignora automático e manual inativo
    Dado a folha "1.79.2" com um lançamento manual ativo em 2231
    E a folha "1.79.5" com um lançamento manual inativo em 2231
    Quando abro o formulário de edição do mapeamento de 2231
    Então o combo oferece "1.79.2" e "1.79.5"

  Cenário: Item inativo não entra na sobreposição da conferência
    Quando confiro o item "1.79.1" com outro item inativo de mesma regra
    Então a conferência não aponta sobreposição
