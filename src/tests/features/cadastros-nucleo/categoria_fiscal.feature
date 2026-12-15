# language: pt
Funcionalidade: Categoria fiscal do qualificador, herdada pela árvore
  Spec `cadastros-nucleo` R15: a marcação é opcional e vale para os
  descendentes; a categoria resolvida é a do próprio nó ou a do ancestral
  marcado MAIS PRÓXIMO.

  O ramo de teste nasce em "2.7", sob a raiz de DESPESA: as metas fiscais só
  olham despesa, e uma raiz inventada não passaria pelo `tipo_fluxo`.

  Cenário: Folha sem marcação herda do bloco
    Dado o bloco "2.7" marcado como "EDUCACAO"
    E a folha "2.7.1" sem marcação sob "2.7"
    Quando consulto a categoria resolvida de "2.7.1"
    Então a categoria é "EDUCACAO"

  Cenário: Marcação própria vence a herdada
    Dado o bloco "2.7" marcado como "SAUDE"
    E a folha "2.7.1" marcada como "EDUCACAO" sob "2.7"
    Quando consulto a categoria resolvida de "2.7.1"
    Então a categoria é "EDUCACAO"

  Cenário: Ancestral mais próximo vence o mais distante
    Dado o bloco "2.7" marcado como "SAUDE"
    E o bloco "2.7.1" marcado como "EDUCACAO" sob "2.7"
    E a folha "2.7.1.1" sem marcação sob "2.7.1"
    Quando consulto a categoria resolvida de "2.7.1.1"
    Então a categoria é "EDUCACAO"

  Cenário: Ramo sem marcação alguma não tem categoria
    Dado o bloco "2.7" sem marcação
    E a folha "2.7.1" sem marcação sob "2.7"
    Quando consulto a categoria resolvida de "2.7.1"
    Então não há categoria

  Cenário: Mudar a marcação do bloco muda a categoria da subárvore
    # Prova que a categoria resolvida NÃO foi persistida: se fosse coluna
    # gravada, mudar a marcação do bloco a deixaria desatualizada até alguém
    # repropagar. (O pai não muda mais na edição — R18.)
    Dado o bloco "2.7" marcado como "EDUCACAO"
    E a folha "2.7.1" sem marcação sob "2.7"
    Quando altero a marcação do bloco "2.7" para "SAUDE"
    E consulto a categoria resolvida de "2.7.1" de novo
    Então a categoria é "SAUDE"

  Cenário: Reapontar o pai muda a categoria da subárvore
    # R15/R18: o pai não muda na edição — a recusa mantém a categoria
    Dado o bloco "2.7" marcado como "EDUCACAO"
    E o bloco "2.8" marcado como "SAUDE"
    E a folha "2.7.1" sem marcação sob "2.7"
    Quando tento editar "2.7.1" informando o pai "2.8"
    Então recebo a recusa "O qualificador pai não pode ser alterado."
    E a categoria resolvida de "2.7.1" é "EDUCACAO"

  Cenário: Marcação é permitida em nó com filhos
    # Exceção DELIBERADA ao "só folha" dos R12–R14: marcar o bloco e deixar as
    # folhas herdarem é justamente o propósito da regra.
    Dado o bloco "2.7" sem marcação
    E a folha "2.7.1" sem marcação sob "2.7"
    Quando marco "2.7" como "EDUCACAO"
    Então a marcação é aceita
    E a categoria resolvida de "2.7.1" é "EDUCACAO"
