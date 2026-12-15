# language: pt
@relatorios @dfc
Funcionalidade: Lançamentos da célula do DFC (relatorios R30)
  A célula do DFC lista, paginados, os lançamentos que formam o seu valor:
  data, qualificador, documento, conta, fonte, valor e origem, mais os
  atributos da linha de staging marcados como exibíveis no dicionário de
  termos. O total e a quantidade são da célula inteira. Ilha 2194.

  Contexto:
    Dado o plano de 2194 com o pai "1.701" e as folhas "1.701.1" e "1.701.2"
    E um lançamento de entrada de "100.00" em "1.701.1" no dia 2194-03-10
    E um lançamento de saída de "50.00" em "1.701.1" no dia 2194-03-10
    E um lançamento de entrada de "30.00" em "1.701.2" no dia 2194-03-10
    E um lançamento de entrada de "7.00" em "1.701.1" no dia 2194-03-11

  Cenário: folha num dia soma com o sinal do fluxo
    Quando abro a célula de "1.701.1" no dia "2194-03-10"
    Então a célula tem 2 lançamentos e total "50.00"
    E os valores listados são "100.00, -50.00"

  Cenário: nó pai no mês inclui os descendentes
    Quando abro a célula de "1.701" no mês "2194-03"
    Então a célula tem 4 lançamentos e total "87.00"

  Cenário: a segunda página não repete linhas e mantém o total da célula
    Quando abro a célula de "1.701" no mês "2194-03" na página 0 com 3 por página
    E abro também a página 1 com 3 por página
    Então as duas páginas somam 4 linhas sem repetir e o total é "87.00" nas duas
    E as linhas seguem a ordem de data e de inclusão

  Esquema do Cenário: parâmetros inválidos são recusados
    Quando abro pela rota a célula de "1.701" com "<parametros>"
    Então a rota recusa com 400 e a mensagem "<mensagem>"

    Exemplos:
      | parametros                         | mensagem                                             |
      | mes=2194-03&dia=2194-03-10         | Informe o dia ou o mês da célula, e só um dos dois. |
      |                                    | Informe o dia ou o mês da célula, e só um dos dois. |
      | mes=2194-03&tamanho=0              | O tamanho da página deve ser de 1 a 100.             |
      | mes=2194-03&tamanho=101            | O tamanho da página deve ser de 1 a 100.             |
      | mes=2194-03&pagina=-1              | A página deve ser zero ou maior.                     |
      | dia=2194-02-30                     | Valor inválido para 'dia'.                           |
      | mes=2194-13                        | Valor inválido para 'mes'.                           |

  Cenário: qualificador de outro plano é recusado
    Dado o qualificador "1.702" do plano de 2193
    Quando abro pela rota a célula de "1.702" com "mes=2194-03"
    Então a rota recusa com 400 e a mensagem "O qualificador informado não pertence ao plano do exercício consultado."

  Cenário: documento e atributos exibíveis vêm da staging, limpos de controle
    Dado um lançamento de entrada de "9.00" em "1.701.2" no dia 2194-03-12 vindo da staging com o documento "NE\t0042" e os atributos ug "UG<b>1\u0000X" e obs "CPF 123"
    E o termo "DFC94 Unidade" do atributo "ug" exibível
    E o termo "DFC94 Observação" do atributo "obs" não exibível
    Quando abro a célula de "1.701.2" no dia "2194-03-12"
    Então o lançamento traz o documento "NE 0042" e a coluna "DFC94 Unidade" com "UG<b>1 X"
    E nenhum valor do atributo "obs" aparece na resposta
    E o detalhe do lançamento traz "DFC94 Unidade" com "UG<b>1 X" e não traz "DFC94 Observação"
    E o texto livre do documento não foi para o log

  Cenário: lançamento sem staging não tem detalhe
    Quando abro a célula de "1.701.2" no dia "2194-03-10"
    Então o lançamento não tem detalhe
    E pedir o detalhe dele responde 404 com "Este lançamento não tem documento de origem."

  Cenário: lançamento que não existe mais
    Quando peço o detalhe do lançamento 999999999
    Então a rota responde 404 com "Lançamento não encontrado. A carga pode ter sido refeita: atualize o relatório."

  Cenário: sem termos exibíveis o detalhe avisa
    Dado um lançamento de entrada de "9.00" em "1.701.2" no dia 2194-03-12 vindo da staging com o documento "NE1" e os atributos ug "U" e obs "O"
    Quando peço o detalhe do último lançamento da staging
    Então o detalhe avisa "Nenhum atributo do documento está marcado como exibível no dicionário de termos."

  Cenário: sem a permissão do DFC não lista
    Quando um usuário sem acesso ao DFC abre a célula de "1.701" no mês "2194-03"
    Então a rota recusa com 403

  Cenário: só os cinco primeiros termos exibíveis viram coluna; o detalhe traz todos
    Dado um lançamento de entrada de "9.00" em "1.701.2" no dia 2194-03-12 vindo da staging com o documento "NE2" e os atributos ug "U" e obs "O"
    E seis termos exibíveis "DFC94 A" a "DFC94 F" do atributo "ug"
    Quando abro a célula de "1.701.2" no dia "2194-03-12"
    Então as colunas extras são "DFC94 A, DFC94 B, DFC94 C, DFC94 D, DFC94 E"
    E o detalhe do último lançamento da staging traz 6 atributos

  Cenário: tamanho padrão é 50, 100 é aceito e página além do fim é recusada
    Quando abro a célula de "1.701" no mês "2194-03"
    Então o tamanho da página é 50
    Quando abro pela rota a célula de "1.701" com "mes=2194-03&tamanho=100"
    Então a rota responde 200 com 4 lançamentos
    Quando abro pela rota a célula de "1.701" com "mes=2194-03&tamanho=100&pagina=21474837"
    Então a rota recusa com 400 e a mensagem "A página informada está além do fim da lista."

  Cenário: qualificador inexistente é recusado
    Quando abro pela rota a célula de seq 99999999 com "mes=2194-03"
    Então a rota recusa com 400 e a mensagem "O qualificador informado não pertence ao plano do exercício consultado."

  Cenário: o pai com movimento próprio soma o próprio nó; a linha "próprio" pela rota só o nó
    Dado um lançamento de entrada de "5.00" em "1.701" no dia 2194-03-15
    Quando abro a célula de "1.701" no mês "2194-03"
    Então a célula tem 5 lançamentos e total "92.00"
    Quando abro pela rota a célula de "1.701" com "mes=2194-03&proprio=1"
    Então a rota responde 200 com 1 lançamentos e total "5.00"

  Cenário: o último dia do mês entra na célula do mês; inativo não entra
    Dado um lançamento de entrada de "11.00" em "1.701.2" no dia 2194-03-31
    E um lançamento inativo de entrada de "1000.00" em "1.701.2" no dia 2194-03-31
    Quando abro a célula de "1.701.2" no mês "2194-03"
    Então a célula tem 2 lançamentos e total "41.00"

  Cenário: a lista segue a data, não a ordem de inclusão
    Dado um lançamento de entrada de "1.00" em "1.701.1" no dia 2194-03-05
    Quando abro a célula de "1.701.1" no mês "2194-03"
    Então as datas listadas são "05/03/2194, 10/03/2194, 10/03/2194, 11/03/2194"

  Cenário: termo exibível inativado sai das colunas
    Dado um lançamento de entrada de "9.00" em "1.701.2" no dia 2194-03-12 vindo da staging com o documento "NE3" e os atributos ug "U" e obs "O"
    E o termo "DFC94 Unidade" do atributo "ug" exibível
    E o termo "DFC94 Unidade" é inativado
    Quando abro a célula de "1.701.2" no dia "2194-03-12"
    Então as colunas extras são ""

  Cenário: projetado em mês já fechado lista os lançamentos realizados
    Dado um cenário qualquer para a célula
    E hoje é 15/06/2195 na célula
    Quando abro a célula projetada de "1.701" no mês "2194-03"
    Então a célula tem 4 lançamentos e total "87.00"

  Cenário: detalhe com a linha de staging removida
    Dado um lançamento de entrada de "9.00" em "1.701.2" no dia 2194-03-12 vindo da staging com o documento "NE4" e os atributos ug "U" e obs "O"
    E a linha de staging desse lançamento foi removida
    Quando peço o detalhe do último lançamento da staging
    Então a rota responde 404 com "O detalhe deste documento não está mais disponível."

  Cenário: detalhe de lançamento inativo não é encontrado
    Dado um lançamento de entrada de "9.00" em "1.701.2" no dia 2194-03-12 vindo da staging com o documento "NE5" e os atributos ug "U" e obs "O"
    E esse lançamento foi inativado
    Quando peço o detalhe do último lançamento da staging
    Então a rota responde 404 com "Lançamento não encontrado. A carga pode ter sido refeita: atualize o relatório."

  Cenário: sem a permissão do DFC não vê o detalhe
    Dado um lançamento de entrada de "9.00" em "1.701.2" no dia 2194-03-12 vindo da staging com o documento "NE6" e os atributos ug "U" e obs "O"
    Quando um usuário sem acesso ao DFC pede o detalhe do último lançamento da staging
    Então a rota recusa com 403

  Cenário: mês fora do formato AAAA-MM é recusado
    Quando abro pela rota a célula de "1.701" com "mes=2194-3"
    Então a rota recusa com 400 e a mensagem "Valor inválido para 'mes'."

  Cenário: projetado no mês corrente traz o item informativo, não os lançamentos
    Dado um cenário qualquer para a célula
    E hoje é 15/03/2194 na célula
    Quando abro a célula projetada de "1.701" no mês "2194-03"
    Então a célula traz só o item informativo da projeção

  Cenário: a rota sem tamanho usa o padrão de 50
    Quando abro pela rota a célula de "1.701" com "mes=2194-03"
    Então a rota responde 200 com 4 lançamentos e tamanho 50
