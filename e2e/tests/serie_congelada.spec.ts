import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Série de entrada congelada na versão (previsao R39). Massa do
// seed_usuarios_e2e.py: "Cenário E2E Ressalva" › "Versão E2E com série"
// (1.8.3: jan/2034 = 150,00; fev = 0,00; mar = 75,50 estimado).

test.describe('Previsão — série de entrada da versão', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('detalhe mostra a série gravada; sem linha é "ausente"', async ({ page }) => {
    await page.goto('/simulador');
    await page.locator('tr', { hasText: 'Cenário E2E Ressalva' }).getByRole('link').first().click();
    await page.waitForLoadState('networkidle');
    await page.goto(page.url().replace(/\/?$/, '') + '/historico');
    await page.getByRole('link', { name: 'Versão E2E com série' }).click();
    await page.waitForLoadState('networkidle');

    const bloco = page.getByTestId('serie-entrada');
    await expect(bloco.getByRole('heading', { name: 'Série de entrada' })).toBeVisible();
    await expect(page.getByTestId('serie-rubrica')).toContainText('Receita · 1.8.3');
    await expect(page.getByTestId('serie-2034-1')).toHaveText('150,00');
    await expect(page.getByTestId('serie-2034-2')).toHaveText('0,00');
    await expect(page.getByTestId('serie-2034-3')).toHaveText('75,50*');
    await expect(page.getByTestId('serie-2034-3').getByTitle('Estimado pelo rateio do De/Para')).toBeVisible();
    await expect(page.getByTestId('serie-2034-4')).toHaveText('ausente');
  });

  test('versão sem série avisa', async ({ page }) => {
    await page.goto('/simulador');
    await page.locator('tr', { hasText: 'Cenário E2E DFC' }).getByRole('link').first().click();
    await page.waitForLoadState('networkidle');
    await page.goto(page.url().replace(/\/?$/, '') + '/historico');
    await page.getByRole('link', { name: 'v1 E2E DFC' }).click();
    await expect(page.getByTestId('serie-entrada')).toContainText('Sem série de entrada gravada.');
  });
});
