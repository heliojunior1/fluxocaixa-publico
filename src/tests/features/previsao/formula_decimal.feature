# language: pt
Funcionalidade: Avaliador de fórmula restrito em decimal e cadastro validado (previsao R35)
  Regras portadas da implementação de referência (change
  alinhar-avaliador-e-cadastro-de-formula-a-referencia).
  Ilhas 2153/2154, ramo 1.954, parâmetro global ipca_bdd54.

  Cenário: Cálculo em decimal com arredondamento comercial
    Quando avalio "base * 1.005" com base "100.10"
    Então o resultado é "100.60"

  Esquema do Cenário: Potência e expoente como a referência
    Quando avalio "<expressao>" com base "2"
    Então o resultado é "<valor>"

    Exemplos:
      | expressao     | valor   |
      | 2 ^ 3 ^ 2     | 512.00  |
      | -2 ^ 2        | -4.00   |
      | 0 ^ 0         | 1.00    |
      | 4 ^ 0.5       | 2.00    |
      | base ^ -1     | 0.50    |

  Esquema do Cenário: Linguagem restrita
    Quando valido a expressão "<expressao>"
    Então a validação recusa com "<trecho>"

    Exemplos:
      | expressao       | trecho                                                    |
      | max(base, 1)    | chamada de função ou acesso a membro não é permitido: 'max(base, 1)' |
      | base.real       | chamada de função ou acesso a membro não é permitido: 'base.real' |
      | base ** 2       | posição 7: símbolo '*' não permitido                       |
      | base * ipca,5   | posição 12: símbolo ',' não permitido (use ponto como separador decimal) |
      | base # 2        | símbolo '#' não permitido                                  |
      | 5. * base       | número inválido '5.'                                       |

  Cenário: Limites de tamanho e profundidade
    Quando valido uma expressão com 4001 caracteres
    Então a validação recusa com "A expressão da fórmula deve ter no máximo 4000 caracteres."
    Quando valido uma expressão com 51 níveis de parênteses
    Então a validação recusa com "aninhamento demais (máximo 50 níveis)"

  Cenário: Potência sem resultado real é recusada na avaliação
    Quando tento avaliar "(0 - 8) ^ 0.5" com base "1"
    Então recebo a mensagem "potência sem resultado real ao avaliar a fórmula"

  Cenário: Divisão por zero vira lacuna
    Dado a folha "1.954.1" de 2154 com lançamentos em 2153
    E o parâmetro global "ipca_bdd54"
    E a fórmula de biblioteca "base / (ipca_bdd54 - 0.1)" na folha "1.954.1"
    E um cenário "Cenário BDD54" com a folha "1.954.1" marcada com fórmula e ipca_bdd54 = "0.1"
    Quando executo o cenário "Cenário BDD54"
    Então a folha "1.954.1" fica como lacuna citando "divisão por zero ao avaliar a fórmula"

  Cenário: Variável desconhecida é recusada na gravação
    Dado a folha "1.954.1" de 2154 com lançamentos em 2153
    Quando cadastro na biblioteca a fórmula "Fórmula BDD54" com a expressão "base * fator_inexistente_bdd54" para "1.954.1"
    Então recebo a mensagem "A variável fator_inexistente_bdd54 não é a base nem parâmetro global ativo. Cadastre o parâmetro antes de usá-lo na fórmula."

  Cenário: Cadastro valida qualificador e nome
    Dado a folha "1.954.1" de 2154 com lançamentos em 2153
    Quando cadastro na biblioteca a fórmula "" com a expressão "base * 2" para "1.954.1"
    Então recebo a mensagem "O nome da fórmula é obrigatório."
    Quando cadastro na biblioteca a fórmula "Fórmula BDD54" com a expressão "base * 2" para "1.954"
    Então recebo a mensagem "A fórmula só se aplica a qualificador folha."

  Cenário: Uma fórmula por qualificador em qualquer situação, reativada pela edição
    Dado a folha "1.954.1" de 2154 com lançamentos em 2153
    E a fórmula de biblioteca "base * 2" na folha "1.954.1"
    E a fórmula da folha "1.954.1" inativada
    Quando cadastro na biblioteca a fórmula "Outra BDD54" com a expressão "base * 3" para "1.954.1"
    Então recebo a mensagem "Já existe fórmula cadastrada para a rubrica 1.954.1 de 2154 ("Fórmula BDD54", inativa): altere a existente."
    Quando reativo pela edição a fórmula da folha "1.954.1"
    Então a fórmula da folha "1.954.1" está ativa

  Cenário: Nome repetido é aceito e o qualificador pode ser trocado
    Dado a folha "1.954.1" de 2154 com lançamentos em 2153
    E a folha "1.954.2" de 2154 com lançamentos em 2153
    E a fórmula de biblioteca "base * 2" na folha "1.954.1"
    Quando cadastro na biblioteca a fórmula "Fórmula BDD54" com a expressão "base * 3" para "1.954.2"
    Então a fórmula é gravada
    Quando troco o qualificador da fórmula da folha "1.954.2" para "1.954.1"
    Então recebo a mensagem "Já existe fórmula cadastrada para a rubrica 1.954.1 de 2154."

  Cenário: Edição e inativação avisam os cenários afetados
    Dado a folha "1.954.1" de 2154 com lançamentos em 2153
    E o parâmetro global "ipca_bdd54"
    E a fórmula de biblioteca "base * 2" na folha "1.954.1"
    E um cenário "Cenário BDD54" com a folha "1.954.1" marcada com fórmula e ipca_bdd54 = "0.1"
    Quando altero a expressão da fórmula da folha "1.954.1" para "base * 3" sem confirmar
    Então recebo um pedido de confirmação citando "Cenário BDD54"
    Quando altero a expressão da fórmula da folha "1.954.1" para "base * 3" confirmando
    Então a fórmula da folha "1.954.1" é "base * 3"
    Quando inativo a fórmula da folha "1.954.1" sem confirmar
    Então recebo um pedido de confirmação citando "Cenário BDD54"

  Cenário: Prévia por qualificador com erro único e base padrão do ano anterior
    Dado a folha "1.954.1" de 2154 com lançamentos em 2153
    E o parâmetro global "ipca_bdd54"
    Quando peço a prévia de "base * (1 + ipca_bdd54)" para "1.954.1" sem cenário
    Então a prévia não traz meses e diz "Fórmula não pôde ser avaliada: parâmetro ipca_bdd54 sem valor no cenário."
    Quando peço a prévia de "base * 2" para "1.954.1" sem cenário
    Então o valor de janeiro da prévia é o dobro da base
