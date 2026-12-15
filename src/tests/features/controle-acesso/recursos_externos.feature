# language: pt
Funcionalidade: Telas sem recurso de origem externa
  Spec controle-acesso R11 (change higiene-de-codigo-aberto)

  O template base foi limpo, mas cinco relatórios ainda pediam o Chart.js a um
  CDN — bloqueado pela política de segurança de conteúdo, a um afrouxamento
  dela de executar código de terceiro em sessão autenticada.

  Contexto:
    Dado que estou autenticado como administrador

  Cenário: Nenhum template referencia recurso externo
    Quando inspeciono todos os templates da aplicação
    Então nenhum script, folha de estilo ou fonte vem de origem externa

  Esquema do Cenário: Relatório com gráfico usa só a biblioteca da aplicação
    Quando abro o relatório "<caminho>"
    Então a página não carrega script de origem externa
    E a página carrega a biblioteca de gráficos servida pela aplicação

    Exemplos:
      | caminho                         |
      | /relatorios/backtest            |
      | /relatorios/resumo              |
      | /relatorios/controle-despesa    |
      | /relatorios/ldo-orcamento       |
      | /relatorios/previsao-receita    |
