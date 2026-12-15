import { expect, Page, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, STORAGE_STATE_CONSULTA } from '../consts';

function nomeUnico(prefixo: string): string {
  return `${prefixo} ${Date.now()}`;
}

// Sistema de origem + staging semeados por seed_usuarios_e2e.py (SIS_E2E):
// 2 linhas com natureza começando em 1112, 1 com 2222 — tudo fictício.
const SISTEMA_E2E = 'SIS_E2E';
// rótulo do option: "num — dsc" (ver QUALIF_ROTULO no mapeamento_form.html)
const QUALIF_E2E = '1.9.9 — Receita E2E Mapeável';

const QUALIF_DESPESA_E2E = '2.9.9 — Despesa E2E Mapeável';

// A unicidade do mapeamento é (ano, sistema de origem): cada teste usa o SEU
// ano, senão o segundo a rodar bate em duplicidade. Só o teste de preview
// precisa de 2026 — é o ano das linhas semeadas na staging. Não há mais
// combo de tipo: receita e despesa convivem no mesmo mapeamento.
async function preencherCabecalho(page: Page, descricao: string, ano = '2026') {
  await page.getByTestId('campo-ano').fill(ano);
  await page.getByTestId('campo-origem').selectOption({ label: SISTEMA_E2E });
  await page.getByTestId('campo-descricao').fill(descricao);
}

