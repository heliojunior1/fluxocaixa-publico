# language: pt
Funcionalidade: Cotas da programação com qualificador e fonte (desembolso R21)
  Como analista do Tesouro
  Quero registrar a cota por qualificador e fonte
  Para que a previsão leia o cronograma com o mesmo recorte do orçamento

  Contexto:
    Dado o plano de 2253 com a despesa "2.970.1" e a receita "1.970.1"
    E o órgão 970001 e as fontes "1.970" e "1.971" vigentes em 2253

  Cenário: Cota com qualificador e fonte registrada
    Quando registro uma cota de 1000.00 do órgão 970001 em 2253-03 para "2.970.1" na fonte "1.970"
    Então a grade de 2253 tem a linha 3, "2.970.1", "1.970", "970001", 1000.00

  Cenário: Fontes diferentes não se inativam
    Dado uma cota de 1000.00 do órgão 970001 em 2253-05 para "2.970.1" na fonte "1.970"
    Quando registro uma cota de 300.00 do órgão 970001 em 2253-05 para "2.970.1" na fonte "1.971"
    Então há 2 cotas ativas do órgão 970001 em 2253-05

  Cenário: A mesma chave completa inativa a anterior
    Dado uma cota de 1000.00 do órgão 970001 em 2253-06 para "2.970.1" na fonte "1.970"
    Quando registro uma cota de 1200.00 do órgão 970001 em 2253-06 para "2.970.1" na fonte "1.970"
    Então há 1 cotas ativas do órgão 970001 em 2253-06

  Esquema do Cenário: Qualificador inválido é recusado
    Quando registro uma cota com o qualificador <qualificador>
    Então a recusa diz "<mensagem>"

    Exemplos:
      | qualificador | mensagem                                        |
      | receita      | O qualificador da cota precisa ser de despesa.  |
      | inativo      | Qualificador da cota inexistente ou inativo.    |
      | inexistente  | Qualificador da cota inexistente ou inativo.    |
      | outro plano  | O qualificador da cota não é do plano de 2253.  |

  Cenário: Fonte inativa é recusada
    Quando registro uma cota com uma fonte inativa
    Então a recusa diz "Fonte de recurso da cota inexistente ou inativa."

  Cenário: Planilha com qualificador e fonte
    Quando importo a planilha de programação de 2253 com as linhas
      | mes | orgao  | valor  | ato | qualificador | fonte |
      | 7   | 970001 | 500,00 | d-1 | 2.970.1      | 1.971 |
      | 8   | 970001 | 400,00 | d-1 |              |       |
      | 9   | 970001 | 100,00 | d-1 | 1.970.1      |       |
      | 10  | 970001 | 100,00 | d-1 | 2.999.9      |       |
      | 11  | 970001 | 100,00 | d-1 |              | 9.999 |
    Então a linha 3 da prévia é recusada com "O qualificador da cota precisa ser de despesa."
    E a linha 4 da prévia é recusada com "Qualificador '2.999.9' não cadastrado no plano de 2253."
    E a linha 5 da prévia é recusada com "Fonte '9.999' não cadastrada."
    E ao confirmar, a grade de 2253 tem a linha 7, "2.970.1", "1.971", "970001", 500.00
    E a grade de 2253 tem a linha 8, "", "", "970001", 400.00

  Cenário: Planilha antiga, sem as colunas novas, continua valendo
    Quando importo a planilha de programação de 2253 com as linhas
      | mes | orgao  | valor  | ato |
      | 12  | 970001 | 250,00 | d-2 |
    Então ao confirmar, a grade de 2253 tem a linha 12, "", "", "970001", 250.00

  Cenário: Cota global e detalhada do mesmo mês geram aviso
    Dado uma cota de 1000.00 do órgão 970001 em 2253-02 para "2.970.1" na fonte "1.970"
    E uma cota global de 400.00 do órgão 970001 em 2253-02
    Então a programação de 2253 avisa "O órgão 970001 tem cota global e cota detalhada em 02/2253: as duas somam no previsto."
    E o previsto mensal de 2253-02 é 1400.00

  Cenário: Opções do ano por código
    Dado uma cota de 1000.00 do órgão 970001 em 2253-03 para "2.970.1" na fonte "1.970"
    E uma cota global de 400.00 do órgão 970001 em 2253-04
    Então as opções de 2253 são qualificadores "2.970.1", fontes "1.970" e órgãos "970001"
