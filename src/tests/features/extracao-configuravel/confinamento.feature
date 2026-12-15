# language: pt
Funcionalidade: Confinamento de destino dos conectores
  Spec extracao-configuravel R23 (change confinar-conectores-extracao)

  O cadastro de fonte é parametrizável pelo usuário — é o princípio de produto.
  O que faltava era delimitar o que o parâmetro pode ALCANÇAR.

  O `diretorio` recusava apenas `..`, então caminho absoluto passava:
  `diretorio=/etc` + `padrao_nome=passwd` lia arquivo do servidor e devolvia o
  conteúdo no detalhe da execução — inclusive `/proc/self/environ`, que guarda
  as credenciais `${VAR}` dos próprios conectores.

  Os destinos de rede aceitavam qualquer host, incluindo o endereço de
  metadados de nuvem, com origem dentro da rede do provedor.

  Contexto:
    Dado que estou autenticado como administrador
    E um sistema de origem "SIS_C" cadastrado
    E uma raiz de extração configurada

  Cenário: Diretório dentro da raiz é aceito
    Quando cadastro a fonte local "Fonte Confinada OK" com diretório dentro da raiz
    Então a fonte "Fonte Confinada OK" existe

  Cenário: Diretório absoluto fora da raiz é recusado
    Quando cadastro a fonte local "Fonte Fora" com o diretório "/etc"
    Então o cadastro é recusado citando a raiz de extração
    E a fonte "Fonte Fora" não existe

  Cenário: Symlink apontando para fora da raiz é recusado
    Dado um link simbólico dentro da raiz apontando para fora dela
    Quando cadastro a fonte local "Fonte Symlink" com o diretório do link
    Então o cadastro é recusado citando a raiz de extração
    E a fonte "Fonte Symlink" não existe

  Cenário: Host de metadados de nuvem é recusado
    Quando cadastro a fonte de API "Fonte Metadados" apontando para "http://169.254.169.254/latest/"
    Então o cadastro é recusado citando destino interno
    E a fonte "Fonte Metadados" não existe

  Cenário: Host de loopback é recusado
    Quando cadastro a fonte de API "Fonte Loopback" apontando para "http://127.0.0.1:8000/api"
    Então o cadastro é recusado citando destino interno
    E a fonte "Fonte Loopback" não existe

  Cenário: Host interno explicitamente permitido é aceito
    Dado que o host "10.0.0.5" está declarado como permitido
    Quando cadastro a fonte de API "Fonte Interna OK" apontando para "http://10.0.0.5/api"
    Então a fonte "Fonte Interna OK" existe

  Cenário: Banco SQLite fora da raiz é recusado
    Quando cadastro a fonte SQL "Fonte SQLite Fora" apontando para um arquivo fora da raiz
    Então o cadastro é recusado citando a raiz de extração
    E a fonte "Fonte SQLite Fora" não existe

  # change endurecer-extracao (extracao-configuravel R7, R47, R48, R50)

  Cenário: Variável de infraestrutura é recusada no cadastro
    Quando cadastro a fonte de API "Fonte Segredo Infra" com o token "${SECRET_KEY}"
    Então o cadastro é recusado citando o prefixo das credenciais
    E a fonte "Fonte Segredo Infra" não existe

  Cenário: Fonte antiga com variável sem o prefixo falha com orientação
    Dado uma fonte "Fonte Antiga Sem Prefixo" gravada antes da regra com token "${TOKEN_ANTIGO_BDD}"
    Quando executo a fonte "Fonte Antiga Sem Prefixo"
    Então a execução da fonte "Fonte Antiga Sem Prefixo" fica ERRO citando "prefixo EXTRACAO_CRED_"

  Cenário: Credencial que resolve para host interno é recusada na execução
    Dado a variável "EXTRACAO_CRED_URL_BDD" apontando para "postgresql://u:p@10.0.0.5/db"
    E a fonte SQL "Fonte URL Resolvida" cadastrada com a URL "${EXTRACAO_CRED_URL_BDD}"
    Quando executo a fonte "Fonte URL Resolvida"
    Então a execução da fonte "Fonte URL Resolvida" fica ERRO citando "destino interno"

  Cenário: Caminho de API que troca o host é recusado
    Quando cadastro a fonte de API "Fonte Caminho Desvio" com o caminho "@outro.exemplo.test/x"
    Então o cadastro é recusado
    E a fonte "Fonte Caminho Desvio" não existe

  Cenário: Host escondido na query da URL SQL é recusado
    Quando cadastro a fonte SQL "Fonte Host Escondido" com a URL "postgresql://u:p@banco.exemplo.test/db?dsn=hostaddr%3D127.0.0.1"
    Então o cadastro é recusado citando "Parâmetro não permitido na URL de conexão: dsn"
    E a fonte "Fonte Host Escondido" não existe

  Cenário: Teste de conexão com credencial que resolve para host interno é recusado
    Dado a variável "EXTRACAO_CRED_URL_TESTE_BDD" apontando para "postgresql://u:p@10.0.0.5/db"
    E a fonte SQL "Fonte URL Teste" cadastrada com a URL "${EXTRACAO_CRED_URL_TESTE_BDD}"
    Quando testo a conexão da fonte "Fonte URL Teste"
    Então o teste de conexão é recusado citando "destino interno"

  Cenário: Segredo com forma de referência não vaza na revalidação
    Dado a variável "EXTRACAO_CRED_SENHA_BDD" apontando para "${minha-senha-real}"
    E uma fonte "Fonte Segredo Estranho" gravada antes da regra com token "${EXTRACAO_CRED_SENHA_BDD}"
    Quando executo a fonte "Fonte Segredo Estranho"
    Então o detalhe da execução da fonte "Fonte Segredo Estranho" não contém "minha-senha-real"

  Cenário: Consulta com segunda instrução é recusada
    Quando cadastro a fonte SQL "Fonte Duas Instrucoes" com a consulta "SELECT 1 AS x; DROP TABLE t"
    Então o cadastro é recusado citando somente leitura
    E a fonte "Fonte Duas Instrucoes" não existe
