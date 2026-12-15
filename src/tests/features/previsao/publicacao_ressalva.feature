# language: pt
@previsao
Funcionalidade: Publicar versão com ressalva (previsao R38)
  Lacuna (rubrica com histórico sem projeção) e distribuição pendente não são
  zero. Publicar uma versão com elas exige uma JUSTIFICATIVA escrita, de 20 a
  1000 caracteres, que não seja o motivo do rascunho. A ressalva fica gravada
  na versão (quem, quando, o que foi aceito), aparece no histórico, nas
  propostas setoriais e como aviso no DFC. Ilha: cenários "RES36 ...".

  Contexto:
    Dado o cenário de ressalva "RES36 A" de 2043

  Cenário: com lacuna e sem justificativa a publicação é recusada citando as rubricas
    Dado um rascunho de ressalva "L1" com 2 lacunas e 1 distribuição pendente no cenário "RES36 A"
    Quando publico a versão de ressalva "L1" com a justificativa ""
    Então a publicação é recusada com "A versão tem 2 rubrica(s) com lacuna e 1 com distribuição pendente (1.736.1, 1.736.2, 1.736.9). Resolva no cenário ou publique com uma justificativa específica para as lacunas aceitas."
    E a versão de ressalva "L1" continua rascunho

  Esquema do Cenário: a justificativa precisa dizer algo
    Dado um rascunho de ressalva "L2" com 1 lacunas e 0 distribuição pendente no cenário "RES36 A"
    Quando publico a versão de ressalva "L2" com uma justificativa <tipo>
    Então a publicação é recusada com "<mensagem>"
    E a versão de ressalva "L2" continua rascunho

    Exemplos:
      | tipo                        | mensagem                                                                                                   |
      | de 19 caracteres            | A justificativa da publicação deve ter pelo menos 20 caracteres e dizer por que as lacunas foram aceitas. |
      | só de espaços em volta      | A justificativa da publicação deve ter pelo menos 20 caracteres e dizer por que as lacunas foram aceitas. |
      | de 1001 caracteres          | A justificativa da publicação deve ter no máximo 1000 caracteres.                                          |
      | com caractere de controle   | A justificativa da publicação não pode ter caractere de controle.                                          |
      | com caractere invisível     | A justificativa da publicação não pode ter caractere de controle.                                          |
      | igual ao motivo do rascunho | O motivo do rascunho não substitui a justificativa da publicação: diga por que as lacunas foram aceitas.   |
      | igual ao motivo com espaços | O motivo do rascunho não substitui a justificativa da publicação: diga por que as lacunas foram aceitas.   |
      | de 1001 com quebra CRLF     | A justificativa da publicação deve ter no máximo 1000 caracteres.                                          |

  Esquema do Cenário: nos limites a justificativa é aceita
    Dado um rascunho de ressalva "L3" com 1 lacunas e 0 distribuição pendente no cenário "RES36 A"
    Quando publico a versão de ressalva "L3" com uma justificativa <tipo>
    Então a versão de ressalva "L3" fica publicada com ressalva

    Exemplos:
      | tipo                    |
      | de 20 caracteres        |
      | de 1000 caracteres      |
      | com quebra de linha     |
      | com tabulação           |
      | de 1000 com quebra CRLF |

  Cenário: a ressalva fica gravada na versão, no histórico e no DFC
    Dado um rascunho de ressalva "L4" com 2 lacunas e 1 distribuição pendente no cenário "RES36 A"
    Quando publico a versão de ressalva "L4" com a justificativa "  Receita extinta, sem base para projetar.  "
    Então a ressalva da versão "L4" registra a justificativa "Receita extinta, sem base para projetar.", quem publicou, quando, 2 lacunas, 1 pendente e as rubricas "1.736.1, 1.736.2, 1.736.9"
    E o histórico do cenário "RES36 A" mostra "Com ressalva" na versão "L4"
    E o selo "Com ressalva" da versão "L4" traz a justificativa no título
    E o DFC do cenário "RES36 A" avisa "Versão \"L4\" publicada com ressalva: 2 rubrica(s) com lacuna e 1 com distribuição pendente aceitas (1.736.1, 1.736.2, 1.736.9). Justificativa: Receita extinta, sem base para projetar."

  Cenário: sem lacuna não há ressalva, mesmo com justificativa
    Dado um rascunho de ressalva "L5" com 0 lacunas e 0 distribuição pendente no cenário "RES36 A"
    Quando publico a versão de ressalva "L5" com a justificativa "Texto que não precisava ser escrito."
    Então a versão de ressalva "L5" fica publicada sem ressalva
    E o histórico do cenário "RES36 A" não mostra "Com ressalva" na versão "L5"
    E o DFC do cenário "RES36 A" não tem aviso de ressalva

  Cenário: pela rota, salvar e publicar com lacuna exige justificativa
    Dado um rascunho de ressalva "L6" com 1 lacunas e 0 distribuição pendente no cenário "RES36 A"
    Quando publico pela rota a versão de ressalva "L6" com a justificativa "curta"
    Então a rota responde 400 com "A justificativa da publicação deve ter pelo menos 20 caracteres e dizer por que as lacunas foram aceitas."
    Quando publico pela rota a versão de ressalva "L6" com a justificativa "Lacuna aceita pela rota do histórico."
    Então a versão de ressalva "L6" fica publicada com ressalva

  Cenário: proposta setorial com lacuna também exige justificativa e mostra a ressalva
    Dado o cenário "RES36 A" é do setor "RES36"
    E um rascunho de ressalva "L7" com 1 lacunas e 0 distribuição pendente no cenário "RES36 A"
    Quando publico a versão de ressalva "L7" com a justificativa ""
    Então a publicação é recusada com "A versão tem 1 rubrica(s) com lacuna e 0 com distribuição pendente (1.736.1). Resolva no cenário ou publique com uma justificativa específica para as lacunas aceitas."
    Quando publico a versão de ressalva "L7" com a justificativa "Proposta do setor com lacuna conhecida."
    Então a lista de propostas mostra a versão "L7" com ressalva "Proposta do setor com lacuna conhecida."

  Cenário: rubrica da previsão sem correspondente no plano do ano sai do DFC com aviso
    Dado o cenário de ressalva "RES36 B" de 2122
    E a rubrica "1.737" só no plano de 2121 e a rubrica "1.738" no plano de 2122
    E a versão "B1" publicada no cenário "RES36 B" com 10.00 em "1.737" e 5.00 em "1.738" em janeiro de 2122
    Então o DFC do cenário "RES36 B" avisa "1 rubrica(s) da previsão (R$ 10,00) sem correspondente no plano de 2122: fora do DFC."
    E o DFC do cenário "RES36 B" projeta 5.00 em "1.738" e nada em "1.737"

  Cenário: mais de 8 rubricas — a mensagem resume, o registro guarda todas
    Dado um rascunho de ressalva "L8" com 10 lacunas e 1 distribuição pendente no cenário "RES36 A"
    Quando publico a versão de ressalva "L8" com a justificativa ""
    Então a publicação é recusada com "A versão tem 10 rubrica(s) com lacuna e 1 com distribuição pendente (1.736.1, 1.736.2, 1.736.3, 1.736.4, 1.736.5, 1.736.6, 1.736.7, 1.736.8 e mais 3). Resolva no cenário ou publique com uma justificativa específica para as lacunas aceitas."
    Quando publico a versão de ressalva "L8" com a justificativa "Muitas rubricas extintas no plano novo."
    Então a ressalva da versão "L8" guarda as 11 rubricas aceitas

  Cenário: só distribuição pendente também pede justificativa na tela
    Dado um rascunho de ressalva "L9" com 0 lacunas e 1 distribuição pendente no cenário "RES36 A"
    Então o histórico do cenário "RES36 A" pede justificativa para a versão "L9" e mostra "1 com distribuição pendente"

  Cenário: salvar e publicar pela rota com lacuna real exige justificativa
    Dado a rubrica "1.735" do plano de 2043 com histórico em 2042
    Quando salvo e publico pela rota a versão "L10" do cenário "RES36 A" com a justificativa ""
    Então a rota responde 400 com uma mensagem que começa por "A versão tem 1 rubrica(s) com lacuna"
    Quando salvo e publico pela rota a versão "L10" do cenário "RES36 A" com a justificativa "Rubrica sem método aceita ao salvar."
    Então a versão de ressalva "L10" fica publicada com ressalva
