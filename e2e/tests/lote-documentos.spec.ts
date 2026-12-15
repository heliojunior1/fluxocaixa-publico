import { expect, Page, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R38–R46 (change registrar-e-editar-lote-de-documentos): seleção
// na fila que sobrevive a filtro, conferência, registro, edição do pendente e
// recusa. Documentos E2ELOTE01–04 do órgão 974462, semeados na posição de hoje.
async function filtrarDocumento(page: Page, texto: string) {
  await page.getByTestId('filtro-documento').fill(texto);
  await page.getByTestId('filtrar-fila').click();
}

function caixa(page: Page, documento: string) {
  return page.getByTestId(`doc-974462-${documento}`).getByTestId('selecionar-documento');
}

test.describe('Lote de documentos a pagar', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('seleção sobrevive ao filtro, registra, edita e recusa', async ({ page }) => {
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('limpar-selecao').click();

    await filtrarDocumento(page, 'E2ELOTE01');
    await caixa(page, 'E2ELOTE01').check();
    await filtrarDocumento(page, 'E2ELOTE02');
    await caixa(page, 'E2ELOTE02').check();
    await expect(page.getByTestId('selecao-quantidade')).toHaveText('2');
    await filtrarDocumento(page, 'E2ELOTE0');
    await expect(caixa(page, 'E2ELOTE01')).toBeChecked();
    await expect(caixa(page, 'E2ELOTE02')).toBeChecked();
    await expect(caixa(page, 'E2ELOTE03')).not.toBeChecked();
    await expect(page.getByTestId('selecao-total')).toContainText('65,50');

    await page.getByTestId('conferir-lote').click();
    await expect(page.getByTestId('tela-conferencia-lote')).toBeVisible();
    await expect(page.getByTestId('conferencia-quantidade')).toHaveText('2');
    await expect(page.getByTestId('grupo-fonte-974462-501')).toContainText('25,50');
    await page.getByTestId('registrar-lote').click();
    await expect(page.getByTestId('erro-finalidade')).toHaveText('A finalidade do lote é obrigatória.');
    await page.getByTestId('lote-finalidade').fill('Pagamento E2E');
    await page.getByTestId('registrar-lote').click();

    await expect(page.getByTestId('tela-lote-documento')).toBeVisible();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Pendente');
    await expect(page.getByTestId('valor-lote')).toContainText('65,50');
    const titulo = await page.locator('h2').first().innerText();
    const numero = titulo.replace(/\D/g, '');

    // a seleção foi limpa e os documentos mostram o lote na fila
    await page.goto('/programacao-financeira/fila');
    await expect(page.getByTestId('selecao-quantidade')).toHaveText('0');
    await filtrarDocumento(page, 'E2ELOTE01');
    await expect(page.getByTestId('doc-974462-E2ELOTE01').getByTestId('lote-do-documento')).toHaveText(`Lote ${numero}`);

    // edição: retirar um e incluir outro pela fila
    await page.goto(`/programacao-financeira/lotes/${numero}`);
    await page.getByTestId('lote-doc-974462-E2ELOTE02').getByTestId('retirar-documento').click();
    await expect(page.getByTestId('quantidade-lote')).toHaveText('1');
    await page.getByTestId('incluir-documentos').click();
    await expect(page.getByTestId('faixa-incluindo')).toBeVisible();
    await filtrarDocumento(page, 'E2ELOTE03');
    await caixa(page, 'E2ELOTE03').check();
    await page.getByTestId('incluir-no-lote').click();
    await expect(page.getByTestId('quantidade-lote')).toHaveText('2');
    await expect(page.getByTestId('valor-lote')).toContainText('50,00');

    // recusa com justificativa devolve os documentos à fila
    await page.getByTestId('justificativa-recusa').fill('Sem caixa');
    await page.getByTestId('recusar-lote').click();
    await expect(page.getByTestId('situacao-lote')).toHaveText('Recusado');
    await page.getByTestId('aba-lotes').click();
    await expect(page.getByTestId(`lote-${numero}`)).toContainText('Recusado');
    await page.goto('/programacao-financeira/fila');
    await filtrarDocumento(page, 'E2ELOTE01');
    await expect(caixa(page, 'E2ELOTE01')).toBeVisible();
  });

  test('selecionar todas as filtradas', async ({ page }) => {
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('limpar-selecao').click();
    await filtrarDocumento(page, 'E2ELOTE04');
    await page.getByTestId('selecionar-filtradas').click();
    await expect(page.getByTestId('selecao-quantidade')).toHaveText('1');
    await expect(caixa(page, 'E2ELOTE04')).toBeChecked();
    await page.getByTestId('limpar-selecao').click();
    await expect(page.getByTestId('selecao-quantidade')).toHaveText('0');
  });
});
