# language: pt
Funcionalidade: Reativação de fundo e guarda de fundo inativo (saldo-por-fundo R24)
  Mensagens e regras da implementação de referência.
  Fundos fictícios 9921 e 9922, auto-cadastrados pela operação interna.

  Cenário: Reativar fundo pendente o mantém pendente
    Dado o fundo auto-cadastrado "9921" pendente de revisão e inativado
    Quando reativo o fundo "9921"
    Então o fundo "9921" está ativo e continua pendente de revisão

  Cenário: Fundo inativo não é alterado nem aprovado
    Dado o fundo auto-cadastrado "9921" pendente de revisão e inativado
    Quando altero a descrição do fundo "9921"
    Então recebo a mensagem "Fundo inativo: reative para alterar."
    Quando aprovo o fundo "9921"
    Então recebo a mensagem "Fundo inativo: reative para aprovar."

  Cenário: Aprovação classifica o tipo de instrumento
    Dado o fundo auto-cadastrado "9922" pendente de revisão
    Quando aprovo o fundo "9922" com o tipo de instrumento "CDB"
    Então o fundo "9922" não está pendente e é do tipo "CDB"

  Cenário: Reativar fundo ativo é recusado
    Dado o fundo auto-cadastrado "9922" pendente de revisão
    Quando reativo o fundo "9922"
    Então recebo a mensagem "O fundo já está ativo."

  Cenário: Inativar fundo já inativo só regrava
    Dado o fundo auto-cadastrado "9921" pendente de revisão e inativado
    Quando inativo o fundo "9921"
    Então a operação é aceita e o fundo "9921" continua inativo
