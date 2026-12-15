import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// previsao R49 (change grafico-base-projetado-e-cor-da-grade): a tela do
// cenário compara o projetado com a base, por rubrica e período, e mostra o
// gráfico Base × Projetado da perna escolhida. Massa: "Cenário base E2E"
// (base de valor fixo 100/mês; 1.989.1 e 2.8.9 projetadas em zero).

test.describe('Base × projetado na tela do cenário', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('alterna a perna, mostra o gráfico e a cor pelo efeito no caixa', async ({ page }) => {
    await page.goto('/simulador');
    const linha = page.locator('tr', { hasText: 'Cenário base E2E' }).first();
    await linha.locator('a[href^="/simulador/"]').first().click();
    await expect(page.getByTestId('base-projetado')).toBeVisible();

    // receita abaixo da base: desfavorável
    await page.getByTestId('aba-perna-C').click();
    await expect(page.getByTestId('painel-perna-C')).toBeVisible();
    await expect(page.getByTestId('titulo-grafico-C')).toHaveText('Base × Projetado de Receita por período');
    await expect(page.getByTestId('linha-base-1.989.1').locator('td[data-tendencia]').first())
      .toHaveAttribute('data-tendencia', 'DESFAVORAVEL');
    const dados = await page.evaluate(() => {
      const c = document.querySelector('[data-testid="grafico-base-C"]') as HTMLCanvasElement;
      // @ts-ignore Chart é global (vendorizado)
      const g = Chart.getChart(c);
      return { rotulos: g.data.labels.length, base: g.data.datasets[0].data[0] };
    });
    expect(dados).toEqual({ rotulos: 12, base: 100 });

    // despesa abaixo da base: favorável
    await page.getByTestId('aba-perna-D').click();
    await expect(page.getByTestId('painel-perna-C')).toBeHidden();
    await expect(page.getByTestId('linha-base-2.8.9').locator('td[data-tendencia]').first())
      .toHaveAttribute('data-tendencia', 'FAVORAVEL');
  });
});
