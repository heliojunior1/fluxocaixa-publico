# language: pt
Funcionalidade: Previsão × Realizado por raiz, três anos e meses encerrados
  Spec relatorios R32 (change reescrever-previsao-x-realizado). Três anos até o
  de referência, um cenário por ano, versão inicial e final pela publicação,
  realizado só em meses encerrados e desvio calculado no servidor.

  # Isolamento: exercícios 2161–2163 e cenários "PR35 …", reservados a esta
  # feature e limpos ao fim de cada cenário. Relógio fixado em 15/05/2163 (o
  # último mês encerrado é abril) salvo quando o passo diz outra data.

  Contexto:
    Dado o plano de 2163 com a receita "1.83.1" e a despesa "2.83.1"

  Cenário: Rubrica renumerada aparece numa linha só
    Dado a receita "1.81.1" do plano de 2162 renumerada para "1.82.3" no plano de 2163
    E um lançamento de receita de "100.00" na rubrica "1.81.1" de 2162 em "2162-03-10"
    E um lançamento de receita de "50.00" na rubrica "1.82.3" de 2163 em "2163-02-10"
    Quando consulto o previsão × realizado de 2163
    Então a linha da rubrica "1.82.3" tem os anos "2163, 2162" com os códigos "1.82.3, 1.81.1"
    E a linha da rubrica "1.82.3" descreve os códigos "1.81.1 em 2162 → 1.82.3 em 2163" e está marcada como renumerada
    E o realizado de 2162 da rubrica "1.82.3" é "100.00"
    E a linha da rubrica "1.82.3" tem a descrição "Rubrica PR35 1.82.3"

  Cenário: Versão gravada em rubrica renumerada entra na linha da raiz
    Dado a receita "1.81.1" do plano de 2162 renumerada para "1.82.3" no plano de 2163
    E um lançamento de receita de "100.00" na rubrica "1.81.1" de 2162 em "2162-03-10"
    E o cenário "PR35 Raiz" de 2163
    E a versão "V1" do cenário "PR35 Raiz" publicada em "2163-01-05" com "10.00" em janeiro na rubrica de 2163 "1.82.3"
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Raiz"
    Então a previsão de 2163 da rubrica "1.82.3" tem inicial "10.00" e final "10.00"

  Cenário: Mês aberto fica sem realizado e mês encerrado sem lançamento vale zero
    Dado um lançamento de receita de "30.00" na rubrica "1.83.1" de 2163 em "2163-04-10"
    E um lançamento de receita de "70.00" na rubrica "1.83.1" de 2163 em "2163-05-10"
    Quando consulto o previsão × realizado de 2163
    Então o realizado de abril de 2163 da rubrica "1.83.1" é "30.00"
    E o realizado de março de 2163 da rubrica "1.83.1" é "0.00"
    E o realizado de maio de 2163 da rubrica "1.83.1" fica vazio
    E o realizado de 2163 da rubrica "1.83.1" é "30.00"
    E o ano de 2163 mostra o rótulo "(jan–abr)" e os meses abertos "mai–dez"

  Cenário: Previsão inicial e final pela data de publicação
    Dado o cenário "PR35 Receita" de 2163
    E a versão "V-B" do cenário "PR35 Receita" publicada em "2163-02-01" com "200.00" em janeiro na rubrica "1.83.1"
    E a versão "V-A" do cenário "PR35 Receita" publicada em "2163-01-10" com "100.00" em janeiro na rubrica "1.83.1"
    E o rascunho "V-0" do cenário "PR35 Receita" com "999.00" em janeiro na rubrica "1.83.1"
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Receita"
    Então a previsão de 2163 da rubrica "1.83.1" tem inicial "100.00" e final "200.00"
    E o cenário de 2163 usa a versão inicial "V-A" e a final "V-B"

  Cenário: Só entram os valores do ano-base da versão
    Dado o cenário "PR35 Anos" de 2163
    E a versão "V1" do cenário "PR35 Anos" publicada em "2163-01-05" com "100.00" em janeiro na rubrica "1.83.1"
    E a versão "V1" também projeta "999.00" em janeiro de 2162 na rubrica "1.83.1"
    E a versão "V2" do cenário "PR35 Anos" de ano-base 2160 publicada em "2163-02-05" com "50.00" em janeiro de 2160 na receita "1.84.1"
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Anos"
    Então a linha da rubrica "1.83.1" só tem o ano 2163
    E a previsão inicial de 2163 da rubrica "1.83.1" é "100.00"
    E nenhuma linha do relatório está sem anos

  Cenário: Sem versão publicada a previsão fica vazia
    Dado o cenário "PR35 Rascunho" de 2163
    E um lançamento de receita de "30.00" na rubrica "1.83.1" de 2163 em "2163-04-10"
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Rascunho"
    Então a previsão de 2163 da rubrica "1.83.1" fica vazia com o motivo "sem versão publicada no ano"

  Cenário: Dois cenários do mesmo ano são recusados
    Dado o cenário "PR35 Um" de 2163
    E o cenário "PR35 Dois" de 2163
    Quando consulto o previsão × realizado de 2163 com os cenários "PR35 Um, PR35 Dois"
    Então o relatório é recusado com 'Informe um cenário por ano: "PR35 Um" e "PR35 Dois" projetam 2163.'

  Cenário: Cenário fora dos três anos é recusado
    Dado o cenário "PR35 Futuro" de 2164
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Futuro"
    Então o relatório é recusado com 'O cenário "PR35 Futuro" projeta 2164, fora dos anos do relatório (2161 a 2163).'

  Cenário: Desvio só nos meses com realizado, favorável pelo efeito no caixa
    Dado o cenário "PR35 Desvio" de 2163
    E a versão "V1" do cenário "PR35 Desvio" publicada em "2163-01-05" com "100.00" em janeiro e fevereiro na rubrica "1.83.1"
    E a versão "V1" também projeta "100.00" em janeiro e fevereiro na despesa "2.83.1"
    E um lançamento de receita de "80.00" na rubrica "1.83.1" de 2163 em "2163-01-10"
    E um lançamento de despesa de "80.00" na rubrica "2.83.1" de 2163 em "2163-01-10"
    Quando consulto em "2163-02-10" o previsão × realizado de 2163 com o cenário "PR35 Desvio"
    Então o desvio final de 2163 da rubrica "1.83.1" é "25.0" e desfavorável
    E o desvio final de 2163 da rubrica "2.83.1" é "-25.0" e favorável
    E o realizado de 2163 da rubrica "2.83.1" é "-80.00"

  Cenário: Linha não detalhada no fim da perna
    Dado o cenário "PR35 ND" de 2163
    E a versão "V1" do cenário "PR35 ND" publicada em "2163-01-05" com "100.00" em janeiro na rubrica "1.83.1"
    E a versão "V1" também projeta "40.00" em janeiro sem rubrica na receita
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 ND"
    Então a última linha da receita é "Projeção do cenário (não detalhada) — receita"
    E a linha não detalhada da receita tem final "40.00" sem realizado nem desvio

  Cenário: Cenário anual só no total do ano
    Dado o cenário "PR35 Anual" de 2163
    E a versão anual "V1" do cenário "PR35 Anual" publicada em "2163-01-05" com "1200.00" na rubrica "1.83.1"
    E um lançamento de receita de "30.00" na rubrica "1.83.1" de 2163 em "2163-04-10"
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Anual"
    Então a previsão de 2163 da rubrica "1.83.1" tem inicial "1200.00" e final "1200.00"
    E os meses de 2163 da rubrica "1.83.1" não têm previsão
    E o desvio final de 2163 da rubrica "1.83.1" fica vazio

  Cenário: Cenário anual com o ano encerrado compara os totais
    Dado o cenário "PR35 Anual" de 2163
    E a versão anual "V1" do cenário "PR35 Anual" publicada em "2163-01-05" com "1200.00" na rubrica "1.83.1"
    E um lançamento de receita de "1000.00" na rubrica "1.83.1" de 2163 em "2163-04-10"
    Quando consulto em "2164-01-10" o previsão × realizado de 2163 com o cenário "PR35 Anual"
    Então o desvio final de 2163 da rubrica "1.83.1" é "20.0" e desfavorável

  Cenário: Versão sem metadados e versão com ressalva geram aviso
    Dado o cenário "PR35 Avisos" de 2163
    E a versão "V1" do cenário "PR35 Avisos" publicada em "2163-01-05" com "100.00" em janeiro na rubrica "1.83.1"
    E a versão "V1" foi publicada com a ressalva "Rubrica nova sem histórico suficiente no exercício."
    E a versão "Velha" do cenário "PR35 Avisos" publicada sem metadados
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Avisos"
    Então os avisos citam 'Versão sem metadados de interpretação: "Velha" do cenário "PR35 Avisos" ficou fora do relatório'
    E os avisos citam 'Versão "V1" publicada com ressalva'
    E o cenário de 2163 lista a versão omitida "Velha"
    E o aviso de ressalva da versão "V1" aparece uma vez

  Cenário: Só versão sem metadados explica a previsão vazia
    Dado o cenário "PR35 Omitida" de 2163
    E a versão "Velha" do cenário "PR35 Omitida" publicada sem metadados
    E um lançamento de receita de "30.00" na rubrica "1.83.1" de 2163 em "2163-04-10"
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Omitida"
    Então a previsão de 2163 da rubrica "1.83.1" fica vazia com o motivo "versão publicada sem metadados de interpretação (omitida)"

  Cenário: Previsão só em mês aberto não tem desvio
    Dado o cenário "PR35 Aberto" de 2163
    E a versão "V1" do cenário "PR35 Aberto" publicada em "2163-01-05" com "100.00" em junho na rubrica "1.83.1"
    E um lançamento de receita de "30.00" na rubrica "1.83.1" de 2163 em "2163-04-10"
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Aberto"
    Então o desvio final de 2163 da rubrica "1.83.1" fica vazio

  Cenário: Perna filtra também a previsão
    Dado o cenário "PR35 Perna" de 2163
    E a versão "V1" do cenário "PR35 Perna" publicada em "2163-01-05" com "100.00" em janeiro na rubrica "1.83.1"
    Quando consulto o previsão × realizado de 2163 da perna "D" com o cenário "PR35 Perna"
    Então o relatório não tem linha da rubrica "1.83.1"

  Cenário: Ano de referência futuro não tem mês encerrado
    Dado um lançamento de receita de "30.00" na rubrica "1.83.1" de 2163 em "2163-04-10"
    Quando consulto o previsão × realizado de 2164
    Então o ano de 2164 não tem mês encerrado

  Cenário: Cenário repetido na lista vale uma vez; setorial, ano e id inválidos são recusados
    Dado o cenário "PR35 Um" de 2163
    E o cenário setorial "PR35 Setor" de 2163
    Quando consulto o previsão × realizado de 2163 com os cenários "PR35 Um, PR35 Um"
    Então o relatório responde com o cenário "PR35 Um"
    Quando consulto o previsão × realizado de 2163 com o cenário "PR35 Setor"
    Então o relatório é recusado com 'O cenário "PR35 Setor" é uma proposta setorial, não a previsão oficial.'
    Quando consulto o previsão × realizado do ano "0"
    Então o relatório é recusado com "Ano de referência inválido: use um ano entre 1900 e 9998."
    Quando consulto o previsão × realizado de 2163 com o id de cenário "99999999999999999999"
    Então o relatório é recusado com "Cenário de previsão 99999999999999999999 não encontrado."

  Cenário: Perna filtra e perna inválida é recusada
    Dado um lançamento de receita de "30.00" na rubrica "1.83.1" de 2163 em "2163-04-10"
    E um lançamento de despesa de "20.00" na rubrica "2.83.1" de 2163 em "2163-04-10"
    Quando consulto o previsão × realizado de 2163 da perna "despesa"
    Então o relatório não tem linha da rubrica "1.83.1"
    E o relatório tem linha da rubrica "2.83.1"
    Quando consulto o previsão × realizado de 2163 da perna "X"
    Então o relatório é recusado com "Perna inválida: use receita (C) ou despesa (D)."

  Cenário: Sem permissão de consultar cenários o relatório ignora o cenário
    Dado o cenário "PR35 Receita" de 2163
    E a versão "V1" do cenário "PR35 Receita" publicada em "2163-01-05" com "100.00" em janeiro na rubrica "1.83.1"
    E um lançamento de receita de "30.00" na rubrica "1.83.1" de 2163 em "2163-04-10"
    E um usuário com o relatório mas sem consultar cenários
    Quando esse usuário consulta o previsão × realizado de 2163 com o cenário "PR35 Receita"
    Então a previsão de 2163 da rubrica "1.83.1" fica vazia com o motivo "sem cenário escolhido"

  Cenário: Lançamento inativo não entra; código do plano prefere o ativo; mesmo código nos três anos
    Dado a receita "1.83.1" repetida nos planos de 2161 e 2162 com a mesma raiz
    E uma linha inativa "1.80.9" da mesma raiz de "1.83.1" no plano de 2163
    E um lançamento de receita de "10.00" na rubrica "1.83.1" de 2161 em "2161-03-10"
    E um lançamento de receita de "20.00" na rubrica "1.83.1" de 2162 em "2162-03-10"
    E um lançamento de receita de "30.00" na rubrica "1.83.1" de 2163 em "2163-03-10"
    E um lançamento INATIVO de receita de "500.00" na rubrica "1.83.1" de 2163 em "2163-03-11"
    Quando consulto o previsão × realizado de 2163
    Então o realizado de 2163 da rubrica "1.83.1" é "30.00"
    E a linha da rubrica "1.83.1" tem os anos "2163, 2162, 2161" com os códigos "1.83.1, 1.83.1, 1.83.1"
    E a linha da rubrica "1.83.1" descreve os códigos "1.83.1 nos 3 anos"
