import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R63–R64 (change registrar-devolucoes-e-exibir-pago-por-lote): a
// aba "Devoluções do mês" abre pela barra da programação financeira e os
// lotes mostram os três totais e as colunas pago e a pagar.
test.describe('Devoluções e pago por lote', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('aba de devoluções e totais dos lotes', async ({ page }) => {
    await page.goto('/programacao-financeira/lotes');
    await expect(page.getByTestId('totais-lotes')).toBeVisible();
    await expect(page.getByTestId('lista-lotes')).toContainText('A pagar');
    await page.getByTestId('aba-devolucoes').click();
    await expect(page.getByTestId('tela-devolucoes')).toBeVisible();
    await page.locator('#f-mes-dev').fill('2000-01');
    await page.getByTestId('filtrar-devolucoes').click();
    await expect(page.getByTestId('devolucoes-vazio')).toHaveText('Nenhuma devolução no mês.');
    await expect(page.getByTestId('total-devolucoes')).toContainText('0 devolução(ões)');
  });
});
