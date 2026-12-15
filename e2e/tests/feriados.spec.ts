import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, hojeNoFusoDaAplicacao } from '../consts';

// cadastros-nucleo R33 (change criar-calendario-bancario): tela do calendário
// bancário. Os nacionais vêm da carga do boot; o ente inclui o feriado local
// bancário e pode inativá-lo (nunca apagar).
test.describe('feriados (admin)', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('lista os nacionais do ano, inclui um municipal bancário e inativa', async ({ page }) => {
    const { ano } = hojeNoFusoDaAplicacao();
    await page.goto('/');
    await page.getByTestId('menu-feriados').click();
    await expect(page).toHaveURL(/\/feriados/);

    const tabela = page.getByTestId('tabela-feriados');
    await expect(tabela).toContainText(`25/12/${ano}`);
    await expect(tabela).toContainText('Natal');
    await expect(tabela).toContainText('Corpus Christi');

    await page.getByTestId('feriado-data').fill(`${ano}-08-14`);
    await page.getByTestId('feriado-descricao').fill('Aniversário do município E2E');
    await page.getByTestId('feriado-abrangencia').selectOption('M');
    await page.getByTestId('salvar-feriado').click();
    await expect(page.getByTestId('flash-erro')).toContainText(`14/08/${ano}`);

    const linha = tabela.getByRole('row').filter({ hasText: 'Aniversário do município E2E' });
    await expect(linha).toContainText('Municipal');
    await expect(linha).toContainText('Sim');

    page.once('dialog', (d) => d.accept());
    await linha.getByTestId(/^inativar-feriado-/).click();
    await expect(tabela).not.toContainText('Aniversário do município E2E');

    await page.getByTestId('filtro-status').selectOption('inativo');
    await page.getByTestId('filtrar-feriados').click();
    const inativa = tabela.getByRole('row').filter({ hasText: 'Aniversário do município E2E' });
    await expect(inativa).toContainText('Inativo');

    // reativar volta o feriado à lista de ativos
    await inativa.getByTestId(/^reativar-feriado-/).click();
    await expect(page.getByTestId('filtro-status')).toHaveValue('ativo');
    await expect(tabela.getByRole('row').filter({ hasText: 'Aniversário do município E2E' }))
      .toContainText('Ativo');
  });
});
