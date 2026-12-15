# language: pt
Funcionalidade: Cadastro de parâmetro global (previsao R34)
  Regras da implementação de referência (change
  alinhar-parametro-global-e-fundo-a-referencia): nome identificador ASCII,
  único (inclusive entre inativos) e imutável; só "base" reservado; tipo P/V
  (vazio vira P); a situação muda pela edição. Parâmetros fictícios *bdd12*.

  Cenário: Nome fora do formato é recusado
    Quando cadastro o parâmetro "taxa juros"
    Então recebo a mensagem "O nome do parâmetro deve começar com letra ou sublinhado e ter só letras, dígitos ou sublinhado (sem espaço nem acento), como ipca ou pib_real."

  Esquema do Cenário: Nome reservado é recusado
    Quando cadastro o parâmetro "<nome>"
    Então recebo a mensagem "O nome base é reservado para a base do cenário."

    Exemplos:
      | nome |
      | base |
      | BASE |

  Esquema do Cenário: Nomes que a referência aceita
    Quando cadastro o parâmetro "<nome>"
    Então o cadastro é aceito

    Exemplos:
      | nome         |
      | max_bdd12    |
      | _x_bdd12     |
      | IPCA_bdd12   |

  Cenário: Nome é imutável
    Dado o parâmetro "ipca_bdd12" do tipo "P"
    Quando altero o nome do parâmetro "ipca_bdd12" para "ipca_bdd12_novo"
    Então recebo a mensagem "O nome do parâmetro não pode ser alterado: fórmulas e valores de cenário o referenciam pelo nome."

  Cenário: Tipo fora do domínio é recusado
    Quando cadastro o parâmetro "fator_bdd12" com o tipo "X"
    Então recebo a mensagem "O tipo do parâmetro deve ser P (percentual) ou V (valor)."

  Cenário: Tipo vazio vira percentual
    Quando cadastro o parâmetro "fator_bdd12" com o tipo ""
    Então o parâmetro "fator_bdd12" é do tipo "P"

  Cenário: Nome de parâmetro inativo não é recriado
    Dado o parâmetro "ipca_bdd12" do tipo "P" inativado
    Quando cadastro o parâmetro "ipca_bdd12"
    Então recebo a mensagem "Já existe um parâmetro global com o nome ipca_bdd12."

  Cenário: Filtro de situação e reativação
    Dado o parâmetro "ipca_bdd12" do tipo "P" inativado
    Quando listo os parâmetros com situação "inativo"
    Então a lista traz "ipca_bdd12"
    Quando listo os parâmetros com situação "ativo"
    Então a lista não traz "ipca_bdd12"
    Quando reativo o parâmetro "ipca_bdd12"
    E listo os parâmetros com situação "ativo"
    Então a lista traz "ipca_bdd12"
    Quando listo os parâmetros com situação "inativo"
    Então a lista não traz "ipca_bdd12"

  Cenário: Parâmetro inativo é editado e reativado pela edição
    Dado o parâmetro "ipca_bdd12" do tipo "P" inativado
    Quando altero o tipo do parâmetro "ipca_bdd12" para "V"
    Então o parâmetro "ipca_bdd12" é do tipo "V"
    Quando altero a situação do parâmetro "ipca_bdd12" para "A"
    E listo os parâmetros com situação "ativo"
    Então a lista traz "ipca_bdd12"

  Cenário: A tela mostra o erro de validação como mensagem
    Quando cadastro pela tela o parâmetro "2invalido"
    Então a tela mostra a mensagem "O nome do parâmetro deve começar com letra ou sublinhado"
