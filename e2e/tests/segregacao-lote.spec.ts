import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, STORAGE_STATE_CONSULTA, hojeNoFusoDaAplicacao } from '../consts';

// desembolso R50/R103, controle-acesso R23 (change fortalecer-segregacao-do-lote):
// só quem tem segregacao_lote.manter liga/desliga, e a tela mostra quem e quando.

test.describe('segregação do lote — administrador', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  // Não clica: ligar a segregação, mesmo por instantes, recusaria as aprovações
  // dos specs que rodam em paralelo (o clique é coberto no pytest de telas).
  test('mostra a situação com a trilha de quem e quando, e o botão de alternar', async ({ page }) => {
    const { dia, mes, ano } = hojeNoFusoDaAplicacao();
    await page.goto('/programacao-financeira/lotes');
    await expect(page.getByTestId('segregacao-situacao')).toHaveText('desligada');
    await expect(page.getByTestId('segregacao-trilha')).toContainText('desligada por ');
    await expect(page.getByTestId('segregacao-trilha')).toContainText(`em ${dia}/${mes}/${ano} `);
    await expect(page.getByTestId('alternar-segregacao')).toHaveText('Ligar');
  });
});

test.describe('segregação do lote — perfil de consulta', () => {
  test.use({ storageState: STORAGE_STATE_CONSULTA });

  test('vê a situação, mas não o botão de alternar', async ({ page }) => {
    await page.goto('/programacao-financeira/lotes');
    await expect(page.getByTestId('segregacao-situacao')).toBeVisible();
    await expect(page.getByTestId('alternar-segregacao')).toHaveCount(0);
  });
});
