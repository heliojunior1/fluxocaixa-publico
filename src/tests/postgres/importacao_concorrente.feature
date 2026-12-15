# language: pt
Funcionalidade: Confirmações simultâneas da mesma importação não dobram (importacao-arquivos R15)
  Duas confirmações do mesmo arquivo ao mesmo tempo: a trava exclusiva da
  importação as serializa, e a segunda reanalisa e SUBSTITUI o que a
  primeira gravou. Plano-ilha 2204.

  Cenário: Duas confirmações simultâneas deixam um lançamento só
    Dado o plano de 2204 com a folha "1.204.1" e a conta 994/0994/994001
    Quando dois processos confirmam ao mesmo tempo o mesmo arquivo com uma linha
    Então há 1 lançamento importado ativo na folha "1.204.1"
