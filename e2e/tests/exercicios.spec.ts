import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Massa do seed_usuarios_e2e.py (change exercicio-aberto-fechado,
// cadastros-nucleo R31): plano-ilha 2131. O bloqueio de escrita do exercício
// fechado (lançamento, plano, mapeamento) é coberto pelo BDD; aqui, o fluxo da
// tela: fechar exige confirmação, fecha com motivo, reabre e o histórico
// registra os dois gestos. Idempotente: em nova tentativa, reabre antes.

test.describe('Exercícios — fechar e reabrir', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('fechar exige confirmação; fechar e reabrir ficam no histórico', async ({ page }) => {
    await page.goto('/exercicios');
    const cartao = page.getByTestId('exercicio-2131');
    await expect(cartao).toBeVisible();

    if ((await page.getByTestId('situacao-2131').textContent())?.includes('Fechado')) {
      await page.getByTestId('form-reabrir-2131').locator('input[name="motivo"]').fill('Retentativa E2E');
      await page.getByTestId('btn-reabrir-2131').click();
      await page.waitForLoadState('networkidle');
    }
    await expect(page.getByTestId('situacao-2131')).toHaveText('Aberto');

    // prévia do fechamento (cadastros-nucleo R37): nada é gravado
    await page.getByTestId('btn-previa-fechar-2131').click();
    await expect(page.getByTestId('previa-fechamento')).toContainText('Último lançamento do ano');
    await expect(page.getByTestId('situacao-2131')).toHaveText('Aberto');

    // sem confirmar: recusa com mensagem de negócio
    const fechar = page.getByTestId('form-fechar-2131');
    await fechar.locator('input[name="motivo"]').fill('Encerramento E2E');
    await page.getByTestId('btn-fechar-2131').click();
    await page.waitForLoadState('networkidle');
    await expect(page.getByTestId('flash-erro')).toContainText('confirme');
    await expect(page.getByTestId('situacao-2131')).toHaveText('Aberto');

    // com confirmação: fecha
    await page.getByTestId('form-fechar-2131').locator('input[name="motivo"]').fill('Encerramento E2E');
    await page.getByTestId('confirmar-fechar-2131').check();
    await page.getByTestId('btn-fechar-2131').click();
    await page.waitForLoadState('networkidle');
    await expect(page.getByTestId('situacao-2131')).toContainText('Fechado');
    await expect(page.getByTestId('historico-2131')).toContainText('FECHAMENTO');
    await expect(page.getByTestId('situacao-2131')).toContainText(/Fechado em \d{2}\/\d{2}\/\d{4}/);

    // prévia da reabertura
    await page.getByTestId('btn-previa-reabrir-2131').click();
    await expect(page.getByTestId('previa-reabertura')).toContainText('Termos de regra alterados');
    await expect(page.getByTestId('situacao-2131')).toContainText('Fechado');

    // reabre com motivo
    await page.getByTestId('form-reabrir-2131').locator('input[name="motivo"]').fill('Ajuste tardio E2E');
    await page.getByTestId('btn-reabrir-2131').click();
    await page.waitForLoadState('networkidle');
    await expect(page.getByTestId('situacao-2131')).toHaveText('Aberto');
    await expect(page.getByTestId('historico-2131')).toContainText('REABERTURA');

    // a reabertura criou uma recuperação pendente (a mais recente fica no topo)
    const recuperacao = page.getByTestId('recuperacoes').locator('tbody tr').first();
    await expect(recuperacao).toContainText('2131');
    await expect(recuperacao).toContainText('Pendente');
    await expect(recuperacao.getByTestId(/^executar-recuperacao-/)).toBeVisible();
  });

  test('prévia da abertura mostra o relatório sem gravar', async ({ page }) => {
    await page.goto('/exercicios');
    await page.locator('#ab-origem').fill('2131');
    await page.locator('#ab-novo').fill('2189');
    await page.getByTestId('btn-previa-abertura').click();
    const previa = page.getByTestId('previa-abertura');
    await expect(previa).toContainText('abrir 2189 a partir de 2131');
    await expect(page.getByTestId('previa-qualificadores')).toContainText('qualificador(es)');
    await expect(page.getByTestId('exercicio-2189')).toHaveCount(0);
  });

  test('menu de Cadastros leva à tela', async ({ page }) => {
    await page.goto('/');
    await page.getByTestId('menu-exercicios').click();
    await expect(page.getByTestId('tela-exercicios')).toBeVisible();
  });
});
