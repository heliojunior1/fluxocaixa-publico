import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, hojeNoFusoDaAplicacao } from '../consts';

// Massa do seed_usuarios_e2e.py (mesma dos KPIs, ilha 2031-07, fundo 9902):
//   conta 001/0001/KPI-1: saldo 900.00 em 10/07/2031 e 1000.00 em 15/07/2031
//   conta 104/0001/KPI-2: saldo 500.00 em 15/07/2031

const DIA = 'data_inicio=2031-07-15&data_fim=2031-07-15';

test.describe('relatório de saldos diários por período', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('alternar modos mantém o período e os totais coerentes', async ({ page }) => {
    await page.goto(`/relatorios/saldos-diarios?visao=agregado&${DIA}`);

    await expect(page.getByTestId('tabela-agregado')).toBeVisible();
    const linha = page.getByTestId('linha-conta-001-KPI-1-2031-07-15');
    await expect(linha).toContainText('900.00'); // inicial = saldo anterior (10/07)
    await expect(linha).toContainText('1,000.00'); // saldo do dia
    await expect(page.getByTestId('total-saldo')).toContainText('1,500.00');
    await expect(page.getByTestId('grafico-evolucao')).toBeVisible();

    // a alternância leva o período junto
    await page.getByTestId('visao-fundo').click();
    await expect(page.getByTestId('tabela-fundo')).toBeVisible();
    await expect(page.getByTestId('filtro-data-inicio')).toHaveValue('2031-07-15');
    await expect(page.getByTestId('total-saldo')).toContainText('1,500.00');
    await expect(page.getByTestId('tabela-fundo')).toContainText('Rendimento');
  });

  test('filtro por conta restringe as linhas e os totais', async ({ page }) => {
    await page.goto(`/relatorios/saldos-diarios?visao=agregado&${DIA}`);

    await page.getByTestId('filtro-conta').selectOption({ label: '001/0001/KPI-1' });
    await page.getByRole('button', { name: 'Filtrar' }).click();

    await expect(page.getByTestId('linha-conta-001-KPI-1-2031-07-15')).toBeVisible();
    await expect(page.getByTestId('linha-conta-104-KPI-2-2031-07-15')).toHaveCount(0);
    await expect(page.getByTestId('total-saldo')).toContainText('1,000.00');
  });

  test('período padrão dos últimos 30 dias e período inválido', async ({ page }) => {
    await page.goto('/relatorios/saldos-diarios');
    const { dia, mes, ano } = hojeNoFusoDaAplicacao();
    const hoje = new Date(Date.UTC(Number(ano), Number(mes) - 1, Number(dia)));
    const inicio = new Date(hoje.getTime() - 29 * 86400000).toISOString().slice(0, 10);
    await expect(page.getByTestId('filtro-data-fim')).toHaveValue(`${ano}-${mes}-${dia}`);
    await expect(page.getByTestId('filtro-data-inicio')).toHaveValue(inicio);

    await page.goto('/relatorios/saldos-diarios?data_inicio=2031-07-16&data_fim=2031-07-15');
    await expect(page.getByTestId('erro-filtro')).toHaveText(
      'A data de início não pode ser posterior à data de fim.');
    await expect(page.getByTestId('tabela-agregado')).toHaveCount(0);
  });
});
