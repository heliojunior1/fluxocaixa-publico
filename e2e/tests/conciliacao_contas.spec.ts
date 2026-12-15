import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Conciliação contábil × bancária por conta (relatorios R23).
// Massa do seed: conta 967/0001/CONC-1 com saldo bancário de 150.00 em
// 01/06/1995; a posição contábil entra pela planilha (data no passado).

const PLANILHA = [
  'banco;agencia;conta;fonte;conta_corrente;aplicacao',
  '967;0001;CONC-1;500;100,00;0,00',
  '967;1;conc-1;501;0,00;50,50',
].join('\n');

test.describe('conciliação contábil × bancária por conta', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('da posição contábil para a conciliação', async ({ page }) => {
    await page.goto('/posicao-contabil?data=1995-06-01');
    await page.getByTestId('importar-data').fill('1995-06-01');
    await page.getByTestId('importar-arquivo').setInputFiles({
      name: 'posicao.csv', mimeType: 'text/csv', buffer: Buffer.from(PLANILHA, 'utf-8'),
    });
    await page.getByTestId('importar-enviar').click();
    await page.getByTestId('preview-confirmar').click();
    await expect(page.getByTestId('flash-sucesso')).toContainText('2 registro(s) gravado(s)');

    await page.getByTestId('link-conciliar').click();
    // as duas grafias da conta casam com a mesma conta do cadastro: uma linha
    const linha = page.getByTestId('linha-conciliacao-CONC-1-1995-06-01');
    await expect(linha).toContainText('150.50');
    await expect(linha).toContainText('150.00');
    await expect(page.getByTestId('situacao-CONC-1-1995-06-01')).toHaveText('Conciliado');
    await expect(page.getByTestId('totais-data')).toContainText('01/06/1995');
    await expect(page.getByTestId('fontes-CONC-1-1995-06-01')).toContainText('2 fonte(s)');
  });

  test('cartão no hub e período inválido', async ({ page }) => {
    await page.goto('/relatorios');
    await page.getByTestId('card-rel-conciliacao-contas').click();
    await expect(page.getByTestId('form-conciliacao')).toBeVisible();
    await page.goto('/relatorios/conciliacao-contas?data_inicio=1995-06-02&data_fim=1995-06-01');
    await expect(page.getByTestId('erro-filtro')).toHaveText(
      'A data de início não pode ser posterior à data de fim.');
  });
});
