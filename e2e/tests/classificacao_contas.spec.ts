import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// cadastros-nucleo R35 (change classificar-contas-por-tipo-e-grupo): tipo e
// grupo de conta. Siglas com sufixo único: o banco do E2E pode ser reaproveitado.
test.describe('tipos e grupos de conta (admin)', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });
  let padraoMarcado: string | null = null;

  // não deixa padrão do DFC no banco reaproveitado pelos outros specs, nem se
  // o teste falhar no meio (o padrão muda o saldo do DFC sem grupo informado)
  test.afterEach(async ({ page }) => {
    if (!padraoMarcado) return;
    await page.goto('/contas-bancarias/classificacao');
    const retirar = page.getByTestId(`retirar-padrao-${padraoMarcado}`);
    if (await retirar.count()) {
      await retirar.click();
      await expect(page.getByTestId(`padrao-dfc-${padraoMarcado}`)).toHaveText('—');
    }
    padraoMarcado = null;
  });

  test('cria tipo e grupo, classifica e agrupa a conta, marca padrão do DFC', async ({ page }) => {
    const sufixo = Date.now().toString(36).toUpperCase();
    const tipo = `TIPO_E2E_${sufixo}`;
    const grupoA = `GRUPO_E2E_A_${sufixo}`;
    const grupoB = `GRUPO_E2E_B_${sufixo}`;

    await page.goto('/');
    await page.getByTestId('menu-classificacao-contas').click();
    await expect(page).toHaveURL(/\/contas-bancarias\/classificacao/);
    // carga do boot
    await expect(page.getByTestId('tabela-tipos-conta')).toContainText('CONTA_UNICA');

    await page.getByTestId('tipo-sigla').fill(tipo.toLowerCase());
    await page.getByTestId('tipo-descricao').fill('Tipo criado no E2E');
    await page.getByTestId('salvar-tipo-conta').click();
    await expect(page.getByTestId(`tipo-linha-${tipo}`)).toContainText('Ativo');

    for (const g of [grupoA, grupoB]) {
      await page.getByTestId('grupo-sigla').fill(g);
      await page.getByTestId('grupo-descricao').fill(`Grupo ${g}`);
      await page.getByTestId('salvar-grupo-conta').click();
      await expect(page.getByTestId(`grupo-linha-${g}`)).toBeVisible();
    }

    // grupo B está aberto (redirect da inclusão): inclui a conta da seed
    await page.getByTestId('grupo-conta-escolha').selectOption({ label: '988 / 0001 / 12345-6 - Conta classificação E2E' });
    await page.getByTestId('associar-conta').click();
    await expect(page.getByTestId('contas-do-grupo')).toContainText('Conta classificação E2E');

    // padrão do DFC: um só
    padraoMarcado = grupoA;
    await page.getByTestId(`marcar-padrao-${grupoA}`).click();
    await expect(page.getByTestId(`padrao-dfc-${grupoA}`)).toHaveText('Sim');
    padraoMarcado = grupoB;
    await page.getByTestId(`marcar-padrao-${grupoB}`).click();
    await expect(page.getByTestId(`padrao-dfc-${grupoB}`)).toHaveText('Sim');
    await expect(page.getByTestId(`padrao-dfc-${grupoA}`)).toHaveText('—');

    // descrição editável na própria tabela
    await page.getByTestId(`grupo-descricao-${grupoA}`).fill('Descrição alterada E2E');
    await page.getByTestId(`alterar-grupo-${grupoA}`).click();
    await expect(page.getByTestId(`grupo-descricao-${grupoA}`)).toHaveValue('Descrição alterada E2E');

    // classifica a conta pela edição na listagem de contas
    await page.goto('/contas-bancarias?cod_banco=988');
    const linha = page.getByRole('row').filter({ hasText: 'Conta classificação E2E' });
    await expect(linha.getByTestId(/^tipo-conta-/)).toHaveText(/Não classificada|TIPO_E2E_/);
    await linha.getByTestId(/^editar-conta-/).click();
    await page.getByTestId('conta-tipo').selectOption({ label: `${tipo} — Tipo criado no E2E` });
    await page.getByTestId('conta-salvar').click();
    await expect(linha.getByTestId(/^tipo-conta-/)).toHaveText(tipo);

    // filtros de tipo e de grupo
    await page.goto('/contas-bancarias');
    await page.getByTestId('filtro-tipo').selectOption({ label: tipo });
    await page.getByTestId('filtro-grupo').selectOption({ label: grupoB });
    await page.getByRole('button', { name: /Filtrar/ }).click();
    const linhas = page.locator('tbody tr').filter({ has: page.getByTestId(/^tipo-conta-/) });
    await expect(linhas).toHaveCount(1);
    await expect(linhas.first()).toContainText('Conta classificação E2E');
  });
});
