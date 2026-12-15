# language: pt
@desembolso @colchao
Funcionalidade: Colchão mínimo de liquidez do caixa (relatorios R28)
  O colchão geral do caixa, comparado à trajetória do DFC anual projetado,
  é informado com data de referência. Vale o valor de data de referência
  mais recente até a data da consulta; informar de novo a mesma data
  substitui. O colchão por grupo da simulação não muda.

  Contexto:
    Dado hoje é 15/06/2195 no colchão
    E nenhum colchão de liquidez informado

  Cenário: sem valor informado não há colchão
    Então o colchão de liquidez vigente em 15/06/2195 não existe
    E a página da simulação mostra "Não informado" no colchão de liquidez

  Cenário: vale a data de referência mais recente, não a ordem de inclusão
    Quando informo o colchão de liquidez "800.00" com referência 10/06/2195
    E informo o colchão de liquidez "500.00" com referência 01/06/2195
    Então o colchão de liquidez vigente em 15/06/2195 é "800.00" de 10/06/2195
    E o colchão de liquidez vigente em 05/06/2195 é "500.00" de 01/06/2195
    E o colchão de liquidez vigente em 10/06/2195 é "800.00" de 10/06/2195
    E a página da simulação mostra "Vigente: R$ 800,00 (posição de 10/06/2195)" no colchão de liquidez

  Cenário: a mesma data informada de novo substitui
    Quando informo o colchão de liquidez "800.00" com referência 10/06/2195
    E informo o colchão de liquidez "900.00" com referência 10/06/2195
    Então o colchão de liquidez vigente em 15/06/2195 é "900.00" de 10/06/2195
    E há 1 colchão de liquidez ativo
    E o colchão substituído ficou inativo com a data de alteração 15/06/2195

  Cenário: zero é um valor informado
    Quando informo o colchão de liquidez "0.00" com referência 10/06/2195
    Então o colchão de liquidez vigente em 15/06/2195 é "0.00" de 10/06/2195

  Cenário: o colchão por grupo da simulação não muda
    Quando informo o colchão de liquidez "800.00" com referência 10/06/2195
    Então o colchão do grupo "L" da simulação não é "800.00"

  Esquema do Cenário: entrada inválida é recusada
    Quando informo pela tela o colchão de liquidez "<valor>" com referência "<data>"
    Então o colchão de liquidez é recusado com "<mensagem>"
    E há 0 colchão de liquidez ativo

    Exemplos:
      | valor   | data       | mensagem                                        |
      | -1.00   | 2195-06-10 | Colchão mínimo não pode ser negativo            |
      |         | 2195-06-10 | Informe o valor do colchão mínimo de liquidez.  |
      | abc     | 2195-06-10 | Informe o valor do colchão mínimo de liquidez.  |
      | 100.00  |            | Informe a data de referência.                   |
      | 100.00  | 2195-06-16 | A data de referência não pode ser futura.       |
      | NaN     | 2195-06-10 | Informe o valor do colchão mínimo de liquidez.  |
      | Infinity | 2195-06-10 | Informe o valor do colchão mínimo de liquidez. |
      | 1e30    | 2195-06-10 | Informe o valor do colchão mínimo de liquidez.  |
      | 10000000000000000.00 | 2195-06-10 | Informe o valor do colchão mínimo de liquidez. |

  Cenário: vírgula decimal é aceita e a tela confirma em verde
    Quando informo pela tela o colchão de liquidez "12,50" com referência "2195-06-10"
    Então a tela confirma "Colchão mínimo de liquidez informado"
    E o colchão de liquidez vigente em 15/06/2195 é "12.50" de 10/06/2195

  Cenário: o histórico mostra as 5 datas mais recentes, só as ativas
    Quando informo o colchão de liquidez "1.00" com referência 01/06/2195
    E informo o colchão de liquidez "2.00" com referência 02/06/2195
    E informo o colchão de liquidez "3.00" com referência 03/06/2195
    E informo o colchão de liquidez "4.00" com referência 04/06/2195
    E informo o colchão de liquidez "5.00" com referência 05/06/2195
    E informo o colchão de liquidez "6.00" com referência 06/06/2195
    E informo o colchão de liquidez "7.00" com referência 06/06/2195
    Então o histórico do colchão de liquidez mostra "06/06/2195: R$ 7,00, 05/06/2195: R$ 5,00, 04/06/2195: R$ 4,00, 03/06/2195: R$ 3,00, 02/06/2195: R$ 2,00"
