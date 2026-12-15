import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R67 (change exportar-resumo-das-liberacoes): aprovar um lote com
// E2ELOTE07 (órgão 974462), baixar o resumo pelo detalhe e pela lista, com a
// caixa "Marcar para o relatório" e o botão dos lotes marcados.
test.describe('Resumo das liberações', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('baixa o resumo do lote liberado pelo detalhe e pela lista', async ({ page }) => {
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('limpar-selecao').click();
    await page.getByTestId('filtro-documento').fill('E2ELOTE07');
    await page.getByTestId('filtrar-fila').click();
    await page.getByTestId('doc-974462-E2ELOTE07').getByTestId('selecionar-documento').check();
    await page.getByTestId('conferir-lote').click();
    await page.getByTestId('lote-finalidade').fill('Resumo E2E');
    await page.getByTestId('registrar-lote').click();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Pendente');
    await expect(page.getByTestId('relatorio-lote')).toHaveCount(0);
    const numero = (await page.locator('h2').first().innerText()).replace(/\D/g, '');

    page.once('dialog', (d) => d.accept());
    await page.getByTestId('aprovar-lote').click();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Liberado');

    const [detalhe] = await Promise.all([page.waitForEvent('download'), page.getByTestId('relatorio-lote').click()]);
    expect(detalhe.suggestedFilename()).toBe('resumo-liberacoes.xlsx');

    await page.goto('/programacao-financeira/lotes');
    const botao = page.getByTestId('relatorio-marcados');
    await expect(botao).toBeDisabled();
    await page.getByTestId(`marcar-${numero}`).check();
    await expect(page.getByTestId('quantidade-marcados')).toHaveText('1');
    await expect(botao).toBeEnabled();
    const [lista] = await Promise.all([page.waitForEvent('download'), botao.click()]);
    expect(lista.suggestedFilename()).toBe('resumo-liberacoes.xlsx');
  });
});
