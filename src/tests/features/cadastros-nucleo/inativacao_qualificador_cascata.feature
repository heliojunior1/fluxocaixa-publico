# language: pt
Funcionalidade: Inativação de qualificador com impacto e cascata (cadastros-nucleo R4)
  Inativar mostra o impacto, desliga os vínculos do exercício na mesma
  transação e registra o que desligou. Ilhas 2180/2181, ramo 1.981, SIS81.

  Contexto:
    Dado o qualificador "1.981.1" de 2181 com 2 lançamentos manuais (100,00 e 50,00), 1 importado (30,00) e 1 automático (20,00) em 2181
    E 1 item de mapeamento ativo no qualificador "1.981.1"

  Cenário: Impacto por origem sem gravar
    Quando consulto o impacto da inativação de "1.981.1"
    Então o impacto mostra Manual 2 / 150.00, Importado 1 / 30.00, Automático 1 / 20.00 e 1 item de mapeamento
    E nada foi alterado em "1.981.1"

  Cenário: Sem confirmação devolve o impacto e não grava
    Quando inativo "1.981.1" sem confirmar
    Então recebo a mensagem "Qualificador possui lançamentos vinculados — confirme a exclusão"
    E o pedido de confirmação traz 4 lançamentos e 1 item de mapeamento
    E nada foi alterado em "1.981.1"

  Cenário: Confirmada, desliga os vínculos do exercício e registra
    Dado o exercício 2180 com plano próprio
    E mais 1 lançamento manual de 70,00 em 2180 no qualificador "1.981.1"
    Quando inativo "1.981.1" confirmando
    Então o qualificador "1.981.1", o item de mapeamento e os 4 lançamentos de 2181 ficam inativos
    E o lançamento de 2180 continua ativo
    E há um registro da inativação de "1.981.1" com Manual 2, Importado 1, Automático 1, 1 item e os identificadores desligados

  Cenário: Ano sem plano próprio que usa o plano do qualificador entra na cascata
    Dado mais 1 lançamento manual de 70,00 em 2183 no qualificador "1.981.1"
    Quando inativo "1.981.1" confirmando
    Então o lançamento de 2183 fica inativo

  Cenário: Só itens de mapeamento também pedem confirmação
    Dado o qualificador "1.981.2" de 2181 só com 1 item de mapeamento ativo
    Quando inativo "1.981.2" sem confirmar
    Então recebo a mensagem "Qualificador possui itens de mapeamento ativos — confirme a exclusão"

  Cenário: Sem vínculos, inativa direto
    Dado o qualificador "1.981.3" de 2181 sem vínculos
    Quando inativo "1.981.3" sem confirmar
    Então o qualificador "1.981.3" fica inativo
    E há um registro da inativação de "1.981.3" com tudo zerado

  Cenário: Já inativo é recusado
    Dado o qualificador "1.981.3" de 2181 sem vínculos
    E o qualificador "1.981.3" já inativado
    Quando inativo "1.981.3" sem confirmar
    Então recebo a mensagem "O qualificador já está inativo."
