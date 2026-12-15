# language: pt
Funcionalidade: Reconstruir os lançamentos automáticos do exercício (automacao-lancamentos R52)
  Change reconstruir-lancamentos-do-exercicio — porte da referência. Os
  automáticos do exercício são apagados e refeitos a partir da staging; manuais
  e importados não são tocados. Ilhas 2271/2272, sistemas SIS23/SIS23B.

  Contexto:
    Dado que estou autenticado como administrador na tela de reconstrução
    E um mapeamento de 2271 do "SIS23" processado com 2 lançamentos automáticos
    E um lançamento manual do qualificador do mapeamento em 2271

  Cenário: Reconstruir refaz os automáticos a partir da staging e preserva o manual
    Dado um lançamento automático de 2271 adulterado para R$ 999,00
    E uma linha de 2271 do "SIS23" em erro
    Quando reconstruo o exercício 2271 confirmando
    Então há 3 lançamentos automáticos em 2271, todos de R$ 10,00
    E o lançamento manual de 2271 continua ativo
    E a última execução de 2271 tem o tipo "RECONSTRUCAO" e 2 removidos

  Cenário: Sem confirmação, com automáticos a apagar, pede confirmação com o impacto
    Quando reconstruo o exercício 2271 sem confirmar
    Então recebo o pedido "A reconstrução de 2271 apaga 2 lançamento(s) automático(s) e os refaz a partir de 2 linha(s) da staging."
    E há 2 lançamentos automáticos em 2271, todos de R$ 10,00

  Cenário: Exercício fechado não é reconstruído
    Dado o exercício 2271 fechado
    Quando reconstruo o exercício 2271 confirmando
    Então a reconstrução é recusada com "fechado"

  Cenário: Escopo sem mapeamento ativo tem os automáticos removidos
    Dado um mapeamento de 2271 do "SIS23B" processado com 2 lançamentos automáticos e depois inativado
    Quando reconstruo o exercício 2271 confirmando
    Então não há lançamento automático do "SIS23B" em 2271

  Cenário: Pela tela, prévia com o impacto e reconstrução confirmada
    Quando abro a prévia da reconstrução de 2271
    Então a prévia mostra "2 lançamento(s) automático(s) serão apagados e refeitos a partir de 2 linha(s) da staging"
    Quando confirmo a reconstrução de 2271 pela tela
    Então a tela informa "Reconstrução de 2271 concluída: 1 mapeamento(s) refeito(s)."

  Cenário: Quem não pode reconstruir não vê a prévia nem reconstrói
    Dado que estou autenticado como usuário só de consulta na tela de reconstrução
    Quando abro a prévia da reconstrução de 2271
    Então a prévia não aparece
    E o formulário de reconstrução não aparece
    Dado que estou autenticado como quem só processa mapeamentos
    Quando confirmo a reconstrução de 2271 pela tela
    Então a reconstrução é recusada por permissão

  # --- cenários da revisão -------------------------------------------------------

  Cenário: Outro exercício do mesmo sistema fica intacto
    Dado um mapeamento de 2272 do "SIS23" processado com 2 lançamentos automáticos
    E um lançamento automático de 2272 adulterado para R$ 999,00
    Quando reconstruo o exercício 2271 confirmando
    Então há um lançamento automático de 2272 de R$ 999,00

  Cenário: A limpeza da reconstrução não alcança outro exercício
    Dado um mapeamento de 2271 do "SIS23B" processado com 2 lançamentos automáticos e depois inativado
    E um mapeamento de 2272 do "SIS23B" processado com 2 lançamentos automáticos e depois inativado
    Quando reconstruo o exercício 2271 confirmando
    Então não há lançamento automático do "SIS23B" em 2271
    E há 2 lançamentos automáticos do "SIS23B" em 2272

  Cenário: O impacto conta os automáticos inativos e separa os só removidos
    Dado um lançamento automático de 2271 inativado
    E um mapeamento de 2271 do "SIS23B" processado com 2 lançamentos automáticos e depois inativado
    Quando abro a prévia da reconstrução de 2271
    Então a prévia mostra "4 lançamento(s) automático(s) serão apagados e refeitos a partir de 2 linha(s) da staging"
    E a prévia mostra "Destes, 2 lançamento(s) são de sistema sem mapeamento ativo no exercício"

  Cenário: Pela tela, sem confirmação, ano inválido e número visto desatualizado
    Quando envio a reconstrução de 2271 pela tela sem confirmar
    Então a tela volta para as execuções com "Confirme a reconstrução"
    Quando envio a reconstrução de 20000 pela tela confirmando
    Então a tela volta para as execuções com "Exercício inválido para a reconstrução."
    Quando envio a reconstrução de 2271 pela tela confirmando com 1 lançamento previsto
    Então a tela volta para as execuções com "Confirme a reconstrução"

  Cenário: Exercício fechado avisa na prévia
    Dado o exercício 2271 fechado
    Quando abro a prévia da reconstrução de 2271
    Então a prévia mostra "O exercício 2271 está fechado"

  Cenário: Reconstrução com escopo em erro não anuncia sucesso
    Dado nenhuma Conta Única ativa
    Quando confirmo a reconstrução de 2271 pela tela
    Então a tela informa "Reconstrução de 2271 com falhas: 0 mapeamento(s) refeito(s), 1 com erro"

  # --- avisar-exercicio-em-reconstrucao (automacao-lancamentos R55) ---------------

  Cenário: Enquanto a reconstrução dura, as telas avisam; ao terminar, o aviso some
    Quando reconstruo o exercício 2271 confirmando e abro uma tela no meio
    Então a tela aberta no meio avisa "Exercício 2271 em reconstrução desde"
    E a tela aberta no meio avisa "os relatórios podem mostrar os lançamentos automáticos do exercício incompletos até o fim."
    E a reconstrução de 2271 registra o autor
    E a reconstrução de 2271 está registrada como "C" com "1 mapeamento(s) refeito(s)"
    E a tela de execuções não avisa reconstrução

  Cenário: Segunda reconstrução do mesmo exercício é recusada enquanto a primeira dura
    Dado uma reconstrução de 2271 em andamento há 10 minutos
    Então a tela de execuções avisa "Exercício 2271 em reconstrução desde"
    Quando reconstruo o exercício 2271 confirmando
    Então a reconstrução é recusada com a data e a hora do início

  Cenário: Reconstrução abandonada não avisa e não impede a próxima
    Dado uma reconstrução de 2271 em andamento há 90 minutos
    Então a tela de execuções não avisa reconstrução
    Quando reconstruo o exercício 2271 confirmando
    Então a reconstrução antiga de 2271 está registrada como "X" com "Abandonada (sem atividade em 60 minutos)."
    E a reconstrução de 2271 está registrada como "C" com "1 mapeamento(s) refeito(s)"

  Cenário: Erro inesperado encerra a reconstrução e tira o aviso
    Quando reconstruo o exercício 2271 confirmando com uma falha inesperada
    Então a reconstrução de 2271 está registrada como "X" com "Interrompida por erro"
    E a tela de execuções não avisa reconstrução

  Cenário: O banco não aceita duas reconstruções em execução do mesmo exercício
    Dado uma reconstrução de 2271 em andamento há 10 minutos
    Então gravar outra reconstrução de 2271 em execução é recusado pelo banco

  Cenário: Reconstrução longa, mas viva, continua avisando e recusando
    Dado uma reconstrução de 2271 iniciada há 90 minutos com atividade há 5 minutos
    Então a tela de execuções avisa "Exercício 2271 em reconstrução desde"
    Quando reconstruo o exercício 2271 sem confirmar
    Então a reconstrução é recusada com "A reconstrução de 2271 já está em andamento desde"

  Cenário: A atividade é renovada a cada escopo
    Quando reconstruo o exercício 2271 confirmando e anoto a atividade no meio
    Então a atividade anotada no meio é posterior ao início

  Cenário: A corrida no índice vira conflito com a mensagem de negócio
    Quando outra reconstrução de 2271 entra entre a verificação e a gravação
    Então a reconstrução é recusada com "A reconstrução de 2271 já está em andamento."

  Cenário: Encerrar não reescreve o registro que outra deu como abandonado
    Quando reconstruo o exercício 2271 confirmando e outra a marca abandonada no meio
    Então a reconstrução de 2271 está registrada como "X" com "Abandonada por outra"

  Cenário: Falha que suja a sessão também encerra a reconstrução
    Quando reconstruo o exercício 2271 confirmando com uma falha que suja a sessão
    Então a reconstrução de 2271 está registrada como "X" com "Interrompida por erro"

  Cenário: Falha na consulta do aviso não derruba a tela
    Dado a consulta das reconstruções em andamento falhando
    Então a tela de execuções abre sem o aviso
