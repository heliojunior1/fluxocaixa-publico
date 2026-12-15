# language: pt
Funcionalidade: Manipulador inline sem dado (controle-acesso R29)
  Change corrigir-xss-em-templates (CH-60). O navegador decodifica `&#39;`
  num atributo de evento antes de rodar o JavaScript: um nome com apóstrofo
  em `onclick="f('{{ nome|e }}')"` executava código. Os dados vão em `data-*`,
  com escape do template, e são lidos como texto.

  Cenário: Nome de órgão com apóstrofo não entra em atributo de evento
    Dado um órgão 976601 cadastrado com o nome "');window.__x=1;//"
    Quando abro a lista de órgãos
    Então nenhum atributo de evento da página contém "window.__x"
    E o botão de editar o órgão 976601 leva o nome escapado em data-args

  Cenário: Descrição de fundo com marcação não entra em atributo de evento
    Dado um fundo "F976601" cadastrado com a descrição "<img src=x onerror=alert(1)>"
    Quando abro a lista de fundos
    Então nenhum atributo de evento da página contém "onerror=alert"
    E a descrição aparece escapada na página
