# language: pt
Funcionalidade: Edição de saldo pela tela preserva a origem
  Spec saldo-por-fundo R23 (change preservar-origem-na-edicao-de-saldo)

  Editar um saldo regravava a linha com a origem padrão MANUAL: um saldo de
  carga automatizada virava manual e perdia o sistema de origem depois de
  qualquer correção. E editar uma chave sem saldo ativo criava um saldo novo.

  Contexto:
    Dado a conta fictícia "996/0001/12345-6" e o fundo "9999"

  Cenário: Editar saldo automatizado mantém a origem
    Dado um saldo ativo automatizado do sistema "SISF02" de "1000.00" em 10/07/2156
    Quando edito pela tela o saldo de 10/07/2156 para "1000.00" com aplicações "50.00" e resgates "20.00"
    Então o saldo ativo de 10/07/2156 é "1000.00", automatizado, do sistema "SISF02"
    E o saldo ativo de 10/07/2156 tem aplicações "50.00" e resgates "20.00"
    E a linha anterior de 10/07/2156 está inativa

  Cenário: Editar saldo manual continua manual
    Dado um saldo ativo manual de "500.00" em 11/07/2156
    Quando edito pela tela o saldo de 11/07/2156 para "550.00"
    Então o saldo ativo de 11/07/2156 é "550.00", manual, sem sistema de origem

  Cenário: Editar chave sem saldo ativo é recusado
    Quando edito pela tela o saldo de 12/07/2156 para "10.00"
    Então a edição é recusada com mensagem contendo "Não há saldo"
    E não há saldo gravado em 12/07/2156

  # --- proteger-saldo-automatizado (saldo-por-fundo R25/R26) ---------------------

  Cenário: No automatizado o valor do saldo não muda e ele não é excluído
    Dado um saldo ativo automatizado do sistema "SISF02" de "1000.00" em 13/07/2156
    Quando edito pela tela o saldo de 13/07/2156 para "1100.00"
    Então a edição é recusada com mensagem contendo "Em saldo de origem automatizada, só aplicações e resgates podem ser alterados."
    Quando excluo pela tela o saldo de 13/07/2156
    Então a edição é recusada com mensagem contendo "Saldo de origem automatizada não pode ser excluído."
    E o saldo ativo de 13/07/2156 é "1000.00", automatizado, do sistema "SISF02"

  Cenário: Saldo manual segue livre
    Dado um saldo ativo manual de "500.00" em 14/07/2156
    Quando excluo pela tela o saldo de 14/07/2156
    Então não há saldo ativo em 14/07/2156

  Cenário: Cadastro manual recusa duplicidade e fundo inativo
    Dado um saldo ativo manual de "500.00" em 15/07/2156
    Quando incluo pela tela o saldo de 15/07/2156 de "600.00"
    Então a edição é recusada com mensagem contendo "Já existe saldo ativo para esta conta, fundo e data."
    E o saldo ativo de 15/07/2156 é "500.00", manual, sem sistema de origem
    Dado o fundo "9999" inativo
    Quando incluo pela tela o saldo de 16/07/2156 de "600.00"
    Então a edição é recusada com mensagem contendo "O fundo informado está inativo."

  Cenário: Na carga, informado vence (inclusive zero) e não informado copia
    Dado um saldo ativo automatizado com aplicações "50.00" e resgates "20.00" em 17/07/2156
    Quando a carga do sistema "SISF02" traz o saldo de 17/07/2156 de "1200.00" sem aplicações e com resgates "0"
    Então o saldo ativo de 17/07/2156 tem aplicações "50.00" e resgates "0.00"
    E a carga conta 1 saldo com movimentação mantida

  Cenário: Cópia de zeros não conta como movimentação mantida
    Dado um saldo ativo automatizado do sistema "SISF02" de "1000.00" em 18/07/2156
    Quando a carga do sistema "SISF02" traz o saldo de 18/07/2156 de "1200.00" sem aplicações e sem resgates
    Então o saldo ativo de 18/07/2156 tem aplicações "0.00" e resgates "0.00"
    E a carga conta 0 saldo com movimentação mantida

  Cenário: Na carga, fundo inativo é erro da linha
    Dado o fundo "9999" inativo
    Quando a carga do sistema "SISF02" traz o saldo de 19/07/2156 de "1200.00" sem aplicações e sem resgates
    Então a carga tem 1 linha com erro "O fundo informado está inativo."

  # --- revisão de proteger-saldo-automatizado -----------------------------------

  Cenário: O mesmo valor escrito de outro jeito passa; sistema inativado não impede
    Dado um saldo ativo automatizado do sistema "SISF02" de "1000.00" em 20/07/2156
    E o sistema de origem "SISF02" inativo
    Quando edito pela tela o saldo de 20/07/2156 para "1000" com aplicações "5.00" e resgates "0"
    Então o saldo ativo de 20/07/2156 é "1000.00", automatizado, do sistema "SISF02"

  Cenário: Saldo importado segue livre para excluir
    Dado um saldo ativo importado de "300.00" em 21/07/2156
    Quando excluo pela tela o saldo de 21/07/2156
    Então não há saldo ativo em 21/07/2156

  Cenário: Duplicidade só considera o saldo ativo
    Dado um saldo ativo manual de "500.00" em 22/07/2156
    E o saldo de 22/07/2156 excluído pela tela
    Quando incluo pela tela o saldo de 22/07/2156 de "600.00"
    Então o saldo ativo de 22/07/2156 é "600.00", manual, sem sistema de origem

  Cenário: Cada campo é decidido sozinho e o contador vale também para o resgate
    Dado um saldo ativo automatizado com aplicações "0.00" e resgates "20.00" em 23/07/2156
    Quando a carga do sistema "SISF02" traz o saldo de 23/07/2156 de "1200.00" com aplicações "7.00" e sem resgates
    Então o saldo ativo de 23/07/2156 tem aplicações "7.00" e resgates "20.00"
    E a carga conta 1 saldo com movimentação mantida
