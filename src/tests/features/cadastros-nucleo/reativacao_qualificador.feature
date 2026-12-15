# language: pt
Funcionalidade: Reativação de qualificador (cadastros-nucleo R39)
  Reativar religa os itens elegíveis da última inativação; manuais e
  importados continuam inativos; automáticos voltam pelo processamento.
  Ilha 2187, ramos 1.987 e 8.987, sistemas SIS87/SIS87B.

  Cenário: Prévia e reativação religando os itens elegíveis
    Dado o qualificador "1.987.1" com um item válido, um item cuja regra vai deixar de valer e 1 lançamento manual
    E o qualificador "1.987.1" inativado
    E a regra do segundo item deixou de ser válida
    Quando consulto a prévia da reativação de "1.987.1"
    Então a prévia mostra 1 item a religar e 1 de fora com o motivo "regra inválida"
    Quando reativo "1.987.1" religando os itens
    Então "1.987.1" fica ativo com 1 item ativo sem marco de execução e o outro inativo
    E o lançamento manual de "1.987.1" continua inativo
    E o registro da inativação de "1.987.1" guarda a reativação

  Cenário: Reativar sem religar
    Dado o qualificador "1.987.1" com um item válido, um item cuja regra vai deixar de valer e 1 lançamento manual
    E o qualificador "1.987.1" inativado
    Quando reativo "1.987.1" sem religar os itens
    Então "1.987.1" fica ativo sem nenhum item ativo

  Cenário: Raiz sem pai é reativada
    Dado a raiz "8.987" inativada
    Quando reativo "8.987" religando os itens
    Então "8.987" fica ativo

  Esquema do Cenário: Recusas
    Dado o qualificador "1.987.1" com um item válido, um item cuja regra vai deixar de valer e 1 lançamento manual
    E o qualificador "1.987.1" inativado
    E <situacao>
    Quando reativo "1.987.1" religando os itens
    Então recebo a mensagem "<mensagem>"

    Exemplos:
      | situacao                                    | mensagem                                              |
      | o qualificador "1.987.1" já reativado       | O qualificador já está ativo.                         |
      | o pai "1.987" inativado                     | Não é possível reativar um qualificador cujo pai está inativo. |
      | outro "1.987.1" ativo em 2187               | Já existe qualificador ativo com o código 1.987.1 no exercício 2187. |
      | outro ativo em 2187 com a mesma identidade  | Outro qualificador ativo do exercício 2187 já usa a identidade desta rubrica. |
      | o exercício 2187 fechado                    | 2187 está fechado                                     |
      | outro com a mesma descrição ativo em 2187   | Já existe qualificador ativo com esta descrição no exercício 2187. |

  Cenário: Automático volta pelo processamento
    Dado o qualificador "1.987.1" com 1 item e 1 lançamento automático gerado pelo processamento
    E o qualificador "1.987.1" inativado
    Quando consulto a prévia da reativação de "1.987.1"
    Então a prévia conta 1 automático que volta e 0 sem item
    Quando reativo "1.987.1" religando os itens e processo o mapeamento
    Então há 1 lançamento automático ativo em "1.987.1"

  Cenário: Automático cujo item fica de fora não é prometido
    Dado o qualificador "1.987.1" com 1 item e 1 lançamento automático gerado pelo processamento
    E o qualificador "1.987.1" inativado
    E o mapeamento do item inativado
    Quando consulto a prévia da reativação de "1.987.1"
    Então a prévia conta 0 automático que volta e 1 sem item

  Cenário: Pai folha com vínculos passa os vínculos ao filho reativado
    Dado o qualificador "1.987.1" com um item válido, um item cuja regra vai deixar de valer e 1 lançamento manual
    E o qualificador "1.987.1" inativado
    E o pai "1.987" recebeu 2 lançamentos e 1 item de mapeamento
    Quando consulto a prévia da reativação de "1.987.1"
    Então a prévia informa que "1.987" deixa de ser folha com 1 item e 2 lançamentos passando
    E a prévia deixa os itens de "1.987.1" de fora com o motivo "o qualificador recebeu o item do pai"
    Quando reativo "1.987.1" religando os itens
    Então os 2 lançamentos e o item de "1.987" passam a "1.987.1"
    E os itens próprios de "1.987.1" continuam inativos

  Cenário: Item do pai chega ao filho com o marco de execução
    Dado o qualificador "1.987.1" com um item válido, um item cuja regra vai deixar de valer e 1 lançamento manual
    E o qualificador "1.987.1" inativado
    E o pai "1.987" recebeu 2 lançamentos e 1 item de mapeamento já executado
    Quando reativo "1.987.1" religando os itens
    Então o item vindo de "1.987" mantém o marco de execução

  Cenário: Pai que tem outro filho ativo não transfere nada
    Dado o qualificador "1.987.1" com um item válido, um item cuja regra vai deixar de valer e 1 lançamento manual
    E o qualificador "1.987.1" inativado
    E o pai "1.987" tem outro filho ativo "1.987.2" e 1 lançamento próprio
    Quando consulto a prévia da reativação de "1.987.1"
    Então a prévia não fala do pai

  Cenário: Ano do pai fechado é recusado já na prévia
    Dado o qualificador "1.987.1" com um item válido, um item cuja regra vai deixar de valer e 1 lançamento manual
    E o qualificador "1.987.1" inativado
    E o pai "1.987" recebeu 2 lançamentos e 1 item de mapeamento
    E o exercício 2187 fechado
    Quando tento consultar a prévia da reativação de "1.987.1"
    Então recebo a mensagem "2187 está fechado"

  Cenário: A tela avisa o pai na faixa e a transferência no sucesso
    Dado o qualificador "1.987.1" com um item válido, um item cuja regra vai deixar de valer e 1 lançamento manual
    E o qualificador "1.987.1" inativado
    E o pai "1.987" recebeu 2 lançamentos e 1 item de mapeamento
    Quando abro a faixa de reativação de "1.987.1" pela tela
    Então a faixa avisa que "1.987" deixará de ser folha e não oferece a escolha de religar
    Quando confirmo a reativação pela tela
    Então vejo o aviso "Os itens de mapeamento e lançamentos ativos do pai foram transferidos para o filho."
