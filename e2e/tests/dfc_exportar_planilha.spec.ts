import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Exportação do DFC em planilha (relatorios R29): o link repete a ÚLTIMA
// consulta, não o formulário. Massa do seed: conta CONC-1 em 06/1995.

test.describe('DFC — exportar planilha', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('baixa a planilha da última consulta, mesmo com o formulário alterado', async ({ page }) => {
    await page.goto('/relatorios/dfc');
    await page.locator('#dfc-form input[name="mes_ano"]').fill('1995-06');
    await page.getByTestId('filtro-grupo-saldo').selectOption('todas-as-contas');
    await page.locator('#dfc-form button[type="submit"]').click();
    await expect(page.getByTestId('saldo-inicial-1')).toContainText('150,00');

    // muda o formulário SEM filtrar: a planilha continua sendo a de 06/1995
    await page.locator('#dfc-form input[name="mes_ano"]').fill('1996-01');
    const download = page.waitForEvent('download');
    await page.getByTestId('dfc-exportar-xlsx').click();
    const arquivo = await download;
    expect(arquivo.suggestedFilename()).toBe('dfc-mensal-06-1995.xlsx');
    const caminho = await arquivo.path();
    const fs = await import('fs');
    const inicio = fs.readFileSync(caminho!).subarray(0, 2).toString();
    expect(inicio).toBe('PK');
  });

  test('com erro na consulta não há link de exportação', async ({ page }) => {
    await page.goto('/relatorios/dfc');
    // grupo que não existe: só por requisição montada (o seletor não oferece)
    await page.evaluate(() => {
      const sel = document.querySelector('#grupo_saldo') as HTMLSelectElement;
      sel.add(new Option('inexistente', 'NAO_EXISTE_E2E'));
      sel.value = 'NAO_EXISTE_E2E';
    });
    await page.locator('#dfc-form button[type="submit"]').click();
    await expect(page.getByTestId('erro-filtro')).toContainText('Grupo de contas inválido: NAO_EXISTE_E2E.');
    await expect(page.getByTestId('dfc-exportar-xlsx')).toHaveCount(0);
  });
});
