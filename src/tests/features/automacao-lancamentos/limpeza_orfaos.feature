# language: pt
Funcionalidade: Limpeza de lançamentos automáticos órfãos (automacao-lancamentos R39–R40)
  Change limpar-lancamentos-automaticos-orfaos — porte da referência.
  A cada processamento, os lançamentos automáticos do escopo (exercício +
  sistema de origem) cujo qualificador não tem item ativo em mapeamento ativo
  são removidos, as linhas da staging voltam a pendente e fica uma linha de
  rastro "Limpeza" por qualificador. Manual e importado nunca são tocados.

  Contexto:
    Dado um mapeamento de 2221 do "SIS18" com os itens "7.18.1" "Natureza começa com '1'" e "7.18.2" "Natureza começa com '2'"
    E linhas pendentes de 2221 do "SIS18" com as naturezas "11" e "22"
    E o mapeamento de 2221 processado com 2 lançamentos automáticos

  Cenário: Item retirado tem os automáticos removidos com rastro por qualificador
    Quando retiro do mapeamento de 2221 o item "7.18.2"
    E processo o mapeamento de 2221
    Então não há lançamento automático do qualificador "7.18.2" em 2221
    E há 1 lançamento automático do qualificador "7.18.1" em 2221
    E há uma execução de limpeza do qualificador "7.18.2" com 1 removido
    E a linha de natureza "22" de 2221 está pendente

  Cenário: Trocar o qualificador do item leva os lançamentos ao novo
    Quando troco no mapeamento de 2221 o qualificador do item "7.18.2" para "7.18.3"
    E processo o mapeamento de 2221
    Então não há lançamento automático do qualificador "7.18.2" em 2221
    E há 1 lançamento automático do qualificador "7.18.3" em 2221

  Cenário: Mapeamento inativado tem todos os automáticos removidos no disparo do sistema
    Quando inativo o mapeamento de 2221
    E disparo o processamento do sistema "SIS18"
    Então não há lançamento automático do qualificador "7.18.1" em 2221
    E não há lançamento automático do qualificador "7.18.2" em 2221
    E há uma execução de limpeza do qualificador "7.18.1" com 1 removido

  Cenário: Manual, outro exercício e outro sistema ficam intactos
    Dado um lançamento manual do qualificador "7.18.2" em 2221
    E um mapeamento de 2222 do "SIS18" com o item "7.18.2" processado com 1 lançamento
    E um mapeamento de 2221 do "SIS18B" com o item "7.18.2" processado com 1 lançamento
    Quando retiro do mapeamento de 2221 o item "7.18.2"
    E processo o mapeamento de 2221
    Então não há lançamento automático do qualificador "7.18.2" em 2221 do "SIS18"
    E o lançamento manual do qualificador "7.18.2" continua ativo
    E há 1 lançamento automático do qualificador "7.18.2" em 2222
    E há 1 lançamento automático do qualificador "7.18.2" em 2221 do "SIS18B"

  Cenário: Exercício fechado não é limpo
    Dado o mapeamento de 2221 inativado e o exercício 2221 fechado
    Quando disparo o processamento do sistema "SIS18"
    Então há 1 lançamento automático do qualificador "7.18.2" em 2221

  Cenário: A tela de execuções mostra a limpeza
    Quando retiro do mapeamento de 2221 o item "7.18.2"
    E processo o mapeamento de 2221
    E abro a tela de execuções
    Então a tela mostra "Limpeza de item inativo" com o qualificador "7.18.2"

  Cenário: Automático inativo também é limpo, em fatias
    Dado os lançamentos automáticos do qualificador "7.18.2" em 2221 inativados
    E a limpeza devolvendo as linhas em fatias de 1
    Quando retiro do mapeamento de 2221 o item "7.18.2"
    E processo o mapeamento de 2221
    Então não há lançamento automático do qualificador "7.18.2" em 2221
    E a linha de natureza "22" de 2221 está pendente

  Cenário: Sem mapeamento ativo o rastro vai para o mapeamento mais recente do escopo
    Quando inativo o mapeamento de 2221
    E disparo o processamento do sistema "SIS18"
    Então a execução de limpeza do qualificador "7.18.2" está no mapeamento de 2221

  Cenário: Falha na limpeza de um exercício não impede o processamento dos outros mapeamentos
    Dado um mapeamento de 2222 do "SIS18" com o item "7.18.2" processado com 1 lançamento
    E o mapeamento de 2221 inativado
    E uma linha pendente de 2222 do "SIS18" com a natureza "23"
    E a limpeza dos exercícios sem mapeamento falhando
    Quando disparo o processamento do sistema "SIS18"
    Então há 2 lançamento automático do qualificador "7.18.2" em 2222
