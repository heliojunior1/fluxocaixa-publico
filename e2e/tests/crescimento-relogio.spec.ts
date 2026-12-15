import { test, expect } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

test.use({ storageState: STORAGE_STATE_ADMIN });

// previsao R41 (CH-55b): o mês de referência do crescimento vem, por padrão,
// do último mês encerrado do ano projetado — não mais junho fixo.
test('novo cenário: mês de referência padrão é o último mês encerrado', async ({ page }) => {
  const erros: string[] = [];
  page.on('pageerror', erro => erros.push(erro.message));

  await page.goto('/simulador/novo');
  const mes = page.locator('#receita_mes_referencia');
  await expect(mes).toHaveValue('');
  await expect(mes.locator('option:checked')).toHaveText('Último mês encerrado');
  await expect(mes.locator('option')).toHaveCount(13);
  expect(erros).toEqual([]);
});

// previsao R43 (CH-55d): o ajuste vale depois de qualquer método — a tela explica.
test('novo cenário: tabela de ajustes explica o ajuste sobre o método', async ({ page }) => {
  await page.goto('/simulador/novo');
  await expect(page.getByTestId('ajuda-ajuste-receita')).toContainText('depois');
  await expect(page.getByTestId('ajuda-ajuste-despesa')).toContainText('Manual');
});
