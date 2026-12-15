import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R47 (change mapear-natureza-para-rubrica): incluir, recusar e
// inativar uma correspondência natureza → rubrica pela tela. A rubrica 2.8.9
// (folha de despesa) vem do seed do E2E; a máscara usa um prefixo improvável
// para não colidir com outros specs.
test.describe('Natureza da despesa → rubrica', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('incluir, recusar rubrica que não é folha e inativar', async ({ page }) => {
    const mascara = `99${Date.now() % 1000000}`;
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('aba-rubricas').click();
    await expect(page.getByTestId('tela-naturezas-rubrica')).toBeVisible();

    await page.getByTestId('natureza-mascara').fill(mascara);
    await page.getByTestId('natureza-rubrica').fill('2');
    await page.getByTestId('natureza-salvar').click();
    await expect(page.getByText('A rubrica 2 precisa ser folha ativa de despesa.')).toBeVisible();

    await page.getByTestId('natureza-mascara').fill(mascara);
    await page.getByTestId('natureza-rubrica').fill('2.8.9');
    await page.getByTestId('natureza-ordem').fill('50');
    await page.getByTestId('natureza-salvar').click();
    const linha = page.locator('[data-testid^="natureza-rubrica-"]', { hasText: mascara });
    await expect(linha).toContainText('2.8.9 - Custeio E2E Liberável');

    await linha.getByRole('button', { name: 'Inativar' }).click();
    await expect(page.locator('[data-testid^="natureza-rubrica-"]', { hasText: mascara })).toHaveCount(0);
  });
});
