# language: pt
Funcionalidade: Regras e indicadores de alerta (alertas R1–R9)
  Como analista do Tesouro
  Quero cadastrar regras sobre indicadores estáveis e testá-las antes de salvar
  Para ser avisado quando o caixa ou um limite fiscal sair do esperado

  Contexto:
    Dado hoje é 15/06/2026
    E a conta "AL41-1" com saldo de 800,00 em 10/06/2026 e a conta "AL41-2" com saldo de 300,00 em 12/06/2026
    E o grupo de contas "Grupo AL41" com as duas contas

  Cenário: Regra válida calcula a próxima conferência
    Quando crio a regra "AL41 saldo baixo" sobre o saldo da conta "AL41-1" menor que 1000,00, mensal no dia 20
    Então a regra fica ativa com a próxima conferência em 20/06/2026
    E o texto da regra é "Avisar 0 destinatário(s) quando Saldo de conta — conta 941/0001/AL41-1 for menor que R$ 1.000,00, conferindo todo dia 20 do mês, com severidade Crítico."

  Cenário: Nome repetido entre as ativas, sem diferenciar maiúsculas
    Dado a regra "AL41 saldo baixo" sobre o saldo da conta "AL41-1" menor que 1000,00, mensal no dia 20
    Quando crio a regra "al41 SALDO baixo" sobre o saldo da conta "AL41-1" menor que 1000,00, mensal no dia 20
    Então a recusa diz "Já existe uma regra ativa com este nome."

  Cenário: Nome de regra inativa pode repetir
    Dado a regra "AL41 saldo baixo" sobre o saldo da conta "AL41-1" menor que 1000,00, mensal no dia 20
    E a regra "AL41 saldo baixo" inativada com "trocar o limite"
    Quando crio a regra "AL41 saldo baixo" sobre o saldo da conta "AL41-1" menor que 1000,00, mensal no dia 20
    Então a regra fica ativa com a próxima conferência em 20/06/2026

  Esquema do Cenário: Recusas da regra
    Quando crio uma regra com <campo> igual a "<valor>"
    Então a recusa diz "<mensagem>"

    Exemplos:
      | campo                 | valor        | mensagem                                          |
      | nom_regra             |              | Informe o nome da regra.                          |
      | seq_indicador_alerta  |              | Informe o indicador.                              |
      | seq_indicador_alerta  | 99999999     | Indicador não encontrado.                         |
      | seq_conta             |              | Informe a conta bancária.                         |
      | seq_fundo             | grupo        | O alvo informado não serve para este indicador.   |
      | val_referencia        |              | Informe o valor da condição.                      |
      | cod_forma_comparacao  | I            | Este indicador não pode ser comparado ao IPCA.    |
      | cod_forma_comparacao  | M            | Informe ao menos uma meta com data.               |
      | num_dia_periodicidade | 29           | O dia do mês deve ficar entre 1 e 28.             |
      | emails                | sem-arroba   | E-mail inválido: sem-arroba.                      |

  Cenário: Semanal no sábado e vigência invertida são recusados
    Quando crio uma regra semanal no dia 6
    Então a recusa diz "O dia da semana deve ficar entre segunda e sexta."
    Quando crio uma regra com vigência de 30/06/2026 a 01/06/2026
    Então a recusa diz "O fim da vigência deve ser depois do início."

  Cenário: Metas com data repetida
    Quando crio uma regra com as metas 01/06/2026 = 10 e 01/06/2026 = 20
    Então a recusa diz "Há duas metas com a mesma data."

  Cenário: Inativar exige justificativa, regra inativa não se altera e reativar volta
    Dado a regra "AL41 saldo baixo" sobre o saldo da conta "AL41-1" menor que 1000,00, mensal no dia 20
    Quando inativo a regra "AL41 saldo baixo" com ""
    Então a recusa diz "Informe a justificativa."
    Quando inativo a regra "AL41 saldo baixo" com "fim do teste"
    E altero a regra inativa "AL41 saldo baixo"
    Então a recusa diz "Regra inativa não pode ser alterada: reative-a antes."
    Quando reativo a regra "AL41 saldo baixo"
    Então a regra "AL41 saldo baixo" está ativa
    Quando reativo a regra "AL41 saldo baixo"
    Então a recusa diz "A regra já está ativa."

  Cenário: Testar antes de salvar mostra hoje e seis períodos sem gravar
    Quando testo a regra "AL41 teste" sobre o saldo do grupo "Grupo AL41" menor que 2000,00, diária
    Então o teste dispararia com apurado "R$ 1.100,00" na posição de 12/06/2026
    E o teste tem 6 períodos anteriores
    E nenhuma regra "AL41 teste" foi gravada

  Cenário: Conta sem posição é sem dado
    Quando testo a regra "AL41 sem dado" sobre o saldo da conta "AL41-1" menor que 2000,00, diária, em 01/06/2026
    Então o resultado de hoje é "SEM_DADO" com "sem saldo carregado"

  Cenário: Meta com data no teste
    Quando testo a regra "AL41 meta" sobre o saldo da conta "AL41-1" com as metas 10/06/2026 = 500 e 12/06/2026 = 900
    Então a meta de 10/06/2026 está "atingida"
    E a meta de 12/06/2026 está "não atingida"

  Cenário: Indicador informado com histórico e data futura recusada
    Quando informo 48,10 para "PESSOAL_RCL" em 31/05/2026
    E informo 47,00 para "PESSOAL_RCL" em 30/04/2026
    Então o valor vigente de "PESSOAL_RCL" em 15/06/2026 é 48,10
    E o valor vigente de "PESSOAL_RCL" em 15/05/2026 é 47,00
    Quando informo 1,00 para "PESSOAL_RCL" em 16/06/2026
    Então a recusa diz "A data de referência não pode ser futura."
    Quando informo 1,00 para "SALDO_CONTA" em 01/06/2026
    Então a recusa diz "Este indicador é calculado pelo sistema e não aceita valor informado."

  Cenário: Indicador do gestor
    Quando crio o indicador "AL41 cobertura de restos" na categoria "LIMITES" em "PERCENTUAL"
    Então o indicador tem código "USR_" e é informado
    Quando crio o indicador "al41 COBERTURA de restos" na categoria "LIMITES" em "PERCENTUAL"
    Então a recusa diz "Já existe um indicador com este nome."

  Cenário: Esfera municipal muda o limite sugerido
    Dado a esfera do ente "municipal"
    Então o limite sugerido para "PESSOAL_RCL" é "51.30"
    Dado a esfera do ente "outro"
    Então "PESSOAL_RCL" não tem limite sugerido
