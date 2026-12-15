# language: pt
Funcionalidade: Rastro e filtros das execuções de mapeamento (automacao-lancamentos R50–R51)
  Change enriquecer-rastro-e-filtrar-execucoes. A execução guarda o exercício e
  o tipo (INCREMENTAL, LIMPEZA, RECONSTRUCAO, RECUPERACAO, CONFERENCIA); a tela
  filtra por exercício, sistema, tipo e situação. Ilhas 2261/2262, sistemas SIS22/SIS22B.

  Contexto:
    Dado que estou autenticado como administrador na tela de execuções
    E execuções de mapeamento em 2261 do "SIS22" e em 2262 do "SIS22B"

  Cenário: O processamento grava o exercício e o tipo INCREMENTAL
    Então a execução de 2261 tem o tipo "INCREMENTAL" e o exercício 2261

  Cenário: Durante uma recuperação do exercício o tipo é RECUPERACAO
    Dado uma recuperação em execução para 2261
    Quando processo de novo o mapeamento de 2261
    Então a última execução de 2261 tem o tipo "RECUPERACAO"

  Cenário: A tela filtra por exercício, sistema, tipo e situação
    Quando filtro a tela pelo exercício 2261
    Então a tela mostra só execuções de 2261
    Quando filtro a tela pelo sistema "SIS22B"
    Então a tela mostra só execuções de 2262
    Quando filtro a tela pelo tipo "LIMPEZA"
    Então a tela não mostra execuções das ilhas
    Quando filtro a tela pela situação "SUCESSO" e o exercício 2262
    Então a tela mostra só execuções de 2262

  Cenário: Tipo inválido e aviso de limite
    Quando filtro a tela pelo tipo "XYZ"
    Então a tela recusa com "Tipo de execução inválido: XYZ."
    Dado o limite da tela de execuções em 1
    Quando processo de novo o mapeamento de 2261
    E filtro a tela pelo exercício 2261
    Então a tela avisa que exibe só as execuções mais recentes

  # --- cenários da revisão -------------------------------------------------------

  Esquema do Cenário: Recuperação de outro exercício ou fora de execução não muda o tipo
    Dado uma recuperação na situação "<situacao>" para <ano>
    Quando processo de novo o mapeamento de 2261
    Então a última execução de 2261 tem o tipo "INCREMENTAL"

    Exemplos:
      | situacao | ano  |
      | E        | 2262 |
      | C        | 2261 |
      | P        | 2261 |

  Cenário: A limpeza grava o exercício do escopo
    Quando retiro o item do mapeamento de 2261 e processo de novo
    Então a execução de limpeza de 2261 tem o exercício 2261

  Cenário: Situação sozinha filtra e situação desconhecida é ignorada
    Quando filtro a tela pela situação "SEM_DADOS"
    Então a tela não mostra execuções das ilhas
    Quando filtro a tela pela situação "SUCESSO"
    Então a tela mostra execuções de 2261 e 2262
    Quando filtro a tela pela situação "QUALQUER"
    Então a tela mostra execuções de 2261 e 2262

  Cenário: O limite corta a lista, mais recentes primeiro, com o rótulo do tipo
    Dado o limite da tela de execuções em 1
    Quando processo de novo o mapeamento de 2261
    E filtro a tela pelo exercício 2261
    Então a tela mostra 1 execução, a mais recente de 2261
    E a tela mostra o rótulo "Processamento"
    E a tela avisa "Exibindo só as 1 execuções mais recentes deste filtro."

  Cenário: Filtros numéricos inválidos voltam para a tela
    Quando abro a tela com o exercício "99999999999999999999"
    Então a tela recusa com "Exercício inválido para o filtro."
    Quando abro a tela com o exercício "abc"
    Então a tela volta para as execuções com uma mensagem
