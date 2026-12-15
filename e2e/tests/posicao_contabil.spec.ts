import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Posição contábil por conta (change registrar-posicao-contabil-por-conta).
// Massa fictícia: banco 967, data 02/05/1996 (a planilha recusa data futura).

const PLANILHA_1 = [
  'banco;agencia;conta;fonte;conta_corrente;aplicacao;unidade_gestora',
  '967;0001;E2E-1;500;100,00;50,00;10',
  '967;0001;E2E-1;501;20,00;0,00;',
].join('\n');

const PLANILHA_2 = [
  'banco;agencia;conta;fonte;conta_corrente;aplicacao;unidade_gestora',
  '967;0001;E2E-1;500;110,00;50,00;10',
].join('\n');

async function importar(page, conteudo: string) {
  await page.goto('/posicao-contabil?data=1996-05-02');
  await page.getByTestId('importar-data').fill('1996-05-02');
  await page.getByTestId('importar-arquivo').setInputFiles({
    name: 'posicao.csv', mimeType: 'text/csv', buffer: Buffer.from(conteudo, 'utf-8'),
  });
  await page.getByTestId('importar-enviar').click();
}

test.describe('posição contábil por conta', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('importa o dia, recarrega e inativa a posição ausente', async ({ page }) => {
    await importar(page, PLANILHA_1);
    await expect(page.getByTestId('resumo-posicao')).toBeVisible();
    await page.getByTestId('preview-confirmar').click();
    await expect(page.getByTestId('flash-sucesso')).toContainText('2 registro(s) gravado(s)');
    await expect(page.getByTestId('linha-posicao-967-E2E-1-500')).toContainText('150.00');
    await expect(page.getByTestId('total-posicao')).toContainText('170.00');

    // recarga: a fonte 501 sumiu do arquivo e será inativada
    await importar(page, PLANILHA_2);
    await expect(page.getByTestId('posicao-inativar')).toContainText('Inativar: 1');
    await expect(page.getByTestId('aviso-inativar')).toContainText('967/0001/E2E-1/501/');
    await page.getByTestId('preview-confirmar').click();
    await expect(page.getByTestId('flash-sucesso')).toContainText('inativada');
    await expect(page.getByTestId('linha-posicao-967-E2E-1-501')).toHaveCount(0);
    await expect(page.getByTestId('total-posicao')).toContainText('160.00');

    await page.getByTestId('filtro-situacao').selectOption('todos');
    await page.getByRole('button', { name: 'Filtrar' }).click();
    await expect(page.getByTestId('linha-posicao-967-E2E-1-501')).toContainText('Inativa');
  });

  test('menu leva à consulta', async ({ page }) => {
    await page.goto('/');
    await page.getByTestId('menu-posicao-contabil').click();
    await expect(page.getByTestId('form-filtro-posicao')).toBeVisible();
  });
});

test.describe('fonte de extração de posição contábil', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('escolher posição contábil esconde a recuperação de saldo', async ({ page }) => {
    await page.goto('/extracao/fontes/nova?tipo=BANCO_SQL');
    await expect(page.getByTestId('fonte-recuperacao-saldo')).toBeVisible();
    await page.getByTestId('fonte-destino').selectOption('POSICAO_CONTABIL');
    await expect(page.getByTestId('fonte-recuperacao-saldo')).toBeHidden();
    await page.getByTestId('fonte-destino').selectOption('SALDO_FUNDO');
    await expect(page.getByTestId('fonte-recuperacao-saldo')).toBeVisible();
  });
});
