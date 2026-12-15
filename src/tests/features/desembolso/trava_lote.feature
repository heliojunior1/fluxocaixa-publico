# language: pt
Funcionalidade: Trava do lote pelo caixa (desembolso R54–R57)
  Como tesouraria
  Quero que o lote só passe se o caixa do banco cobrir o que já está comprometido
  Para não liberar mais do que há na conta

  Contexto:
    Dado hoje é 20/03/2110 com caixa de 100.00 na véspera
    E a posição de 10/03/2110 da trava tem os documentos:
      | documento | valor | tipo |
      | NE1       | 60.00 | O    |
      | NE2       | 50.00 | O    |
      | NED       | 30.00 | D    |

  Cenário: Lote dentro do limite é registrado com o retrato da trava
    Quando registro o lote da trava com "NE1"
    Então o lote da trava guarda o caixa 100.00 e o limite 100.00

  Cenário: Lote acima do limite é recusado
    Dado o lote da trava registrado com "NE1"
    Quando tento registrar o lote da trava com "NE2"
    Então a trava recusa com "Lote de R$ 50,00 excede o limite de R$ 40,00"

  Cenário: Discricionária desconta as obrigatórias fora do lote
    Quando tento registrar o lote da trava com "NED"
    Então a trava recusa com "obrigatórias pendentes fora do lote R$ 110,00"

  Cenário: Inclusão acima do limite é recusada
    Dado o lote da trava registrado com "NE1"
    Quando tento incluir "NE2" no lote da trava
    Então a trava recusa com "Lote de R$ 110,00 excede o limite de R$ 100,00"

  Cenário: A aprovação recalcula a trava
    Dado o lote da trava registrado com "NE1"
    E outro lote pendente da trava com "NE2" registrado com a trava desligada
    Quando tento aprovar o lote da trava
    Então a trava recusa com "lotes pendentes R$ 50,00"

  Cenário: Trava desligada só mostra o limite
    Dado a trava pelo caixa desligada
    Quando registro o lote da trava com "NE1, NE2"
    Então o lote da trava guarda o caixa 100.00 e o limite 100.00
