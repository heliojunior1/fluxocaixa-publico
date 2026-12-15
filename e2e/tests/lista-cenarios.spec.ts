import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// previsao R50/R51 (change faixa-da-versao-lida-e-lista-de-cenarios): a tela do
// cenário diz se o DFC lê uma versão publicada; a lista filtra por situação e
// reativa o inativo. Massa: "Cenário lista E2E" (sem versão publicada).

test.describe('Lista de cenários e versão lida pelo DFC', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('faixa sem publicada, inativar, filtrar inativos e reativar', async ({ page }) => {
    const dialogos: string[] = [];
    page.on('dialog', d => { dialogos.push(d.message()); d.accept(); });
    await page.goto('/simulador');
    const linha = page.locator('tr', { hasText: 'Cenário lista E2E' }).first();
    const testid = await linha.getAttribute('data-testid');
    const seq = testid!.replace('cenario-', '');

    await page.goto(`/simulador/${seq}`);
    await expect(page.getByTestId('faixa-versao-dfc')).toHaveAttribute('data-estado', 'AO_VIVO');
    await expect(page.getByTestId('faixa-versao-dfc')).toContainText('Previsão não publicada');

    await page.goto('/simulador');
    await page.getByTestId(`inativar-${seq}`).click();
    await expect(page.getByTestId(`cenario-${seq}`)).toHaveCount(0);

    await page.locator('#f-situacao').selectOption('inativo');
    await expect(page).toHaveURL(/situacao=inativo/);
    await expect(page.getByTestId(`cenario-${seq}`)).toBeVisible();
    await page.goto(`/simulador/${seq}`);
    await expect(page.getByTestId('faixa-versao-dfc')).toHaveAttribute('data-estado', 'INATIVO');

    await page.goto('/simulador?situacao=inativo');
    await page.getByTestId(`reativar-${seq}`).click();
    await expect(page).toHaveURL(/situacao=inativo/);
    await expect(page.locator('body')).toContainText('Cenário de previsão reativado com sucesso.');
    await expect(page.getByTestId(`cenario-${seq}`)).toHaveCount(0);

    expect(dialogos).toEqual([
      'Tem certeza que deseja inativar o cenário Cenário lista E2E?',
      'Tem certeza que deseja reativar o cenário Cenário lista E2E?',
    ]);

    await page.locator('#f-situacao').selectOption('todos');
    await expect(page.getByTestId('coluna-situacao')).toBeVisible();
    await expect(page.getByTestId(`cenario-${seq}`)).toContainText('Ativo');
  });
});
