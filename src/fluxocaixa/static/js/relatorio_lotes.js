// desembolso R67: conta os lotes marcados para o relatório e só habilita o
// botão quando há ao menos um.
(function () {
  var botao = document.querySelector('[data-testid="relatorio-marcados"]');
  var quantidade = document.querySelector('[data-testid="quantidade-marcados"]');
  if (!botao || !quantidade) { return; }
  function atualizar() {
    var n = document.querySelectorAll('input.marcar-relatorio:checked').length;
    quantidade.textContent = String(n);
    botao.disabled = n === 0;
  }
  document.querySelectorAll('input.marcar-relatorio').forEach(function (caixa) {
    caixa.addEventListener('change', atualizar);
  });
  atualizar();
})();
