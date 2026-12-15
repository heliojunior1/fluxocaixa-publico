import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R58–R59 (change apropriar-pagamento-pelo-documento): o lote com
// E2ELOTE06 (órgão 974462) é aprovado; um pagamento manual que informa o
// documento de origem sai apropriado sozinho.
test.describe('Apropriação pelo documento de origem', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('pagamento com documento de origem já sai apropriado', async ({ page }) => {
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('limpar-selecao').click();
    await page.getByTestId('filtro-documento').fill('E2ELOTE06');
    await page.getByTestId('filtrar-fila').click();
    await page.getByTestId('doc-974462-E2ELOTE06').getByTestId('selecionar-documento').check();
    await page.getByTestId('conferir-lote').click();
    await page.getByTestId('lote-finalidade').fill('Apropriação E2E');
    await page.getByTestId('registrar-lote').click();
    page.once('dialog', (d) => d.accept());
    await page.getByTestId('aprovar-lote').click();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Liberado');

    const descricao = `E2E doc origem ${Date.now()}`;
    await page.goto('/pagamentos');
    await page.locator('input[name="dat_pagamento"]').fill('2026-01-15');
    await page.locator('select[name="cod_orgao"]').selectOption('974462');
    await page.getByTestId('pagamento-qualificador').selectOption({ label: '2.8.9 - Custeio E2E Liberável' });
    await page.locator('input[name="val_pagamento"]').fill('15.00');
    await page.getByTestId('pagamento-documento-origem').fill('E2ELOTE06');
    await page.locator('input[name="dsc_pagamento"]').fill(descricao);
    await page.locator('form', { has: page.locator('input[name="dsc_pagamento"]') })
      .locator('button[type="submit"]').click();
    const linha = page.locator('[data-testid^="pagamento-"]', { hasText: descricao });
    await expect(linha.locator('[data-testid^="badge-apropriado-"]')).toContainText('15.00');
  });
});
