# language: pt
Funcionalidade: Conta de destino do lançamento automático (automacao-lancamentos R46–R47, extracao-configuravel R27)
  Change definir-conta-de-destino-do-lancamento-automatico. A conta é resolvida
  por linha: a configurada na fonte da linha; senão a ÚNICA conta ativa do tipo
  Conta Única (porte da referência). Ilha 2241, sistema SIS20, ramo 1.80.

  Contexto:
    Dado um mapeamento de 2241 do "SIS20" com o item "1.80.1" "Natureza começa com '1'"
    E uma linha pendente de 2241 com data 10/06/2241

  Cenário: Sem conta na fonte, o lançamento vai para a Conta Única
    Quando processo o mapeamento de 2241
    Então o lançamento automático está na Conta Única

  Cenário: Com conta na fonte, o lançamento vai para ela
    Dado a conta "990/0990/990201" configurada na fonte de "SIS20"
    Quando processo o mapeamento de 2241
    Então o lançamento automático está na conta "990/0990/990201"

  Cenário: Sem Conta Única o processamento é recusado sem gravar nada
    Dado nenhuma conta ativa do tipo Conta Única
    Quando processo o mapeamento de 2241
    Então a execução sai em ERRO com "Nenhuma conta bancária ativa do tipo Conta Única cadastrada."
    E nenhum lançamento automático foi gerado em 2241
    E a linha de 2241 continua pendente

  Cenário: Duas Contas Únicas recusam o processamento citando as contas
    Dado uma segunda conta ativa do tipo Conta Única "990/0990/990202"
    Quando processo o mapeamento de 2241
    Então a execução sai em ERRO com "Há mais de uma conta bancária ativa do tipo Conta Única:"
    E a mensagem cita a conta "990 / 0990 / 990202"

  Cenário: Conta da fonte inativa antes da data do movimento é erro da linha; carga retroativa passa
    Dado a conta "990/0990/990203" configurada na fonte de "SIS20"
    E a conta "990/0990/990203" inativa desde 01/06/2241
    E uma linha pendente de 2241 com data 20/05/2241
    Quando processo o mapeamento de 2241
    Então há 1 lançamento automático em 2241
    E a linha de 10/06/2241 está em erro com "Conta bancária inativa desde 01/06/2241."

  Cenário: Conta de destino só em fonte de lançamento e ativa
    Quando configuro uma conta de destino numa fonte de saldo
    Então a configuração é recusada com "A conta de destino só se aplica a fonte de lançamentos."
    Quando configuro uma conta inativa como destino da fonte de "SIS20"
    Então a configuração é recusada com "A conta de destino informada não existe ou está inativa."

  # --- cenários da revisão -------------------------------------------------------

  Cenário: A tela de edição mostra a conta da fonte e salvar a preserva
    Dado a conta "990/0990/990206" configurada na fonte de "SIS20"
    Quando abro a edição da fonte de "SIS20"
    Então o select da conta de destino vem com "990 / 0990 / 990206" selecionada
    Quando salvo a fonte de "SIS20" pela tela mudando só os dias retroativos
    Então a fonte de "SIS20" continua com a conta "990/0990/990206"

  Cenário: Conta da fonte inativada continua no select e pode ser mantida
    Dado a conta "990/0990/990207" configurada na fonte de "SIS20"
    E a conta "990/0990/990207" inativa desde 01/06/2241
    Quando abro a edição da fonte de "SIS20"
    Então o select da conta de destino vem com "990 / 0990 / 990207" selecionada
    Quando salvo a fonte de "SIS20" pela tela mudando só os dias retroativos
    Então a fonte de "SIS20" continua com a conta "990/0990/990207"

  Cenário: Sem Conta Única mas com conta na fonte, processa
    Dado a conta "990/0990/990208" configurada na fonte de "SIS20"
    E nenhuma conta ativa do tipo Conta Única
    Quando processo o mapeamento de 2241
    Então o lançamento automático está na conta "990/0990/990208"

  Cenário: Sem Conta Única e sem linha a gravar, a recusa não ocorre
    Dado nenhuma conta ativa do tipo Conta Única
    E a linha de 2241 já processada
    Quando processo o mapeamento de 2241
    Então a execução não sai em ERRO

  Cenário: A recusa desfaz o resync: o lançamento anterior fica intacto
    Quando processo o mapeamento de 2241
    Dado o item do mapeamento de 2241 alterado
    E nenhuma conta ativa do tipo Conta Única
    Quando processo o mapeamento de 2241
    Então a execução sai em ERRO com "Nenhuma conta bancária ativa do tipo Conta Única cadastrada."
    E há 1 lançamento automático em 2241
