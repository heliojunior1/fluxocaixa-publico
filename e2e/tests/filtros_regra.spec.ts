import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

test.use({ storageState: STORAGE_STATE_ADMIN });

// automacao-lancamentos R23–R28 (change criar-filtros-reutilizaveis-de-regra)
test('cadastrar, citar, alterar e inativar filtro de regra pela tela', async ({ page }) => {
  page.on('dialog', (d) => d.accept());
  await page.goto('/filtros-regra');
  await expect(page.getByTestId('menu-filtros-regra')).toBeVisible();

  // filtro base (os termos do seed E2E incluem "Natureza")
  await page.getByTestId('dsc-filtro').fill('Filtro E2E Base');
  await page.getByTestId('txt-filtro').fill("Natureza = '1'");
  await page.getByTestId('salvar-filtro').click();
  await expect(page.getByTestId('flash-sucesso')).toContainText('Filtro cadastrado.');
  const linhaBase = page.locator('[data-testid^="filtro-"]').filter({ hasText: 'Filtro E2E Base' });
  const idBase = (await linhaBase.getAttribute('data-testid'))!.replace('filtro-', '');

  // filtro que cita o base: a lista mostra a regra traduzida
  await page.getByTestId('dsc-filtro').fill('Filtro E2E Composto');
  await page.getByTestId('txt-filtro').fill(`<F>${idBase}</F> ou Natureza = '2'`);
  await page.getByTestId('salvar-filtro').click();
  const composto = page.locator('[data-testid^="filtro-"]').filter({ hasText: 'Filtro E2E Composto' });
  await expect(composto).toContainText("[filtro: Filtro E2E Base] ou Natureza = '2'");

  // o base em uso não é inativado
  await linhaBase.getByTestId(`inativar-filtro-${idBase}`).click();
  await expect(page.getByTestId('flash-erro')).toContainText('utilizado por outros Filtros ativos');

  // alterar o composto e inativá-lo
  const idComposto = (await composto.getAttribute('data-testid'))!.replace('filtro-', '');
  await page.getByTestId(`editar-filtro-${idComposto}`).click();
  await page.getByTestId('txt-filtro').fill("Natureza = '3'");
  await page.getByTestId('salvar-filtro').click();
  await expect(page.getByTestId('flash-sucesso')).toContainText('Filtro alterado.');
  await page.getByTestId(`inativar-filtro-${idComposto}`).click();
  await expect(page.getByTestId('flash-sucesso')).toContainText('Filtro inativado com sucesso.');
  await page.getByTestId('situacao-filtro').selectOption('inativo');
  await page.getByRole('button', { name: 'Pesquisar' }).click();
  await expect(page.getByTestId(`reativar-filtro-${idComposto}`)).toBeVisible();
});
