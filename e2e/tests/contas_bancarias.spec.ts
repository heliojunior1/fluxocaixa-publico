import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, STORAGE_STATE_CONSULTA, hojeNoFusoDaAplicacao } from '../consts';

// Dados sempre fictícios (repositório público): banco 001/237, agência 0001,
// contas no padrão 12345-6.

test.describe('gestão de contas bancárias (admin)', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('cadastra uma conta pelo modal e a vê na lista', async ({ page }) => {
    await page.goto('/contas-bancarias');
    await page.getByTestId('nova-conta').click();
    await expect(page.locator('#conta-modal')).toBeVisible();
    await page.getByTestId('conta-cod-banco').fill('001');
    await page.getByTestId('conta-num-agencia').fill('0001');
    await page.getByTestId('conta-num-conta').fill('E2E-90');
    await page.getByTestId('conta-dsc').fill('Conta E2E Cadastrada');
    await page.getByTestId('conta-salvar').click();

    await expect(page).toHaveURL(/\/contas-bancarias/);
    await expect(page.getByText('Conta E2E Cadastrada')).toBeVisible();
  });

  test('filtra pelo número da conta', async ({ page }) => {
    await page.goto('/contas-bancarias');
    await page.getByTestId('filtro-conta').fill('E2E-1');
    await page.getByRole('button', { name: 'Filtrar' }).click();

    await expect(page.getByText('Conta E2E', { exact: true })).toBeVisible();
    await expect(page.getByText('Conta E2E Inativa')).toHaveCount(0);
  });

  test('inativa uma conta e ela some da listagem default', async ({ page }) => {
    // Conta própria deste teste, sem vínculos — cadastrada aqui mesmo
    await page.goto('/contas-bancarias');
    await page.getByTestId('nova-conta').click();
    await page.getByTestId('conta-cod-banco').fill('001');
    await page.getByTestId('conta-num-agencia').fill('0001');
    await page.getByTestId('conta-num-conta').fill('E2E-91');
    await page.getByTestId('conta-dsc').fill('Conta E2E Para Inativar');
    await page.getByTestId('conta-salvar').click();
    await expect(page.getByText('Conta E2E Para Inativar')).toBeVisible();

    const linha = page.locator('tr', { hasText: 'Conta E2E Para Inativar' });
    page.once('dialog', (dialog) => dialog.accept());
    await linha.locator('[data-testid^="inativar-conta-"]').click();

    await expect(page).toHaveURL(/\/contas-bancarias/);
    await expect(page.getByText('Conta E2E Para Inativar')).toHaveCount(0);
  });

  test('reativa a conta inativa do seed pelo filtro Todas', async ({ page }) => {
    await page.goto('/contas-bancarias?status=todas');
    const linha = page.locator('tr', { hasText: 'Conta E2E Inativa' });
    await expect(linha).toBeVisible();

    await linha.locator('[data-testid^="reativar-conta-"]').click();

    await expect(page).toHaveURL(/status=todas/);
    const linhaDepois = page.locator('tr', { hasText: 'Conta E2E Inativa' });
    await expect(linhaDepois.getByText('Ativa', { exact: true })).toBeVisible();
  });
});

test.describe('gestão de contas bancárias (CONSULTA)', () => {
  test.use({ storageState: STORAGE_STATE_CONSULTA });

  test('vê a lista sem botões de ação', async ({ page }) => {
    await page.goto('/contas-bancarias');
    await expect(page.getByRole('heading', { name: 'Contas Bancárias' })).toBeVisible();
    await expect(page.getByTestId('nova-conta')).toHaveCount(0);
    await expect(page.locator('[data-testid^="inativar-conta-"]')).toHaveCount(0);
    await expect(page.locator('[data-testid^="editar-conta-"]')).toHaveCount(0);
  });
});

// cadastros-nucleo R22 (change inativar-conta-com-data-preservando-historico):
// a conta 992/0001/INAT-E2E tem saldo HOJE; inativar hoje pede confirmação
// (o saldo deixa de aparecer), confirma, mostra "Inativa desde" e reativa.
test.describe('inativação com data', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('inativar com saldo pede confirmação, mostra a data e reativa', async ({ page }) => {
    const { dia, mes, ano } = hojeNoFusoDaAplicacao();
    await page.goto('/contas-bancarias?num_conta=INAT-E2E');
    const linha = page.getByRole('row').filter({ hasText: 'INAT-E2E' });
    await expect(linha).toContainText('Ativa');

    page.once('dialog', (d) => d.accept());
    await linha.getByTestId(/^inativar-conta-/).click();
    await expect(page.getByTestId('flash-erro')).toContainText('1 saldo(s)');
    await page.getByTestId('confirmar-inativacao').click();

    await page.goto('/contas-bancarias?num_conta=INAT-E2E&status=todas');
    const inativa = page.getByRole('row').filter({ hasText: 'INAT-E2E' });
    await expect(inativa).toContainText('Inativa');
    await expect(inativa.getByTestId(/^inativa-desde-/)).toHaveText(`${dia}/${mes}/${ano}`);

    await inativa.getByTestId(/^reativar-conta-/).click();
    const reativada = page.getByRole('row').filter({ hasText: 'INAT-E2E' });
    await expect(reativada).toContainText('Ativa');
    await expect(reativada.getByTestId(/^inativa-desde-/)).toHaveText('');
  });
});

// Achado da revisão (change inativar-conta-com-data-preservando-historico): o
// botão Editar levava os valores para dentro de JS inline — quebrou o modal e
// abriu XSS com número de conta hostil. Agora os valores vão em data-*.
test.describe('edição com valores hostis', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('abrir a edição mostra os valores e não executa nada', async ({ page }) => {
    const dialogos: string[] = [];
    page.on('dialog', async (d) => { dialogos.push(d.message()); await d.dismiss(); });

    await page.goto('/contas-bancarias?cod_banco=991');
    const linha = page.getByRole('row').filter({ hasText: 'Conta "hostil" E2E' });
    await linha.getByTestId(/^editar-conta-/).click();

    await expect(page.locator('#conta-modal')).toBeVisible();
    await expect(page.getByTestId('conta-num-conta')).toHaveValue('x onfocus=alert(7) autofocus');
    await expect(page.getByTestId('conta-dsc')).toHaveValue('Conta "hostil" E2E');
    expect(dialogos).toEqual([]);
  });
});
