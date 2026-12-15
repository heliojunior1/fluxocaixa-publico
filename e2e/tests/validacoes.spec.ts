import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

test.use({ storageState: STORAGE_STATE_ADMIN });

test('lançamento com valor zero mostra mensagem de validação na tela', async ({ page }) => {
  await page.goto('/saldos');
  await page.getByTestId('novo-lancamento').click();

  const modal = page.locator('#manual-entry-modal');
  await expect(modal).toBeVisible();
  await modal.locator('[name="dat_lancamento"]').fill('2026-07-10');
  await modal.locator('[name="seq_qualificador"]').selectOption({ index: 1 });
  await modal.locator('[name="val_lancamento"]').fill('0');
  await modal.locator('[name="seq_conta"]').selectOption({ index: 1 });
  await modal.locator('form#manual-entry-form button[type="submit"]').click();

  await expect(page.getByTestId('flash-erro')).toContainText(
    'O valor do lançamento deve ser positivo'
  );
});

test('excluir qualificador com lançamentos pede confirmação em duas etapas', async ({ page }) => {
  // Rubrica 9.9.9 (com lançamento) criada pelo seed_usuarios_e2e.py
  page.on('dialog', (dialog) => dialog.accept());

  await page.goto('/qualificadores');
  await page.getByTestId('excluir-qualificador-9.9.9').click();

  // 1ª etapa: flash + banner de confirmação
  await expect(page.getByTestId('flash-erro')).toContainText('confirme a exclusão');
  await expect(page.getByTestId('banner-confirmar-exclusao')).toBeVisible();
  // cadastros-nucleo R4: a faixa mostra o impacto por origem
  await expect(page.getByTestId('impacto-exclusao')).toContainText('lançamento(s) manual(s)');

  // 2ª etapa: confirmar de fato
  await page.getByTestId('confirmar-exclusao').click();
  await expect(page.getByTestId('banner-confirmar-exclusao')).toHaveCount(0);
  await expect(page.getByTestId('excluir-qualificador-9.9.9')).toHaveCount(0);
});

test('inativar transferindo os vínculos para outra folha', async ({ page }) => {
  // cadastros-nucleo R38 (change transferir-vinculos-de-qualificador): 9.9.7
  // (com lançamento) → 9.9.6, criados pelo seed_usuarios_e2e.py
  page.on('dialog', (dialog) => dialog.accept());

  await page.goto('/qualificadores');
  await page.getByTestId('excluir-qualificador-9.9.7').click();
  await expect(page.getByTestId('banner-confirmar-exclusao')).toBeVisible();

  await page.getByTestId('destino-transferencia').selectOption({ label: '9.9.6 — Rubrica E2E Destino' });
  await page.getByTestId('confirmar-transferencia').click();

  await expect(page.getByTestId('flash-erro')).toContainText('Vínculos transferidos para 9.9.6');
  await expect(page.getByTestId('excluir-qualificador-9.9.7')).toHaveCount(0);
  await expect(page.getByTestId('excluir-qualificador-9.9.6')).toBeVisible();
});

test('inativar e reativar qualificador pela tela, com prévia', async ({ page }) => {
  // cadastros-nucleo R39 (change reativar-qualificador): 9.9.5 do seed
  page.on('dialog', (dialog) => dialog.accept());

  await page.goto('/qualificadores');
  await page.getByTestId('excluir-qualificador-9.9.5').click();
  await expect(page.getByTestId('excluir-qualificador-9.9.5')).toHaveCount(0);

  const inativos = page.getByTestId('qualificadores-inativos');
  await expect(inativos).toContainText('9.9.5');
  await page.getByTestId('reativar-qualificador-9.9.5').click();

  // 1ª etapa: a prévia
  await expect(page.getByTestId('banner-confirmar-reativacao')).toContainText('Reativar');
  await expect(page.getByTestId('religar-itens')).toBeChecked();
  // 2ª etapa: confirmar
  await page.getByTestId('confirmar-reativacao').click();
  await expect(page.getByTestId('flash-sucesso')).toContainText('Qualificador reativado com sucesso.');
  await expect(page.getByTestId('excluir-qualificador-9.9.5')).toBeVisible();
});

