/**
 * Seleção de documentos da fila para o lote (desembolso R39, CH-45a).
 *
 * Guardada no navegador (sessionStorage), por usuário e posição: sobrevive a
 * filtro, troca de página e de aba; outra posição ou outro usuário começam
 * vazios. O servidor revalida tudo na conferência e no registro — o total
 * daqui é só informativo.
 *
 * Valor guardado: { "órgão/documento": {orgao, documento, valor} }.
 */
(function () {
  'use strict';

  var PREFIXO = 'fila-selecao:';

  function ler(chave) {
    try {
      var bruto = window.sessionStorage.getItem(chave);
      var mapa = bruto ? JSON.parse(bruto) : {};
      return mapa && typeof mapa === 'object' && !Array.isArray(mapa) ? mapa : {};
    } catch (e) {
      return {};
    }
  }

  function gravar(chave, mapa) {
    try {
      window.sessionStorage.setItem(chave, JSON.stringify(mapa));
    } catch (e) { /* armazenamento cheio ou bloqueado: a seleção fica só na página */ }
  }

  // Depois do registro, o detalhe do lote pede a limpeza da seleção usada —
  // uma vez só: o parâmetro sai da URL, e voltar/recarregar não apaga uma
  // seleção nova.
  var limpar = document.querySelector('[data-limpar-selecao]');
  if (limpar) {
    try {
      window.sessionStorage.removeItem(PREFIXO + limpar.getAttribute('data-usuario') + ':' +
                                       limpar.getAttribute('data-limpar-selecao') + ':' +
                                       limpar.getAttribute('data-modo'));
      window.history.replaceState(null, '', window.location.pathname);
    } catch (e) { /* armazenamento bloqueado: nada a limpar */ }
  }

  var barra = document.getElementById('selecao-fila');
  if (!barra) return;
  // lote novo e "incluindo no lote N" têm seleções separadas
  var CHAVE = PREFIXO + barra.getAttribute('data-usuario') + ':' + barra.getAttribute('data-posicao') + ':' +
              barra.getAttribute('data-modo');
  var selecao = ler(CHAVE);
  var aviso = barra.querySelector('[data-testid="aviso-selecao"]');
  var formato = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });

  function id(orgao, documento) { return orgao + '/' + documento; }

  function caixas() { return Array.prototype.slice.call(document.querySelectorAll('input.sel-doc')); }

  // desembolso R57: a barra "cabe / excede" repete a fórmula da trava com os
  // componentes do servidor (buscados uma vez); quem decide é o registro.
  var trava = null;
  var rotuloTrava = barra.querySelector('[data-testid="trava-barra"]');

  function avaliarTrava(chaves, total) {
    if (!trava || !rotuloTrava) return;
    var temD = trava.lote_tem_discricionaria;
    var obrigatoriasMarcadas = 0;
    chaves.forEach(function (k) {
      if (selecao[k].tipo === 'D') temD = true;
      if (selecao[k].tipo === 'O') obrigatoriasMarcadas += Number(selecao[k].valor) || 0;
    });
    var valorLote = total + (Number(trava.valor_lote) || 0);
    var limite = Number(trava.caixa) - Number(trava.liberado_aberto) - Number(trava.lotes_pendentes);
    if (temD) limite -= Math.max(Number(trava.obrigatorias_fora) - obrigatoriasMarcadas, 0);
    if (trava.teto !== null && limite > Number(trava.teto)) limite = Number(trava.teto);
    var cabe = valorLote <= limite + 0.000001;
    rotuloTrava.textContent = (cabe ? 'Cabe no limite' : 'Acima do limite da trava') +
      ' (limite da trava ' + formato.format(limite) + ')' +
      (trava.trava_ligada ? '' : ' — trava desligada: não recusa');
    rotuloTrava.className = 'text-xs ' + (cabe ? 'text-green-700' : 'text-red-700 font-semibold');
    rotuloTrava.setAttribute('data-cabe', cabe ? 'S' : 'N');
  }

  function atualizar() {
    var chaves = Object.keys(selecao);
    var total = chaves.reduce(function (soma, k) { return soma + (Number(selecao[k].valor) || 0); }, 0);
    barra.querySelector('[data-testid="selecao-quantidade"]').textContent = String(chaves.length);
    barra.querySelector('[data-testid="selecao-total"]').textContent = formato.format(total);
    avaliarTrava(chaves, total);
    gravar(CHAVE, selecao);
  }

  if (barra.getAttribute('data-trava')) {
    fetch(barra.getAttribute('data-trava'), { headers: { Accept: 'application/json' } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (dados) { trava = dados; atualizar(); })
      .catch(function () { /* sem a barra da trava: o registro ainda decide */ });
  }

  function marcar(caixa, ligado) {
    var orgao = caixa.getAttribute('data-orgao');
    var documento = caixa.getAttribute('data-documento');
    caixa.checked = ligado;
    if (ligado) {
      selecao[id(orgao, documento)] = { orgao: Number(orgao), documento: documento,
                                        valor: caixa.getAttribute('data-valor'),
                                        tipo: caixa.getAttribute('data-tipo') };
    } else {
      delete selecao[id(orgao, documento)];
    }
  }

  // Documento que a página mostra sem caixa (entrou em lote, valor não
  // positivo, erro de execução) sai da seleção guardada.
  Array.prototype.slice.call(document.querySelectorAll('tr.linha-doc')).forEach(function (linha) {
    if (!linha.querySelector('input.sel-doc')) {
      delete selecao[id(linha.getAttribute('data-orgao'), linha.getAttribute('data-documento'))];
    }
  });

  caixas().forEach(function (caixa) {
    caixa.checked = Object.prototype.hasOwnProperty.call(
      selecao, id(caixa.getAttribute('data-orgao'), caixa.getAttribute('data-documento')));
    caixa.addEventListener('change', function () { marcar(caixa, caixa.checked); atualizar(); });
  });

  barra.addEventListener('click', function (evento) {
    var botao = evento.target.closest('[data-acao]');
    if (!botao) return;
    var acao = botao.getAttribute('data-acao');
    if (acao === 'marcar-pagina' || acao === 'desmarcar-pagina') {
      caixas().forEach(function (c) { marcar(c, acao === 'marcar-pagina'); });
      atualizar();
    } else if (acao === 'limpar') {
      selecao = {};
      caixas().forEach(function (c) { c.checked = false; });
      atualizar();
    } else if (acao === 'todas-filtradas') {
      botao.disabled = true;
      aviso.textContent = '';
      fetch(barra.getAttribute('data-chaves'), { headers: { Accept: 'application/json' } })
        .then(function (r) {
          if (!r.ok) throw new Error('falha');
          return r.json();
        })
        .then(function (dados) {
          if (dados.truncado) {
            aviso.textContent = 'O filtro trouxe documentos demais: só os primeiros entraram na seleção.';
          }
          (dados.documentos || []).forEach(function (d) {
            selecao[id(d.orgao, d.documento)] = { orgao: d.orgao, documento: d.documento, valor: d.valor, tipo: d.tipo };
          });
          caixas().forEach(function (c) {
            c.checked = Object.prototype.hasOwnProperty.call(
              selecao, id(c.getAttribute('data-orgao'), c.getAttribute('data-documento')));
          });
          atualizar();
        })
        .catch(function () {
          aviso.textContent = 'Não foi possível buscar os documentos filtrados. Recarregue a página e tente de novo.';
        })
        .finally(function () { botao.disabled = false; });
    }
  });

  barra.querySelector('form').addEventListener('submit', function () {
    var lista = Object.keys(selecao).map(function (k) {
      return { orgao: selecao[k].orgao, documento: selecao[k].documento };
    });
    this.querySelector('input[name="selecao"]').value = JSON.stringify(lista);
  });

  atualizar();
})();
