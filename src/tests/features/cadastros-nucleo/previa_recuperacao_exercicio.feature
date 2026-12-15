# language: pt
Funcionalidade: Prévias do exercício e recuperação na reabertura (cadastros-nucleo R37)
  Fechar grava a data; abrir, fechar e reabrir têm prévia sem gravar; reabrir
  cria uma recuperação que reexecuta as fontes de lançamento desde o
  fechamento. Ilhas 2175/2176, ramo 1.975, sistema SIS75.

  Cenário: Fechamento grava a data e a prévia mostra a última movimentação
    Dado o exercício 2175 com um lançamento em 10/05/2175 e uma linha pendente na automação
    E um lançamento inativo em 20/06/2175
    Quando consulto a prévia do fechamento de 2175
    Então a prévia mostra 1 linha pendente e o último lançamento em 10/05/2175
    E fechar 2175 em 15/03/2176 grava a data do fechamento 15/03/2176

  Cenário: Prévia da abertura igual ao relatório gravado
    Dado o plano de 2175 com uma rubrica inativa usada por um item do mapeamento "Mapeamento 2175"
    E um item inativo no mapeamento "Mapeamento 2175"
    E um cenário de previsão ativo com ano-base 2176
    Quando consulto a prévia da abertura de 2176 a partir de 2175
    Então a prévia lista o mapeamento com a descrição "Mapeamento 2176"
    E a prévia lista um item não copiado com o motivo "rubrica inativa na origem"
    E a prévia conta 1 cenário re-apontado
    E abrir 2176 grava no evento o mesmo relatório da prévia
    E o mapeamento copiado para 2176 tem a descrição "Mapeamento 2176"

  Cenário: Prévia da abertura valida como a abertura
    Dado o plano de 2175 com uma rubrica inativa usada por um item do mapeamento "Mapeamento 2175"
    E o exercício 2176 já com plano
    Quando consulto a prévia da abertura de 2176 a partir de 2175
    Então a prévia é recusada com a mesma mensagem da abertura

  Cenário: Prévia da reabertura acusa termo alterado e regra inválida
    Dado o mapeamento de 2175 com um item que usa o termo "Natureza BDD75" e outro que usa o termo "Fonte BDD75"
    E 2175 fechado em 15/03/2176
    E o termo "Natureza BDD75" alterado em 15/03/2176
    E o termo "Fonte BDD75" inativado em 20/03/2176
    Quando consulto a prévia da reabertura de 2175
    Então a prévia lista o termo "Natureza BDD75" com 1 item afetado
    E a prévia lista o termo "Fonte BDD75" como inativo
    E a prévia lista 1 item com regra inválida

  Cenário: Reabrir cria recuperação pendente e executar reexecuta as fontes
    Dado a fonte de lançamento "Fonte BDD75" ativa
    E a fonte de lançamento "Fonte BDD75 inativa" inativada
    E 2175 fechado em 15/03/2176
    Quando reabro 2175 em 01/07/2176 com o motivo "Ajuste tardio"
    Então existe uma recuperação Pendente de 2175 desde 15/03/2176
    Quando executo a recuperação de 2175
    Então a fonte "Fonte BDD75" foi executada nas janelas 15/03/2176–12/06/2176 e 13/06/2176–01/07/2176
    E toda fonte de lançamento ativa foi executada
    E a recuperação de 2175 fica Concluída com o resumo das execuções

  Cenário: Recuperação com falha fica em erro e pode ser repetida
    Dado a fonte de lançamento "Fonte BDD75" ativa
    E 2175 fechado em 15/03/2176
    E 2175 reaberto em 01/07/2176
    E a fonte "Fonte BDD75" falhando
    Quando executo a recuperação de 2175
    Então a recuperação de 2175 fica Erro com "Fonte BDD75" no resumo
    Quando a fonte "Fonte BDD75" volta a funcionar e executo a recuperação de 2175
    Então a recuperação de 2175 fica Concluída com o resumo das execuções
    E executar de novo a recuperação de 2175 é recusado com "já foi concluída"
