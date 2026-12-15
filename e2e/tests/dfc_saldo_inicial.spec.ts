import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Saldo inicial bancário do DFC por conta (relatorios R24).
// Massa do seed: conta 967/0001/CONC-1 com saldo de 150.00 em 01/06/1995
// (quinta). Coluna do dia 2 (véspera 01/06): posição própria. Coluna do dia 3
// (véspera sexta 02/06, dia útil sem posição): conta fora da soma.

test.describe('DFC — saldo inicial bancário por conta', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('indicação por coluna e modal de contas sem posição', async ({ page }) => {
    await page.goto('/relatorios/dfc');
    await page.locator('#dfc-form input[name="mes_ano"]').fill('1995-06');
    await page.getByTestId('filtro-grupo-saldo').selectOption('todas-as-contas');
    await page.locator('#dfc-form button[type="submit"]').click();
    await expect(page.getByText('Saldo inicial bancário (D-1)')).toBeVisible();
    await expect(page.getByTestId('saldo-inicial-1')).toContainText('150,00');
    await expect(page.getByTestId('saldo-inicial-1')).toHaveAttribute('data-tipo', 'POSICAO_PROPRIA');

    const coluna3 = page.getByTestId('saldo-inicial-2');
    await expect(coluna3).toHaveAttribute('data-tipo', 'POSICAO_INCOMPLETA');
    await expect(coluna3).toHaveAttribute('title', /sem arquivo desde 02\/06/);
    await coluna3.click();
    await expect(page.getByTestId('modal-sem-posicao-titulo')).toHaveText(
      'Contas sem posição bancária em 02/06/1995');
    await expect(page.getByTestId('modal-sem-posicao')).toContainText('CONC-1');
    await expect(page.getByTestId('modal-sem-posicao')).toContainText('01/06/1995');
    await expect(page.getByTestId('sem-posicao-situacao').first()).toHaveText('Fora da soma (sem arquivo)');
    const texto = await page.getByTestId('modal-sem-posicao').innerText();
    expect(texto).not.toMatch(/aproximação|estimativa/i);
    await page.getByTestId('modal-sem-posicao-fechar').click();
    await expect(page.getByTestId('modal-sem-posicao')).toBeHidden();

    // relatorios R25: o extrato do próprio dia 01/06 (posição própria)
    await expect(page.getByTestId('linha-saldo-final-bancario')).toContainText('Saldo final bancário (extrato)');
    await expect(page.getByTestId('saldo-final-bancario-0')).toContainText('150,00');
    await expect(page.getByTestId('saldo-final-bancario-0')).toHaveAttribute('title', /Extrato de 01\/06\/1995/);
    await expect(page.getByTestId('saldo-final-bancario-1')).toHaveAttribute('data-tipo', 'POSICAO_INCOMPLETA');
    await expect(page.getByText('Saldo final calculado', { exact: true })).toBeVisible();
    // o modal aberto pela linha do extrato usa a data do PRÓPRIO dia (não a véspera)
    await page.getByTestId('saldo-final-bancario-1').click();
    await expect(page.getByTestId('modal-sem-posicao-titulo')).toHaveText(
      'Contas sem posição bancária em 02/06/1995');
    await page.getByTestId('modal-sem-posicao-fechar').click();
  });
});
