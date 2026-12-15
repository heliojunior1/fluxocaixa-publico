// desembolso R84: alternâncias do detalhe do painel sem nova requisição —
// "Por órgão e fonte" × "Por fonte" (guardada no navegador) e "Só órgão ×
// fonte com documento na fila" (marcada por padrão). As quatro combinações,
// com os totais de cada uma, saem prontas do servidor; aqui só se troca a
// visível.
(function () {
  var CHAVE = 'fluxocaixa.programacao.visaoDetalhe';
  var caixa = document.getElementById('so-com-fila');
  var blocos = document.querySelectorAll('[data-visao-bloco]');
  if (!blocos.length) { return; }
  function lerVisao() {
    try {
      var v = window.localStorage.getItem(CHAVE);
      return v === 'fonte' ? 'fonte' : 'orgao';
    } catch (e) { return 'orgao'; }
  }
  function gravarVisao(v) {
    try { window.localStorage.setItem(CHAVE, v); } catch (e) { /* sem armazenamento: só não guarda */ }
  }
  function aplicar(visao) {
    var conjunto = (!caixa || caixa.checked) ? 'fila' : 'todas';
    blocos.forEach(function (b) { b.hidden = b.getAttribute('data-visao-bloco') !== visao; });
    document.querySelectorAll('[data-conjunto]').forEach(function (c) {
      c.hidden = c.getAttribute('data-conjunto') !== conjunto;
    });
    document.querySelectorAll('[data-visao]').forEach(function (b) {
      var ativo = b.getAttribute('data-visao') === visao;
      b.classList.toggle('font-semibold', ativo);
      b.setAttribute('aria-pressed', ativo ? 'true' : 'false');
    });
  }
  var atual = lerVisao();
  document.querySelectorAll('[data-visao]').forEach(function (b) {
    b.addEventListener('click', function () { atual = b.getAttribute('data-visao'); gravarVisao(atual); aplicar(atual); });
  });
  if (caixa) { caixa.addEventListener('change', function () { aplicar(atual); }); }
  aplicar(atual);
})();
