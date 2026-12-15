# language: pt
Funcionalidade: Importação de lançamentos com prévia fiel e substituição (importacao-arquivos R9–R16)
  Regras da implementação de referência (change
  importar-lancamentos-com-previa-fiel-e-substituicao): CSV com cabeçalho
  fixo, qualificador pelo CÓDIGO no plano que vale para o ano da data, conta
  já cadastrada, data e valor brasileiros estritos, competência obrigatória,
  todos os motivos da linha, totais, "só as válidas" e substituição.
  Plano-ilha 2202 (ramo 1.202), conta de teste 990/0990/990001.

  Contexto:
    Dado o plano de 2202 com o bloco "1.202", a folha "1.202.1" e a folha inativa "1.202.9"

  Cenário: Cabeçalho tolerante a BOM, aspas e caixa; diferente do modelo recusa o arquivo
    Quando analiso o arquivo com o cabeçalho "﻿\"data\";Qualificador;banco;AGENCIA;domicilio;tipo_lancamento;valor;"
    Então a análise traz 1 válida
    Quando analiso o arquivo com o cabeçalho "DATA;QUALIFICADOR;CONTA;TIPO;VALOR"
    Então o arquivo é recusado com "Cabeçalho do arquivo diferente do modelo de importação. Baixe o modelo e mantenha a primeira linha."

  Esquema do Cenário: Data e valor no formato brasileiro estrito
    Quando analiso a linha "<data>;1.202.1;990;0990;990001;C;<valor>"
    Então a linha é <resultado>

    Exemplos:
      | data       | valor    | resultado                                                                                                                   |
      | 10/03/2202 | 1.234,56 | válida                                                                                                                      |
      | 10/03/2202 | 1000,5   | válida                                                                                                                      |
      | 31/02/2202 | 10,00    | rejeitada com "Data "31/02/2202" inválida: use uma data existente no formato dd/MM/aaaa."                                 |
      | 2202-03-10 | 10,00    | rejeitada com "Data "2202-03-10" inválida: use uma data existente no formato dd/MM/aaaa."                                 |
      | 10/03/2202 | 1234.56  | rejeitada com "Valor "1234.56" em formato inválido: use vírgula decimal e, se houver ponto de milhar, duas casas decimais (ex.: 1234,56 ou 1.234,56)." |
      | 10/03/2202 | 1.000    | rejeitada com "Valor "1.000" em formato inválido"                                                                         |
      | 10/03/2202 | 0,00     | rejeitada com "O valor do lançamento não pode ser zero."                                                                    |
      | 10/03/2202 | -10,00   | rejeitada com "O valor do lançamento deve ser positivo"                                                                     |
      | 10/03/2202 | 12345678901234567,00 | rejeitada com "O valor do lançamento deve ter no máximo 16 algarismos antes da vírgula."                        |

  Cenário: Todos os motivos da linha, na ordem da referência
    Quando analiso a linha "10/03/2202;9.999;991;0001;1;X;1.000"
    Então a linha é rejeitada com os motivos "Conta não encontrada." "Valor \"1.000\" em formato inválido" "Qualificador Financeiro não encontrado." "Tipo Lançamento inválido! Use apenas C ou D."

  Esquema do Cenário: Qualificador pelo código, ativo e folha; conta obrigatória
    Quando analiso a linha "10/03/2202;<codigo>;990;0990;<domicilio>;C;10,00"
    Então a linha é rejeitada com "<mensagem>"

    Exemplos:
      | codigo  | domicilio | mensagem                                                                       |
      | 1.202.9 | 990001    | O qualificador financeiro informado está inativo.                              |
      | 1.202   | 990001    | Apenas qualificadores folha de qualquer nível podem ser associados a um lançamento. |
      |         | 990001    | Qualificador Financeiro obrigatório.                                           |
      | 1.202.1 |           | Dados de conta incompletos.                                                    |

  Cenário: Plano que vale para o ano da data
    Quando analiso com a competência de 2203 a linha "10/03/2203;1.202.1;990;0990;990001;C;10,00"
    Então a análise traz 1 válida

  Cenário: Exercício fechado é recusado já na prévia
    Dado o exercício 2202 fechado
    Quando analiso a linha "10/03/2202;1.202.1;990;0990;990001;C;10,00"
    Então a linha é rejeitada com "O exercício 2202 está fechado. Reabra o exercício para alterar."

  Cenário: Competência — linha fora é contada e ignorada; totais em valor
    Quando analiso com a competência de março de 2202 o arquivo:
      | linha                                           |
      | 10/03/2202;1.202.1;990;0990;990001;C;100,00    |
      | 11/03/2202;1.202.1;990;0990;990001;D;1.000,50  |
      | 12/03/2202;9.999;990;0990;990001;C;7,00        |
      | 10/04/2202;1.202.1;990;0990;990001;C;5,00      |
      | ;;;;;;                                          |
    Então a análise traz 2 válidas somando "1100.50", 1 rejeitada somando "7.00" e 1 fora da competência

  Cenário: Com rejeitadas só importa confirmando "só as válidas"; sem válida não importa
    Quando confirmo o arquivo com uma linha válida e uma rejeitada sem "só as válidas"
    Então a importação é recusada com "Não é possível realizar importação de arquivo com erros."
    Quando confirmo o arquivo com uma linha válida e uma rejeitada com "só as válidas"
    Então 1 lançamento importado é gravado
    Quando confirmo um arquivo só com linhas rejeitadas com "só as válidas"
    Então a importação é recusada com "Não há linhas válidas para importar na competência informada."

  Cenário: Reimportação substitui manual e importado; automático nunca
    Dado um lançamento Manual, um Importado e um Automático iguais à linha "10/03/2202;1.202.1;990;0990;990001;C;100,00"
    Quando analiso a linha "10/03/2202;1.202.1;990;0990;990001;C;100,00"
    Então a prévia mostra 2 lançamentos a substituir
    Quando confirmo essa linha
    Então o Manual e o Importado ficam inativos, o Automático continua ativo e há 1 Importado novo

  Cenário: Prévia e confirmação pela tela
    Quando envio pela tela o arquivo com uma linha válida e uma rejeitada na competência de março de 2202
    Então a prévia mostra os totais e o aviso de rejeitadas
    Quando confirmo pela tela importando só as válidas
    Então volto à consulta com o aviso "Importação concluída: 1 registro(s) gravado(s)."

  Cenário: Erro de data encerra a linha, mas o valor entra nos totais
    Quando analiso a linha "31/02/2202;9.999;991;0001;1;X;7,00"
    Então a linha é rejeitada com os motivos "Data \"31/02/2202\" inválida"
    E as rejeitadas somam "7.00" com 0 sem valor legível

  Cenário: Tipo e valor em branco têm mensagem própria
    Quando analiso a linha "10/03/2202;1.202.1;990;0990;990001;;"
    Então a linha é rejeitada com os motivos "Valor não informado." "Tipo Lançamento não informado."

  Cenário: Código repetido no plano prefere o ativo
    Dado uma folha inativa com o mesmo código "1.202.1" no plano de 2202
    Quando analiso a linha "10/03/2202;1.202.1;990;0990;990001;C;10,00"
    Então a análise traz 1 válida

  Cenário: Competência invertida ou longa demais é recusada
    Quando analiso com a competência de 10/03/2202 a 01/03/2202
    Então o arquivo é recusado com "A data de início não pode ser maior que a data fim."
    Quando analiso com a competência de 01/01/2202 a 31/12/2212
    Então o arquivo é recusado com "A competência deve ter no máximo 10 anos."

  Cenário: Substituição conta lançamentos distintos, não toca inativo nem outro tipo, e registra o autor
    Dado um lançamento Manual, um Importado e um Automático iguais à linha "10/03/2202;1.202.1;990;0990;990001;C;100,00"
    E um lançamento Manual inativo e um Manual de tipo D iguais à mesma linha
    Quando analiso o arquivo com a mesma linha duas vezes
    Então a prévia mostra 2 lançamentos a substituir
    Quando confirmo a mesma linha duas vezes
    Então o resultado informa 2 substituídos, o inativo e o de tipo D não mudam e os substituídos têm autor e data da importação

  Cenário: Falha na gravação não deixa nada gravado nem inativado
    Dado um lançamento Manual, um Importado e um Automático iguais à linha "10/03/2202;1.202.1;990;0990;990001;C;100,00"
    Quando a confirmação falha no meio da gravação
    Então nenhum lançamento novo existe e o Manual e o Importado continuam ativos
