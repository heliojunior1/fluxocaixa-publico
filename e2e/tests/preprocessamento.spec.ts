import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, hojeNoFusoDaAplicacao } from '../consts';

test.use({ storageState: STORAGE_STATE_ADMIN });

test('import de saldos passa por preview e grava só as linhas válidas', async ({ page }) => {
  await page.goto('/saldos-bancarios');

  // CSV de transição: 1 linha ok (conta E2E existente) + 1 erro (conta inexistente)
  const csv = [
    'Data;Conta;Valor',
    '01/08/2025;104/0001/E2E-1;123.456,78',
    '01/08/2025;999/9999/NAO-EX;5000,00',
  ].join('\n');

  await page.locator('[data-testid="importar-saldos"] input[type=file]').setInputFiles({
    name: 'saldos.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(csv),
  });
  await page.locator('[data-testid="importar-saldos"] button[type=submit]').click();

  // Preview: 1 ok, 1 erro
  await expect(page.getByTestId('preview-total-ok')).toContainText('1');
  await expect(page.getByTestId('preview-total-erro')).toContainText('1');
  await expect(page.getByTestId('preview-linha-2')).toContainText('Erro');

  // Confirmar → grava só a válida e volta à listagem, com flash do resumo
  await page.getByTestId('preview-confirmar').click();
  await expect(page).toHaveURL(/\/saldos-bancarios/);
  await expect(page.getByTestId('flash-sucesso')).toContainText('1 registro');
});

// importacao-arquivos R16 (change importar-varios-arquivos-de-saldo)
test('vários arquivos: o recusado não impede os outros e o resumo é por arquivo', async ({ page }) => {
  await page.goto('/saldos-bancarios');
  await page.getByTestId('import-arquivo').setInputFiles([
    { name: 'bom.csv', mimeType: 'text/csv',
      buffer: Buffer.from('Data;Conta;Valor\n03/08/2025;104/0001/E2E-1;10,00') },
    { name: 'ruim.csv', mimeType: 'text/csv', buffer: Buffer.from('Foo;Bar\n1;2') },
  ]);
  await page.getByTestId('import-enviar').click();
  await expect(page.getByTestId('resumo-arquivo-situacao-0')).toHaveText('Aceito');
  await expect(page.getByTestId('resumo-arquivo-situacao-1')).toHaveText('Recusado');
  await expect(page.getByTestId('resumo-arquivo-motivo-1')).toContainText('Layout de arquivo inválido');
  await page.getByTestId('preview-confirmar').click();
  await expect(page.getByTestId('flash-sucesso')).toContainText('bom.csv: 1 gravado(s); ruim.csv: recusado');
});

// importacao-arquivos R17 (change importar-saldo-por-layout-cadastrado)
test('o layout escolhido na tela vale para o envio', async ({ page }) => {
  await page.goto('/saldos-bancarios');
  await expect(page.getByTestId('import-layout').locator('option')).toContainText(['Detectar o layout', 'Modelo CSV']);
  await page.getByTestId('import-layout').selectOption('modelo');
  await page.getByTestId('import-arquivo').setInputFiles({
    name: 'm.csv', mimeType: 'text/csv',
    buffer: Buffer.from('Data;Conta;Valor\n04/08/2025;104/0001/E2E-1;11,00'),
  });
  await page.getByTestId('import-enviar').click();
  await expect(page.getByTestId('resumo-arquivo-situacao-0')).toHaveText('Aceito');
});

test('cancelar o preview não grava nada', async ({ page }) => {
  await page.goto('/saldos-bancarios');
  const csv = 'Data;Conta;Valor\n02/08/2025;104/0001/E2E-1;999,99';
  await page.locator('[data-testid="importar-saldos"] input[type=file]').setInputFiles({
    name: 'saldos.csv', mimeType: 'text/csv', buffer: Buffer.from(csv),
  });
  await page.locator('[data-testid="importar-saldos"] button[type=submit]').click();

  await expect(page.getByTestId('preview-confirmar')).toBeVisible();
  await page.getByTestId('preview-cancelar').click();
  await expect(page).toHaveURL(/\/saldos-bancarios/);
});

// importacao-arquivos R9 (change corrigir-coerencia-previa-gravacao-lancamento):
// importacao-arquivos R9–R16 (regras da referência): CSV com cabeçalho fixo,
// qualificador pelo CÓDIGO, conta cadastrada, competência, totais, "só as
// válidas" e substituição na reimportação.
test('importação de lançamentos: competência, totais, só as válidas e substituição', async ({ page }) => {
  const { ano } = hojeNoFusoDaAplicacao();
  const csv = [
    'DATA;QUALIFICADOR;BANCO;AGENCIA;DOMICILIO;TIPO_LANCAMENTO;VALOR',
    `10/02/${ano};1.9.9;104;0001;E2E-1;C;1.234,56`,
    `11/02/${ano};1.9.9;104;0001;E2E-1;Entrada;10,00`,
    `10/05/${ano};1.9.9;104;0001;E2E-1;C;5,00`,
  ].join('\n');
  const enviar = async () => {
    await page.goto('/saldos');
    await page.getByTestId('importar-competencia-inicio').fill(`${ano}-02-01`);
    await page.getByTestId('importar-competencia-fim').fill(`${ano}-02-28`);
    await page.locator('[data-testid="importar-lancamentos"] input[type=file]').setInputFiles({
      name: 'lancamentos.csv', mimeType: 'text/csv', buffer: Buffer.from(csv),
    });
    await page.locator('[data-testid="importar-lancamentos"] button[type=submit]').click();
  };

  await enviar();
  await expect(page.getByTestId('resumo-competencia')).toContainText('2 de 3 linhas');
  await expect(page.getByTestId('resumo-validas')).toContainText('Válidas: 1');
  await expect(page.getByTestId('resumo-rejeitadas')).toContainText('Rejeitadas: 1');
  await expect(page.getByTestId('preview-linha-3')).toContainText('Tipo Lançamento inválido! Use apenas C ou D.');
  await expect(page.getByTestId('aviso-rejeitadas')).toBeVisible();
  page.on('dialog', (d) => d.accept());
  await page.getByTestId('preview-confirmar').click();
  await expect(page.getByTestId('flash-sucesso')).toContainText('1 registro(s) gravado(s)');

  // reimportar a mesma planilha substitui (não duplica)
  await enviar();
  await expect(page.getByTestId('resumo-substituidos')).toContainText('Serão Substituídos: 1');
  await page.getByTestId('preview-confirmar').click();
  await expect(page.getByTestId('flash-sucesso')).toContainText('1 lançamento(s) substituído(s)');
});
