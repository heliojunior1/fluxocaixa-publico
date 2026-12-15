# language: pt
Funcionalidade: Confirmação e expiração da remessa (desembolso R74–R77, extracao R44)
  Como tesouraria
  Quero ver a remessa confirmada pela origem e ser avisada quando ela não for registrada no prazo
  Para não deixar documento liberado sem registro e não liberar o mesmo documento duas vezes

  Contexto:
    Dado hoje é 20/03/2110 com um layout de remessa e o prazo de 3 dias

  Cenário: Agrupado confirmado
    Dado um lote aprovado com os documentos "NE1" de 10.00 e "NE2" de 20.00 baixado no modo agrupado
    Quando a origem informa o registro "R1" de 30.00 para "NE1" e para "NE2"
    Então a linha agrupada fica confirmada com o registro "R1"

  Cenário: Prazo vencido
    Dado um lote aprovado com os documentos "NE1" de 10.00 e "NE2" de 20.00 baixado no modo agrupado
    Quando a carga de liberações da origem roda em 24/03/2110 sem registros
    Então a linha agrupada fica expirada
    E o lote continua liberado

  Cenário: Liberado por fora
    Dado a origem informou o registro "R9" de 5.00 para o documento "NE3", sem remessa
    Quando aprovo um lote com o documento "NE3"
    Então vejo a recusa "O documento 975411/NE3 já tem liberação registrada no sistema contábil (registro R9). Retire-o do lote antes de aprovar."

  Cenário: Aviso na fila
    Dado um lote aprovado com os documentos "NE1" de 10.00 e "NE2" de 20.00 baixado no modo agrupado
    Quando a carga de liberações da origem roda em 24/03/2110 sem registros
    Então a fila mostra "Remessa expirada · lote" para "NE1" e "NE2"

  Cenário: Liberação estornada desconsiderada
    Dado a origem informou o registro "R9" de 5.00 para o documento "NE3", sem remessa
    Quando desconsidero o registro "R9" com a justificativa "Estornado no sistema contábil"
    E aprovo um lote com o documento "NE3"
    Então o lote é aprovado
