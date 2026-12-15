import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// previsao R47 (change prever-despesa-pela-programacao-de-desembolso): o
// método só aparece na despesa; sem cotas do ano-base a marcação vira lacuna
// com o motivo (nunca valor inventado). Massa: "Cenário métodos E2E" (ano-base
// corrente, sem cotas nesse ano) e a folha de despesa 2.9.9 do seed.

test.describe('Programação de desembolso como método de previsão', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('marca a folha, grava os filtros e a cobertura mostra a lacuna sem cronograma', async ({ page }) => {
    await page.goto('/simulador');
    await page.locator('tr', { hasText: 'Cenário métodos E2E' }).first()
      .locator('a[title^="Métodos por qualificador"]').click();
    await expect(page.getByTestId('tela-metodos')).toBeVisible();

    await page.getByTestId('no-2.9.9').locator('a').click();
    await expect(page.getByTestId('painel-no')).toBeVisible();
    await page.locator('#f-metodo').selectOption('PROGRAMACAO');
    const campos = page.getByTestId('campos-programacao');
    await expect(campos).toBeVisible();
    await expect(page.getByTestId('programacao-sem-cronograma')).toBeVisible();
    await page.locator('#f-prog-fator').fill('0,9');

    // R48: a prévia não grava e explica a lacuna e a aderência
    await page.getByTestId('btn-programacao-previa').click();
    await expect(page.getByTestId('programacao-previa').locator('[data-testid="previa-lacuna"]'))
      .toContainText('ainda não foi cadastrado');
    await expect(page.getByTestId('programacao-previa').locator('[data-testid^="previa-aderencia"]'))
      .toBeVisible();
    await page.locator('#f-prog-fator').fill('5');
    await page.getByTestId('btn-programacao-previa').click();
    await expect(page.getByTestId('programacao-previa').locator('[data-testid="previa-erro"]'))
      .toContainText('O fator de execução da programação deve ser maior que 0 e no máximo 2.');
    await page.locator('#f-prog-fator').fill('0,9');
    await page.getByTestId('salvar-metodo').click();

    await expect(page.getByTestId('no-2.9.9')).toHaveAttribute('data-metodo', 'PROGRAMACAO');
    await expect(page.getByTestId('no-2.9.9')).toContainText('Programação de desembolso · fator 0,90');

    await page.getByTestId('btn-cobertura').click();
    await expect(page.getByTestId('painel-cobertura')).toBeVisible();
    await expect(page.getByTestId('lacuna-2.9.9'))
      .toContainText('O cronograma da programação de desembolso para');

    // a receita não oferece o método
    await page.getByTestId('no-1').locator('a').first().click();
    await expect(page.locator('#f-metodo option[value="PROGRAMACAO"]')).toHaveCount(0);
  });
});
