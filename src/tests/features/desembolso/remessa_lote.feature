# language: pt
Funcionalidade: Arquivo de remessa do lote liberado (desembolso R69–R73, controle-acesso R24)
  Como tesouraria
  Quero baixar o arquivo de remessa gravado na aprovação do lote
  Para registrar a liberação no sistema contábil sem liberar documento duas vezes

  Contexto:
    Dado hoje é 20/03/2110 com um layout de remessa que agrupa por órgão e fonte
    E um lote aprovado com o documento "NE1" de 60.00 na fonte 500 e 40.00 na fonte 501 e o documento "NE2" de 20.00 na fonte 500

  Cenário: Documento com duas fontes
    Então a remessa tem as linhas de "NE1" de 60.00 e 40.00 e de "NE2" de 20.00, todas geradas

  Cenário: Mudança na fila depois da aprovação
    Dado o documento "NE1" mudou de valor na fila
    Quando baixo o arquivo no modo individual
    Então o arquivo traz 60.00 e 40.00 para "NE1"
    E as linhas ficam como arquivo baixado

  Cenário: Agrupado por órgão e fonte
    Quando baixo o arquivo no modo agrupado
    Então a linha da fonte 500 tem 80.00 com os documentos "NE1, NE2"

  Cenário: Documento anulado no agrupado
    Dado baixei o arquivo no modo agrupado
    Quando anulo o documento "NE2"
    E baixo o arquivo no modo agrupado
    Então a linha da fonte 500 tem 60.00 com os documentos "NE1"

  Cenário: Campo com atributo no layout
    Quando gravo um layout com o conteúdo "{documento.__class__}"
    Então vejo a recusa 'O conteúdo da coluna "Doc" só pode usar campos simples, como {documento}.'
