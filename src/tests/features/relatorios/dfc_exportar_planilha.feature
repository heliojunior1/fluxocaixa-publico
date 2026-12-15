# language: pt
@relatorios @dfc
Funcionalidade: Exportação do DFC em planilha (relatorios R29)
  A planilha repete a consulta da tela com os mesmos parâmetros: mesmos
  valores, cabeçalho que descreve o filtro, notas do saldo inicial e a tabela
  de contas sem posição própria. Ilha 2195, banco fictício 995.

  Contexto:
    Dado a conta da planilha "A" com posição de "100.00" em 27/02/2195
    E a conta da planilha "C" com posição de "5.00" em 02/03/2195
    E a conta da planilha "B" com posição de "40.00" em 02/03/2195
    E o grupo da planilha "PLAN_G" com a conta "A"

  Cenário: a planilha mensal tem os mesmos valores da consulta
    Quando exporto o DFC de março de 2195 com o grupo "todas-as-contas" e as contas "A,B"
    Então recebo a planilha "dfc-mensal-03-2195.xlsx"
    E o saldo inicial da planilha é igual ao da consulta com as contas "A,B"
    E o saldo final calculado da planilha é igual ao da consulta com as contas "A,B"
    E o saldo do dia da planilha é igual ao da consulta com as contas "A,B"

  Cenário: o cabeçalho descreve o período, o filtro e a hora da geração
    Quando exporto o DFC de março de 2195 com o grupo "PLAN_G"
    Então a planilha traz a linha "Período: Mensal — março/2195"
    E a planilha traz a linha "Estratégia: Realizado"
    E a planilha traz a linha "Grupo de contas (saldo): Grupo da planilha"
    E a planilha traz a linha "Contas (saldo): Todas as contas do grupo"
    E a planilha traz a linha "O filtro de saldo restringe só o saldo inicial; receitas e despesas incluem todos os lançamentos."
    E a planilha traz a linha de geração com a hora do relógio da aplicação

  Cenário: contas marcadas são listadas no cabeçalho
    Quando exporto o DFC de março de 2195 com o grupo "todas-as-contas" e as contas "C,B,A"
    Então a planilha traz a linha "Contas (saldo): 995/0001/PLAN-A — Conta A; 995/0001/PLAN-B — Conta B; 995/0001/PLAN-C — Conta C"
    E a planilha traz a linha "Grupo de contas (saldo): Todas as contas"

  Cenário: as notas explicam o saldo de dia não útil e listam a conta
    Quando exporto o DFC de março de 2195 com o grupo "todas-as-contas" e as contas "A"
    Então a planilha traz a linha "02/SEG: saldo inicial calculado a partir da posição de 27/02/2195 (dia não útil)."
    E a tabela de contas da planilha lista "PLAN-A" na coluna "02/SEG" como "Na soma com o saldo final calculado da véspera (dia não útil)"

  Cenário: grupo inválido é recusado como na consulta
    Quando exporto o DFC de março de 2195 com o grupo "NAO_EXISTE"
    Então a exportação é recusada com 400 e a mensagem "Grupo de contas inválido: NAO_EXISTE."

  Cenário: pelo navegador, a recusa volta para a tela do DFC
    Quando exporto pelo navegador o DFC de março de 2195 com o grupo "NAO_EXISTE"
    Então sou redirecionado para "/relatorios/dfc"

  Esquema do Cenário: período inválido é recusado
    Quando exporto o DFC com o período "<mes_ano>"
    Então a exportação é recusada com 400 e a mensagem "Valor inválido para 'mes_ano'."

    Exemplos:
      | mes_ano |
      | abc     |
      | 2195-13 |
      | 2195-00 |
      | 0001-01 |

  Esquema do Cenário: meses e cenário inválidos são recusados
    Quando exporto o DFC de março de 2195 com o parâmetro extra "<extra>"
    Então a exportação é recusada com 400 e a mensagem "<mensagem>"

    Exemplos:
      | extra                              | mensagem                           |
      | meses=13                           | Valor inválido para 'meses'.       |
      | meses=x                            | Valor inválido para 'meses'.       |
      | cenario_id=99999999999999999999999 | Valor inválido para 'cenario_id'.  |

  Cenário: o cabeçalho de contas segue o grupo e a interseção
    Quando exporto o DFC de março de 2195 com o grupo "todas-as-contas"
    Então a planilha traz a linha "Contas (saldo): Todas as contas"
    Quando exporto o DFC de março de 2195 com o grupo "PLAN_G" e as contas "A,B"
    Então a planilha traz a linha "Contas (saldo): 995/0001/PLAN-A — Conta A"
    Quando exporto o DFC de março de 2195 com o grupo "PLAN_G" e as contas "B"
    Então a planilha traz a linha "Contas (saldo): Nenhuma"

  Cenário: na visão mensal não há linha de meses
    Quando exporto o DFC de março de 2195 com o parâmetro extra "meses=1"
    Então a planilha não traz linha começando por "Meses para análise"

  Cenário: projetado em período fechado, pelo link da tela
    Dado o cenário da planilha "CEN_PLAN" que projeta 2196
    Quando consulto na tela o DFC projetado de março de 2195 com o cenário "CEN_PLAN"
    Então o link de exportação leva "estrategia=projetado" e o cenário "CEN_PLAN"
    E o link de exportação está escapado no HTML
    E baixar o link devolve a planilha "dfc-mensal-03-2195.xlsx"
    E a planilha traz a linha "Estratégia: Projetado (período fechado: valores realizados, sem previsão)"

  Cenário: conta marcada que não existe deixa o cabeçalho com nenhuma conta
    Quando exporto o DFC de março de 2195 com o grupo "todas-as-contas" e a conta inexistente
    Então a planilha traz a linha "Contas (saldo): Nenhuma"

  Cenário: na tela, período inválido volta para o DFC
    Quando consulto pelo navegador a tela do DFC com o período "abc"
    Então sou redirecionado para "/relatorios/dfc"

  Cenário: o link da visão anual leva todos os parâmetros da consulta
    Quando consulto na tela o DFC anual de 2195 com os meses "3,1,2", o grupo "todas-as-contas" e a conta "A"
    Então o link de exportação leva "periodo=ano", "mes_ano=2195", "estrategia=realizado", "meses=1", "meses=2", "meses=3", "grupo_saldo=todas-as-contas" e a conta "A"
    E baixar o link devolve a planilha "dfc-anual-2195.xlsx"
    E a planilha traz a linha "Período: Anual — 2195"
    E a planilha traz a linha "Meses para análise: JAN, FEV, MAR"
    E a planilha traz a linha "Contas (saldo): 995/0001/PLAN-A — Conta A"

  Cenário: sem a permissão do DFC não exporta
    Quando um usuário sem acesso ao DFC exporta o DFC de março de 2195
    Então a exportação é recusada com 403

  Cenário: o link da tela repete a última consulta
    Quando consulto na tela o DFC de março de 2195 com o grupo "PLAN_G"
    Então o link de exportação leva o período "2195-03" e o grupo "PLAN_G"
    E baixar o link devolve a planilha "dfc-mensal-03-2195.xlsx"

  Cenário: com erro na consulta a tela não oferece a exportação
    Quando consulto na tela o DFC de março de 2195 com o grupo inválido "NAO_EXISTE"
    Então a tela não oferece o link de exportação
