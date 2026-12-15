import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R92–R93 (change cadastrar-beneficiarios-de-repasse): a aba
// Repasses abre o cadastro de beneficiários e a recusa volta com a mensagem.
test.describe('Beneficiários de repasse', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('aba e recusa da rubrica inexistente', async ({ page }) => {
    await page.goto('/programacao-financeira/repasses/beneficiarios');
    await expect(page.getByTestId('tela-beneficiarios-repasse')).toBeVisible();
    await page.getByTestId('beneficiario-nome').fill('Beneficiário E2E');
    await page.getByTestId('beneficiario-orgao').selectOption({ index: 1 });
    await page.getByTestId('beneficiario-rubrica').fill('9.9.9.9.9');
    await page.getByTestId('beneficiario-salvar').click();
    await expect(page.locator('body')).toContainText(/não encontrada no plano|Não há plano de rubricas cadastrado/);
  });
});
