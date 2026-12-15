# language: pt
@previsao
Funcionalidade: Metadados da versão, travas do cenário e reativação (previsao R37)
  A versão publicada é interpretada com o ano-base e a periodicidade DO
  CÁLCULO. Com versão publicada, o cenário não muda esses dois. Cenário
  inativo é somente leitura; reativar tem permissão própria. Publicar exige a
  permissão de publicar. Ilha: cenários "MET34 ...".

  Contexto:
    Dado o cenário manual "MET34 A" de 2041 com periodicidade "MENSAL"

  Cenário: publicar rascunho calculado antes de o cenário mudar é recusado
    Dado um rascunho "R1" salvo no cenário "MET34 A"
    E o cenário "MET34 A" passa a ter ano-base 2042 e periodicidade "QUINZENAL"
    Quando publico a versão "R1" do cenário "MET34 A"
    Então a operação é recusada com "O cenário mudou depois do cálculo da versão (ano-base 2041 → 2042; periodicidade MENSAL → QUINZENAL). Recalcule a versão (salve um novo rascunho) antes de publicar."

  Cenário: a versão guarda os metadados do cálculo e a publicação
    Quando salvo e publico a versão "P1" do cenário "MET34 A"
    Então a versão "P1" tem ano-base 2041, periodicidade "MENSAL" e data de publicação
    E publicar de novo a versão "P1" é recusado com "A versão já está publicada."

  Cenário: com versão publicada o ano-base e a periodicidade não mudam
    Dado a versão "P1" salva e publicada no cenário "MET34 A"
    Quando altero o cenário "MET34 A" para ano-base 2042
    Então a operação é recusada com "O cenário tem versão publicada: o ano-base e a periodicidade não podem mudar, porque a versão publicada é interpretada com eles. Copie o cenário para projetar outro ano ou outra periodicidade."
    Quando altero o cenário "MET34 A" para periodicidade "QUINZENAL"
    Então a operação é recusada com "O cenário tem versão publicada: o ano-base e a periodicidade não podem mudar, porque a versão publicada é interpretada com eles. Copie o cenário para projetar outro ano ou outra periodicidade."
    Quando altero o cenário "MET34 A" para 24 períodos e o nome "MET34 A2"
    Então o cenário "MET34 A2" tem 24 períodos

  Cenário: versão publicada sem metadados fica fora e a anterior vale
    Dado a versão "P1" salva e publicada no cenário "MET34 A"
    E uma versão publicada "SEM" sem metadados no cenário "MET34 A", publicada depois
    Então a última publicada interpretável do cenário "MET34 A" é "P1"
    E o DFC projetado do cenário "MET34 A" avisa "Versão sem metadados de interpretação: \"SEM\" ficou fora do DFC (o cálculo não registrou o ano-base e a periodicidade)."

  Cenário: vale a data de publicação, não a de cálculo
    Dado um rascunho "ANTIGO" salvo no cenário "MET34 A"
    E a versão "NOVA" salva e publicada no cenário "MET34 A"
    Quando publico a versão "ANTIGO" do cenário "MET34 A"
    Então a última publicada interpretável do cenário "MET34 A" é "ANTIGO"

  Cenário: cenário inativo é somente leitura em toda escrita
    Dado um rascunho "R1" salvo no cenário "MET34 A"
    E o cenário "MET34 A" inativado
    Então salvar versão no cenário "MET34 A" é recusado com "Cenário inativo: reative para alterar."
    E publicar a versão "R1" do cenário "MET34 A" é recusado com "Cenário inativo: reative para alterar."
    E apagar a versão "R1" do cenário "MET34 A" é recusado com "Cenário inativo: reative para alterar."
    E alterar o cenário "MET34 A" é recusado com "Cenário inativo: reative para alterar."
    E atualizar o realizado da versão "R1" é recusado com "Cenário inativo: reative para alterar."

  Cenário: reativar o cenário
    Dado o cenário "MET34 A" inativado
    Quando reativo o cenário "MET34 A"
    Então o cenário "MET34 A" está ativo
    E reativar de novo o cenário "MET34 A" é recusado com "O cenário já está ativo."

  Cenário: reativar com o nome em uso por outro cenário ativo é recusado
    Dado o cenário "MET34 A" inativado
    E o cenário manual "MET34 A" de 2041 com periodicidade "MENSAL"
    Então reativar o primeiro cenário "MET34 A" é recusado com "Já existe cenário ativo chamado 'MET34 A'"

  Cenário: versão de outro cenário pela URL não é encontrada
    Dado o cenário manual "MET34 B" de 2041 com periodicidade "MENSAL"
    E um rascunho "R1" salvo no cenário "MET34 B"
    Quando publico pela rota a versão "R1" na URL do cenário "MET34 A"
    Então a rota responde com a mensagem "Versão do cenário de previsão não encontrada."

  Cenário: publicar exige a permissão de publicar
    Dado um rascunho "R1" salvo no cenário "MET34 A"
    E um usuário com as permissões de previsão "previsao.consultar,previsao.incluir,previsao.alterar"
    Então esse usuário não publica a versão "R1" pela rota (403)
    E esse usuário não salva com publicar pela rota (403)
    E esse usuário não reativa o cenário pela rota (403)

  Cenário: a versão é lida com a periodicidade do cálculo, não com a do cenário atual
    Dado uma versão publicada "Q" calculada QUINZENAL em 2041 no cenário "MET34 A" com receita "50.00" no período 3 de "1.734.1"
    E uma versão publicada "M" calculada MENSAL em 2041 no cenário "MET34 A" com receita "10.00" no período 3 de "1.734.1", publicada antes
    Então o DFC do cenário "MET34 A" põe a receita "50.00" de "1.734.1" no mês 2
    E o detalhe da versão "Q" põe o período 3 no mês 2
    E a tela do cenário "MET34 A" mostra a receita "50.00" em fevereiro de 2041
    E o previsão × realizado põe a versão "Q" no mês 2 para "1.734.1"
    E comparar as versões "Q" e "M" é recusado com "Versões com periodicidades diferentes não são comparáveis"
    E atualizar o realizado da versão "Q" com "7.00" de "1.734.1" em 05/02/2041 grava no período 3
    Dado uma versão publicada "Q2" calculada QUINZENAL em 2041 no cenário "MET34 A" com receita "60.00" no período 3 de "1.734.1", publicada antes
    Então comparar "Q" com "Q2" rotula o período 3 como "Q3" no mês 2

  Cenário: o DFC usa o ano-base da versão; o previsão × realizado ordena pela publicação
    Dado uma versão publicada "V40" calculada MENSAL em 2040 no cenário "MET34 A" com receita "5.00" no período 1 de "1.734.1"
    Então o DFC do cenário "MET34 A" em 2041 informa o ano-base 2040 da versão
    Dado um rascunho "ANTIGA" salvo no cenário "MET34 A"
    E a versão "NOVA" salva e publicada no cenário "MET34 A"
    Quando publico a versão "ANTIGA" do cenário "MET34 A"
    Então o previsão × realizado do cenário "MET34 A" lista as publicadas na ordem "V40, NOVA, ANTIGA"

  Cenário: a cópia compara com a versão do cenário de origem
    Dado a versão "PO" salva e publicada no cenário "MET34 A"
    E a cópia "MET34 COPIA" do cenário "MET34 A" com a versão "PC" publicada
    Então pela URL da cópia comparar "PO" com "PC" abre a comparação

  Cenário: publicar versão sem metadados é recusado
    Dado um rascunho "SEMMETA" sem metadados no cenário "MET34 A"
    Quando publico a versão "SEMMETA" do cenário "MET34 A"
    Então a operação é recusada com "A versão não tem metadados de interpretação (ano-base e periodicidade do cálculo). Recalcule a versão (salve um novo rascunho) antes de publicar."

  Cenário: só com versão sem metadados não há última publicada
    Dado uma versão publicada "SEM" sem metadados no cenário "MET34 A", publicada depois
    Então o repositório não acha última publicada do cenário "MET34 A"

  Cenário: as rotas de versão buscam a versão no cenário da URL
    Dado o cenário manual "MET34 B" de 2041 com periodicidade "MENSAL"
    E um rascunho "R1" salvo no cenário "MET34 B"
    E um rascunho "R2" salvo no cenário "MET34 A"
    Então pela URL do cenário "MET34 A" o detalhe, o atualizar realizado e o apagar da versão "R1" respondem "Versão do cenário de previsão não encontrada."
    E pela URL do cenário "MET34 A" comparar "R2" com "R1" responde "Versão do cenário de previsão não encontrada."

  Cenário: o caminho por qualificador também trava e respeita o inativo
    Dado a versão "P1" salva e publicada no cenário "MET34 A"
    Quando altero por qualificador o cenário "MET34 A" para ano-base 2042
    Então a operação é recusada com "O cenário tem versão publicada: o ano-base e a periodicidade não podem mudar, porque a versão publicada é interpretada com eles. Copie o cenário para projetar outro ano ou outra periodicidade."
    Dado o cenário "MET34 A" inativado
    Quando altero por qualificador o cenário "MET34 A" para ano-base 2041
    Então a operação é recusada com "Cenário inativo: reative para alterar."

  Cenário: publicar pela rota com lacuna sem justificativa é recusado; quem publica fica gravado
    Dado um rascunho "LAC" com 1 lacuna no cenário "MET34 A"
    Quando publico pela rota a versão "LAC" do cenário "MET34 A" sem justificativa
    Então a rota recusa com uma mensagem que contém "publique com uma justificativa específica"
    Quando publico pela rota a versão "LAC" do cenário "MET34 A" justificando
    Então a versão "LAC" fica publicada por quem está logado

  Cenário: reativar não colide com cenário inativo de mesmo nome
    Dado o cenário "MET34 A" inativado
    E o cenário manual "MET34 A" de 2041 com periodicidade "MENSAL"
    E o último cenário "MET34 A" inativado
    Quando reativo o primeiro cenário "MET34 A"
    Então o primeiro cenário "MET34 A" está ativo
