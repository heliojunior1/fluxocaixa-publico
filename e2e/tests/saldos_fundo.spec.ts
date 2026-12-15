import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

test.use({ storageState: STORAGE_STATE_ADMIN });

test('toggle alterna entre visão agregada e por fundo', async ({ page }) => {
  await page.goto('/saldos-bancarios');
  // default: agregado — coluna Origem visível, sem botão "Novo Saldo"
  await expect(page.getByTestId('visao-agregado')).toBeVisible();
  await expect(page.getByTestId('novo-saldo')).toHaveCount(0);

  await page.getByTestId('visao-fundo').click();
  await expect(page).toHaveURL(/visao=fundo/);
  await expect(page.getByTestId('novo-saldo')).toBeVisible();
});

test('cria um saldo pelo modal na visão por fundo', async ({ page }) => {
  // filtrada pela data: com a paginação (R27) a linha nova cabe na 1ª página
  await page.goto('/saldos-bancarios?visao=fundo&data_inicio=2025-05-15&data_fim=2025-05-15');
  await page.getByTestId('novo-saldo').click();
  await expect(page.locator('#saldo-modal')).toBeVisible();

  await page.getByTestId('saldo-conta').selectOption({ index: 0 });
  await page.getByTestId('saldo-fundo').selectOption({ index: 0 });
  await page.getByTestId('saldo-data').fill('2025-05-15');
  await page.getByTestId('saldo-valor').fill('4242.42');
  await page.getByTestId('saldo-salvar').click();

  // o retorno preserva a consulta (R27)
  await expect(page).toHaveURL(/visao=fundo.*data_inicio=2025-05-15/);
  await expect(page.getByText('4,242.42')).toBeVisible();
});

test('edição mantém as chaves somente leitura', async ({ page }) => {
  await page.goto('/saldos-bancarios?visao=fundo');
  // um saldo que se pode excluir não é automatizado: o valor fica editável
  const manual = page.getByRole('row').filter({ has: page.getByTestId(/^inativar-saldo-\d/) }).first();
  await manual.getByTestId(/^editar-saldo-/).click();
  await expect(page.locator('#saldo-modal')).toBeVisible();
  // conta/fundo/data desabilitados (chaves imutáveis)
  await expect(page.getByTestId('saldo-conta')).toBeDisabled();
  await expect(page.getByTestId('saldo-data')).toBeDisabled();
  await expect(page.getByTestId('saldo-valor')).toBeEditable();
  await expect(page.getByTestId('aviso-saldo-automatizado')).toBeHidden();
});

// saldo-por-fundo R23/R25 (changes preservar-origem-na-edicao-de-saldo e
// proteger-saldo-automatizado): no saldo AUTOMATIZADO só aplicações e resgates
// mudam, a origem se mantém e ele não é excluído. O seed grava 777,77
// automatizado (SIS_E2E) na conta 995/0001/F02-E2E.
test('saldo automatizado: só movimentação, mantém a origem e não é excluído', async ({ page }) => {
  await page.goto('/saldos-bancarios?visao=fundo&data_inicio=2025-06-20&data_fim=2025-06-20');
  const linha = page.getByRole('row').filter({ hasText: 'F02-E2E' }).filter({ hasText: '20/06/2025' });
  await expect(linha.getByTestId(/^inativar-saldo-bloqueado-/)).toBeDisabled();
  await expect(linha.getByTestId(/^inativar-saldo-\d/)).toHaveCount(0);
  await linha.getByTestId(/^editar-saldo-/).click();
  await expect(page.locator('#saldo-modal')).toBeVisible();
  await expect(page.getByTestId('saldo-valor')).not.toBeEditable();
  await expect(page.getByTestId('aviso-saldo-automatizado'))
    .toHaveText('Saldo vindo do banco: edite só aplicações e resgates.');
  await page.locator('#saldo-apl').fill('12.34');
  await page.getByTestId('saldo-salvar').click();
  await expect(page).toHaveURL(/visao=fundo/);
  await expect(page.getByRole('row').filter({ hasText: 'F02-E2E' }).filter({ hasText: '20/06/2025' }))
    .toContainText('12.34');

  await page.goto('/saldos-bancarios?data_inicio=2025-06-20&data_fim=2025-06-20');
  const agregada = page.getByRole('row').filter({ hasText: 'F02-E2E' }).filter({ hasText: '20/06/2025' });
  await expect(agregada).toContainText('777');
  await expect(agregada).toContainText('SIS_E2E');
});

test('cadastro manual recusa saldo duplicado', async ({ page }) => {
  await page.goto('/saldos-bancarios?visao=fundo');
  for (const valor of ['10.00', '20.00']) {
    await page.getByTestId('novo-saldo').click();
    await page.getByTestId('saldo-conta').selectOption({ index: 0 });
    await page.getByTestId('saldo-fundo').selectOption({ index: 0 });
    await page.getByTestId('saldo-data').fill('2025-05-16');
    await page.getByTestId('saldo-valor').fill(valor);
    await page.getByTestId('saldo-salvar').click();
    await expect(page).toHaveURL(/visao=fundo/);
  }
  await expect(page.getByTestId('flash-erro'))
    .toContainText('Já existe saldo ativo para esta conta, fundo e data.');
});

// saldo-por-fundo R27 (change filtrar-e-paginar-listagem-de-saldos)
test('filtros: origem, situação, bancos em cascata e paginação', async ({ page }) => {
  await page.goto('/saldos-bancarios?data_inicio=2025-06-20&data_fim=2025-06-20');
  await page.getByTestId('filtro-origem').selectOption('AUTOMATIZADO:SIS_E2E');
  await page.getByTestId('filtro-situacao').selectOption('todos');
  await page.getByTestId('filtrar-saldos').click();
  await expect(page).toHaveURL(/origem=AUTOMATIZADO%3ASIS_E2E/);
  // todos os bancos marcados não vão na URL (ausente = todos)
  await expect(page).not.toHaveURL(/banco=/);
  const linha = page.getByRole('row').filter({ hasText: 'F02-E2E' });
  await expect(linha.getByTestId('saldo-origem').first()).toHaveText('Automatizado - SIS_E2E');
  await expect(linha.getByTestId('saldo-situacao').first()).toBeVisible();
  await expect(page.getByTestId('saldos-total')).toContainText('página 1 de');

  // nenhum banco marcado: aviso e não consulta
  await page.getByTestId('filtro-bancos').locator('summary').click();
  for (const caixa of await page.locator('.filtro-banco').all()) await caixa.uncheck();
  await page.getByTestId('filtrar-saldos').click();
  await expect(page.getByTestId('aviso-filtro')).toHaveText('Selecione ao menos um banco.');
  // cascata: sem banco marcado, só "Todas" fica no combo de contas
  await expect(page.locator('#filtro-conta option:not([hidden])')).toHaveCount(1);
});
