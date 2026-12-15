import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, hojeNoFusoDaAplicacao } from '../consts';

// Grade do DFC (CH-34b): seletor de mês com setas, dia em duas linhas,
// destaque de hoje e de fim de semana, partes fixas e TOTAIS no realizado.

test.describe('DFC — grade', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('setas trocam o mês no campo sem consultar e cruzam o ano', async ({ page }) => {
    await page.goto('/relatorios/dfc');
    const campo = page.locator('#dfc-form input[name="mes_ano"]');
    await campo.fill('2031-12');
    await campo.dispatchEvent('input');
    await expect(page.getByTestId('dfc-mes-rotulo')).toHaveText('dezembro de 2031');
    let consultas = 0;
    page.on('request', r => { if (r.url().includes('/relatorios/dfc') && r.resourceType() === 'document') consultas++; });
    await page.getByTestId('dfc-mes-proximo').click();
    await expect(campo).toHaveValue('2032-01');
    await expect(page.getByTestId('dfc-mes-rotulo')).toHaveText('janeiro de 2032');
    await page.getByTestId('dfc-mes-anterior').click();
    await page.getByTestId('dfc-mes-anterior').click();
    await expect(campo).toHaveValue('2031-11');
    expect(consultas).toBe(0);
  });

  test('cabeçalho em duas linhas, fim de semana, hoje, TOTAIS e partes fixas', async ({ page }) => {
    await page.goto('/relatorios/dfc');  // abre o mês corrente (relógio da aplicação)
    const { dia } = hojeNoFusoDaAplicacao();
    const primeiro = page.getByTestId('dfc-cab-1');
    await expect(primeiro.locator('span').first()).toHaveText('01');
    await expect(primeiro.locator('span').nth(1)).toHaveText(/^(dom|seg|ter|qua|qui|sex|sáb)$/);
    // fim de semana: a coluna do primeiro sábado do mês
    const nomes = await page.locator('#dfc-table-head th span:nth-child(2)').allInnerTexts();
    const sabado = nomes.indexOf('sáb') + 1;
    expect(sabado).toBeGreaterThan(0);
    await expect(page.getByTestId(`dfc-cab-${sabado}`)).toHaveClass(/dfc-fds/);
    // um dia útil não é fim de semana
    const util = nomes.indexOf('qua') + 1;
    await expect(page.getByTestId(`dfc-cab-${util}`)).not.toHaveClass(/dfc-fds/);
    // hoje
    const hoje = page.getByTestId(`dfc-cab-${Number(dia)}`);
    await expect(hoje).toHaveClass(/dfc-hoje/);
    await expect(hoje).toHaveAttribute('title', 'Hoje');
    expect(await page.locator('#dfc-table-head th.dfc-hoje').count()).toBe(1);
    // TOTAIS também no realizado, fixo à direita; cabeçalho e 1ª coluna fixos
    const ultimo = page.locator('#dfc-table-head th').last();
    await expect(ultimo).toHaveText('TOTAIS');
    await expect(ultimo).toHaveClass(/dfc-totais/);
    expect(await ultimo.evaluate(e => getComputedStyle(e).position)).toBe('sticky');
    expect(await page.locator('#dfc-table-head th').first().evaluate(e => getComputedStyle(e).position)).toBe('sticky');
    expect(await page.locator('#dfc-table-body td').first().evaluate(e => getComputedStyle(e).position)).toBe('sticky');
    // TOTAIS não abre lançamentos também no realizado
    await expect(page.locator('#dfc-table-body td.dfc-totais.clickable-value')).toHaveCount(0);
  });

  test('em outro mês não há coluna de hoje', async ({ page }) => {
    await page.goto('/relatorios/dfc');
    await page.locator('#dfc-form input[name="mes_ano"]').fill('1995-06');
    await page.locator('#dfc-form button[type="submit"]').click();
    await expect(page.getByTestId('dfc-cab-1')).toBeVisible();
    await expect(page.locator('#dfc-table-head th.dfc-hoje')).toHaveCount(0);
  });

  test('mesmo mês de outro ano não tem coluna de hoje; TOTAIS do saldo em branco', async ({ page }) => {
    const { mes, ano } = hojeNoFusoDaAplicacao();
    await page.goto('/relatorios/dfc');
    await page.locator('#dfc-form input[name="mes_ano"]').fill(`${Number(ano) - 1}-${mes}`);
    await page.getByTestId('filtro-grupo-saldo').selectOption('todas-as-contas');
    await page.locator('#dfc-form button[type="submit"]').click();
    await expect(page.getByTestId('dfc-cab-1')).toBeVisible();
    await expect(page.locator('#dfc-table-head th.dfc-hoje')).toHaveCount(0);
    // realizado: o TOTAIS dos saldos (estoque) fica vazio, não "—"
    const ultimo = (await page.locator('#dfc-table-head th').count()) - 2;
    await expect(page.getByTestId(`saldo-inicial-${ultimo}`)).toHaveText('');
    await expect(page.getByTestId(`saldo-final-${ultimo}`)).toHaveText('');
  });

  test('escolher o cenário atualiza o rótulo do mês; na anual não há setas', async ({ page }) => {
    await page.goto('/relatorios/dfc');
    await page.locator('#dfc-form input[name="mes_ano"]').fill('2031-05');
    await page.locator('#dfc-form input[name="mes_ano"]').dispatchEvent('input');
    await page.locator('#estrategia').selectOption('projetado');
    await page.locator('#cenario_id').selectOption({ label: 'Cenário E2E DFC (2034)' });
    await expect(page.getByTestId('dfc-mes-rotulo')).toHaveText('maio de 2034');
    await expect(page.getByTestId('dfc-mes-anterior')).toHaveAttribute('aria-label', 'Mês anterior');
    await expect(page.getByTestId('dfc-mes-proximo')).toHaveAttribute('aria-label', 'Próximo mês');
    await page.locator('#dfc-periodo-filter').selectOption('ano');
    await expect(page.getByTestId('dfc-mes-anterior')).toHaveCount(0);
    await expect(page.getByTestId('dfc-mes-rotulo')).toHaveCount(0);
  });

  test('cabeçalho, primeira coluna e TOTAIS ficam no lugar ao rolar', async ({ page }) => {
    await page.setViewportSize({ width: 1400, height: 800 });
    await page.goto('/relatorios/dfc');
    const rolagem = page.getByTestId('dfc-rolagem');
    const cab = page.locator('#dfc-table-head th').nth(3);
    const nome = page.locator('#dfc-table-body td').first();
    const totais = page.locator('#dfc-table-head th').last();
    const cabX = await cab.boundingBox();
    const antes = { cab: await cab.boundingBox(), nome: await nome.boundingBox(), totais: await totais.boundingBox() };
    await rolagem.evaluate(e => { e.scrollLeft = 400; e.scrollTop = 200; });
    const depois = { cab: await cab.boundingBox(), nome: await nome.boundingBox(), totais: await totais.boundingBox() };
    expect(Math.abs(depois.cab!.y - antes.cab!.y)).toBeLessThanOrEqual(3);        // cabeçalho fixo no topo
    expect(Math.abs(depois.nome!.x - antes.nome!.x)).toBeLessThanOrEqual(3);      // 1ª coluna fixa à esquerda
    expect(Math.abs(depois.totais!.x - antes.totais!.x)).toBeLessThanOrEqual(3);  // TOTAIS fixa à direita
    expect(antes.nome!.width).toBeLessThanOrEqual(301);                     // 1ª coluna limitada
    // e a rolagem andou de fato: a coluna do meio saiu do lugar
    expect(Math.abs(depois.cab!.x - cabX!.x)).toBeGreaterThan(100);
  });
});
