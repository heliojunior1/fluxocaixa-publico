import { test, expect } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

test.use({ storageState: STORAGE_STATE_ADMIN });

test('fórmulas de receita e despesa mostram vínculos e preservam parâmetros', async ({ page }) => {
  const erros: string[] = [];
  page.on('pageerror', erro => erros.push(erro.message));
  await page.goto('/simulador/novo');
  const csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  const headers = { 'X-CSRF-Token': csrf! };
  // previsao R35: variável de fórmula é `base` ou parâmetro global ativo
  for (const [nome, tipo] of [['taxa_formula_e2e', 'P'], ['acrescimo_formula_e2e', 'V']]) {
    await page.request.post('/parametros-globais/criar', {
      headers, maxRedirects: 0, form: { nom_parametro: nome, dsc_parametro: 'E2E', cod_tipo: tipo },
    });
  }
  for (const [tipo, codigo] of [['receita', '1.987.65'], ['despesa', '2.987.65']]) {
    const qualificador = await page.request.post('/qualificadores/add', {
      headers, maxRedirects: 0,
      form: { num_qualificador: codigo, dsc_qualificador: `Fórmula E2E ${tipo}` },
    });
    expect(qualificador.status()).toBe(303);
    await page.goto('/formulas');
    const seq = await page.locator('#select_qualificador option')
      .filter({ hasText: `Fórmula E2E ${tipo}` }).getAttribute('value');
    const formula = await page.request.post('/formulas/criar', {
      headers, maxRedirects: 0,
      form: {
        seq_qualificador: seq!, nom_formula: `Projeção E2E ${tipo}`,
        dsc_formula_expressao: tipo === 'receita'
          ? 'base * (1 + taxa_formula_e2e)'
          : 'base * (1 + taxa_formula_e2e) + acrescimo_formula_e2e',
      },
    });
    expect(formula.status()).toBe(303);
  }

  await page.goto('/simulador/novo');
  await page.locator('#cod_periodicidade').selectOption('ANUAL');
  await page.locator('#tipo_receita').selectOption('ARIMA');
  await page.locator('#tipo_despesa').selectOption('FORMULA');
  await expect(page.locator('#receita_model_fields')).toBeVisible();
  await expect(page.locator('#formula_despesa')).toBeVisible();
  await expect(page.locator('#formula_despesa')).toContainText('2.987.65');
  await expect(page.locator('#formula_despesa')).toContainText('base * (1 + taxa_formula_e2e) + acrescimo_formula_e2e');
  await expect(page.locator('#formula_receita')).toBeHidden();
  const taxa = page.locator('[name="formula_param_taxa_formula_e2e"]');
  const acrescimo = page.locator('[name="formula_param_acrescimo_formula_e2e"]');
  await taxa.fill('0.05');
  await acrescimo.fill('20');
  await page.locator('#tipo_receita').selectOption('FORMULA');
  await expect(page.locator('#formula_receita')).toContainText('1.987.65');
  await expect(taxa).toHaveCount(1);
  await expect(taxa).toHaveValue('0.05');
  await page.locator('#tipo_despesa').selectOption('MANUAL');
  await expect(acrescimo).toBeDisabled();
  await expect(acrescimo).toBeHidden();
  await page.locator('#tipo_despesa').selectOption('FORMULA');
  await expect(acrescimo).toHaveValue('20');
  await page.locator('[name="nom_cenario"]').fill('Cenário de fórmulas E2E');
  await page.locator('label').filter({
    has: page.locator('[name="cod_metodo_base"][value="VALOR_FIXO"]'),
  }).click();
  await page.locator('[name="valor_fixo_cenario"]').fill('100');
  await page.getByRole('button', { name: 'Salvar Cenário', exact: true }).click();
  await expect(page).toHaveURL(/\/simulador\/\d+$/);
  await page.goto(`${page.url()}/editar`);
  await expect(page.locator('#formula_despesa')).toBeVisible();
  await expect(taxa).toHaveValue('0.050000');
  await expect(acrescimo).toHaveValue('20.000000');
  expect(erros).toEqual([]);
});

