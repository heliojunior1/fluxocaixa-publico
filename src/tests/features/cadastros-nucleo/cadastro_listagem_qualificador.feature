# language: pt
Funcionalidade: Cadastro e listagem de qualificador (cadastros-nucleo R3/R30/R40)
  Código do filho com um segmento, candidatas à herança de qualquer exercício
  anterior (uma por identidade), busca, situação, indicadores e ordem
  numérica. Ilhas 2189–2192, ramos 1.990 e 1.991.

  Cenário: Filho com mais de um segmento é recusado
    Dado o qualificador "1.991" de 2190
    Quando cadastro o filho "1.991.3.4" sob "1.991" em 2190
    Então recebo a mensagem "O código do filho deve ser o do pai mais um segmento (1.991.N)"

  Cenário: Editar só a descrição de nó legado é aceito
    Dado o qualificador "1.991" de 2190
    E o nó legado "1.991.3.4" sob "1.991" em 2190
    Quando altero só a descrição de "1.991.3.4" para "Legado BDD90 corrigido"
    Então a alteração é aceita

  Cenário: Candidatas de qualquer exercício anterior, uma por identidade
    Dado a rubrica "1.990.1" em 2190 e a mesma identidade como "1.990.1" em 2191
    E a rubrica extinta "1.990.5" só em 2189
    Quando listo as candidatas à herança para 2192
    Então as candidatas trazem "1.990.1" de 2191 e não a de 2190
    E as candidatas trazem a extinta "1.990.5" de 2189

  Cenário: Busca e filtro de situação
    Dado em 2190 os qualificadores "1.990.1 Receita Busca BDD", "1.990.2 Outra BDD90" e o inativo "1.990.3 Receita Busca BDD Inativa"
    Quando busco "busca bdd" com situação "todos" em 2190
    Então a lista traz "1.990.1" e "1.990.3"
    Quando busco "busca" com situação "inativo" em 2190
    Então a lista traz só "1.990.3"

  Cenário: Busca acentuada não diferencia maiúsculas
    Dado em 2190 os qualificadores "1.990.1 RECEITA TRIBUTÁRIA BDD", "1.990.2 Outra BDD90" e o inativo "1.990.3 Receita Busca BDD Inativa"
    Quando busco "tributária" com situação "ativo" em 2190
    Então a lista traz só "1.990.1"
    Quando busco "%" com situação "todos" em 2190
    Então a lista vem vazia

  Cenário: Indicadores por linha
    Dado em 2190 os qualificadores "1.990.1 Receita Busca BDD", "1.990.2 Outra BDD90" e o inativo "1.990.3 Receita Busca BDD Inativa"
    E "1.990.1" com lançamento ativo e "1.990.2" com item de mapeamento ativo
    Quando busco "" com situação "ativo" em 2190
    Então "1.990.1" indica lançamento e não indica item
    E "1.990.2" indica item e não indica lançamento

  Cenário: Ordem numérica
    Dado os filhos "1.990.10", "1.990.2" e "1.990.1" de "1.990" em 2190
    Então os filhos de "1.990" vêm na ordem "1.990.1", "1.990.2", "1.990.10"
