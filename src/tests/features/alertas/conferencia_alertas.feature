# language: pt
Funcionalidade: Conferência das regras e ocorrências de alerta (alertas R11–R18)
  Como analista do Tesouro
  Quero que as regras sejam conferidas na vez e virem ocorrências enquanto violadas
  Para acompanhar e reconhecer os alertas sem duplicidade

  Contexto:
    Dado hoje é 15/06/2026 para a conferência
    E a conta "AL41B-1" com saldo de 800,00 em 14/06/2026
    E a regra "AL41B saldo" sobre o saldo da conta menor que 1000,00, mensal no dia 20

  Cenário: Regra violada abre ocorrência e avança a agenda
    Quando a conferência de 20/06/2026 roda
    Então o resultado da regra é "VIOLADA"
    E a regra tem 1 ocorrência "Aberta" com a mensagem "Saldo de conta (conta 944/0001/AL41B-1): apurado R$ 800,00; a regra avisa quando for menor que R$ 1.000,00."
    E a próxima conferência da regra é 20/07/2026

  Cenário: Regra fora da vez
    Quando a conferência de 12/06/2026 roda
    Então a regra não tem resultado

  Cenário: Data futura é recusada
    Quando a conferência de 16/06/2026 é pedida em 15/06/2026
    Então a recusa diz "A data de conferência não pode ser futura."

  Cenário: Segunda conferência no mesmo dia não duplica
    Quando a conferência de 20/06/2026 roda
    E a conferência de 20/06/2026 roda
    Então a regra tem 1 resultado e 1 ocorrência

  Cenário: Sem dado não normaliza a ocorrência aberta
    Quando a conferência de 20/06/2026 roda
    E a regra é executada na hora em 10/07/2026
    Então o resultado da regra é "SEM_DADO"
    E a regra tem 1 ocorrência "Aberta"

  Cenário: Execução na hora não mexe na agenda
    Quando a regra é executada na hora em 15/06/2026
    Então a regra tem 1 ocorrência "Aberta"
    E a próxima conferência da regra é 20/06/2026

  Cenário: Normalização e nova violação
    Quando a conferência de 20/06/2026 roda
    E o saldo da conta passa a 5000,00 em 19/07/2026
    E a conferência de 20/07/2026 roda
    Então a regra tem 1 ocorrência "Normalizada"
    Quando o saldo da conta passa a 10,00 em 19/08/2026
    E a conferência de 20/08/2026 roda
    Então a regra tem 1 ocorrência "Aberta"

  Cenário: Falha isolada por regra
    Dado mais duas regras diárias "AL41B um" e "AL41B dois", e a "AL41B um" falha ao conferir
    Quando a conferência de 20/06/2026 roda
    Então o resumo traz 2 conferidas e 1 com erro
    E a regra "AL41B um" tem o resultado "ERRO"

  Cenário: Reconhecer com providência
    Quando a conferência de 20/06/2026 roda
    E reconheço a ocorrência com "Revisão marcada para 15/10."
    Então a regra tem 1 ocorrência "Reconhecida"
    Quando reconheço a ocorrência com "de novo"
    Então a recusa diz "A ocorrência já foi reconhecida."
