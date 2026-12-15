import { expect, Page, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, STORAGE_STATE_CONSULTA } from '../consts';

// Semeado por seed_usuarios_e2e.py: sistema SIS_E2E, 3 linhas de staging
// (2 com natureza 1112xxxx, 1 com 2222xxxx — tudo fictício) e o mapeamento
// "Mapeamento E2E Receita" com a regra "Natureza começa com '1112'".
const MAPEAMENTO_E2E = 'Mapeamento E2E Receita';

async function processarAgora(page: Page) {
  await page.goto('/mapeamentos/execucoes');
  await page.getByTestId('mapeamento-alvo').selectOption({ label: MAPEAMENTO_E2E });
  await page.getByTestId('processar-mapeamento').click();
}

test.describe('processamento de mapeamentos (admin)', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('processa a staging e registra a execução com os contadores', async ({ page }) => {
    await processarAgora(page);

    const tabela = page.getByTestId('tabela-execucoes-mapeamento');
    await expect(tabela).toContainText(MAPEAMENTO_E2E);
    await expect(tabela).toContainText('MANUAL');
    // 2 das 3 linhas casam com "Natureza começa com '1112'"
    await expect(tabela.locator('tr').nth(1)).toContainText('2');
  });

  test('reprocessar não duplica: a segunda execução não gera nada', async ({ page }) => {
    await processarAgora(page);   // 1ª: gera
    await processarAgora(page);   // 2ª: as linhas já não estão pendentes

    // a execução mais recente (1ª linha da tabela) fica sem dados a processar
    const primeira = page.getByTestId('tabela-execucoes-mapeamento').locator('tr').nth(1);
    await expect(primeira).toContainText('SEM_DADOS');
  });
});

test.describe('filtros das execuções (admin)', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('filtra pelo tipo e mostra o exercício da execução', async ({ page }) => {
    await processarAgora(page);
    await page.getByTestId('filtro-execucao-tipo').selectOption('INCREMENTAL');
    await page.getByTestId('filtrar-execucoes').click();
    await expect(page).toHaveURL(/tipo=INCREMENTAL/);
    const tabela = page.getByTestId('tabela-execucoes-mapeamento');
    await expect(tabela).toContainText(MAPEAMENTO_E2E);
    await expect(tabela.getByTestId('execucao-exercicio').first()).toHaveText(/^\d{4}$/);

    await page.getByTestId('filtro-execucao-tipo').selectOption('CONFERENCIA');
    await page.getByTestId('filtrar-execucoes').click();
    await expect(tabela).not.toContainText(MAPEAMENTO_E2E);
  });
});

test.describe('reconstrução do exercício (admin)', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('prévia do impacto e reconstrução confirmada', async ({ page }) => {
    // exercício sem dados na massa E2E: a reconstrução não mexe no que as outras specs usam
    await page.goto('/mapeamentos/execucoes');
    await page.getByTestId('reconstruir-ano').fill('2099');
    await page.getByTestId('previa-reconstrucao').click();
    await expect(page.getByTestId('previa-reconstrucao-texto'))
      .toContainText('0 lançamento(s) automático(s) serão apagados');
    await page.getByTestId('confirmar-reconstrucao').check();
    await page.getByTestId('reconstruir-confirmado').click();
    await expect(page.getByTestId('flash-sucesso')).toContainText('Reconstrução de 2099 concluída');
    // automacao R55: concluída, nenhuma tela avisa "em reconstrução" (o aviso
    // durante a execução é coberto no BDD — semear uma em andamento poria o
    // aviso em todas as telas da suíte)
    await expect(page.getByTestId('aviso-reconstrucao')).toHaveCount(0);
  });
});

test.describe('processamento de mapeamentos (consulta)', () => {
  test.use({ storageState: STORAGE_STATE_CONSULTA });

  test('não vê a ação de processar', async ({ page }) => {
    await page.goto('/mapeamentos/execucoes');
    await expect(page.getByTestId('tabela-execucoes-mapeamento')).toBeVisible();
    await expect(page.getByTestId('processar-mapeamento')).toHaveCount(0);
  });
});
