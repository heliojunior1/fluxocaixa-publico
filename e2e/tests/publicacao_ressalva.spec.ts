import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Publicar versão com ressalva (previsao R38). Massa do seed_usuarios_e2e.py:
//   "Cenário E2E Ressalva" com o rascunho "Rascunho E2E com lacuna"
//   (1 lacuna e 1 distribuição pendente), refeito a cada subida do servidor.

test.describe('Previsão — publicação com ressalva', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('lacuna exige justificativa; a publicada mostra "Com ressalva"', async ({ page }) => {
    await page.goto('/simulador');
    await page.locator('tr', { hasText: 'Cenário E2E Ressalva' }).getByRole('link').first().click();
    await page.waitForLoadState('networkidle');
    await page.goto(page.url().replace(/\/?$/, '') + '/historico');

    const linha = page.locator('tr', { hasText: 'Rascunho E2E com lacuna' });
    await expect(linha.getByTestId('lacunas-versao')).toHaveText('1 sem projeção');
    await expect(linha.getByTestId('pendentes-versao')).toHaveText('1 com distribuição pendente');

    const justificativa = linha.getByRole('textbox', { name: 'Justificativa da publicação com lacunas' });
    await expect(justificativa).toHaveAttribute('required', '');
    await expect(justificativa).toHaveAttribute('minlength', '20');

    page.on('dialog', (d) => d.accept());
    // curta: o navegador não deixa enviar (minlength)
    await justificativa.fill('curta demais');
    await linha.getByTitle('Publicar').click();
    await expect(linha.getByText('Rascunho', { exact: true })).toBeVisible();
    expect(await justificativa.evaluate((el: HTMLTextAreaElement) => el.validity.valid)).toBe(false);

    const texto = 'Rubrica 1.8.3 sem base histórica; aceita no E2E.';
    await justificativa.fill(texto);
    await Promise.all([page.waitForURL(/\/historico/), linha.getByTitle('Publicar').click()]);
    await page.waitForLoadState('networkidle');

    const publicada = page.locator('tr', { hasText: 'Rascunho E2E com lacuna' });
    await expect(publicada.getByText('Publicada', { exact: true })).toBeVisible();
    const selo = publicada.locator('[data-testid^="ressalva-versao-"]');
    await expect(selo).toHaveText('Com ressalva');
    await expect(selo).toHaveAttribute('title', texto);
    await expect(publicada.getByRole('textbox')).toHaveCount(0);
  });
});
