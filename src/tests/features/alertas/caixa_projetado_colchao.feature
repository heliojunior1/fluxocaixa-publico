# language: pt
Funcionalidade: Caixa projetado e colchão mínimo no motor de alertas (alertas R25–R26)
  Como gestor financeiro
  Quero ser avisado quando o caixa projetado ficar negativo ou abaixo do colchão em qualquer mês
  Para agir antes da ruptura, e não só quando o saldo de 31/12 for ruim

  Contexto:
    Dado o grupo padrão do DFC com posição de 100.000.000,00 em 09/10/2205
    E o cenário "AL42B cenário" de 2205 publicado com receita de 30, 40 e 50 milhões e despesa de 25, 75 e 45 milhões de outubro a dezembro

  Cenário: Menor saldo projetado é o vale da trajetória
    Quando apuro "CAIXA_MIN_PROJ" em 12/10/2205
    Então o resultado é 70.000.000,00 com "Mês do menor saldo" igual a "novembro de 2205"

  Cenário: Folga negativa sobre o colchão lista os meses abaixo dele
    Dado o colchão mínimo de liquidez de 80.000.000,00
    Quando apuro "FOLGA_COLCHAO_PROJ" em 12/10/2205
    Então o resultado é -10.000.000,00 com "Meses abaixo do colchão" igual a "novembro, dezembro"

  Cenário: Folga sem colchão informado fica sem dado
    Quando apuro "FOLGA_COLCHAO_PROJ" em 12/10/2205
    Então o resultado é "sem dado" com "colchão mínimo de liquidez não informado"
