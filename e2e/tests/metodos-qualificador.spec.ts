import { test, expect } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

test.use({ storageState: STORAGE_STATE_ADMIN });

// Previsão por qualificador (docs/previsao-metodo-por-qualificador.md):
// marcar o bloco, a folha herda; cobertura a pedido; duplicar o cenário.
// Massa: seed_usuarios_e2e.py ("Cenário métodos E2E", bloco 1.986.60).
test('métodos por qualificador: marca o bloco, herda na folha, cobre e duplica', async ({ page }) => {
  const erros: string[] = [];
  page.on('pageerror', erro => erros.push(erro.message));

  await page.goto('/simulador');
  const linha = page.locator('tr', { hasText: 'Cenário métodos E2E' });
  await linha.locator('a[title^="Métodos por qualificador"]').click();
  await expect(page.getByTestId('tela-metodos')).toBeVisible();

  await page.getByTestId('no-1.986.60').locator('a').click();
  await expect(page.getByTestId('painel-no')).toBeVisible();
  await page.locator('#f-metodo').selectOption('VALOR_FIXO');
  await expect(page.locator('#f-valor')).toBeVisible();
  await page.locator('#f-valor').fill('1200');
  await page.getByTestId('salvar-metodo').click();

  await expect(page.getByTestId('no-1.986.60')).toHaveAttribute('data-origem', 'PROPRIA');
  await expect(page.getByTestId('no-1.986.60.1')).toHaveAttribute('data-origem', 'HERDADA');
  await expect(page.getByTestId('no-1.986.60.1')).toHaveAttribute('data-metodo', 'VALOR_FIXO');
  await expect(page.getByTestId('no-1.986.60.1')).toContainText('herdado de 1.986.60');

  await page.getByTestId('btn-cobertura').click();
  await expect(page.getByTestId('painel-cobertura')).toBeVisible();

  await page.getByTestId('duplicar').locator('summary').click();
  await page.locator('#dup-nome').fill('Cenário métodos E2E — cópia');
  await page.getByRole('button', { name: 'Criar cópia' }).click();
  await expect(page).toHaveURL(/\/simulador\/\d+\/metodos$/);
  await expect(page.getByTestId('origem-copia')).toContainText('Cenário métodos E2E');
  await expect(page.getByTestId('no-1.986.60.1')).toHaveAttribute('data-metodo', 'VALOR_FIXO');

  expect(erros).toEqual([]);
});

test('novo cenário escolhendo o método por qualificador no próprio formulário', async ({ page }) => {
  const erros: string[] = [];
  page.on('pageerror', erro => erros.push(erro.message));

  await page.goto('/simulador/novo');
  await page.locator('[name="nom_cenario"]').fill('Cenário por qualificador E2E');
  await expect(page.getByTestId('arvore-metodos-form')).toBeHidden();
  await page.getByTestId('modo-qualificador').check();
  await expect(page.getByTestId('arvore-metodos-form')).toBeVisible();
  await expect(page.locator('#bloco_por_perna')).toBeHidden();

  const bloco = page.getByTestId('linha-1.986.60');
  await bloco.locator('select').selectOption('VALOR_FIXO');
  await bloco.locator('input').fill('1200');
  const folha2 = page.getByTestId('linha-1.986.60.2');
  await folha2.locator('select').selectOption('PERCENTUAL');
  await folha2.locator('input').fill('5');
  await expect(page.getByTestId('linha-1.986.60.1').locator('.res-metodo')).toContainText('herda Valor fixo');
  await expect(folha2.locator('.res-metodo')).toContainText('próprio');

  await page.getByRole('button', { name: 'Salvar Cenário', exact: true }).click();
  await expect(page).toHaveURL(/\/simulador\/\d+\/metodos\?cobertura=1$/);
  await expect(page.getByTestId('no-1.986.60')).toHaveAttribute('data-origem', 'PROPRIA');
  await expect(page.getByTestId('no-1.986.60.1')).toHaveAttribute('data-origem', 'HERDADA');
  await expect(page.getByTestId('no-1.986.60.2')).toHaveAttribute('data-metodo', 'PERCENTUAL');
  expect(erros).toEqual([]);
});

