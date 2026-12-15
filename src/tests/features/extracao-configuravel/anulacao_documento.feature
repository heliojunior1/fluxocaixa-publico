# language: pt
Funcionalidade: Anulação de documento (extracao-configuravel R31, automacao-lancamentos R54)
  Change registrar-anulacao-de-documento — porte da referência. Uma fonte
  de anulações registra cada anulação por documento e marca os lançamentos
  automáticos do documento, sem apagar nem mudar o valor. Ilha 2291, sistema SIS25.

  Contexto:
    Dado que estou autenticado como administrador para anulações
    E um mapeamento de 2291 do "SIS25" que classifica a natureza "11"
    E extraídos e processados os documentos "D1" de 10,00 e "D2" de 20,00 em 2291

  Cenário: A anulação marca só o lançamento do documento e é idempotente
    Quando extraio as anulações do documento "D1" pelo "A9" em 15/07/2291
    Então a extração de anulações registra 1 e marca 1 lançamento
    E o lançamento do documento "D1" está cancelado em 15/07/2291 pelo "A9" e vale 10,00
    E o lançamento do documento "D2" não está cancelado
    Quando extraio as anulações do documento "D1" pelo "A9" em 15/07/2291
    Então a extração de anulações registra 0 e marca 0 lançamento

  Cenário: O lançamento refeito depois da reextração nasce marcado
    Dado extraídas as anulações do documento "D1" pelo "A9" em 15/07/2291
    Quando reextraio e processo os documentos de 2291
    Então o lançamento do documento "D1" está cancelado em 15/07/2291 pelo "A9" e vale 10,00

  Cenário: O detalhe do lançamento mostra o cancelamento
    Dado extraídas as anulações do documento "D1" pelo "A9" em 15/07/2291
    Quando abro o detalhe do lançamento do documento "D1"
    Então o detalhe mostra "15/07/2291 (anulação A9)"

  Cenário: Linha incompleta é erro e exercício fechado é descartado com aviso
    Quando extraio uma anulação sem o documento de anulação
    Então a extração de anulações tem 1 erro "Cada anulação precisa do documento, do documento de anulação e da data de cancelamento."
    Dado o exercício 2291 fechado
    Quando extraio as anulações do documento "D2" pelo "A8" em 16/07/2291
    Então a extração de anulações termina em "SEM_DADOS"
    E o detalhe da extração cita "exercício 2291 fechado: anulação descartada"

  Cenário: Fonte de anulações exige o layout com os três campos
    Quando cadastro uma fonte de anulações sem a data de cancelamento no layout
    Então o cadastro é recusado com "Fonte de anulações exige o layout mapeando dat_cancelamento"
    Quando cadastro uma fonte de anulações com conector de arquivo
    Então o cadastro é recusado com "Fonte de anulações exige conector com mapeamento de campos"

  # --- cenários da revisão -------------------------------------------------------

  Cenário: A marca respeita o exercício informado e não alcança o mesmo documento de outro ano
    Dado o documento "D1" também lançado em 2292 pelo mesmo sistema
    Quando extraio a anulação do documento "D1" do exercício 2291 pelo "A9" em 05/01/2292
    Então o lançamento do documento "D1" está cancelado em 05/01/2292 pelo "A9" e vale 10,00
    E o lançamento do documento "D1" em 2292 não está cancelado

  Cenário: Segunda anulação diferente mantém a primeira e avisa
    Dado extraídas as anulações do documento "D1" pelo "A9" em 15/07/2291
    Quando extraio as anulações do documento "D1" pelo "A8" em 16/07/2291
    Então o lançamento do documento "D1" está cancelado em 15/07/2291 pelo "A9" e vale 10,00
    E o detalhe da extração cita "documento D1 já anulado por A9: mantida a primeira anulação"

  Cenário: Situações da extração de anulações
    Quando extraio a anulação do documento "D1" pelo "A9" e uma linha incompleta
    Então a extração de anulações termina em "PARCIAL"
    Quando extraio a anulação do documento "D1" com data inválida e a do "D2" válida
    Então a extração de anulações termina em "PARCIAL"
    E o lançamento do documento "D2" está cancelado em 15/07/2291 pelo "A7" e vale 20,00
    Quando extraio uma anulação com documento de 61 caracteres
    Então a extração de anulações termina em "ERRO"
    Quando extraio uma anulação sem o exercício
    Então a extração de anulações tem 1 erro "Informe o exercício do documento anulado."

  Cenário: Tudo de exercício fechado não é sucesso
    Dado o exercício 2291 fechado
    Quando extraio as anulações do documento "D2" pelo "A8" em 16/07/2291
    Então a extração de anulações termina em "SEM_DADOS"

  Cenário: Documento longo na fonte de lançamentos é erro da linha, não do lote
    Quando extraio um lançamento com documento de 61 caracteres
    Então a extração tem 1 erro de linha e 1 linha gravada
