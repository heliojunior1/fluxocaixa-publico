import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Filtro "Saldo inicial de" do DFC (relatorios R26). Massa do seed: conta
// 967/0001/CONC-1 com saldo de 150.00 em 01/06/1995 — a única com posição
// nessa data, então marcar só ela dá 150,00 na coluna do dia 2.

test.describe('DFC — filtro do saldo inicial por grupo de contas', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('nenhuma conta marcada bloqueia o envio; uma conta marcada filtra o saldo', async ({ page }) => {
    await page.goto('/relatorios/dfc');
    await page.locator('#dfc-form input[name="mes_ano"]').fill('1995-06');
    await page.getByTestId('filtro-grupo-saldo').selectOption('todas-as-contas');
    await expect(page.locator('#contas-saldo-resumo')).toHaveText('Todas as contas do grupo');

    await page.locator('#contas-saldo-resumo').click();
    const caixas = page.locator('.conta-saldo');
    const total = await caixas.count();
    expect(total).toBeGreaterThan(0);
    for (let i = 0; i < total; i++) await caixas.nth(i).uncheck();
    await expect(page.locator('#contas-saldo-resumo')).toHaveText(`0 de ${total} contas`);
    await page.locator('#dfc-form button[type="submit"]').click();
    await expect(page.getByTestId('aviso-contas-saldo')).toHaveText('Selecione ao menos uma conta para o saldo.');
    await expect(page.getByTestId('aviso-contas-saldo')).toBeVisible();

    await page.locator('label').filter({ hasText: '967/0001/CONC-1' }).locator('.conta-saldo').check();
    await page.locator('#dfc-form button[type="submit"]').click();
    await expect(page.getByTestId('saldo-inicial-1')).toContainText('150,00');
    await expect(page.getByTestId('filtro-grupo-saldo')).toHaveValue('todas-as-contas');
    await expect(page.locator('#contas-saldo-resumo')).toHaveText(/^1 de \d+ contas$/);
    await expect(page.getByTestId('aviso-contas-saldo')).toBeHidden();
  });

  test('grupo real: troca de grupo, grupo vazio e envio sem contas quando todas marcadas', async ({ page }) => {
    const sufixo = Date.now().toString(36).toUpperCase();
    const grupo = `DFC_E2E_${sufixo}`;
    const vazio = `DFC_VAZIO_${sufixo}`;
    await page.goto('/contas-bancarias/classificacao');
    for (const g of [vazio, grupo]) {
      await page.getByTestId('grupo-sigla').fill(g);
      await page.getByTestId('grupo-descricao').fill(`Grupo ${g}`);
      await page.getByTestId('salvar-grupo-conta').click();
      await expect(page.getByTestId(`grupo-linha-${g}`)).toBeVisible();
    }
    // o último incluído fica aberto: associa a conta CONC-1 da seed
    const escolha = page.getByTestId('grupo-conta-escolha');
    const valor = await escolha.locator('option', { hasText: 'CONC-1' }).first().getAttribute('value');
    await escolha.selectOption(valor!);
    await page.getByTestId('associar-conta').click();
    await expect(page.getByTestId('contas-do-grupo')).toContainText('CONC-1');

    await page.goto('/relatorios/dfc');
    await page.locator('#dfc-form input[name="mes_ano"]').fill('1995-06');
    const seletor = page.getByTestId('filtro-grupo-saldo');
    await seletor.selectOption(vazio);
    await expect(page.getByTestId('aviso-grupo-vazio')).toBeVisible();
    await expect(page.locator('#contas-saldo-resumo')).toHaveText('Nenhuma conta');
    await seletor.selectOption(grupo);
    await expect(page.getByTestId('aviso-grupo-vazio')).toBeHidden();
    await expect(page.locator('.conta-saldo')).toHaveCount(1);
    await expect(page.locator('.conta-saldo')).toBeChecked();
    await expect(page.locator('#contas-saldo-resumo')).toHaveText('Todas as contas do grupo');

    // aviso de nenhuma conta some ao remarcar
    await page.locator('#contas-saldo-resumo').click();
    await page.locator('.conta-saldo').uncheck();
    await page.locator('#dfc-form button[type="submit"]').click();
    await expect(page.getByTestId('aviso-contas-saldo')).toBeVisible();
    await page.locator('.conta-saldo').check();
    await expect(page.getByTestId('aviso-contas-saldo')).toBeHidden();

    // todas marcadas: o envio omite contas_saldo (vale o grupo inteiro)
    const pedido = page.waitForRequest(r => r.method() === 'POST' && r.url().includes('/relatorios/dfc'));
    await page.locator('#dfc-form button[type="submit"]').click();
    const corpo = (await pedido).postData() || '';
    expect(corpo).toContain(`grupo_saldo=${grupo}`);
    expect(corpo).not.toContain('contas_saldo');
    await expect(page.getByTestId('saldo-inicial-1')).toContainText('150,00');
    await expect(seletor).toHaveValue(grupo);
  });
});
