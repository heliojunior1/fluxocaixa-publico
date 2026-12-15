# language: pt
Funcionalidade: Prever despesa pela programação de desembolso (R47)
  Como analista do Tesouro
  Quero projetar a despesa pelo cronograma das cotas de desembolso
  Para usar a programação oficial onde ela existe, sem inventar valor onde não existe

  Contexto:
    Dado o plano de 2256 com o bloco "2.967" e as folhas "2.967.1" e "2.967.2"
    E os órgãos 967001 e 967002 e a fonte "1.967" vigente em 2256
    E um cenário "Cenário PD39 base" com ano-base 2256

  Cenário: Folha sem realizado recebe o total com o fator
    Dado cotas de 1000.00 do órgão 967001 em 2256-03
    Quando marco a folha "2.967.1" com a programação e o fator "0,9"
    E executo o cenário
    Então a folha "2.967.1" é projetada em 900.00 no mês 3

  Cenário: Nó rateado pela participação no realizado
    Dado cotas de 1000.00 do órgão 967001 em 2256-04
    E a folha "2.967.1" com 600.00 de realizado em 2255
    E a folha "2.967.2" com 200.00 de realizado em 2255
    Quando marco o bloco "2.967" com a programação
    E executo o cenário
    Então a folha "2.967.1" é projetada em 750.00 no mês 4
    E a folha "2.967.2" é projetada em 250.00 no mês 4

  Cenário: Órgãos excluídos e fonte filtram as cotas
    Dado cotas de 1000.00 do órgão 967001 em 2256-05
    E cotas de 300.00 do órgão 967002 em 2256-05
    E cotas de 50.00 do órgão 967001 em 2256-05 na fonte "1.967"
    Quando marco a folha "2.967.1" com a programação excluindo o órgão "967002"
    E executo o cenário
    Então a folha "2.967.1" é projetada em 1050.00 no mês 5
    Quando marco a folha "2.967.1" com a programação na fonte "1.967"
    E executo o cenário
    Então a folha "2.967.1" é projetada em 50.00 no mês 5

  Cenário: Filtro por qualificador casa o código exato
    Dado cotas de 700.00 do órgão 967001 em 2256-06 para o qualificador "2.967.2"
    E cotas de 100.00 do órgão 967001 em 2256-06
    Quando marco a folha "2.967.1" com a programação do qualificador "2.967.2"
    E executo o cenário
    Então a folha "2.967.1" é projetada em 700.00 no mês 6

  Cenário: Ano sem cronograma vira lacuna com aviso
    Quando marco a folha "2.967.1" com a programação
    E executo o cenário
    Então a folha "2.967.1" fica em lacuna com "O cronograma da programação de desembolso para 2256 ainda não foi cadastrado."
    E a execução avisa "O cronograma da programação de desembolso para 2256 ainda não foi cadastrado."

  Cenário: Filtro sem valores vira lacuna; meses zerados geram aviso
    Dado cotas de 1000.00 do órgão 967001 em 2256-01
    Quando marco a folha "2.967.1" com a programação excluindo o órgão "967001"
    E executo o cenário
    Então a folha "2.967.1" fica em lacuna com "Sem valores na programação de desembolso para 2256 com os filtros de 2.967.1 (qualificadores todos; fontes todas; órgãos exceto 967001)."
    Quando marco a folha "2.967.1" com a programação
    E executo o cenário
    Então a folha "2.967.1" é projetada em 1000.00 no mês 1
    E a execução avisa "A programação de desembolso de 2.967.1 não tem valor em fevereiro, março, abril, maio, junho, julho, agosto, setembro, outubro, novembro e dezembro de 2256: esses meses ficam sem projeção pela programação."

  Cenário: Nó sem realizado para ratear vira lacuna
    Dado cotas de 1000.00 do órgão 967001 em 2256-04
    Quando marco o bloco "2.967" com a programação
    E executo o cenário
    Então a folha "2.967.2" fica em lacuna com "Nenhuma folha do bloco tem realizado para ratear a programação de desembolso: o total não foi projetado."

  Cenário: Método como padrão da perna é recusado
    Quando crio o cenário "Cenário PD39 padrão" com a programação como padrão da despesa
    Então a recusa diz "O método Programação de desembolso só pode ser marcado em qualificadores de despesa: a programação não cobre toda a despesa e não serve como método padrão da perna."

  Esquema do Cenário: Configuração inválida é recusada
    Quando marco a folha "2.967.1" com a configuração <configuracao>
    Então a recusa diz "<mensagem>"

    Exemplos:
      | configuracao                                              | mensagem                                                                                           |
      | {"orgaos": ["967001"], "orgaos_excluidos": ["967002"]}    | Informe os órgãos a incluir ou os órgãos a excluir da programação: só uma das duas listas.        |
      | {"fator_execucao": "0"}                                   | O fator de execução da programação deve ser maior que 0 e no máximo 2.                            |
      | {"fator_execucao": "2,5"}                                 | O fator de execução da programação deve ser maior que 0 e no máximo 2.                            |
      | {"fator_execucao": "abc"}                                 | O fator de execução da programação deve ser maior que 0 e no máximo 2.                            |
      | {"fontes": {"a": 1}}                                      | Informe uma lista em fontes.                                                                       |

  Cenário: Configuração gravada normalizada
    Quando marco a folha "2.967.1" com a configuração {"orgaos": [" 967002", "967001", "967001", ""], "fontes": [], "fator_execucao": "1"}
    Então a marcação de "2.967.1" guarda {"orgaos": ["967001", "967002"]}

  Cenário: Receita não aceita o método
    Dado a receita "1.967.1" no plano de 2256
    Quando marco a folha "1.967.1" com a configuração {}
    Então a recusa contém "não se aplica a receita"

  Cenário: A versão grava o cronograma lido
    Dado cotas de 1000.00 do órgão 967001 em 2256-03
    Quando marco a folha "2.967.1" com a programação e o fator "0,9"
    E salvo a versão "v1" do cenário
    Então a versão guarda a programação de 2256 de "2.967.1" com 900.00 em março e a configuração {"fator_execucao": 0.9}

  Cenário: Cenário sem o método não lê a programação
    Quando executo o cenário
    Então a programação de desembolso não foi lida

  Cenário: O backtest não aceita o método
    Quando peço um backtest da despesa com o método "PROGRAMACAO"
    Então a recusa começa com "O método PROGRAMACAO não entra no backtest"