test.describe('mapeamentos (admin)', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('monta regra no builder, confere no mês e a sobreposição, e salva', async ({ page }) => {
    const descricao = nomeUnico('Mapeamento E2E');
    await page.goto('/mapeamentos');
    await page.getByTestId('novo-mapeamento').click();

    await preencherCabecalho(page, descricao);
    await page.getByTestId('item-qualificador').first()
      .selectOption({ label: QUALIF_E2E });

    // uma condição no builder: Natureza começa com '1112'
    const linha = page.getByTestId('regra-linha').first();
    await linha.getByTestId('regra-termo').selectOption('Natureza');
    await linha.getByTestId('regra-operador').selectOption('COMECA_COM');
    await linha.getByTestId('regra-valor').fill('1112');

    // Validar confere a regra contra a staging do sistema de origem, no mês
    // padrão (o último com dados antes do corrente: julho, onde está a massa)
    await page.getByTestId('validar-regra').first().click();
    await expect(page.getByTestId('regra-resultado').first())
      .toContainText('Regra válida. Julho de 2026: 2 registro(s)');
    await expect(page.getByTestId('regra-amostra').first().locator('tbody tr')).toHaveCount(2);
    await expect(page.getByTestId('regra-ultima-carga').first()).toContainText('Staging carregada em');
    await expect(page.getByTestId('item-mes').first()).toHaveValue('2026-07');

    // segundo item que pega uma das mesmas linhas: sobreposição informada
    await page.getByTestId('add-item').click();
    await page.getByTestId('item-qualificador').nth(1).selectOption({ label: QUALIF_DESPESA_E2E });
    const linha2 = page.getByTestId('item-mapeamento').nth(1).getByTestId('regra-linha').first();
    await linha2.getByTestId('regra-termo').selectOption('Natureza');
    await linha2.getByTestId('regra-operador').selectOption('COMECA_COM');
    await linha2.getByTestId('regra-valor').fill('11120');
    await page.getByTestId('validar-todos').click();
    await expect(page.getByTestId('validacao-geral')).toHaveText('2 regra(s) válida(s), 0 inválida(s).');
    await expect(page.getByTestId('regra-sobreposicao').first()).toContainText('em comum com 2.9.9');
    await page.getByTestId('item-mapeamento').nth(1).getByTestId('remover-item').click();

    await page.getByTestId('salvar-mapeamento').click();
    await expect(page.getByTestId('tabela-mapeamentos')).toContainText(descricao);
  });

  test('Validar todos: apóstrofo invalida só o seu item e 503 interrompe', async ({ page }) => {
    await page.goto('/mapeamentos/form');
    await preencherCabecalho(page, nomeUnico('Mapeamento Todos'), '2026');
    await page.getByTestId('item-qualificador').first().selectOption({ label: QUALIF_E2E });
    const l1 = page.getByTestId('regra-linha').first();
    await l1.getByTestId('regra-termo').selectOption('Natureza');
    await l1.getByTestId('regra-operador').selectOption('COMECA_COM');
    await l1.getByTestId('regra-valor').fill('1112');

    await page.getByTestId('add-item').click();
    const item2 = page.getByTestId('item-mapeamento').nth(1);
    await item2.getByTestId('item-qualificador').selectOption({ label: QUALIF_DESPESA_E2E });
    const l2 = item2.getByTestId('regra-linha').first();
    await l2.getByTestId('regra-termo').selectOption('Natureza');
    await l2.getByTestId('regra-operador').selectOption('IGUAL');
    await l2.getByTestId('regra-valor').fill("d'água");

    // o item com apóstrofo é o único inválido; o primeiro é conferido normalmente
    await page.getByTestId('validar-todos').click();
    await expect(page.getByTestId('validacao-geral')).toHaveText('1 regra(s) válida(s), 1 inválida(s).');
    await expect(page.getByTestId('regra-resultado').first()).toContainText('Regra válida. Julho de 2026');
    await expect(item2.getByTestId('regra-resultado')).toContainText('apóstrofo');

    // falha de consulta no segundo pedido interrompe a validação
    await l2.getByTestId('regra-valor').fill('2222');
    let pedidos = 0;
    await page.route('**/mapeamentos/conferir-regra', async (rota) => {
      pedidos += 1;
      if (pedidos === 2) {
        await rota.fulfill({ status: 503, contentType: 'application/json',
          body: JSON.stringify({ detail: 'Não foi possível conferir a regra agora. Tente de novo.' }) });
      } else {
        await rota.continue();
      }
    });
    await page.getByTestId('validar-todos').click();
    await expect(page.getByTestId('validacao-geral')).toHaveText('Validação interrompida: 1 de 2 itens conferidos.');
    await expect(item2.getByTestId('regra-resultado')).toContainText('Tente de novo');
    await expect(page.getByTestId('validar-todos')).toBeEnabled();
  });

  test('salvar com itens sobrepostos avisa, preserva o formulário e grava ao continuar', async ({ page }) => {
    const descricao = nomeUnico('Mapeamento Sobreposto');
    await page.goto('/mapeamentos/form');
    await preencherCabecalho(page, descricao, '2033');
    await page.getByTestId('item-qualificador').first().selectOption({ label: QUALIF_E2E });
    const l1 = page.getByTestId('regra-linha').first();
    await l1.getByTestId('regra-termo').selectOption('Natureza');
    await l1.getByTestId('regra-operador').selectOption('COMECA_COM');
    await l1.getByTestId('regra-valor').fill('1112');
    await page.getByTestId('add-item').click();
    const item2 = page.getByTestId('item-mapeamento').nth(1);
    await item2.getByTestId('item-qualificador').selectOption({ label: QUALIF_DESPESA_E2E });
    const l2 = item2.getByTestId('regra-linha').first();
    await l2.getByTestId('regra-termo').selectOption('Unidade Gestora');
    await l2.getByTestId('regra-operador').selectOption('IGUAL');
    await l2.getByTestId('regra-valor').fill('999001');

    await page.getByTestId('salvar-mapeamento').click();
    const faixa = page.getByTestId('faixa-sobreposicao');
    await expect(faixa).toContainText('Regras sobrepostas');
    await expect(page.getByTestId('par-sobreposicao')).toHaveCount(1);
    await expect(page.getByTestId('par-sobreposicao')).toContainText('Esta regra pega 1 lançamentos que já estão em');
    // o formulário voltou como estava
    await expect(page.getByTestId('campo-descricao')).toHaveValue(descricao);
    await expect(page.getByTestId('item-mapeamento')).toHaveCount(2);

    await expect(page.getByTestId('par-sobreposicao')).toContainText('(R$ 100,00)');

    // editar depois do aviso o descarta: Enter não "continua" sem o clique
    await page.getByTestId('campo-descricao').fill(descricao + ' X');
    await expect(faixa).toHaveCount(0);
    await page.getByTestId('campo-descricao').press('Enter');
    await expect(faixa).toBeVisible();   // verificou de novo e avisou

    await page.getByTestId('confirmar-sobreposicao').click();
    await expect(page.getByTestId('tabela-mapeamentos')).toContainText(descricao + ' X');
  });

  test('operadores é nulo (negado) e termina com no builder', async ({ page }) => {
    await page.goto('/mapeamentos/form');
    await preencherCabecalho(page, nomeUnico('Mapeamento Operadores'), '2026');
    await page.getByTestId('item-qualificador').first().selectOption({ label: QUALIF_E2E });
    const l1 = page.getByTestId('regra-linha').first();
    await l1.getByTestId('regra-termo').selectOption('Natureza');
    await l1.getByTestId('regra-operador').selectOption('NULO');
    await expect(l1.getByTestId('regra-valor')).toBeDisabled();
    await l1.getByTestId('regra-negar').check();

    // "não Natureza é nulo" = natureza preenchida: as 3 linhas de julho
    await page.getByTestId('validar-regra').first().click();
    await expect(page.getByTestId('regra-resultado').first())
      .toContainText('Regra válida. Julho de 2026: 3 registro(s)');

    await page.getByTestId('add-condicao').first().click();
    const l2 = page.getByTestId('regra-linha').nth(1);
    await l2.getByTestId('regra-termo').selectOption('Natureza');
    await l2.getByTestId('regra-operador').selectOption('TERMINA_COM');
    await l2.getByTestId('regra-valor').fill('01');
    await page.getByTestId('ir-avancado').first().click();
    await expect(page.getByTestId('item-regra').first())
      .toHaveValue("não Natureza é nulo e Natureza termina com '01'");

    // salva e reabre: a linha negada volta marcada e sem valor (o sentido não inverte)
    await page.getByTestId('ir-builder').first().click();
    const descricao = await page.getByTestId('campo-descricao').inputValue();
    await page.getByTestId('campo-ano').fill('2034');
    await page.getByTestId('salvar-mapeamento').click();
    await page.getByTestId('tabela-mapeamentos').getByRole('row', { name: descricao })
      .getByTestId(/^editar-\d+$/).click();
    const r1 = page.getByTestId('regra-linha').first();
    await expect(r1.getByTestId('regra-negar')).toBeChecked();
    await expect(r1.getByTestId('regra-valor')).toBeDisabled();
    await expect(r1.getByTestId('regra-valor')).toHaveValue('');
  });

  test('ciclo de vida: inativar com prévia, reativar sem itens e ativar o item', async ({ page }) => {
    const descricao = nomeUnico('Mapeamento Ciclo');
    await page.goto('/mapeamentos/form');
    await preencherCabecalho(page, descricao, '2035');
    await page.getByTestId('item-qualificador').first().selectOption({ label: QUALIF_E2E });
    const l1 = page.getByTestId('regra-linha').first();
    await l1.getByTestId('regra-termo').selectOption('Natureza');
    await l1.getByTestId('regra-operador').selectOption('COMECA_COM');
    await l1.getByTestId('regra-valor').fill('1112');
    await page.getByTestId('salvar-mapeamento').click();

    const linha = page.getByTestId('tabela-mapeamentos').getByRole('row', { name: descricao });
    await linha.getByTestId(/^inativar-\d+$/).click();
    await expect(page.getByTestId('previa-inativar')).toContainText('Nenhum lançamento automático de 2035 será removido.');
    await page.getByTestId('confirmar-inativacao').check();
    await page.getByTestId('inativar-confirmado').click();
    await expect(page.getByTestId('flash-sucesso')).toContainText('Mapeamento inativado com sucesso.');
    await expect(page.getByTestId('tabela-mapeamentos')).not.toContainText(descricao);

    await page.getByTestId('filtro-situacao').selectOption('inativos');
    const inativa = page.getByTestId('tabela-mapeamentos').getByRole('row', { name: descricao });
    await inativa.getByTestId(/^reativar-\d+$/).click();
    await expect(page.getByTestId('flash-sucesso')).toContainText('Mapeamento reativado com sucesso.');

    // reativado sem itens: o item aparece inativo e é ativado pela edição
    await page.getByTestId('tabela-mapeamentos').getByRole('row', { name: descricao })
      .getByTestId(/^editar-\d+$/).click();
    await expect(page.getByTestId('item-inativo')).toBeVisible();
    await page.getByTestId('item-ativar').click();
    await page.getByTestId('salvar-mapeamento').click();
    // coluna Itens: o item ativado conta de novo
    await expect(page.getByTestId('tabela-mapeamentos').getByRole('row', { name: descricao })
      .locator('td').nth(3)).toHaveText('1');
  });

  test('regra inválida é recusada com mensagem de negócio', async ({ page }) => {
    await page.goto('/mapeamentos/form');
    await preencherCabecalho(page, nomeUnico('Mapeamento Ruim'), '2027');
    await page.getByTestId('item-qualificador').first()
      .selectOption({ label: QUALIF_E2E });

    await page.getByTestId('ir-avancado').first().click();
    await page.getByTestId('item-regra').first().fill("Coisa Inexistente = '1'");

    await page.getByTestId('validar-regra').first().click();
    await expect(page.getByTestId('regra-resultado').first())
      .toContainText('Coisa Inexistente');

    await page.getByTestId('salvar-mapeamento').click();
    await expect(page.getByTestId('flash-erro')).toContainText('Coisa Inexistente');
  });

  test('editar item preserva o mapeamento e reabre a regra no builder', async ({ page }) => {
    const descricao = nomeUnico('Mapeamento Edit');
    await page.goto('/mapeamentos/form');
    await preencherCabecalho(page, descricao, '2028');
    await page.getByTestId('item-qualificador').first()
      .selectOption({ label: QUALIF_E2E });
    const linha = page.getByTestId('regra-linha').first();
    await linha.getByTestId('regra-termo').selectOption('Unidade Gestora');
    await linha.getByTestId('regra-operador').selectOption('IGUAL');
    await linha.getByTestId('regra-valor').fill('999001');
    await page.getByTestId('salvar-mapeamento').click();

    // reabre: a regra é plana, então volta ao builder com a linha preenchida
    await page.getByRole('row', { name: descricao })
      .getByTestId(/^editar-/).click();
    const salva = page.getByTestId('regra-linha').first();
    await expect(salva.getByTestId('regra-termo')).toHaveValue('Unidade Gestora');
    await expect(salva.getByTestId('regra-valor')).toHaveValue('999001');

    await salva.getByTestId('regra-valor').fill('999002');
    await page.getByTestId('salvar-mapeamento').click();
    await expect(page.getByTestId('tabela-mapeamentos')).toContainText(descricao);
  });

  // automacao-lancamentos R22: exercício e sistema de origem são a chave do
  // mapeamento — na edição aparecem sem permitir troca, e a alteração do resto
  // continua gravando (pela rota de alteração, R11).
  test('edição mostra exercício e sistema somente leitura e grava a descrição', async ({ page }) => {
    const descricao = nomeUnico('Mapeamento Fixo');
    await page.goto('/mapeamentos/form');
    await preencherCabecalho(page, descricao, '2032');
    await page.getByTestId('item-qualificador').first()
      .selectOption({ label: QUALIF_E2E });
    const linha = page.getByTestId('regra-linha').first();
    await linha.getByTestId('regra-termo').selectOption('Unidade Gestora');
    await linha.getByTestId('regra-operador').selectOption('IGUAL');
    await linha.getByTestId('regra-valor').fill('999032');
    await page.getByTestId('salvar-mapeamento').click();

    await page.getByRole('row', { name: descricao }).getByTestId(/^editar-/).click();
    await expect(page.getByTestId('campo-ano')).toHaveValue('2032');
    await expect(page.getByTestId('campo-ano')).toHaveAttribute('readonly', '');
    await expect(page.getByTestId('campo-origem')).toBeDisabled();

    const revista = `${descricao} revisto`;
    await page.getByTestId('campo-descricao').fill(revista);
    await page.getByTestId('salvar-mapeamento').click();
    await expect(page.getByTestId('tabela-mapeamentos')).toContainText(revista);
  });
});

