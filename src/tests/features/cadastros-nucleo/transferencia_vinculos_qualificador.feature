# language: pt
Funcionalidade: Transferência de vínculos de qualificador (cadastros-nucleo R13/R38)
  Inativar transferindo os vínculos do exercício para um destino válido; a
  folha que vira pai na criação leva os vínculos ao filho. Ilha 2183, ramos
  1.983 (receita) e 2.983 (despesa), sistema SIS83.

  Cenário: Transferência move os vínculos e inativa a origem
    Dado a folha "1.983.1" com 1 lançamento manual, 1 importado e 1 automático em 2183
    E 1 item de mapeamento ativo em "1.983.1"
    E a folha "1.983.2"
    Quando transfiro "1.983.1" para "1.983.2" confirmando
    Então os 3 lançamentos e o item passam a "1.983.2"
    E "1.983.1" fica inativo com registro apontando o destino "1.983.2"

  Cenário: Sem confirmação devolve o impacto e não grava
    Dado a folha "1.983.1" com 1 lançamento manual em 2183
    E a folha "1.983.2"
    Quando transfiro "1.983.1" para "1.983.2" sem confirmar
    Então recebo um pedido de confirmação com 1 lançamento e destino "1.983.2"
    E "1.983.1" continua ativo com o lançamento

  Esquema do Cenário: Destino inválido é recusado com mensagem própria
    Dado a folha "1.983.1" com 1 lançamento manual em 2183
    E o destino <caso>
    Quando transfiro "1.983.1" para "<destino>" confirmando
    Então recebo a mensagem "<mensagem>"

    Exemplos:
      | caso                        | destino   | mensagem                                                                     |
      | o próprio                   | 1.983.1   | O destino tem de ser outro qualificador.                                     |
      | inativo                     | 1.983.5   | O qualificador de destino está inativo.                                      |
      | que não é folha             | 1.983.6   | O qualificador de destino tem de ser folha.                                  |
      | de outro exercício          | 1.983.7   | O qualificador de destino tem de ser do mesmo exercício.                     |
      | de outra natureza           | 2.983.1   | O qualificador de destino tem de ser da mesma natureza (receita ou despesa). |
      | com item de mapeamento      | 1.983.8   | O qualificador de destino já tem item de mapeamento ativo.                   |

  Cenário: Só automáticos sem item é recusado
    Dado a folha "1.983.1" só com 1 lançamento automático em 2183
    E a folha "1.983.2"
    Quando transfiro "1.983.1" para "1.983.2" confirmando
    Então recebo a mensagem "Inative sem transferir"

  Cenário: Folha só com item de mapeamento também pede confirmação ao ganhar filho
    Dado 1 item de mapeamento ativo em "1.983.1"
    Quando cadastro o filho "1.983.1.1" sob "1.983.1" sem confirmar
    Então recebo a mensagem "confirme para continuar"
    E "1.983.1" continua folha

  Cenário: Só automáticos sem item não oferece destino
    Dado a folha "1.983.1" só com 1 lançamento automático em 2183
    E a folha "1.983.2"
    Então a tela não oferece destino para transferir "1.983.1"

  Cenário: Vínculos do exercício passam ao novo filho
    Dado a folha "1.983.1" com 1 lançamento manual, 1 importado e 1 automático em 2183
    E 1 item de mapeamento ativo em "1.983.1"
    Quando cadastro o filho "1.983.1.1" sob "1.983.1" confirmando
    Então os 3 lançamentos e o item passam a "1.983.1.1"
    E "1.983.1" vira pai sem vínculos próprios em 2183
