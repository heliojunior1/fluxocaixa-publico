import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// alertas R16–R19 (change conferir-regras-e-registrar-ocorrencias): executar
// uma regra na hora abre a ocorrência, o detalhe mostra o histórico, o
// reconhecimento registra a providência e o painel filtra por situação.
test.describe('Painel de alertas', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('executar agora, reconhecer e ver no painel', async ({ page }) => {
    const nome = `E2E ocorrência ${Date.now()}`;
    await page.goto('/alertas/novo');
    await page.getByTestId('regra-nome').fill(nome);
    await page.getByTestId('regra-indicador').selectOption({ label: 'Fundos pendentes de aprovação' });
    await page.getByTestId('regra-operador').selectOption('MAIOR_IGUAL');
    await page.getByTestId('regra-valor').fill('0');            // sempre violada: contagem ≥ 0
    await page.getByTestId('regra-severidade').selectOption('3');
    await page.getByTestId('regra-emails').fill('tesouraria@exemplo.test');
    // alertas R24: e-mail de teste num ambiente com o envio desligado (padrão)
    await page.getByTestId('regra-email-teste').click();
    await expect(page.getByTestId('regra-resultado-email-teste')).toHaveText('O envio de e-mail está desligado neste ambiente.');
    await page.getByTestId('regra-salvar').click();
    await expect(page).toHaveURL(/\/alertas$/);

    const linha = page.locator('[data-testid^="regra-"]', { hasText: nome });
    await linha.getByRole('button', { name: 'Executar agora' }).click();
    await expect(page).toHaveURL(/\/alertas\/ocorrencias\/\d+$/);
    await expect(page.getByTestId('ocorrencia-situacao')).toHaveText('Aberta');
    await expect(page.getByTestId('ocorrencia-severidade')).toHaveText('Crítico');
    await expect(page.getByTestId('ocorrencia-mensagem')).toContainText('Fundos pendentes de aprovação: apurado');
    const historico = page.getByTestId('historico-ocorrencia');
    await expect(historico).toContainText('Ocorrência aberta.');
    await expect(historico).toContainText('violada.');
    // alertas R23: a notificação fica registrada, sem envio
    await expect(historico).toContainText('para tesouraria@exemplo.test: não enviada (envio desligado).');

    await page.getByTestId('providencia').fill('Fundos em análise pela equipe.');
    await page.getByTestId('reconhecer').click();
    await expect(page.getByTestId('ocorrencia-situacao')).toHaveText('Reconhecida');
    await expect(historico).toContainText('Fundos em análise pela equipe.');
    await expect(page.getByTestId('form-reconhecer')).toHaveCount(0);

    const id = page.url().split('/').pop();
    await page.goto('/alertas/painel?situacao=RECONHECIDA');
    await expect(page.getByTestId(`situacao-${id}`)).toHaveText('Reconhecida');
    await page.locator('#f-situacao').selectOption('NORMALIZADA');
    await expect(page.getByTestId(`ocorrencia-${id}`)).toHaveCount(0);
    await expect(page.getByTestId('contadores-alertas')).toBeVisible();

    // limpeza: a regra não fica ativa para os outros specs
    await page.goto('/alertas');
    const ativa = page.locator('[data-testid^="regra-"]', { hasText: nome });
    await ativa.locator('input[name="justificativa"]').fill('fim do teste E2E');
    await ativa.getByRole('button', { name: 'Inativar' }).click();
    await expect(page.locator('[data-testid^="regra-"]', { hasText: nome })).toHaveCount(0);
  });
});
