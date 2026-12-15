import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R78–R82 (change exibir-painel-da-programacao-financeira): a aba
// Análise abre o painel com os cartões, a projeção e as faixas; os dias de
// pagamento viram faixas e o valor inválido é recusado.
test.describe('Painel da programação financeira', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('cartões, projeção e dias de pagamento', async ({ page }) => {
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('aba-analise').click();
    await expect(page.getByTestId('tela-painel-programacao')).toBeVisible();
    await expect(page.getByTestId('cartao-caixa')).toContainText('Caixa do banco');
    await expect(page.getByTestId('cartao-programado')).toContainText('Total programado');
    await expect(page.getByTestId('projecao-painel')).toContainText('Projeção do mês (mensal)');

    await page.getByTestId('dias-pagamento').fill('40');
    await page.getByTestId('definir-dias-pagamento').click();
    await expect(page.locator('body')).toContainText('Informe os dias de pagamento como números de 1 a 31');

    await page.goto('/programacao-financeira/analise');
    await page.getByTestId('dias-pagamento').fill('28, 14');
    await page.getByTestId('definir-dias-pagamento').click();
    await expect(page.getByTestId('faixa-DIA_14')).toContainText('Dia 14');
    await expect(page.getByTestId('faixa-DIA_28')).toContainText('Dia 28');
    await page.getByTestId('dias-pagamento').fill('');
    await page.getByTestId('definir-dias-pagamento').click();
    await expect(page.getByTestId('faixas-painel')).toContainText('dias de pagamento não definidos');
  });
});

test.describe('Detalhe do painel', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('alterna por fonte e guarda a escolha', async ({ page }) => {
    await page.goto('/programacao-financeira/analise');
    await expect(page.getByTestId('detalhe-orgao')).toBeVisible();
    await expect(page.getByTestId('detalhe-fonte')).toBeHidden();
    await page.getByTestId('visao-fonte').click();
    await expect(page.getByTestId('detalhe-fonte')).toBeVisible();
    await expect(page.getByTestId('detalhe-orgao')).toBeHidden();
    await page.reload();
    await expect(page.getByTestId('detalhe-fonte')).toBeVisible();
    await page.getByTestId('visao-orgao').click();
    await expect(page.getByTestId('detalhe-orgao')).toBeVisible();
    await expect(page.getByTestId('visao-orgao')).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByTestId('detalhe-orgao-fila')).toBeVisible();
    await expect(page.getByTestId('detalhe-orgao-todas')).toBeHidden();
    await page.getByTestId('so-com-fila').uncheck();
    await expect(page.getByTestId('detalhe-orgao-todas')).toBeVisible();
    await expect(page.getByTestId('detalhe-orgao-fila')).toBeHidden();
    await page.getByTestId('so-com-fila').check();
    await expect(page.getByTestId('credores-painel')).toContainText('Dez maiores credores da fila');
    await expect(page.getByTestId('cartao-divida')).toContainText('Dívida total (a pagar)');
  });
});

test.describe('Conciliação do painel', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('tolerância da conciliação', async ({ page }) => {
    await page.goto('/programacao-financeira/analise');
    await expect(page.getByTestId('conciliacao-painel')).toContainText('Conciliação do dia');
    await page.getByTestId('tolerancia').fill('-1');
    await page.getByTestId('definir-tolerancia').click();
    await expect(page.locator('body')).toContainText('A tolerância da conciliação deve ser um valor em reais maior ou igual a zero.');
    await page.goto('/programacao-financeira/analise');
    await page.getByTestId('tolerancia').fill('0');
    await page.getByTestId('definir-tolerancia').click();
    await expect(page.getByTestId('tolerancia')).toHaveValue('0,00');
  });
});

test.describe('Registros de liberação da origem', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('cartão do painel abre a página de registros', async ({ page }) => {
    await page.goto('/programacao-financeira/analise');
    await expect(page.getByTestId('cartao-duplicidades')).toContainText('Documentos com mais de um registro de liberação');
    await page.getByTestId('link-registros').click();
    await expect(page.getByTestId('tela-registros-liberacao')).toBeVisible();
    await expect(page.getByTestId('lista-duplicidades')).toContainText('Candidatos a duplicidade');
    await expect(page.getByTestId('lista-sem-remessa')).toContainText('Registros sem remessa');
  });
});
