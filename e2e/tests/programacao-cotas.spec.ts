import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R21 (change completar-cotas-da-programacao-de-desembolso):
// a cota pode ter qualificador e fonte; cota global e detalhada do mesmo
// órgão e mês somam no previsto e a tela avisa. Ilha: ano 2043, órgão 70001,
// qualificador 2.8.9 do seed. Dados fictícios.

test.describe('programação de desembolso — cota detalhada', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('registra cota com qualificador e fonte e avisa a coexistência', async ({ page }) => {
    await page.goto('/desembolso/programacao?ano=2043');

    await page.getByTestId('cota-mes').fill('3');
    await page.getByTestId('cota-orgao').selectOption('70001');
    await page.getByTestId('cota-qualificador').selectOption({ label: '2.8.9 · Custeio E2E Liberável' });
    const fonte = page.getByTestId('cota-fonte');
    await fonte.selectOption((await fonte.locator('option:nth-child(2)').getAttribute('value'))!);
    await page.getByTestId('cota-valor').fill('700');
    await page.getByTestId('cota-ato').fill('decreto-e2e-39a');
    await page.getByTestId('cota-salvar').click();
    await expect(page).toHaveURL(/ano=2043/);

    // cota global do mesmo órgão e mês
    await page.getByTestId('cota-mes').fill('3');
    await page.getByTestId('cota-orgao').selectOption('70001');
    await page.getByTestId('cota-valor').fill('300');
    await page.getByTestId('cota-ato').fill('decreto-e2e-39a-global');
    await page.getByTestId('cota-salvar').click();

    await expect(page.getByTestId('avisos-programacao'))
      .toContainText('O órgão 070001 tem cota global e cota detalhada em 03/2043: as duas somam no previsto.');
    await expect(page.getByTestId('prog-70001-cota')).toContainText('R$ 1,000.00');
  });
});