test('prévia por qualificador e variável desconhecida na tela de fórmulas', async ({ page }) => {
  // previsao R35 (regras da referência — change alinhar-avaliador-e-cadastro-de-formula-a-referencia)
  await page.goto('/formulas');
  const csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  const qualificador = await page.request.post('/qualificadores/add', {
    headers: { 'X-CSRF-Token': csrf! }, maxRedirects: 0,
    form: { num_qualificador: '1.987.66', dsc_qualificador: 'Prévia E2E' },
  });
  expect(qualificador.status()).toBe(303);

  await page.goto('/formulas');
  await page.getByRole('button', { name: /Nova Fórmula/ }).first().click();
  const seq = await page.locator('#select_qualificador option')
    .filter({ hasText: 'Prévia E2E' }).getAttribute('value');
  await page.locator('#select_qualificador').selectOption(seq!);
  await page.locator('#formulaForm [name="nom_formula"]').fill('Prévia E2E');
  await page.locator('#input_expressao').fill('base * (1 + nao_cadastrado_e2e)');
  await page.getByTestId('previa-qualificador').click();
  await expect(page.getByTestId('previa-erro')).toContainText(
    'A variável nao_cadastrado_e2e não é a base nem parâmetro global ativo.');

  // rubrica sem realizado: com `base` é um erro só (como a referência)…
  await page.locator('#input_expressao').fill('base * 2');
  await page.getByTestId('previa-qualificador').click();
  await expect(page.getByTestId('previa-erro')).toContainText(
    'Fórmula não pôde ser avaliada: sem série nos anos da base para a variável base.');
  // …sem `base`, os 12 meses entram
  await page.locator('#input_expressao').fill('100 * 2');
  await page.getByTestId('previa-qualificador').click();
  await expect(page.getByTestId('previa-meses').locator('tbody tr')).toHaveCount(12);
});

test('fórmula inativada aparece no filtro e é reativada pela edição', async ({ page }) => {
  // R35 (como a referência): uma fórmula por qualificador em qualquer situação
  await page.goto('/formulas');
  const csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  await page.request.post('/qualificadores/add', {
    headers: { 'X-CSRF-Token': csrf! }, maxRedirects: 0,
    form: { num_qualificador: '1.987.67', dsc_qualificador: 'Reativar E2E' },
  });
  await page.goto('/formulas');
  await page.getByRole('button', { name: /Nova Fórmula/ }).first().click();
  const seq = await page.locator('#select_qualificador option')
    .filter({ hasText: 'Reativar E2E' }).getAttribute('value');
  await page.locator('#select_qualificador').selectOption(seq!);
  await page.locator('#formulaForm [name="nom_formula"]').fill('Fórmula Reativar E2E');
  await page.locator('#input_expressao').fill('base * 2');
  await page.locator('#formulaForm button[type="submit"]').click();
  await expect(page.getByTestId('flash-sucesso')).toContainText('Fórmula criada');

  const card = page.locator('[id^="formula-card-"]').filter({ hasText: 'Fórmula Reativar E2E' });
  // aceita os avisos (inativar e, se outro teste deixou cenário que usa fórmula
  // por referência, a ciência dos cenários afetados na edição)
  page.on('dialog', (d) => d.accept());
  await card.getByTestId(/^inativar-formula-/).click();
  // espera o RESULTADO do clique (o aviso de "criada" ainda está na tela antes
  // da navegação — contar ali dava corrida): sucesso da inativação ou o pedido
  // de ciência do servidor (cenário criado em paralelo), que é reenviado
  const inativada = page.getByTestId('flash-sucesso').filter({ hasText: 'Fórmula inativada' });
  await expect(inativada.or(page.getByTestId('flash-erro'))).toBeVisible();
  if (!(await inativada.count())) {
    await page.locator('[id^="formula-card-"]').filter({ hasText: 'Fórmula Reativar E2E' })
      .getByTestId(/^inativar-formula-/).click();
  }
  await expect(page.getByTestId('flash-sucesso')).toContainText('Fórmula inativada');

  await page.getByTestId('filtro-situacao-formula').selectOption('inativo');
  const inativa = page.locator('[id^="formula-card-"]').filter({ hasText: 'Fórmula Reativar E2E' });
  await expect(inativa.getByTestId(/^formula-inativa-/)).toBeVisible();
  // se outro teste em paralelo criou um cenário que usa fórmula depois de a
  // página carregar, o servidor pede ciência e a página recarregada já a mostra:
  // reenviar (é o que o usuário faria)
  for (let tentativa = 0; tentativa < 2; tentativa++) {
    if (tentativa) await page.goto('/formulas?situacao=inativo');
    const card = page.locator('[id^="formula-card-"]').filter({ hasText: 'Fórmula Reativar E2E' });
    await card.getByTitle('Editar').click();
    // abrir a edição dispara a validação da expressão (fetch). A sessão é
    // cookie: se a resposta dela chegar depois do envio, regrava o cookie
    // antigo e apaga o aviso de sucesso — espera a validação terminar
    await expect(page.locator('#validacao_ok')).toBeVisible();
    await page.getByTestId('formula-situacao').selectOption('A');
    await page.locator('#formulaForm button[type="submit"]').click();
    const atualizada = page.getByTestId('flash-sucesso').filter({ hasText: 'Fórmula atualizada' });
    await expect(atualizada.or(page.getByTestId('flash-erro'))).toBeVisible();
    if (await atualizada.count()) break;
  }
  await expect(page.getByTestId('flash-sucesso')).toContainText('Fórmula atualizada');
  await expect(page.locator('[id^="formula-card-"]').filter({ hasText: 'Fórmula Reativar E2E' })).toBeVisible();
});
