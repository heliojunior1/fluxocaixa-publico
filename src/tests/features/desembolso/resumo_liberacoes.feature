# language: pt
Funcionalidade: Relatório de resumo das liberações (desembolso R67–R68)
  Como tesouraria
  Quero baixar o resumo das liberações dos lotes liberados em planilha
  Para acompanhar o liberado e o que falta pagar por órgão, classe e data

  Contexto:
    Dado hoje é 20/03/2110 com um lote liberado do documento "NE1" com linhas de 60.00 e 40.00 e o credor "=1+1"
    E o pagamento "OP1" de 70.00 do documento "NE1"

  Cenário: Lote parcialmente pago
    Quando gero o relatório do lote liberado
    Então a aba "dados" traz pago 60.00 e 10.00 e a pagar 0.00 e 30.00
    E a aba "A pagar - Total por Órgão" traz 30.00 para o órgão

  Cenário: Lote pendente na seleção é ignorado
    Dado um lote pendente do documento "NE9"
    Quando gero o relatório do lote liberado e do lote pendente
    Então só o lote liberado aparece na aba "dados"

  Cenário: Nenhum lote liberado
    Dado um lote pendente do documento "NE9"
    Quando gero o relatório só do lote pendente
    Então vejo a recusa "O relatório só traz lotes liberados: nenhum dos lotes selecionados está liberado."

  Cenário: Nome de credor que parece fórmula
    Quando gero o relatório do lote liberado
    Então o credor "=1+1" fica como texto com quotePrefix
