import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// controle-acesso R29 (change corrigir-xss-em-templates): nome com apóstrofo
// não executa ao clicar; o modal recebe o texto literal pelo data-args.

test.use({ storageState: STORAGE_STATE_ADMIN });

const PAYLOAD = "');window.__x=1;//";

test('órgão com apóstrofo no nome: editar não executa código e mostra o texto literal', async ({ page }) => {
  const cod = String(976000 + (Date.now() % 900));
  await page.goto('/orgaos');
  await page.getByTestId('novo-orgao').click();
  await page.getByTestId('orgao-cod').fill(cod);
  await page.getByTestId('orgao-nom').fill(PAYLOAD);
  await page.getByTestId('orgao-salvar').click();
  await expect(page.getByTestId(`orgao-${cod}`)).toBeVisible();

  await page.getByTestId(`editar-orgao-${cod}`).click();
  expect(await page.evaluate(() => (window as unknown as { __x?: number }).__x)).toBeUndefined();
  await expect(page.getByTestId('orgao-nom')).toHaveValue(PAYLOAD);
});

test("termo com aspas: a confirmação mostra o nome literal e a inativação segue", async ({ page }) => {
  const nome = `Termo 'E2E' ${Date.now()}`;
  await page.goto('/termos-regra');
  await page.getByTestId('novo-termo').click();
  await page.getByTestId('campo-nom-termo').fill(nome);
  await page.getByTestId('campo-origem').selectOption('ATRIBUTO');
  await page.getByTestId('campo-atributo').fill(`ug_e2e_${Date.now()}`);
  await page.getByTestId('salvar-termo').click();
  const linha = page.locator('tr', { hasText: nome });
  await expect(linha).toBeVisible();

  const mensagens: string[] = [];
  page.once('dialog', async (dialogo) => {
    mensagens.push(dialogo.message());
    await dialogo.accept();
  });
  await linha.locator('[data-testid^="inativar-"]').click();
  await expect(page.locator('tr', { hasText: nome })).toContainText('Inativo');
  expect(mensagens).toEqual([`Inativar o termo ${nome}?`]);
});

test('termo: recusar a confirmação não inativa', async ({ page }) => {
  const nome = `Termo Recusa ${Date.now()}`;
  await page.goto('/termos-regra');
  await page.getByTestId('novo-termo').click();
  await page.getByTestId('campo-nom-termo').fill(nome);
  await page.getByTestId('campo-origem').selectOption('ATRIBUTO');
  await page.getByTestId('campo-atributo').fill(`ug_rec_${Date.now()}`);
  await page.getByTestId('salvar-termo').click();
  const linha = page.locator('tr', { hasText: nome });
  await expect(linha).toContainText('Ativo');
  page.once('dialog', (dialogo) => dialogo.dismiss());
  await linha.locator('[data-testid^="inativar-"]').click();
  await page.goto('/termos-regra');
  await expect(page.locator('tr', { hasText: nome })).toContainText('Ativo');
});

// relatorios R21: resposta da fonte externa na prévia aparece literal
test('prévia do mapeamento mostra a resposta da fonte como texto', async ({ page }) => {
  await page.route('**/extracao/fontes/preview-mapeamento', (rota) => rota.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({
      linhas: [{ cod_fundo: '<img src=x onerror="window.__y=1">', val_saldo: '1.00' }],
      erros: [{ item: '<b>2</b>', mensagem: '<i>falhou</i>' }],
    }),
  }));
  await page.goto('/extracao/fontes/nova?tipo=API_REST');
  await page.getByTestId('map-amostra').fill('{"x": 1}');
  await page.getByTestId('map-preview-btn').click();
  const resultado = page.getByTestId('map-preview-resultado');
  await expect(resultado).toContainText('fundo <img src=x onerror="window.__y=1">');
  await expect(resultado).toContainText('item <b>2</b>: <i>falhou</i>');
  await expect(resultado.locator('img, b, i')).toHaveCount(0);
  expect(await page.evaluate(() => (window as unknown as { __y?: number }).__y)).toBeUndefined();
});
