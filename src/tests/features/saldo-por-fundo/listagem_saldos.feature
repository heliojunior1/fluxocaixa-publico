# language: pt
Funcionalidade: Listagem de saldos com filtros, paginação e ordenação (saldo-por-fundo R27)
  Change filtrar-e-paginar-listagem-de-saldos. Ilha 2160: contas fictícias
  990/0001/22-1 (A), 990/0001/22-2 (C) e 991/0001/22-3 (B), fundos L22A e
  L22B, sistema SISL22.

  Contexto:
    Dado a massa da listagem de saldos de 2160

  Cenário: Origem consolidada em branco quando mista e filtro de origem antes do agrupamento
    Quando listo o agregado de 10/03/2160
    Então a conta "22-1" tem saldo "150.00" e origem ""
    Quando listo o agregado de 10/03/2160 com origem "AUTOMATIZADO:SISL22"
    Então a conta "22-1" tem saldo "50.00" e origem "Automatizado - SISL22"
    Quando listo o agregado de 10/03/2160 com origem "MANUAL"
    Então a conta "22-1" tem saldo "100.00" e origem "Manual"
    Quando listo o agregado de 10/03/2160 com origem "QUALQUER"
    Então a conta "22-1" tem saldo "150.00" e origem ""
    Quando listo o agregado de 10/03/2160 com origem "AUTOMATIZADO:NAO_EXISTE"
    Então a listagem está vazia

  Cenário: Em "todos" o agregado não soma ativo com inativo, ativos primeiro
    Dado o saldo manual da conta "22-1" em 10/03/2160 regravado para "120.00"
    Quando listo o agregado de 10/03/2160 na situação "todos"
    Então a conta "22-1" aparece com "170.00" ativo e depois "100.00" inativo
    Quando listo o agregado de 10/03/2160 na situação "inativo"
    Então a conta "22-1" tem saldo "100.00" e origem "Manual"

  Cenário: Bancos, tipo de conta e o limite de bancos
    Quando listo o agregado de 10/03/2160 dos bancos "990"
    Então a listagem tem as contas "22-1"
    Quando listo o agregado de 10/03/2160 dos tipos de conta "sem"
    Então a listagem tem as contas "22-1"
    Quando listo o agregado de 10/03/2160 com 101 bancos
    Então a listagem é recusada com "Informe no máximo 100 bancos no filtro de saldos."
    E o banco "990" aparece no filtro como "Banco 990"

  Cenário: Conta inativa só mostra saldo de antes da inativação
    Quando listo o agregado de 09/03/2160 a 10/03/2160 da conta "22-2"
    Então a listagem tem só a data 09/03/2160

  Cenário: Paginação com total, última página e ordenação
    Dado 25 dias de saldo manual da conta "22-1" a partir de 01/05/2160
    Quando listo por fundo de maio de 2160 a página 1
    Então a página tem 20 linhas de 25 no total, página 1 de 2
    Quando listo por fundo de maio de 2160 a página 99
    Então a página tem 5 linhas de 25 no total, página 2 de 2
    Quando listo por fundo de maio de 2160 ordenado por "saldo" crescente
    Então o primeiro saldo é "1.00"

  Cenário: O combo de origem traz o sistema com saldo gravado
    Então o filtro de origem oferece "AUTOMATIZADO:SISL22"

  Cenário: Pela tela, filtros na URL e retorno à mesma consulta depois de gravar
    Quando abro a tela por fundo de 10/03/2160 filtrada pelo banco "990"
    Então a tela mostra "22-1" e não mostra "22-3"
    Quando abro a tela por fundo filtrada pelo banco "990" com a conta "22-3"
    Então a conta do filtro é descartada
    Quando edito pela tela o saldo manual de 10/03/2160 voltando à consulta do banco "990"
    Então volto para a consulta com "banco=990"

  # --- revisão de filtrar-e-paginar-listagem-de-saldos ----------------------------

  Cenário: A situação padrão lista só o ativo; fundo e data final filtram
    Dado o saldo manual da conta "22-1" em 10/03/2160 regravado para "120.00"
    Quando listo o agregado de 10/03/2160
    Então a conta "22-1" tem saldo "170.00" e origem ""
    Quando listo por fundo de 01/03/2160 a 10/03/2160 do fundo "L22B"
    Então a listagem por fundo tem só o fundo "L22B"
    Quando listo o agregado da conta "22-1" de 01/01/2160 a 09/03/2160
    Então a listagem está vazia

  Cenário: Ordenação por saldo independente da data e mista por último
    Dado saldos manuais da conta "22-3" em maio de 2160 de "30.00", "10.00" e "20.00"
    Quando listo por fundo de maio de 2160 ordenado por "saldo" crescente
    Então os saldos saem na ordem "10.00", "20.00", "30.00"
    Quando listo o agregado de 10/03/2160 ordenado por "origem" crescente
    Então a última linha tem origem ""

  Cenário: Tipo de conta pelo identificador e rótulo do banco conhecido
    Quando listo o agregado de 10/03/2160 do tipo de conta da conta "22-3"
    Então a listagem tem as contas "22-3"
    E o catálogo rotula o banco "1" como "001 — Banco do Brasil"

  Cenário: Entrada inválida é recusada com mensagem, não erro de servidor
    Quando abro a tela com "tipo_conta=%C2%B2"
    Então a tela recusa com "Tipo de conta inválido"
    Quando abro a tela com "seq_conta=99999999999999999999"
    Então a tela recusa com "Valor inválido para conta."
    Quando abro a tela com "visao=agregado&seq_fundo=1"
    Então a tela abre normalmente

  Cenário: Na visão por fundo, linha inativa não tem ações
    Dado o saldo manual da conta "22-1" em 10/03/2160 regravado para "120.00"
    Quando abro a tela por fundo de 10/03/2160 na situação todos
    Então a tela tem 4 linhas e 3 botões de editar
