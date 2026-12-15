# language: pt
Funcionalidade: Beneficiários de repasse (desembolso R92–R93, controle-acesso R26)
  Como tesouraria
  Quero cadastrar quem recebe repasse mensal obrigatório
  Para acompanhar o repasse contra um doze avos da dotação

  Contexto:
    Dado o plano de 2110 com a rubrica de repasse "2.945.1" e o órgão 975611

  Cenário: Órgão repetido
    Dado um beneficiário ativo do órgão 975611
    Quando cadastro outro beneficiário para o órgão 975611
    Então vejo a recusa "O órgão 975611 já tem beneficiário de repasse ativo."

  Cenário: Município
    Dado a esfera do ente municipal
    Quando abro o formulário de beneficiário
    Então o grupo vem "Câmara municipal"

  Cenário: Estorno e reimportação idêntica
    Dado um beneficiário ativo do órgão 975611
    Quando importo a planilha de 2110 com 100,00 e -30,00 no mês 3 para o órgão 975611
    E importo a mesma planilha de novo
    Então o repasse de março do órgão 975611 é 70,00
    E a segunda importação não alterou nenhuma linha

  Cenário: Mês de encerramento
    Dado um beneficiário ativo do órgão 975611
    Quando vejo a prévia de uma planilha com a linha do mês 13 para o órgão 975611
    Então a linha aparece como aviso "mês de encerramento: ignorada"

  Cenário: Linha de planilha preservada pela carga
    Dado um beneficiário ativo do órgão 975611
    E o repasse de março de 2110 do órgão 975611 informado por planilha com 50,00
    Quando a carga da origem traz 80,00 para março de 2110 do órgão 975611
    Então o repasse de março do órgão 975611 é 50,00
    E a carga avisa que a planilha foi mantida

  Cenário: Repasse fora do pago do painel
    Dado um beneficiário ativo do órgão 975611
    E um pagamento de 100,00 na rubrica de repasse e outro de 30,00 sem rubrica, do órgão 975611 em março de 2110
    Quando calculo o pago de março de 2110 sem os repasses
    Então o pago do órgão 975611 é 30,00
