import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// alertas R4–R9 (change criar-regras-e-indicadores-de-alerta): cria uma regra
// pela tela, testa antes de salvar (nada gravado), salva, inativa com
// justificativa e informa valor de indicador. Nome único por execução.

test.describe('Regras de alerta', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('testar antes de salvar, salvar, inativar e informar valor', async ({ page }) => {
    const nome = `E2E regra fundos ${Date.now()}`;
    await page.goto('/alertas/novo');
    await page.getByTestId('regra-nome').fill(nome);
    await page.getByTestId('regra-indicador').selectOption({ label: 'Fundos pendentes de aprovação' });
    await page.getByTestId('regra-operador').selectOption('MAIOR');
    await page.getByTestId('regra-valor').fill('100');
    await page.getByTestId('regra-periodicidade').selectOption('M');
    await page.getByTestId('regra-dia').fill('5');

    await page.getByTestId('regra-testar').click();
    const resultado = page.getByTestId('regra-resultado-teste');
    await expect(resultado.locator('[data-testid="teste-texto"]'))
      .toHaveText('Avisar 0 destinatário(s) quando Fundos pendentes de aprovação for maior que 100, conferindo todo dia 5 do mês, com severidade Atenção.');
    await expect(resultado.locator('[data-testid="teste-periodo"]')).toHaveCount(6);

    // recusa aparece no teste, sem gravar
    await page.getByTestId('regra-dia').fill('29');
    await page.getByTestId('regra-testar').click();
    await expect(resultado.locator('[data-testid="teste-erro"]')).toHaveText('O dia do mês deve ficar entre 1 e 28.');
    await page.getByTestId('regra-dia').fill('5');

    await page.getByTestId('regra-salvar').click();
    await expect(page).toHaveURL(/\/alertas$/);
    const linha = page.locator('[data-testid^="regra-"]', { hasText: nome });
    await expect(linha).toContainText('todo dia 5 do mês');

    await linha.locator('input[name="justificativa"]').fill('fim do teste E2E');
    await linha.getByRole('button', { name: 'Inativar' }).click();
    await expect(page.locator('[data-testid^="regra-"]', { hasText: nome })).toHaveCount(0);
    await page.locator('#f-situacao-regra').selectOption('inativo');
    await expect(page.locator('[data-testid^="regra-"]', { hasText: nome })).toContainText('Inativada: fim do teste E2E');

    await page.goto('/alertas/indicadores');
    const ipca = page.getByTestId('form-valor-IPCA_12M');
    await ipca.locator('input[name="dat_referencia"]').fill('2026-01-31');
    await ipca.locator('input[name="val_informado"]').fill('4,25');
    await ipca.getByRole('button', { name: 'Informar' }).click();
    await expect(page.getByTestId('historico-IPCA_12M')).toContainText('31/01/2026: 4,25%');
  });
});

test.describe('Regras de alerta — alvo e edição', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('alvo de conta pelos selects e edição mantendo o e-mail', async ({ page }) => {
    const nome = `E2E regra saldo ${Date.now()}`;
    await page.goto('/alertas/novo');
    await page.getByTestId('regra-nome').fill(nome);
    await page.getByTestId('regra-indicador').selectOption({ label: 'Saldo de conta' });
    await expect(page.getByTestId('regra-conta')).toBeVisible();
    const conta = await page.getByTestId('regra-conta').locator('option:nth-child(2)').getAttribute('value');
    await page.getByTestId('regra-conta').selectOption(conta!);
    // escolher um grupo limpa a conta; limpar o grupo devolve o tipo à conta escolhida de novo
    const opcoesGrupo = page.getByTestId('regra-grupo').locator('option');
    const grupo = (await opcoesGrupo.count()) > 1 ? await opcoesGrupo.nth(1).getAttribute('value') : null;
    if (grupo) {
      await page.getByTestId('regra-grupo').selectOption(grupo);
      await expect(page.getByTestId('regra-conta')).toHaveValue('');
      await page.getByTestId('regra-grupo').selectOption('');
      await page.getByTestId('regra-conta').selectOption(conta!);
    }
    await page.getByTestId('regra-valor').fill('1.000');
    await page.getByTestId('regra-emails').fill('Tesouraria@exemplo.gov.br');
    await page.getByTestId('regra-testar').click();
    await expect(page.locator('[data-testid="teste-texto"]'))
      .toContainText('Avisar 1 destinatário(s) quando Saldo de conta — conta ');
    await expect(page.locator('[data-testid="teste-texto"]')).toContainText('for menor que R$ 1.000,00');
    await page.getByTestId('regra-salvar').click();
    await expect(page).toHaveURL(/\/alertas$/);

    const linha = page.locator('[data-testid^="regra-"]', { hasText: nome });
    await linha.getByRole('link', { name: 'Editar' }).click();
    await expect(page.getByTestId('regra-emails')).toHaveValue('tesouraria@exemplo.gov.br');
    await page.getByTestId('regra-nome').fill(`${nome} editada`);
    await page.getByTestId('regra-salvar').click();
    await expect(page).toHaveURL(/\/alertas$/);
    await expect(page.locator('[data-testid^="regra-"]', { hasText: `${nome} editada` })).toBeVisible();
  });
});

