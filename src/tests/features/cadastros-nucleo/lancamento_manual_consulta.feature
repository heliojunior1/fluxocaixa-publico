# language: pt
Funcionalidade: Lançamento manual endurecido e consulta (cadastros-nucleo R2/R41)
  Ilha 2157, ramo 1.957.

  Contexto:
    Dado o plano de 2157 com o agrupador "1.957", as folhas "1.957.1" e "1.957.2" e a folha inativa "1.957.9"

  Cenário: Origem vem da operação
    Quando incluo um lançamento manual em "1.957.1" enviando a origem "Importado"
    Então o lançamento é gravado com a origem "Manual"
    Quando edito esse lançamento enviando a origem "Automático"
    Então o lançamento continua com a origem "Manual"

  Cenário: Data muda dentro do exercício e não para outro
    Dado um lançamento manual em "1.957.1" em 10/07/2157
    Quando edito o lançamento para 11/07/2157
    Então o lançamento passa a ter a data 11/07/2157
    Quando edito o lançamento para 10/01/2158
    Então recebo a mensagem "A data do lançamento só pode ser alterada dentro do mesmo exercício (2157). Para mudar de exercício, inative o lançamento e inclua outro."

  Cenário: Lançamento inativo não é editado e reinativar só regrava
    Dado um lançamento manual em "1.957.1" em 10/07/2157
    E o lançamento inativado
    Quando edito o lançamento para 11/07/2157
    Então recebo a mensagem "Não é possível editar um lançamento inativo."
    Quando inativo o lançamento de novo
    Então a inativação é aceita e o lançamento segue inativo

  Cenário: Conta é obrigatória no lançamento manual
    Quando incluo um lançamento manual em "1.957.1" sem conta
    Então recebo a mensagem "O campo conta bancária é obrigatório."

  Cenário: Filtro de situação
    Dado um lançamento manual em "1.957.1" em 10/07/2157
    E um lançamento manual em "1.957.1" em 12/07/2157 inativado
    Quando consulto 2157 com situação "inativo"
    Então a consulta traz 1 lançamento
    Quando consulto 2157 com situação "todos"
    Então a consulta traz 2 lançamentos

  Cenário: Qualificador filtra exatamente o nó escolhido
    Dado um lançamento manual em "1.957.1" em 10/07/2157
    E um lançamento manual em "1.957.2" em 11/07/2157
    Quando consulto 2157 filtrando pelo qualificador "1.957"
    Então a consulta traz 0 lançamentos
    Quando consulto 2157 filtrando pelo qualificador "1.957.1"
    Então a consulta traz 1 lançamento

  Cenário: Qualificadores do período com sufixo de inativo e ações conforme o lançamento
    Dado um lançamento manual em "1.957.1" em 10/07/2157
    E um lançamento importado em "1.957.2" em 11/07/2157
    Quando abro a consulta pela tela no período de 2157
    Então o filtro de qualificador oferece "1.957 - BDD57 bloco" e "1.957.9 - BDD57 1.957.9 (inativo)"
    E o lançamento manual tem editar e inativar
    E o lançamento importado tem só visualizar
    E a confirmação de inativação avisa que não há reativação

  Cenário: Quem não altera vê o olho
    Dado um lançamento manual em "1.957.1" em 10/07/2157
    Quando um usuário de consulta abre a consulta pela tela no período de 2157
    Então o lançamento manual tem só visualizar
    E a lixeira aparece esmaecida

  Cenário: Depois de gravar volta à mesma consulta com aviso
    Dado um lançamento manual em "1.957.1" em 10/07/2157
    Quando inativo o lançamento pela tela vindo da consulta de 2157
    Então volto à consulta de 2157 com o aviso "Lançamento inativado com sucesso."

  Cenário: Ano sem plano próprio usa o plano que vale para ele
    Dado que só 2157 tem plano
    Quando abro a consulta pela tela no período de 2158
    Então o filtro de qualificador oferece "1.957.1 - BDD57 1.957.1" e "1.957.9 - BDD57 1.957.9 (inativo)"

  Cenário: Ordenação pelo código do qualificador e desempate pela ordem de cadastro
    Dado um lançamento manual em "1.957.2" em 10/07/2157
    E um lançamento manual em "1.957.1" em 10/07/2157
    Quando consulto 2157 ordenando por "seq_qualificador" crescente
    Então o primeiro é o de "1.957.1"
    Quando consulto 2157 ordenando por "dat_lancamento" crescente
    Então o primeiro é o de "1.957.2"

  Cenário: Edição checa inativo antes da origem
    Dado um lançamento importado em "1.957.2" em 11/07/2157
    E o lançamento importado inativado
    Quando edito o lançamento importado
    Então recebo a mensagem "Não é possível editar um lançamento inativo."

  Cenário: Mensagens de campo obrigatório e conta inexistente
    Quando incluo pela tela sem a data
    Então a tela mostra o erro "O campo data é obrigatório."
    Quando incluo um lançamento manual em "1.957.1" com conta inexistente
    Então recebo a mensagem "Conta não encontrada."

  Cenário: Editar pela tela avisa o sucesso e o detalhe inativo tem título próprio
    Dado um lançamento manual em "1.957.1" em 10/07/2157
    Quando edito o lançamento pela tela para o valor "25.00"
    Então a tela mostra o aviso "Lançamento atualizado com sucesso."
    Quando o lançamento é inativado e abro o detalhe
    Então o título é "Visualizar Lançamento Inativo"

  Cenário: Inativar o último da última página mostra a última página que existe
    Dado 21 lançamentos manuais em "1.957.1" em 2157
    Quando inativo pela tela o último da página 2 de 2157
    Então a consulta mostra a página 1 com 20 lançamentos
