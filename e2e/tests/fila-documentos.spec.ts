import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R32–R37 (change consultar-fila-de-documentos-a-pagar): a fila da
// posição de hoje (semeada em seed_usuarios_e2e.py, órgão 974461), filtro,
// detalhe e a lista de outra conta; extracao R41: o formulário da fonte de
// documentos mostra a defasagem e o editor só os campos do destino.
test.describe('Fila de documentos a pagar', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('fila, filtro, detalhe e outra conta', async ({ page }) => {
    await page.goto('/');
    await page.getByTestId('menu-fila-documentos').click();
    await expect(page.getByTestId('tela-fila-documentos')).toBeVisible();

    const doc1 = page.getByTestId('doc-974461-E2EFILA01');
    await expect(doc1).toContainText('150,25');
    await expect(page.getByTestId('doc-974461-E2EFILA02')).toBeVisible();
    await expect(page.getByTestId('doc-974461-E2EFILA03')).toHaveCount(0);

    // filtro pelo documento: só ele fica
    await page.getByTestId('filtro-documento').fill('fila02');
    await page.getByTestId('filtrar-fila').click();
    await expect(page.getByTestId('doc-974461-E2EFILA02')).toBeVisible();
    await expect(page.getByTestId('doc-974461-E2EFILA01')).toHaveCount(0);
    await page.getByTestId('limpar-fila').click();
    await expect(page.getByTestId('doc-974461-E2EFILA01')).toBeVisible();

    // detalhe: os itens do documento, natureza com pontos
    await page.getByTestId('doc-974461-E2EFILA01').getByRole('link').first().click();
    await expect(page.getByTestId('tela-documento')).toBeVisible();
    await expect(page.getByTestId('valor-documento')).toContainText('150,25');
    await expect(page.getByTestId('itens-documento')).toContainText('3.3.90.39');
    await expect(page.getByTestId('itens-documento')).toContainText('3.1.90.11');

    // aba de outra conta
    await page.getByTestId('aba-outra-conta').click();
    await expect(page.getByTestId('tela-outra-conta')).toBeVisible();
    await expect(page.getByTestId('outra-conta-974461-777001')).toContainText('12,00');
  });

  test('período de programação invertido vira mensagem', async ({ page }) => {
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('filtro-programacao-de').fill('2026-03-15');
    await page.getByTestId('filtro-programacao-ate').fill('2026-03-01');
    await page.getByTestId('filtrar-fila').click();
    await expect(page.getByText('A data de início da programação não pode ser posterior à data de fim.')).toBeVisible();
  });

  test('fonte de documentos: defasagem visível e só os campos do destino', async ({ page }) => {
    await page.goto('/extracao/fontes/nova?tipo=API_REST');
    const campo = page.getByTestId('map-campo').first().getByTestId('map-campo-destino');
    await expect(campo.locator('option[value="val_saldo"]')).toHaveCount(1);
    await expect(campo.locator('option[value="cod_orgao"]')).toHaveCount(0);

    await page.getByTestId('fonte-destino').selectOption('DOCUMENTO_PAGAR');
    await expect(page.getByTestId('fonte-recuperacao-saldo')).toBeVisible();
    await expect(page.getByTestId('fonte-defasagem')).toBeVisible();
    await expect(page.getByTestId('fonte-somente-dias-sem-saldo')).toBeHidden();
    await expect(campo.locator('option[value="cod_orgao"]')).toHaveCount(1);
    await expect(campo.locator('option[value="val_saldo"]')).toHaveCount(0);
  });
});