// alertas R10 (change calcular-indicadores-de-execucao-orcamentaria): o alvo
// de um indicador de execução é a rubrica da natureza dele; o cenário só
// aparece (e é exigido) para realizado ÷ previsto e estimativa de fechamento.
test.describe('Regras de alerta — execução orçamentária', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('rubrica da natureza do indicador e cenário exigido', async ({ page }) => {
    await page.goto('/alertas/novo');
    await page.getByTestId('regra-nome').fill(`E2E regra execução ${Date.now()}`);
    await page.getByTestId('regra-indicador').selectOption({ label: 'Variação da receita sobre o ano anterior' });
    const rubrica = page.getByTestId('regra-rubrica');
    await expect(rubrica).toBeVisible();
    await expect(page.getByTestId('regra-cenario')).toBeHidden();
    const visiveis = rubrica.locator('option[value]:not([value=""]):not([hidden])');
    expect(await visiveis.count()).toBeGreaterThan(0);
    for (const natureza of await visiveis.evaluateAll(os => os.map(o => (o as HTMLOptionElement).dataset.natureza))) {
      expect(natureza).toBe('1');
    }
    await rubrica.selectOption(await visiveis.first().getAttribute('value') as string);
    await page.getByTestId('regra-valor').fill('5');
    await page.getByTestId('regra-testar').click();
    const resultado = page.getByTestId('regra-resultado-teste');
    await expect(resultado.locator('[data-testid="teste-texto"]')).toContainText('Variação da receita sobre o ano anterior — rubrica');

    await page.getByTestId('regra-indicador').selectOption({ label: 'Despesa realizada sobre a prevista' });
    await expect(rubrica).toHaveValue('');                       // receita não serve para despesa
    await expect(page.getByTestId('regra-cenario')).toBeVisible();
    const despesa = rubrica.locator('option[data-natureza="2"]').first();
    await rubrica.selectOption(await despesa.getAttribute('value') as string);
    await page.getByTestId('regra-testar').click();
    await expect(resultado.locator('[data-testid="teste-erro"]')).toHaveText('Informe o cenário de previsão.');
  });
});

// alertas R25–R26 (change alertar-caixa-projetado-e-colchao): a folga sobre o
// colchão não tem alvo, exige cenário e sugere "menor que 0".
test.describe('Regras de alerta — caixa projetado', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('folga sobre o colchão sem alvo, com cenário e sugestão', async ({ page }) => {
    await page.goto('/alertas/novo');
    await page.getByTestId('regra-indicador').selectOption({ label: 'Folga do caixa projetado sobre o colchão mínimo' });
    await expect(page.locator('#sem-alvo')).toBeVisible();
    await expect(page.getByTestId('regra-cenario')).toBeVisible();
    await expect(page.getByTestId('regra-operador')).toHaveValue('MENOR');
    await expect(page.getByTestId('regra-valor')).toHaveValue('0,00');
    await page.getByTestId('regra-nome').fill(`E2E folga ${Date.now()}`);
    await page.getByTestId('regra-testar').click();
    await expect(page.getByTestId('regra-resultado-teste').locator('[data-testid="teste-erro"]'))
      .toHaveText('Informe o cenário de previsão.');
  });
});
