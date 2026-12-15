import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R30 (change classificar-documentos-por-obrigacao): incluir,
// editar e inativar uma regra de classificação pela tela; o menu leva a ela.
test.describe('Regras de classificação dos documentos a pagar', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('incluir, editar e inativar', async ({ page }) => {
    const nome = `E2E regra ${Date.now()}`;
    await page.goto('/');
    await page.getByTestId('menu-regras-obrigacao').click();
    await expect(page.getByTestId('tela-regras-obrigacao')).toBeVisible();

    await page.getByTestId('regra-dsc').fill(nome);
    await page.getByTestId('regra-tipo').selectOption('D');
    await page.getByTestId('regra-classe').fill('investimento');
    await page.getByTestId('regra-mascara').fill('4.4');
    await page.getByTestId('regra-inicio').fill('2026-01-01');
    await page.getByTestId('regra-salvar').click();
    const linha = page.locator('[data-testid^="regra-obrigacao-"]', { hasText: nome });
    await expect(linha).toContainText('INVESTIMENTO');
    await expect(linha).toContainText('44');
    await expect(linha).toContainText('Discricionária');

    await linha.getByRole('link', { name: 'Editar' }).click();
    await page.getByTestId('regra-mascara').fill('');
    await page.getByTestId('regra-salvar').click();
    await expect(page.locator('[data-testid^="regra-obrigacao-"]', { hasText: nome })).toContainText('qualquer');

    // recusa aparece como mensagem, sem gravar
    await page.getByTestId('regra-dsc').fill('E2E sem tipo válido');
    await page.getByTestId('regra-classe').fill('');
    await page.getByTestId('regra-inicio').fill('2026-01-01');
    await page.getByTestId('regra-salvar').click();
    await expect(page.getByText('Informe a classe da obrigação.')).toBeVisible();

    await page.locator('[data-testid^="regra-obrigacao-"]', { hasText: nome }).getByRole('button', { name: 'Inativar' }).click();
    await expect(page.locator('[data-testid^="regra-obrigacao-"]', { hasText: nome })).toHaveCount(0);
    await page.locator('#f-situacao').selectOption('inativo');
    await expect(page.locator('[data-testid^="regra-obrigacao-"]', { hasText: nome })).toContainText('(inativa)');
  });
});
