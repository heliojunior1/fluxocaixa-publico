import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, STORAGE_STATE_CONSULTA } from '../consts';

// previsao R52 / controle-acesso R28 (change exigir-permissao-para-executar-backtest):
// consultar segue com a permissão de relatório; executar exige a de execução.

test.describe('backtest — perfil de consulta', () => {
  test.use({ storageState: STORAGE_STATE_CONSULTA });

  test('vê a tela, sem o botão de executar e com o aviso', async ({ page }) => {
    await page.goto('/relatorios/backtest');
    await expect(page.locator('#btn-executar')).toHaveCount(0);
    await expect(page.getByTestId('backtest-sem-permissao')).toHaveText(
      'Seu perfil consulta os resultados; a execução exige permissão.');
  });

  test('o pedido direto à rota é recusado', async ({ page }) => {
    await page.goto('/relatorios/backtest');
    const status = await page.evaluate(async () => {
      const r = await fetch('/relatorios/backtest/executar', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ perna: 'C', anos_teste: [2020] }),
      });
      return r.status;
    });
    expect(status).toBe(403);
  });
});

test.describe('backtest — administrador', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('vê o botão de executar', async ({ page }) => {
    await page.goto('/relatorios/backtest');
    await expect(page.locator('#btn-executar')).toBeVisible();
    await expect(page.getByTestId('backtest-sem-permissao')).toHaveCount(0);
  });
});
