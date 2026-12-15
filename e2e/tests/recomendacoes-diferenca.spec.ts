import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// R46 (change aplicar-recomendacoes-com-diferenca): a tela de métodos mostra o
// método atual ao lado da sugestão do backtest, deixa escolher a execução que
// serve de fonte e informa quantas recomendações foram aplicadas.
// Massa: seed_usuarios_e2e.py — "Folha backtest E2E" (1.989.1, 2024/2025) e
// "Cenário métodos E2E" (plano corrente, sem padrão nas pernas).

test.describe('Recomendações do backtest com a diferença', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('escolhe a execução, mostra o método atual e aplica', async ({ page }) => {
    await page.goto('/relatorios/backtest');
    const csrf = await page.evaluate(() =>
      document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '');
    const folha = await page.locator('label', { hasText: 'Folha backtest E2E' })
      .locator('.qual-cb').getAttribute('value');
    const pedido = await page.request.post('/relatorios/backtest/executar', {
      data: { perna: 'C', anos_treino: [2024], anos_teste: [2025], modelos: ['MEDIA_HISTORICA'],
              qualificadores_ids: [Number(folha)] },
      headers: { 'X-CSRF-Token': csrf },
    });
    expect(pedido.status()).toBe(202);
    const seq = (await pedido.json()).seq_backtest_execucao;
    await expect.poll(async () => {
      const r = await page.request.get(`/relatorios/backtest/execucoes/${seq}?resumo=1`);
      return (await r.json()).situacao;
    }, { timeout: 30000 }).toBe('C');

    await page.goto('/simulador');
    await page.locator('tr', { hasText: 'Cenário métodos E2E' }).first()
      .locator('a[title^="Métodos por qualificador"]').click();
    await expect(page.getByTestId('tela-metodos')).toBeVisible();

    // a fonte escolhida recarrega a tela com só aquela execução
    await page.locator('#f-fonte-backtest').selectOption(String(seq));
    await expect(page).toHaveURL(new RegExp(`backtest=${seq}`));
    const linha = page.getByTestId('rec-1.989.1');
    await page.getByTestId('filtro-recomendacoes').getByLabel('Todas').check();
    await expect(linha).toBeVisible();
    // o cenário não tem padrão: sem método, ou próprio se uma rodada anterior aplicou
    await expect(page.getByTestId('rec-atual-1.989.1'))
      .toHaveText(/^(Sem método|Média histórica \(próprio\))$/);
    await expect(linha).toContainText('Média histórica');

    await linha.locator('input[type="checkbox"]').check();
    await page.getByRole('button', { name: 'Aplicar selecionadas' }).click();
    await expect(page.getByTestId('aviso-recomendacoes-aplicadas'))
      .toHaveText('1 recomendação(ões) aplicada(s) ao cenário.');
    await expect(page.getByTestId('no-1.989.1')).toHaveAttribute('data-origem', 'PROPRIA');

    // aplicada, a sugestão deixa de mudar o método: some do filtro padrão
    await expect(page.getByTestId('rec-atual-1.989.1')).toContainText('(próprio)');
    await expect(linha).toBeHidden();

    // voltar à fonte padrão não quebra a tela
    await page.locator('#f-fonte-backtest').selectOption('');
    await expect(page.getByTestId('tela-metodos')).toBeVisible();
    await expect(page.getByTestId('painel-recomendacoes')).toBeVisible();
    await expect(page.getByTestId('erro-recomendacoes')).toHaveCount(0);
  });
});
