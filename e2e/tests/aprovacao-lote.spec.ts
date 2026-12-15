import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R49–R53 (change aprovar-e-anular-lote-de-documentos): registrar
// um lote com E2ELOTE05 (órgão 974462, natureza 3.3.90 → rubrica 2.8.9 do
// seed), aprovar, ver a linha do lote em Liberações e anular o lote.
test.describe('Aprovação do lote de documentos', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('aprovar gera a liberação e anular desfaz', async ({ page }) => {
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('limpar-selecao').click();
    await page.getByTestId('filtro-documento').fill('E2ELOTE05');
    await page.getByTestId('filtrar-fila').click();
    await page.getByTestId('doc-974462-E2ELOTE05').getByTestId('selecionar-documento').check();
    await page.getByTestId('conferir-lote').click();
    await page.getByTestId('lote-finalidade').fill('Aprovação E2E');
    await page.getByTestId('registrar-lote').click();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Pendente');
    const numero = (await page.locator('h2').first().innerText()).replace(/\D/g, '');

    page.once('dialog', (d) => d.accept());
    await page.getByTestId('aprovar-lote').click();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Liberado');
    await expect(page.getByTestId('aprovacao-lote')).toBeVisible();

    await page.goto('/liberacoes');
    await expect(page.getByTestId(`liberacao-lote-${numero}-974462`)).toContainText(`Lote ${numero}`);

    await page.goto(`/programacao-financeira/lotes/${numero}`);
    await page.getByTestId('justificativa-anulacao').fill('Anulação E2E');
    await page.getByTestId('anular-lote').click();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Anulado');
  });
});
