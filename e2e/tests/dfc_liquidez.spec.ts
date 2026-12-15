import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Bloco de liquidez do DFC anual projetado (relatorios R28). Massa do seed:
// "Cenário E2E DFC" projeta 2034 (ano futuro: todas as colunas projetadas).
// O banco do E2E é reaproveitado entre execuções: o colchão informado aqui
// fica; por isso o teste não afere "Não informado".

async function abrirProjetado2034(page) {
  await page.goto('/relatorios/dfc');
  await page.locator('#dfc-periodo-filter').selectOption('ano');
  await page.locator('#estrategia').selectOption('projetado');
  await page.locator('#cenario_id').selectOption({ label: 'Cenário E2E DFC (2034)' });
  await page.getByTestId('filtro-grupo-saldo').selectOption('todas-as-contas');
  await page.getByRole('button', { name: 'Filtrar' }).click();
  await page.waitForLoadState('networkidle');
}

test.describe('DFC — bloco de liquidez e colchão', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('cards, gráfico e destaque das células com o colchão informado', async ({ page }) => {
    // informa um colchão alto: todos os meses projetados ficam abaixo dele
    await page.goto('/simulacao-desembolso');
    await page.getByTestId('colchao-liquidez-valor').fill('9000000000');
    await page.getByTestId('informar-colchao-liquidez').click();
    await expect(page.getByTestId('colchao-liquidez-vigente')).toContainText('Vigente: R$ 9.000.000.000,00');
    await expect(page.getByTestId('historico-colchao-liquidez')).toContainText('R$ 9.000.000.000,00');

    await abrirProjetado2034(page);
    const bloco = page.getByTestId('dfc-trajetoria');
    await expect(bloco).toBeVisible();
    for (const card of ['posicao-real', 'menor-saldo', 'colchao', 'folga', 'fim-ano']) {
      await expect(page.getByTestId(`dfc-card-${card}`)).toBeVisible();
    }
    await expect(page.getByTestId('dfc-card-colchao')).toContainText('R$ 9.000.000.000,00');
    await expect(page.getByTestId('dfc-card-folga')).toContainText('Déficit no pior mês');
    await expect(page.getByTestId('dfc-atalho-colchao')).toHaveText('Ver em Desembolso › Simulação');
    await expect(page.getByTestId('dfc-grafico-trajetoria')).toBeVisible();
    // dezembro: abaixo do colchão (ou negativo), com o título explicando
    const dezembro = page.getByTestId('saldo-final-11');
    await expect(dezembro).toHaveClass(/abaixo-colchao|saldo-negativo/);
    await expect(dezembro).toHaveAttribute('title', /Abaixo do colchão mínimo de liquidez \(R\$ 9\.000\.000\.000,00\): faltam R\$ /);
    await expect(page.getByTestId('dfc-avisos')).toContainText('Saldo projetado abaixo do colchão mínimo de liquidez (R$ 9.000.000.000,00)');
  });

  test('realizado não tem o bloco', async ({ page }) => {
    await page.goto('/relatorios/dfc');
    await page.locator('#dfc-periodo-filter').selectOption('ano');
    await page.getByRole('button', { name: 'Filtrar' }).click();
    await page.waitForLoadState('networkidle');
    await expect(page.getByTestId('dfc-trajetoria')).toHaveCount(0);
  });
});
