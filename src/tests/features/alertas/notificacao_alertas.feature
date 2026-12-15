# language: pt
Funcionalidade: Notificação das ocorrências por e-mail (alertas R20–R24)
  Como analista do Tesouro
  Quero receber por e-mail as ocorrências das regras que acompanho
  Sem que a falha do envio desfaça a conferência

  Contexto:
    Dado hoje é 15/06/2026 para o envio
    E o envio de e-mail ligado com um servidor de teste
    E a regra crítica "AL41M caixa" sobre o saldo da conta "AL41M-1" menor que 1000,00 com os destinatários "a@exemplo.test, b@exemplo.test"

  Cenário: Ocorrência crítica notifica cada destinatário
    Quando a conta "AL41M-1" fica com saldo de 800,00 e a regra é conferida em 15/06/2026
    Então há 2 notificações pendentes com o assunto "[Fluxo de Caixa] Crítico: AL41M caixa"

  Cenário: Envio separado, nova tentativa e sem reenvio
    Dado o servidor de e-mail recusa a próxima mensagem
    Quando a conta "AL41M-1" fica com saldo de 800,00 e a regra é conferida em 15/06/2026
    E as notificações pendentes são enviadas
    Então o resumo do envio traz 1 enviada e 1 falha
    E a ocorrência continua "Aberta"
    Quando as notificações pendentes são enviadas
    Então o resumo do envio traz 1 enviada e 0 falha
    E as 2 notificações estão "ENVIADA"
    Quando as notificações pendentes são enviadas
    Então o resumo do envio traz 0 enviada e 0 falha

  Cenário: Ambiente sem envio
    Dado o envio de e-mail desligado
    Quando a conta "AL41M-1" fica com saldo de 800,00 e a regra é conferida em 15/06/2026
    Então o histórico da ocorrência mostra "não enviada (envio desligado)"

  Cenário: E-mail de teste com o envio desligado
    Dado o envio de e-mail desligado
    Quando peço o e-mail de teste da regra "AL41M caixa" para "a@exemplo.test"
    Então a recusa diz "O envio de e-mail está desligado neste ambiente."
