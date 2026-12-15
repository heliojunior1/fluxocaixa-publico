import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// desembolso R57 (change travar-lote-pelo-caixa): a barra da seleção e a
// conferência mostram a trava. O ambiente E2E roda com a trava desligada (só
// mostra) e com posição bancária parcial na véspera: o teste confere que o
// limite aparece, não o valor (que depende do seed).
test.describe('Trava do lote pelo caixa', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('barra e conferência mostram o limite', async ({ page }) => {
    await page.goto('/programacao-financeira/fila');
    await page.getByTestId('limpar-selecao').click();
    await page.getByTestId('filtro-documento').fill('E2ELOTE04');
    await page.getByTestId('filtrar-fila').click();
    await page.getByTestId('doc-974462-E2ELOTE04').getByTestId('selecionar-documento').check();
    await expect(page.getByTestId('trava-barra')).toHaveText(/(Cabe no limite|Acima do limite da trava) \(limite da trava -?R\$/);
    await page.getByTestId('conferir-lote').click();
    await expect(page.getByTestId('trava-conferencia')).toBeVisible();
    await expect(page.getByTestId('trava-limite')).toContainText('R$');
    // o aviso de posição depende das cargas que outros specs fazem em paralelo:
    // é coberto no pytest (test_trava_lote.py), não aqui
    await page.goto('/programacao-financeira/lotes');
    await expect(page.getByTestId('trava-situacao')).toContainText('desligada');
  });

  // A fórmula da barra, com componentes fixos (a rota é interceptada): não
  // depende do seed nem dos lotes que outros specs registram em paralelo.
  for (const [caixa, teto, esperado] of [
    ['10.00', null, 'Cabe no limite (limite da trava R$ 7,00)'],
    ['6.00', null, 'Acima do limite da trava (limite da trava R$ 3,00)'],
    ['100.00', '4.00', 'Acima do limite da trava (limite da trava R$ 4,00)'],
  ] as const) {
    test(`barra com caixa ${caixa} e teto ${teto}`, async ({ page }) => {
      await page.route('**/programacao-financeira/trava-lote*', (rota) => rota.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({
          data_referencia: '2026-01-01', caixa, teto, liberado_aberto: '2.00', lotes_pendentes: '1.00',
          obrigatorias_fora: '50.00', valor_lote: '0.00', lote_tem_discricionaria: false, avisos: [],
          trava_ligada: true,
        }),
      }));
      await page.goto('/programacao-financeira/fila');
      await page.getByTestId('limpar-selecao').click();
      await page.getByTestId('filtro-documento').fill('E2ELOTE04');
      await page.getByTestId('filtrar-fila').click();
      // E2ELOTE04: 5,00, obrigatória — lote só de obrigatórias não desconta as 50,00 de fora
      await page.getByTestId('doc-974462-E2ELOTE04').getByTestId('selecionar-documento').check();
      await expect(page.getByTestId('trava-barra')).toHaveText(esperado);
    });
  }
});
