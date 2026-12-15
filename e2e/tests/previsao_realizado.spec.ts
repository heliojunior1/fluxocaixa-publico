import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// Previsão × Realizado (relatorios R32). Massa do seed_usuarios_e2e.py:
// "Cenário E2E PxR" projeta o ano ANTERIOR ao corrente com a "Versão E2E PxR"
// publicada com ressalva (1.8.7: 100,00 em janeiro); realizado de 80,00 em
// janeiro → desvio +25,0%, desfavorável ao caixa.

const ANO = new Date().getFullYear() - 1;

test.describe('Relatório Previsão × Realizado', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  async function consultar(page) {
    await page.goto('/relatorios/previsao-realizado');
    await page.getByTestId('realizado-ano').selectOption(String(ANO));
    await page.getByTestId(`realizado-cenario-${ANO}`).selectOption({ label: 'Cenário E2E PxR' });
    const resposta = page.waitForResponse(r => r.url().includes('/relatorios/previsao-realizado/data') && r.url().includes('cenarios='));
    await page.getByTestId('realizado-btn-consultar').click();
    await resposta;
  }

  test('mostra a versão usada, a ressalva e o desvio colorido', async ({ page }) => {
    await consultar(page);
    await expect(page.getByTestId('realizado-ano')).toBeVisible();
    await expect(page.locator('#realizado-ano-dica')).toHaveText(`mostra ${ANO - 2}, ${ANO - 1} e ${ANO}`);

    const versoes = page.getByTestId('realizado-versoes-usadas');
    await expect(versoes.locator(`tr[data-ano="${ANO}"]`)).toContainText('Cenário E2E PxR');
    await expect(versoes.locator(`tr[data-ano="${ANO}"]`)).toContainText('Versão E2E PxR · publicada 05/01/');
    await expect(versoes.locator(`tr[data-ano="${ANO}"]`)).toContainText('(só uma versão)');
    await expect(versoes.getByTestId('realizado-ressalva').first()).toContainText('Com ressalva');
    await expect(page.getByTestId('realizado-avisos')).toContainText('Versão "Versão E2E PxR" publicada com ressalva');

    const grupo = page.getByTestId('realizado-rubrica').filter({ hasText: 'Rubrica E2E PxR 1.8.7' });
    await expect(grupo).toBeVisible();
    const chave = await grupo.getAttribute('data-chave');
    const linha = page.locator(`tr[data-chave="${chave}-${ANO}"]`);
    await expect(linha.getByTestId('realizado-valor')).toHaveText('80,00');
    await expect(linha.getByTestId('realizado-desvio-final')).toHaveText('+25,0%');
    await expect(linha.getByTestId('realizado-desvio-final')).toHaveClass(/desvio-desfavoravel/);

    await linha.getByTestId('realizado-btn-meses').click();
    const meses = page.getByTestId('realizado-meses');
    await expect(meses).toBeVisible();
    await expect(meses).toContainText('100,00');
    await expect(page.getByTestId('realizado-legenda-desvio')).toContainText('Desvio = (previsão − realizado) ÷ |realizado|');
  });

  test('filtro de texto e período mensal na tela', async ({ page }) => {
    await consultar(page);
    await page.getByTestId('realizado-texto').fill('1.8.7');
    await expect(page.getByTestId('realizado-rubrica')).toHaveCount(1);
    await page.getByTestId('realizado-periodo').selectOption('MENSAL');
    await expect(page.getByTestId('realizado-meses').first()).toBeVisible();
    await page.getByTestId('realizado-texto').fill('nenhuma rubrica assim');
    await expect(page.getByTestId('realizado-tabela')).toContainText('Nenhuma rubrica para os filtros.');
  });

  test('sem cenário escolhido mostra só o realizado', async ({ page }) => {
    await page.goto('/relatorios/previsao-realizado');
    await page.getByTestId('realizado-ano').selectOption(String(ANO));
    await page.getByTestId(`realizado-cenario-${ANO}`).selectOption('');
    const resposta = page.waitForResponse(r => r.url().includes('/relatorios/previsao-realizado/data')
      && r.url().includes(`ano=${ANO}`) && !r.url().includes('cenarios='));
    await page.getByTestId('realizado-btn-consultar').click();
    await resposta;
    const versoes = page.getByTestId('realizado-versoes-usadas');
    await expect(versoes.locator(`tr[data-ano="${ANO}"]`)).toContainText('sem cenário escolhido — só o realizado');
    const grupo = page.getByTestId('realizado-rubrica').filter({ hasText: 'Rubrica E2E PxR 1.8.7' });
    const chave = await grupo.getAttribute('data-chave');
    await expect(page.locator(`tr[data-chave="${chave}-${ANO}"]`)).toContainText('sem cenário escolhido');
  });
});

