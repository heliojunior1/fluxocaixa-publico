# language: pt
Funcionalidade: Confirmação necessária estruturada e conflito sem erro de servidor
  Spec infraestrutura-banco R20 (change padronizar-erros-e-confirmacoes)

  Pedir confirmação era um erro de negócio genérico, só com texto: pela API não
  dava para distinguir "precisa confirmar" de "foi recusado" nem ler o impacto.
  E violação de integridade do banco virava erro 500.

  Cenário: Fechar exercício sem confirmar pede confirmação com o impacto
    Dado o exercício 2159 com 2 linhas pendentes na automação
    Quando peço pela API o fechamento do exercício 2159 sem confirmar
    Então a resposta é 400 pedindo confirmação da operação "fechar_exercicio"
    E o impacto informa "pendentes" igual a 2 e "erros" igual a 0
    E o exercício 2159 continua aberto

  Cenário: Inativar qualificador com lançamentos pede confirmação com a quantidade
    Dado a folha "1.959.1" do exercício 2159 com 3 lançamentos ativos
    Quando peço pela API a inativação da folha "1.959.1" sem confirmar
    Então a resposta é 400 pedindo confirmação da operação "inativar_qualificador"
    E o impacto informa "lancamentos" igual a 3

  Cenário: Criar filho sob folha com lançamentos pede confirmação pela API
    Dado a folha "1.959.1" do exercício 2159 com 3 lançamentos ativos
    Quando peço pela API a criação do filho "1.959.1.1" sob a folha "1.959.1" sem confirmar
    Então a resposta é 400 pedindo confirmação da operação "folha_vira_pai"
    E o impacto informa "lancamentos" igual a 3

  Cenário: Inativar mapeamento pela tela sem confirmar pede confirmação pela API
    Quando peço pela API a inativação de um mapeamento sem confirmar
    Então a resposta é 400 pedindo confirmação da operação "inativar_mapeamento"

  Cenário: Recusa definitiva não é pedido de confirmação
    Dado a folha "1.959.1" do exercício 2159 com 3 lançamentos ativos
    Quando peço pela API a inativação do nó "1.959" que tem filho ativo
    Então a resposta é 400 sem pedido de confirmação

  Cenário: Violação de integridade vira conflito sem detalhe do banco
    Quando uma gravação pela API viola uma restrição de unicidade do banco
    Então a resposta é 409 com mensagem genérica de conflito
    E a mensagem não traz nome de tabela, coluna, restrição nem SQL
    E a sessão do banco continua utilizável
