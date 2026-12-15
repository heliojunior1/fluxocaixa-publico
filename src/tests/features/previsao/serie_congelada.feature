# language: pt
@previsao
Funcionalidade: Série de entrada congelada na versão (previsao R39)
  A versão guarda a série histórica que alimentou o cálculo, por perna, raiz,
  ano e mês, de janeiro de ano-base − 4 a dezembro de ano-base − 1. Dentro do
  período carregado da perna (previsao R40), mês sem movimento vale zero;
  fora, não há linha. O perfil
  mensal do cenário ANUAL de versão publicada com série vem da série gravada:
  corrigir lançamento depois não muda o DFC dessa versão. Ilha: rubricas
  "1.939" e "2.939" do plano de 2141, cenários "SER36 ...".

  Contexto:
    Dado a receita "1.939" e a despesa "2.939" do plano de 2141

  Cenário: a versão salva congela a série na janela, em magnitude
    Dado lançamentos de receita em "1.939": "100.00" em "2136-05-10", "200.00" em "2138-02-10" e "50.00" em "2138-04-10"
    E um lançamento de despesa de "80.00" em "2.939" em "2139-05-10"
    E o último mês encerrado é dezembro de 2140
    E o cenário "SER36 A" ANUAL de 2141
    Quando salvo a versão "S1" do cenário "SER36 A"
    Então a série da versão "S1" para "1.939" é "2138-02=200.00, 2138-03=0.00, 2138-04=50.00"
    E a série da versão "S1" para "1.939" cobre de "2137-01" a "2140-12"
    E a série da versão "S1" para "2.939" é "2139-05=80.00"
    E a série da versão "S1" para "2.939" cobre de "2137-01" a "2140-12"
    E o resumo da versão "S1" marca a série de 2137 a 2140

  Cenário: lançamento corrigido depois não muda o DFC da versão publicada
    Dado lançamentos de receita em "1.939": "900.00" em "2140-01-10" e "300.00" em "2140-02-10"
    E o cenário "SER36 A" ANUAL de 2141
    E a versão "S2" salva no cenário "SER36 A" projetando "1200.00" no ano para "1.939" e publicada
    Quando lanço "1200.00" de receita em "1.939" em "2140-12-10"
    Então o DFC de 2141 do cenário "SER36 A" projeta para "1.939" "900.00" em janeiro, "300.00" em fevereiro e "0.00" em dezembro
    Quando a versão "S2" perde o marcador de série
    Então o DFC de 2141 do cenário "SER36 A" projeta para "1.939" "450.00" em janeiro, "150.00" em fevereiro e "600.00" em dezembro

  Cenário: a série é do cálculo, não da publicação; apagar o rascunho apaga a série
    Dado lançamentos de receita em "1.939": "100.00" em "2139-01-10" e "100.00" em "2139-02-10"
    E o último mês encerrado é dezembro de 2140
    E o cenário "SER36 A" ANUAL de 2141
    Quando salvo a versão "S3" do cenário "SER36 A"
    E lanço "999.00" de receita em "1.939" em "2139-03-10"
    E publico a versão "S3" do cenário "SER36 A"
    Então a série da versão "S3" para "1.939" é "2139-01=100.00, 2139-02=100.00"
    Quando salvo a versão "S4" do cenário "SER36 A"
    E apago a versão "S4" do cenário "SER36 A"
    Então não sobra série da versão apagada

  Cenário: a tela de detalhe mostra a série de uma rubrica por vez
    Dado lançamentos de receita em "1.939": "100.00" em "2139-01-10" e "40.00" em "2139-03-10"
    E um lançamento de despesa de "80.00" em "2.939" em "2139-02-10"
    E o último mês encerrado é junho de 2139
    E o cenário "SER36 A" ANUAL de 2141
    Quando salvo a versão "S5" do cenário "SER36 A"
    E abro o detalhe da versão "S5" na rubrica "1.939"
    Então a série de entrada mostra "100,00" em janeiro de 2139, "0,00" em fevereiro e "ausente" em dezembro de 2139
    Quando o mês 3 de 2139 da série de "1.939" na versão "S5" é estimado
    E abro o detalhe da versão "S5" na rubrica "1.939"
    Então o mês 3 de 2139 aparece como "40,00*" com a marca de estimado
    Quando abro o detalhe da versão "S5" na rubrica "2.939"
    Então a série de entrada mostra "0,00" em janeiro de 2139, "80,00" em fevereiro e "ausente" em dezembro de 2139
    Quando a versão "S5" não tem série gravada
    E abro o detalhe da versão "S5" na rubrica "1.939"
    Então a tela mostra "Sem série de entrada gravada."
