# language: pt
Funcionalidade: Carga dos pagamentos da origem (extracao R42, desembolso R61)
  Como tesouraria
  Quero carregar os pagamentos com o documento que cada um quita
  Para que o pago dos documentos liberados se atualize sozinho

  Contexto:
    Dado hoje é 20/03/2110 com o documento "NE1" de 100.00 liberado para a carga de pagamentos

  Cenário: Duas linhas do mesmo pagamento
    Dado a origem devolve o pagamento "OP1" em duas linhas de 10.00 e 5.00 com documento de origem "NE1"
    Quando a carga de pagamentos roda
    Então há um pagamento "OP1" de 15.00 e o documento "NE1" tem 15.00 pagos

  Cenário: Anulação depois do pagamento
    Dado a origem devolve o pagamento "OP1" em duas linhas de 20.00 e 10.00 com documento de origem "NE1"
    E a carga de pagamentos roda
    Quando chega a anulação do pagamento "OP1"
    Então o pagamento "OP1" fica cancelado e o documento "NE1" tem 0.00 pagos
