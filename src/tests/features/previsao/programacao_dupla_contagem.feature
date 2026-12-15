# language: pt
Funcionalidade: Prévia e dupla contagem da programação de desembolso (R48)
  Como analista do Tesouro
  Quero ver o que a marcação pela programação calcularia e o quanto o cronograma é cumprido
  E ser avisado quando duas marcações alcançam as mesmas cotas

  Contexto:
    Dado o plano de 2258 com o bloco "2.965" e as folhas "2.965.1" e "2.965.2" e o bloco "2.964" com a folha "2.964.1"
    E os órgãos 965001 e 965002
    E um cenário "Cenário DC39 base" com ano-base 2258

  Cenário: Prévia com aderência medida até o último mês encerrado
    Dado hoje é 15/04/2257
    E cotas de 1000.00 do órgão 965001 em 2257 de janeiro a março
    E realizado de 800.00 por mês em "2.965.1" em 2257 de janeiro a março
    E cotas de 500.00 do órgão 965001 em 2258-02
    Quando peço a prévia do nó "2.965" com o fator "0,9"
    Então o projetado anual é 450.00
    E a aderência de 2257 é 0.8 em 3 meses

  Cenário: Aderência sem mês encerrado
    Dado hoje é 15/01/2256
    E cotas de 500.00 do órgão 965001 em 2258-02
    Quando peço a prévia do nó "2.965" com o fator "1"
    Então a aderência diz "O ano 2257 ainda não tem mês encerrado: não há aderência a medir."

  Cenário: Aderência sem programação no ano medido
    Dado hoje é 15/04/2258
    Quando peço a prévia do nó "2.965" com o fator "1"
    Então a prévia diz "O cronograma da programação de desembolso para 2258 ainda não foi cadastrado."
    E a aderência diz "Sem programação de desembolso em 2257 com esses filtros: não há como medir a aderência."

  Cenário: Prévia recusa receita e configuração inválida
    Dado a receita "1.965.1" no plano de 2258
    Quando peço a prévia do nó "1.965.1" com o fator "1"
    Então a recusa diz "O método Programação de desembolso só vale para qualificadores de despesa."
    Quando peço a prévia do nó "2.965" com o fator "3"
    Então a recusa diz "O fator de execução da programação deve ser maior que 0 e no máximo 2."

  Cenário: Filtros que podem cruzar avisam na gravação
    Dado o nó "2.965" marcado com a programação dos órgãos "965001,965002"
    Quando marco o nó "2.964" com a programação dos órgãos "965002"
    Então a gravação avisa "Atenção: as marcações de programação de desembolso de 2.964 e 2.965 podem alcançar as mesmas cotas: confira os filtros para não contar o valor duas vezes."

  Cenário: Inclusão contida na exclusão da outra não avisa
    Dado o nó "2.965" marcado com a programação dos órgãos "965001"
    Quando marco o nó "2.964" com a programação excluindo os órgãos "965001"
    Então a gravação não avisa

  Cenário: Descendente com método próprio avisa nos dois sentidos
    Dado o nó "2.965" marcado com a programação dos órgãos "965001"
    Quando marco a folha "2.965.2" com valor fixo anual de 1200
    Então a gravação avisa "Atenção: 2.965.2 tem método próprio (VALOR_FIXO) e fica fora do total da programação de desembolso de 2.965: a programação vai para as demais folhas de 2.965 e 2.965.2 é projetado por fora."
    Quando marco o nó "2.965" com a programação dos órgãos "965001"
    Então a gravação avisa "Atenção: 2.965.2 tem método próprio (VALOR_FIXO) e fica fora do total da programação de desembolso de 2.965: a programação vai para as demais folhas de 2.965 e 2.965.2 é projetado por fora."

  Cenário: Cotas em comum no cálculo
    Dado cotas de 5000.00 do órgão 965001 em 2258-03
    E o nó "2.965.1" marcado com a programação dos órgãos "965001"
    E o nó "2.964.1" marcado com a programação dos órgãos "965001"
    Quando executo o cenário
    Então a execução avisa "As marcações de programação de desembolso de 2.964.1 e 2.965.1 alcançam as mesmas cotas de 2258 (R$ 5.000,00 em comum no ano): o valor pode estar contado duas vezes."

  Cenário: Filtros disjuntos não avisam no cálculo
    Dado cotas de 5000.00 do órgão 965001 em 2258-03
    E cotas de 100.00 do órgão 965002 em 2258-03
    E o nó "2.965.1" marcado com a programação dos órgãos "965001"
    E o nó "2.964.1" marcado com a programação dos órgãos "965002"
    Quando executo o cenário
    Então a execução não avisa cotas em comum
