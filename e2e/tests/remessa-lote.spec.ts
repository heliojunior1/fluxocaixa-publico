import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R69–R72 (change gerar-remessa-do-lote-aprovado): gravar o layout
// da remessa, aprovar um lote com E2ELOTE08 (órgão 974462), baixar o arquivo
// no modo individual e depois no agrupado, com o aviso de arquivo já baixado.
test.describe('Arquivo de remessa do lote', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('layout, aprovação e download nos dois modos', async ({ page }) => {
    await page.goto('/programacao-financeira/layout-remessa');
    await page.getByTestId('layout-nome').fill('Layout E2E');
    await page.getByTestId('layout-agrupamento').fill('orgao, fonte');
    await page.getByTestId('layout-colunas').fill(JSON.stringify([
      { titulo: 'Documento', tipo: 'T', conteudo: '{documento}', conteudo_agrupado: '{documentos}' },
      { titulo: 'Valor', tipo: 'N', conteudo: '{valor}' },
    ]));
    await page.getByTestId('layout-salvar').click();
    await expect(page.getByTestId('layout-ativo-nome')).toHaveText('Layout E2E');

    // recusa com a mensagem, sem perder o que foi digitado
    await page.getByTestId('layout-colunas').fill('[{"titulo": "Doc", "conteudo": "{nada}"}]');
    await page.getByTestId('layout-salvar').click();
    await expect(page.getByTestId('erro-layout')).toHaveText('Campo desconhecido no layout: nada.');
    await expect(page.getByTestId('layout-colunas')).toHaveValue('[{"titulo": "Doc", "conteudo": "{nada}"}]');

    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('limpar-selecao').click();
    await page.getByTestId('filtro-documento').fill('E2ELOTE08');
    await page.getByTestId('filtrar-fila').click();
    await page.getByTestId('doc-974462-E2ELOTE08').getByTestId('selecionar-documento').check();
    await page.getByTestId('conferir-lote').click();
    await page.getByTestId('lote-finalidade').fill('Remessa E2E');
    await page.getByTestId('registrar-lote').click();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Pendente');
    page.once('dialog', (d) => d.accept());
    await page.getByTestId('aprovar-lote').click();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Liberado');
    await expect(page.getByTestId('remessa-lote')).toContainText('gerada');

    await page.getByTestId('modo-remessa').selectOption('I');
    const [individual] = await Promise.all([page.waitForEvent('download'), page.getByTestId('baixar-remessa').click()]);
    expect(individual.suggestedFilename()).toMatch(/^lote-\d+-remessa\.xlsx$/);

    await page.reload();
    await expect(page.getByTestId('remessa-lote')).toContainText('arquivo baixado');
    await expect(page.getByTestId('aviso-ja-baixado')).toBeVisible();
    await page.getByTestId('modo-remessa').selectOption('A');
    const [agrupado] = await Promise.all([page.waitForEvent('download'), page.getByTestId('baixar-remessa').click()]);
    expect(agrupado.suggestedFilename()).toMatch(/^lote-\d+-remessa\.xlsx$/);
    await page.reload();
    await expect(page.getByTestId('aviso-outro-modo')).toContainText('já foi baixado no modo individual');
  });
});