// previsao R40 (CH-55a): o percentual sem anos próprios usa a base do cenário.
test('percentual sobre a base do cenário', async ({ page }) => {
  const erros: string[] = [];
  page.on('pageerror', erro => erros.push(erro.message));

  await page.goto('/simulador');
  const linha = page.locator('tr', { hasText: 'Cenário métodos E2E' }).first();
  await linha.locator('a[title^="Métodos por qualificador"]').click();
  await page.getByTestId('no-1.986.60.2').locator('a').click();
  await page.locator('#f-metodo').selectOption('PERCENTUAL');
  await page.locator('#f-pct').fill('5');
  await page.locator('#f-anos').selectOption('');
  await page.getByTestId('salvar-metodo').click();

  const no = page.getByTestId('no-1.986.60.2');
  await expect(no).toHaveAttribute('data-metodo', 'PERCENTUAL');
  await expect(no).toContainText('base do cenário');
  await no.locator('a').click();
  await expect(page.locator('#f-anos')).toHaveValue('');
  await page.locator('#f-anos').selectOption('3');
  await page.getByTestId('salvar-metodo').click();
  await expect(page.getByTestId('no-1.986.60.2')).not.toContainText('base do cenário');
  expect(erros).toEqual([]);
});

// previsao R41 (CH-55b): mês e anos de referência do crescimento na tela.
test('média de crescimento com anos e mês de referência', async ({ page }) => {
  const erros: string[] = [];
  page.on('pageerror', erro => erros.push(erro.message));

  await page.goto('/simulador');
  const linha = page.locator('tr', { hasText: 'Cenário métodos E2E' }).first();
  await linha.locator('a[title^="Métodos por qualificador"]').click();
  await page.getByTestId('no-1.986.60.2').locator('a').click();
  await page.locator('#f-metodo').selectOption('MODELO');
  await expect(page.getByTestId('campos-crescimento')).toBeHidden();
  await page.locator('#f-modelo').selectOption('MEDIA_CRESCIMENTO');
  await expect(page.getByTestId('campos-crescimento')).toBeVisible();
  await expect(page.locator('#f-mes-ref')).toHaveValue('');
  const anos = page.getByTestId('anos-referencia').locator('input[type="checkbox"]');
  await expect(anos).toHaveCount(10);
  await anos.last().check();
  await page.locator('#f-mes-ref').selectOption('4');
  await page.getByTestId('salvar-metodo').click();

  const no = page.getByTestId('no-1.986.60.2');
  await expect(no).toHaveAttribute('data-metodo', 'MODELO');
  await expect(no).toContainText('Média de crescimento');
  await no.locator('a').click();
  await expect(page.locator('#f-mes-ref')).toHaveValue('4');
  await expect(page.getByTestId('anos-referencia').locator('input[type="checkbox"]').last()).toBeChecked();
  expect(erros).toEqual([]);
});

// previsao R45 (CH-38): a planilha de previsão recusa valor ambíguo e com
// mais de duas casas — o preview mostra o motivo, nada é gravado.
test('planilha de previsão recusa valor ambíguo e com três casas', async ({ page }) => {
  await page.goto('/simulador');
  const linha = page.locator('tr', { hasText: 'Cenário métodos E2E' }).first();
  await linha.locator('a[title^="Métodos por qualificador"]').click();
  const form = page.getByTestId('form-importar-proposta');
  await expect(form).toBeVisible();
  await form.locator('input[type="file"]').setInputFiles({
    name: 'proposta.csv', mimeType: 'text/csv',
    buffer: Buffer.from('codigo;mes;valor\n1.986.60.1;1;1.000\n1.986.60.1;2;10,005\n1.986.60.1;3;1.000,50\n'),
  });
  await form.getByRole('button', { name: 'Pré-visualizar' }).click();
  await expect(page.locator('body')).toContainText("Valor ambíguo '1.000': use 1000 ou 1.000,00.");
  await expect(page.locator('body')).toContainText("Valor com mais de duas casas decimais '10,005'.");
});