test.describe('mapeamento único — receita e despesa juntas (admin)', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  test('salva um mapeamento com item de receita E item de despesa', async ({ page }) => {
    const descricao = nomeUnico('Mapeamento Misto');
    await page.goto('/mapeamentos/form');
    await preencherCabecalho(page, descricao, '2075');

    // item 1: rubrica de RECEITA
    const itemReceita = page.locator('.item-mapeamento').first();
    await itemReceita.getByTestId('item-qualificador')
      .selectOption({ label: QUALIF_E2E });
    const linhaReceita = itemReceita.getByTestId('regra-linha').first();
    await linhaReceita.getByTestId('regra-termo').selectOption('Natureza');
    await linhaReceita.getByTestId('regra-operador').selectOption('COMECA_COM');
    await linhaReceita.getByTestId('regra-valor').fill('1112');

    // item 2: rubrica de DESPESA — o MESMO combo oferece as duas árvores
    await page.getByTestId('add-item').click();
    const itemDespesa = page.locator('.item-mapeamento').nth(1);
    await itemDespesa.getByTestId('item-qualificador')
      .selectOption({ label: QUALIF_DESPESA_E2E });
    const linhaDespesa = itemDespesa.getByTestId('regra-linha').first();
    await linhaDespesa.getByTestId('regra-termo').selectOption('Natureza');
    await linhaDespesa.getByTestId('regra-operador').selectOption('COMECA_COM');
    await linhaDespesa.getByTestId('regra-valor').fill('2222');

    await page.getByTestId('salvar-mapeamento').click();
    await expect(page.getByTestId('tabela-mapeamentos')).toContainText(descricao);
  });

  test('o formulário não tem mais o combo de tipo', async ({ page }) => {
    await page.goto('/mapeamentos/form');
    await expect(page.getByTestId('campo-ano')).toBeVisible();
    await expect(page.getByTestId('campo-tipo')).toHaveCount(0);
  });
});

test.describe('mapeamentos (consulta)', () => {
  test.use({ storageState: STORAGE_STATE_CONSULTA });

  test('não vê as ações de manutenção', async ({ page }) => {
    await page.goto('/mapeamentos');
    await expect(page.getByTestId('tabela-mapeamentos')).toBeVisible();
    await expect(page.getByTestId('novo-mapeamento')).toHaveCount(0);
    await expect(page.getByTestId(/^editar-/)).toHaveCount(0);
    await expect(page.getByTestId(/^inativar-/)).toHaveCount(0);
  });
});
