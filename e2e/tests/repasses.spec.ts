import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R95–R96 (change consolidar-repasses-por-planilha): a aba Repasses
// abre a grade do exercício; a importação sem arquivo volta com a recusa.
test.describe('Repasses do exercício', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('grade e importação', async ({ page }) => {
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('aba-repasses').click();
    await expect(page.getByTestId('tela-repasses')).toBeVisible();
    await expect(page.getByTestId('grade-repasses')).toBeVisible();
    await expect(page.getByTestId('painel-repasses')).toContainText('referência = dotação atualizada da rubrica');
    await page.getByTestId('repasses-mes').fill('2026-03');
    await page.getByTestId('repasses-consultar').click();
    await expect(page.getByTestId('painel-repasses')).toContainText('Repasses de 03/2026');
    await page.getByTestId('importar-ano').fill('21');
    await page.getByTestId('importar-arquivo').setInputFiles({
      name: 'repasses.csv', mimeType: 'text/csv', buffer: Buffer.from('mes;orgao;valor\n3;1;10\n'),
    });
    await page.getByTestId('importar-repasse').click();
    await expect(page.locator('body')).toContainText('Exercício inválido: informe um ano de 2000 a 9998.');
    await page.getByTestId('link-beneficiarios').click();
    await expect(page.getByTestId('tela-beneficiarios-repasse')).toBeVisible();
  });
});
