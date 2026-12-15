# language: pt
Funcionalidade: Candidatos ordenados no conector de arquivo (extracao-configuravel R34)
  Change candidatos-ordenados-no-conector-de-arquivo — porte da lista ordenada
  de arquivos da referência. O par diretório/padrão é o 1º candidato; as
  alternativas (até 4, mesmo layout) são tentadas em ordem; só a ausência faz
  passar ao próximo. Pastas e arquivos fictícios.

  Cenário: O primeiro encontrado é lido; alternativa usada gera aviso
    Dado as pastas "principal" e "reserva" com o arquivo do dia 01/03/2163 só na "reserva"
    Quando o conector lê o dia 01/03/2163 com a "principal" e a alternativa "reserva"
    Então sai 1 linha do arquivo da "reserva" e o aviso "lido o candidato alternativo 2: o prioritário não estava disponível"
    Dado o arquivo do dia 01/03/2163 também na "principal"
    Quando o conector lê o dia 01/03/2163 com a "principal" e a alternativa "reserva"
    Então sai 1 linha do arquivo da "principal" e nenhum aviso

  Cenário: Arquivo encontrado e recusado não cai para a alternativa
    Dado as pastas "principal" e "reserva" com o arquivo do dia 01/03/2163 nas duas, o da "principal" com cabeçalho errado
    Quando o conector lê o dia 01/03/2163 com a "principal" e a alternativa "reserva"
    Então sai só o erro do arquivo da "principal"

  Cenário: Dia sem arquivo só se todos os candidatos faltarem
    Dado as pastas "principal" e "reserva" vazias
    Quando o conector lê o dia 01/03/2163 com a "principal" e a alternativa "reserva"
    Então não sai nada

  Cenário: Validação dos candidatos
    Então a configuração com candidato repetido é recusada
    E a configuração que mistura padrão com data e nome fixo é recusada
    E a configuração com 5 alternativas é recusada
    E a alternativa com ".." no padrão é recusada
    E a alternativa com diretório fora da raiz de extração é recusada

  Cenário: O teste de conexão percorre as alternativas
    Então o teste de conexão falha quando a pasta da alternativa não existe

  Cenário: Pela tela, as alternativas são gravadas, pré-carregadas e preservadas na edição
    Quando cadastro pela tela uma fonte de arquivo com a alternativa "reserva"
    Então a fonte tem 1 alternativa
    E o formulário de edição traz a alternativa "reserva"
    Quando edito pela tela só o nome da fonte de arquivo
    Então a fonte tem 1 alternativa
    Quando edito pela tela a fonte com as alternativas "não é json"
    Então a edição é recusada com "Configuração inválida: 'alternativas' deve ser uma lista em JSON."

  Cenário: Na importação pela tela, o dia sai do nome de uma alternativa
    Então o dia do nome "alt_20630301.csv" sai pelo padrão da alternativa

  # --- revisão de candidatos-ordenados-no-conector-de-arquivo ---------------------

  Cenário: Duas alternativas de padrões distintos são tentadas em ordem
    Dado as pastas "principal", "alt1" e "alt2" com o arquivo do dia 01/03/2163 nas duas alternativas, cada uma no seu padrão
    Quando o conector lê o dia 01/03/2163 com a "principal" e as alternativas "alt1" e "alt2"
    Então sai 1 linha do arquivo da "alt1" e o aviso "lido o candidato alternativo 2: o prioritário não estava disponível"

  Cenário: Erro que não é ausência não cai para a alternativa
    Dado as pastas "principal" e "reserva" com o arquivo do dia 01/03/2163 só na "reserva"
    Quando o conector lê o dia 01/03/2163 com a "principal" falhando por erro de leitura e a alternativa "reserva"
    Então a leitura falha com o erro da "principal"

  Cenário: Validação fina dos candidatos
    Então o padrão "{0.foo}.csv" é recusado como inválido
    E o padrão "sub/x_{:%Y%m%d}.csv" é recusado como inválido
    E a alternativa igual à principal com barra no fim é recusada como repetida
    E uma fonte FTP aceita diretório remoto fora da raiz local
    E pela tela, alternativas que não são lista em JSON são recusadas
