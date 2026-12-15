# language: pt
Funcionalidade: Devoluções e pago por lote (desembolso R62–R65, extracao R43)
  Como tesouraria
  Quero que a devolução reabra a parcela do documento e ver o pago e o a pagar dos lotes
  Para acompanhar o que ainda falta pagar

  Contexto:
    Dado hoje é 20/03/2110 com o documento "NE1" de 100.00 liberado e o pagamento "OP1" de 30.00

  Cenário: Devolução parcial
    Quando chega a devolução "DV1" de 10.00 do pagamento "OP1"
    Então o documento "NE1" fica com 20.00 pagos

  Cenário: Recarga da mesma devolução
    Dado a devolução "DV1" de 10.00 do pagamento "OP1" já carregada
    Quando a devolução "DV1" de 10.00 do pagamento "OP1" chega de novo
    Então o documento "NE1" fica com 20.00 pagos
    E o lote mostra pago 20.00 e a pagar 80.00