test.describe('Previsão × Realizado — gráfico de desvio (relatorios R33)', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('barra de janeiro desfavorável, some com o filtro e soma em centavos', async ({ page }) => {
    await page.goto('/relatorios/previsao-realizado');
    await page.getByTestId('realizado-ano').selectOption(String(ANO));
    await page.getByTestId(`realizado-cenario-${ANO}`).selectOption({ label: 'Cenário E2E PxR' });
    const resposta = page.waitForResponse(r => r.url().includes('/relatorios/previsao-realizado/data') && r.url().includes('cenarios='));
    await page.getByTestId('realizado-btn-consultar').click();
    await resposta;

    // aparece já na consulta, antes de qualquer filtro
    await expect(page.getByTestId('realizado-desvio')).toBeVisible();
    await expect(page.getByTestId('realizado-desvio-titulo')).toHaveText(`Desvio mensal de ${ANO} — realizado menos previsão final`);
    await page.getByTestId('realizado-texto').fill('Rubrica E2E PxR 1.8.7');
    await expect(page.getByTestId('realizado-desvio')).toBeVisible();
    const grafico = await page.evaluate(() => {
      const c = document.querySelector('[data-testid="realizado-grafico-desvio"]') as HTMLCanvasElement;
      // @ts-ignore Chart é global (vendorizado)
      const g = Chart.getChart(c);
      const i = g.data.labels.indexOf('Jan');
      return { valor: g.data.datasets[0].data[i], cor: g.data.datasets[0].backgroundColor[i],
               desvio: g.data.datasets[0].desvios[i],
               dica: g.options.plugins.tooltip.callbacks.label({ dataset: g.data.datasets[0], dataIndex: i }) };
    });
    // realizado 80,00 − previsão final 100,00 = −20,00 (receita abaixo: desfavorável)
    expect(grafico).toEqual({ valor: 20, cor: '#D92D20', desvio: -20, dica: '-R$\u00a020,00 (desfavorável)' });

    // a barra nos três sentidos (receita acima, despesa −120 × −100, exato)
    const barras = await page.evaluate(() => [20, -20, 0].map(d => (window as any).__barraDesvio(d)));
    expect(barras).toEqual([
      { valor: 20, cor: '#12B76A', dica: '+R$\u00a020,00 (favorável)' },
      { valor: 20, cor: '#D92D20', dica: '-R$\u00a020,00 (desfavorável)' },
      { valor: 0, cor: '#12B76A', dica: 'R$\u00a00,00 (sem desvio)' },
    ]);

    await page.getByTestId('realizado-texto').fill('nenhuma rubrica com este texto');
    await expect(page.getByTestId('realizado-desvio')).toBeHidden();

    // a soma é em centavos, pula a linha não detalhada e o mês aberto
    const soma = await page.evaluate(() => (window as any).__desvioPorMes([
      { anos: [{ ano: 2030, periodos: [{ mes: 1, final: '0', realizado: '0.29' }, { mes: 2, final: '5', realizado: null }] }] },
      { anos: [{ ano: 2030, periodos: [{ mes: 1, final: '0', realizado: '0.57' }] }] },
      { nao_detalhado: true, anos: [{ ano: 2030, periodos: [{ mes: 1, final: '0', realizado: '999' }] }] },
      { anos: [{ ano: 2029, periodos: [{ mes: 1, final: '0', realizado: '999' }] }] },
    ], 2030));
    // 0,29 + 0,57 em ponto flutuante dá 0,8599999…; em centavos, 0,86
    expect(soma).toEqual([{ mes: 1, rotulo: 'Jan', desvio: 0.86 }]);
  });
});
