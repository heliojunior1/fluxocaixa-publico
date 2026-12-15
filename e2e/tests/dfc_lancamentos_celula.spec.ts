import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Lançamentos da célula do DFC (relatorios R30). Massa do seed dos KPIs:
// receita realizada em 2031 (julho tem o lançamento de 2.000,00).

async function anual(page, ano: string, cenario?: string) {
  await page.goto('/relatorios/dfc');
  await page.locator('#dfc-periodo-filter').selectOption('ano');
  await page.locator('select[name="mes_ano"]').selectOption(ano);
  if (cenario) {
    await page.locator('#estrategia').selectOption('projetado');
    await page.locator('#cenario_id').selectOption({ label: cenario });
  }
  await page.getByTestId('filtro-grupo-saldo').selectOption('todas-as-contas');
  await page.getByRole('button', { name: 'Filtrar' }).click();
  await page.waitForLoadState('networkidle');
}

function linhaReceita(page) {
  return page.locator('#dfc-table-body tr')
    .filter({ has: page.locator('span.number-badge', { hasText: /^1$/ }) }).first();
}

test.describe('DFC — lançamentos da célula', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('colunas, total da célula e fechar', async ({ page }) => {
    await anual(page, '2031');
    await linhaReceita(page).locator('td[data-col="7"]').click();
    const modal = page.locator('#modal-eventos');
    await expect(modal).toBeVisible();
    await expect(page.getByTestId('eventos-titulo')).toHaveText(/^Lançamentos: /);
    const cabecalho = page.getByTestId('eventos-tabela').locator('thead');
    for (const coluna of ['Data', 'Qualificador', 'Documento', 'Conta', 'Fonte', 'Valor (R$)', 'Origem']) {
      await expect(cabecalho).toContainText(coluna);
    }
    await expect(page.getByTestId('eventos-tabela')).toContainText('2.000,00');
    await expect(page.getByTestId('eventos-total')).toHaveText(/^Total: .+ \(\d+ lançamentos?\)$/);
    await modal.getByRole('button', { name: 'Fechar' }).last().click();
    await expect(modal).toBeHidden();
  });

  test('trocar de célula rápido nunca mostra a célula anterior', async ({ page }) => {
    await anual(page, '2031');
    const celulas = page.locator('#dfc-table-body td.clickable-value:visible');
    const a = linhaReceita(page).locator('td[data-col="7"]');
    // só os dígitos: a célula e o total formatam sinal e "R$" de jeitos diferentes
    const valor = (t: string) => t.replace(/[^\d,.]/g, '');
    const textoA = valor(await a.innerText());
    // outra célula clicável com valor diferente da primeira
    const n = await celulas.count();
    let b = null, textoB = '';
    for (let i = 0; i < n; i++) {
      const t = valor(await celulas.nth(i).innerText());
      if (t && t !== textoA) { b = celulas.nth(i); textoB = t; break; }
    }
    expect(b, 'a massa precisa de duas células com valores diferentes').not.toBeNull();
    // segura a 1ª resposta: a 2ª célula responde antes e a 1ª é cancelada
    let primeira = true;
    await page.route('**/relatorios/dfc/eventos?*', async route => {
      if (primeira) {
        primeira = false;
        await new Promise(r => setTimeout(r, 1500));
      }
      await route.continue().catch(() => {});
    });
    await a.click();
    await page.locator('#modal-eventos .btn-close-modal').first().click();
    await b!.click();
    await expect(page.getByTestId('eventos-total')).toContainText(textoB);
    await page.waitForTimeout(2000);  // a resposta atrasada da 1ª célula chega e é descartada
    await expect(page.getByTestId('eventos-total')).toContainText(textoB);
  });

  test('a coluna TOTAIS não abre lançamentos', async ({ page }) => {
    await anual(page, '2034', 'Cenário E2E DFC (2034)');
    const totais = linhaReceita(page).locator('td').last();
    await expect(totais).not.toHaveClass(/clickable-value/);
  });

  test('dados hostis viram texto; negativo sem HTML; paginação e detalhe um por vez', async ({ page }) => {
    const HOSTIL = '<img src=x onerror="window.__xss=1">';
    await anual(page, '2031');
    const pedidos: URLSearchParams[] = [];
    await page.route('**/relatorios/dfc/eventos?*', async route => {
      const u = new URL(route.request().url());
      pedidos.push(u.searchParams);
      const pagina = Number(u.searchParams.get('pagina') || 0);
      const ev = (i: number, v: number, det: boolean) => ({
        seq_lancamento: 1000 + pagina * 10 + i, data: '10/07/2031', qualificador: HOSTIL,
        documento: '<script>window.__xss=1</script>', conta: HOSTIL, fonte: null, valor: v, origem: HOSTIL,
        tem_detalhe: det, extras: { t1: HOSTIL } });
      await route.fulfill({ json: { eventos: [ev(1, -50.0, true), ev(2, 100.0, true)], total: -1234.56,
        total_linhas: 120, pagina, tamanho: 50, colunas_extras: [{ chave: 't1', rotulo: '<b>Extra</b>' }] } });
    });
    await page.route('**/relatorios/dfc/lancamentos/*/detalhe', async route => {
      const seq = route.request().url().split('/').slice(-2)[0];
      if (seq.endsWith('2')) return route.fulfill({ status: 404, json: { detail: 'Este lançamento não tem documento de origem.' } });
      await route.fulfill({ json: { documento: 'NE1', atributos: [{ rotulo: '<i>R</i>', valor: HOSTIL }], mensagem: null } });
    });
    await linhaReceita(page).locator('td[data-col="7"]').click();
    const linhas = page.getByTestId('evento-linha');
    await expect(linhas).toHaveCount(2);
    // negativo como texto puro (nada de marcação literal)
    await expect(page.getByTestId('eventos-total')).toHaveText('Total: -R$ 1.234,56 (120 lançamentos)');
    await expect(linhas.nth(0).locator('td').nth(5)).toHaveText('-R$ 50,00');
    await expect(linhas.nth(0).locator('td').nth(5)).toHaveClass(/text-red-700/);
    // texto hostil é texto: aparece literal e nada é injetado
    await expect(linhas.nth(0).locator('td').nth(1)).toHaveText(HOSTIL);
    await expect(page.getByTestId('eventos-tabela').locator('thead')).toContainText('<b>Extra</b>');
    expect(await page.locator('#modal-eventos img, #modal-eventos script, #modal-eventos b').count()).toBe(0);
    // paginação: 120 linhas de 50 em 50
    await expect(page.getByTestId('eventos-pagina')).toHaveText('Página 1 de 3');
    await expect(page.getByTestId('eventos-anterior')).toBeDisabled();
    await page.getByTestId('eventos-proxima').click();
    await expect(page.getByTestId('eventos-pagina')).toHaveText('Página 2 de 3');
    expect(pedidos.at(-1)!.get('pagina')).toBe('1');
    expect(pedidos[0].get('mes')).toBe('2031-07');
    // detalhe: um por vez; o 404 mostra a mensagem do servidor
    await linhas.nth(0).click();
    await expect(page.getByTestId('evento-detalhe')).toContainText('<i>R</i>');
    await expect(page.getByTestId('evento-detalhe').locator('dd')).toHaveText(HOSTIL);
    await linhas.nth(1).click();
    await expect(page.getByTestId('evento-detalhe')).toHaveCount(1);
    await expect(page.getByTestId('evento-detalhe')).toHaveText('Este lançamento não tem documento de origem.');
    await expect(linhas.nth(0)).toHaveAttribute('aria-expanded', 'false');
    await linhas.nth(1).click();  // segundo clique fecha
    await expect(page.getByTestId('evento-detalhe')).toHaveCount(0);
    expect(await page.evaluate(() => (window as any).__xss)).toBeUndefined();
  });

  test('erro de validação mostra a mensagem do servidor', async ({ page }) => {
    await anual(page, '2031');
    await page.route('**/relatorios/dfc/eventos?*', route => route.fulfill({
      status: 400, json: { detail: 'O qualificador informado não pertence ao plano do exercício consultado.' } }));
    await linhaReceita(page).locator('td[data-col="7"]').click();
    await expect(page.getByTestId('eventos-erro')).toHaveText(
      'O qualificador informado não pertence ao plano do exercício consultado.');
  });

  test('trocar de página cancela a requisição da página anterior', async ({ page }) => {
    await anual(page, '2031');
    await page.route('**/relatorios/dfc/eventos?*', async route => {
      const u = new URL(route.request().url());
      const pagina = Number(u.searchParams.get('pagina') || 0);
      await route.fulfill({ json: { eventos: [{ seq_lancamento: pagina, data: '01/07/2031',
        qualificador: `pedido ${u.searchParams.get('marca') || 'abertura'}`, documento: null, conta: null, fonte: null,
        valor: 1, origem: 'x', tem_detalhe: false, extras: {} }], total: 3, total_linhas: 150, pagina, tamanho: 50,
        colunas_extras: [] } });
    });
    // o 1º pedido de página demora NO NAVEGADOR, antes de ir à rede: se ele
    // não for cancelado, a resposta dele chega por último e sobrescreve a tela
    await page.evaluate(() => {
      const original = window.fetch.bind(window);
      let n = 0;
      (window as any).fetch = async (url: string, opts: RequestInit) => {
        if (!String(url).includes('pagina=1')) return original(url, opts);
        n += 1;
        const marca = n === 1 ? 'lento' : 'rapido';
        if (n === 1) await new Promise(r => setTimeout(r, 1500));
        return original(`${url}&marca=${marca}`, opts);
      };
    });
    await linhaReceita(page).locator('td[data-col="7"]').click();
    await expect(page.getByTestId('eventos-pagina')).toHaveText('Página 1 de 3');
    await page.getByTestId('eventos-proxima').click();   // pedido lento da página 2
    await page.getByTestId('eventos-proxima').click();   // ainda na 1: pede a 2 de novo (rápido)
    await expect(page.getByTestId('eventos-tabela')).toContainText('pedido rapido');
    await page.waitForTimeout(2000);
    await expect(page.getByTestId('eventos-tabela')).toContainText('pedido rapido');
  });

  test('título com o nome do qualificador como texto e a linha "próprio" envia o marcador', async ({ page }) => {
    await anual(page, '2031');
    const pedidos: URLSearchParams[] = [];
    await page.route('**/relatorios/dfc/eventos?*', async route => {
      pedidos.push(new URL(route.request().url()).searchParams);
      await route.fulfill({ json: { eventos: [], total: 0, total_linhas: 0, pagina: 0, tamanho: 50, colunas_extras: [] } });
    });
    const celula = linhaReceita(page).locator('td[data-col="7"]');
    // nome hostil e marcador de linha "próprio" na célula (o que a grade entrega)
    await celula.evaluate((td: HTMLElement) => {
      td.dataset.qualifierName = '<img src=x onerror="window.__xss=1">';
      td.dataset.proprio = '1';
    });
    await celula.click();
    await expect(page.getByTestId('eventos-titulo')).toHaveText('Lançamentos: <img src=x onerror="window.__xss=1">');
    expect(await page.locator('#modal-eventos img').count()).toBe(0);
    await expect(page.getByTestId('eventos-vazio')).toHaveText('Nenhum lançamento nesta célula.');
    expect(pedidos.at(-1)!.get('proprio')).toBe('1');
  });
});
