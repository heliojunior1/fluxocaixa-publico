# language: pt
Funcionalidade: Apropriação do pagamento pelo documento de origem (desembolso R58–R60)
  Como tesouraria
  Quero que o pagamento de um documento liberado em lote seja apropriado sozinho
  Para saber o pago e o a pagar de cada documento sem parear valores

  Contexto:
    Dado hoje é 20/03/2110 com o documento "NE1" de 100.00 liberado em lote

  Cenário: Pagamento quita parte do documento
    Quando chega um pagamento de 30.00 com documento de origem "NE1"
    Então o documento "NE1" tem 30.00 pagos e 70.00 em aberto

  Cenário: Cancelamento reabre
    Dado um pagamento de 30.00 com documento de origem "NE1"
    Quando o pagamento é cancelado
    Então o documento "NE1" tem 0.00 pagos e 100.00 em aberto

  Cenário: Estorno duplo é recusado
    Dado um pagamento manual de 20.00 apropriado numa liberação manual
    Quando estorno a apropriação duas vezes
    Então o segundo estorno é recusado com "Esta apropriação já foi estornada."

  Cenário: Anular a parcela em aberto de documento parcialmente pago (desembolso R66)
    Dado um pagamento de 30.00 com documento de origem "NE1"
    Quando anulo o documento "NE1" do lote com a justificativa "Saldo não será pago"
    Então o documento "NE1" tem 30.00 pagos e 0.00 em aberto
