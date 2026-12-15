# language: pt
Funcionalidade: Conta de destino trazida pela linha (automacao-lancamentos R48, extracao-configuravel R28)
  Change conta-de-destino-pela-linha. Primeiro nível da conta do lançamento
  automático: banco, agência e conta trazidos pela própria linha da staging
  (só quando o layout da fonte mapeia a conta). Ilha 2242, sistema SIS21.

  Contexto:
    Dado um mapeamento de 2242 do "SIS21" com o item "1.81.1" "Natureza começa com '1'"
    E a conta "991/0991/991001" cadastrada

  Cenário: A conta da linha vence a da fonte e a Conta Única
    Dado a conta "991/0991/991002" configurada na fonte de "SIS21"
    E uma linha de 2242 com a conta "991/0991/991001"
    Quando processo o mapeamento de 2242
    Então o lançamento automático de 2242 está na conta "991/0991/991001"

  Cenário: Conta da linha não cadastrada é erro da linha, sem descer de nível
    Dado uma linha de 2242 com a conta "991/0991/991099"
    Quando processo o mapeamento de 2242
    Então a linha de 2242 está em erro com "Conta bancária 991/0991/991099 da linha não está cadastrada."
    E não há lançamento automático em 2242

  Cenário: Linha sem conta desce para a Conta Única
    Dado uma linha de 2242 sem conta
    Quando processo o mapeamento de 2242
    Então o lançamento automático de 2242 está na Conta Única

  Cenário: Sem o banco, agência e conta em dois bancos é ambígua
    Dado a conta "992/0991/991001" cadastrada
    E uma linha de 2242 com agência "0991" e conta "991001" sem banco
    Quando processo o mapeamento de 2242
    Então a linha de 2242 está em erro com "Conta bancária 0991/991001 da linha é ambígua: informe o banco no layout da fonte."

  Cenário: Conta da linha inativa na data do movimento
    Dado a conta "991/0991/991001" inativa desde 01/03/2242
    E uma linha de 2242 com a conta "991/0991/991001"
    Quando processo o mapeamento de 2242
    Então a linha de 2242 está em erro com "Conta bancária inativa desde 01/03/2242."

  Cenário: A staging só guarda a conta quando o layout a mapeia
    Quando gravo na staging uma linha extraída com conta "991/0991/991001" e o layout mapeando a conta
    Então a linha gravada tem a conta "991/0991/991001"
    Quando gravo na staging uma linha extraída com conta "991/0991/991001" e o layout sem a conta
    Então a linha gravada não tem conta

  # --- cenários da revisão -------------------------------------------------------

  Cenário: Com o banco na linha, a mesma agência e conta em outro banco não é ambígua
    Dado a conta "992/0991/991001" cadastrada
    E uma linha de 2242 com a conta "992/0991/991001"
    Quando processo o mapeamento de 2242
    Então o lançamento automático de 2242 está na conta "992/0991/991001"

  Esquema do Cenário: Só agência ou só conta desce de nível
    Dado uma linha de 2242 com agência "<agencia>" e conta "<conta>" sem banco
    Quando processo o mapeamento de 2242
    Então o lançamento automático de 2242 está na Conta Única

    Exemplos:
      | agencia | conta  |
      | 0991    |        |
      |         | 991001 |

  Esquema do Cenário: Casamento sem zeros à esquerda, formatação nem espaços
    Dado uma linha de 2242 com a conta "<linha>"
    Quando processo o mapeamento de 2242
    Então o lançamento automático de 2242 está na conta "991/0991/991001"

    Exemplos:
      | linha              |
      | 991/991/991001     |
      | 991/0991/99100-1   |
      | 991/ 0991 /991001  |
      | 991/0991/991001.0  |

  Cenário: Pela extração, a conta só é guardada com o opt-in do layout; nula na origem desce
    Quando extraio pela fonte de "SIS21" uma linha com a conta "991/0991/991001" e o layout mapeando a conta
    Então a linha gravada tem a conta "991/0991/991001"
    Quando extraio pela fonte de "SIS21" uma linha com a conta "991/0991/991001" e o layout sem a conta
    Então a linha gravada não tem conta
    Quando mapeio um item da origem com a conta nula e o layout mapeando a conta
    Então o item mapeado não traz conta

  Cenário: Conta da linha maior que a coluna é erro da linha na extração
    Quando extraio pela fonte de "SIS21" uma linha com conta de 40 caracteres e o layout mapeando a conta
    Então a execução da extração registra 1 erro de linha e nenhuma linha gravada

  Cenário: Layout com a conta e sem a agência é recusado
    Quando cadastro uma fonte de lançamento com layout mapeando a conta sem a agência
    Então o cadastro da fonte é recusado com "O layout que traz a conta da linha (num_conta) precisa mapear também a agência (num_agencia)."
