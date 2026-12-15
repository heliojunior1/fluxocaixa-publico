import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R75 e extracao R44 (change confirmar-e-expirar-remessa): o prazo
// da remessa é definido na lista de lotes, com recusa de valor inválido, e a
// fonte de extração oferece o destino das liberações registradas na origem.
test.describe('Confirmação e expiração da remessa', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('prazo da remessa na lista de lotes', async ({ page }) => {
    await page.goto('/programacao-financeira/lotes');
    await page.getByTestId('prazo-remessa-dias').fill('99');
    await page.getByTestId('definir-prazo-remessa').click();
    await expect(page.locator('body')).toContainText(
      'O prazo da remessa deve ser um número inteiro de dias, de 0 a 60 (0 = não expira).');
    await page.goto('/programacao-financeira/lotes');
    await page.getByTestId('prazo-remessa-dias').fill('0');
    await page.getByTestId('definir-prazo-remessa').click();
    await expect(page.getByTestId('prazo-remessa-valor')).toHaveText('não expira');
    await page.getByTestId('prazo-remessa-dias').fill('3');
    await page.getByTestId('definir-prazo-remessa').click();
    await expect(page.getByTestId('prazo-remessa-valor')).toHaveText('3 dia(s)');
  });

  test('destino das liberações da origem na fonte de extração', async ({ page }) => {
    await page.goto('/extracao/fontes/nova?tipo=BANCO_SQL');
    await expect(page.locator('option[value="LIBERACAO_ORIGEM"]')).toHaveText(
      'Liberações registradas na origem (API ou banco SQL)');
    // extracao R46 (CH-49d): destino dos repasses a beneficiários
    await expect(page.locator('option[value="REPASSE"]')).toHaveText('Repasses a beneficiários (API ou banco SQL)');
  });
});