test('busca de qualificador em lista plana, em ordem numérica', async ({ page }) => {
  // cadastros-nucleo R40 (change ajustar-cadastro-e-listagem-de-qualificador)
  await page.goto('/qualificadores');
  await page.getByTestId('busca-qualificador').fill('ordem e2e 9.8.');
  await page.getByTestId('filtrar-qualificadores').click();

  const linhas = page.getByTestId('lista-qualificadores').locator('tbody tr');
  await expect(linhas).toHaveCount(2);
  await expect(linhas.nth(0)).toContainText('9.8.2');
  await expect(linhas.nth(1)).toContainText('9.8.10');
  await expect(page.getByTestId('tem-lancamento-9.8.2')).toHaveText('—');

  await page.getByTestId('situacao-qualificador').selectOption('inativo');
  await page.getByTestId('filtrar-qualificadores').click();
  await expect(page.getByTestId('lista-qualificadores')).toContainText('Nenhum qualificador neste filtro');
});

test('consulta de lançamentos: situação, limpar, visualizar e confirmação sem reativação', async ({ page }) => {
  // cadastros-nucleo R41 (change endurecer-lancamento-manual-e-consulta):
  // lançamento da rubrica 9.9.6 (transferido do 9.9.7 pelo seed ou pelo teste
  // de transferência) — consulta pelo período amplo
  await page.goto('/saldos');
  await expect(page.getByTestId('filtro-situacao')).toHaveValue('ativo');
  await page.locator('input[name="start_date"]').fill('2000-01-01');
  await page.locator('input[name="end_date"]').fill('2100-12-31');
  await page.getByTestId('filtro-situacao').selectOption('todos');
  await page.getByTestId('consultar-lancamentos').click();
  await expect(page.getByTestId('coluna-situacao')).toBeVisible();

  // situação ordenável; o primeiro clique ordena crescente
  await page.getByTestId('coluna-situacao').click();
  await expect(page.locator('#sort_by')).toHaveValue('ind_status');
  await expect(page.locator('#sort_order')).toHaveValue('asc');

  // Limpar volta ao padrão (mês anterior, só ativos) e mantém a ordenação
  await page.getByTestId('limpar-filtros').click();
  await expect(page.getByTestId('filtro-situacao')).toHaveValue('ativo');
  await expect(page.getByTestId('coluna-situacao')).toHaveCount(0);
  await expect(page.locator('#sort_by')).toHaveValue('ind_status');
  await expect(page.locator('#sort_order')).toHaveValue('asc');
});

test('lançamento importado só tem visualizar, em modo leitura', async ({ page }) => {
  // seed: lançamento IMPORTADO de 2.345,67 na rubrica 9.9.4 (dia corrente)
  await page.goto('/saldos');
  await page.locator('input[name="start_date"]').fill('2000-01-01');
  await page.locator('input[name="end_date"]').fill('2100-12-31');
  await page.locator('select[name="cod_origem"]').selectOption({ label: 'Importado' });
  await page.getByTestId('consultar-lancamentos').click();
  const linha = page.getByRole('row').filter({ hasText: 'Rubrica E2E Importada' });
  await expect(linha.getByTestId(/^editar-lancamento-/)).toHaveCount(0);
  await linha.getByTestId(/^visualizar-lancamento-/).click();
  await expect(page.getByTestId('detalhe-origem')).toHaveText('Importado');
  await expect(page.getByTestId('titulo-visualizar')).toHaveText('Visualizar Lançamento');
  await expect(page.getByTestId('detalhe-situacao')).toHaveText('Ativo');
});

test('combo de qualificador do formulário segue o ano da data', async ({ page }) => {
  // folhas ativas do plano do exercício da DATA; o plano-ilha 2078
  // do seed tem folhas que o plano corrente não tem
  await page.goto('/saldos');
  await page.getByTestId('novo-lancamento').click();
  const combo = page.locator('#seq_qualificador');
  const resposta = page.waitForResponse(r => r.url().includes('/saldos/qualificadores-da-data'));
  await page.locator('#dat_lancamento').fill('2078-03-10');
  await page.locator('#dat_lancamento').dispatchEvent('change');
  const lista = await (await resposta).json();
  expect(lista.length).toBeGreaterThan(0);
  await expect(combo.locator('option')).toHaveCount(lista.length + 1);
});
