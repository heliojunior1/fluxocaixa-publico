import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN, hojeNoFusoDaAplicacao } from '../consts';

// infraestrutura-banco R16 (change centralizar-relogio-e-fuso): a data do
// painel é a do FUSO DA APLICAÇÃO, não a da máquina que hospeda o servidor.
// A esperada é calculada no mesmo fuso que o start-server.sh declara.
test.describe('relógio da aplicação', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  // O servidor de teste roda com o sistema operacional em UTC+14
  // (start-server.sh): se a página usasse o relógio da máquina, mostraria o
  // dia seguinte na maior parte do tempo.
  test('painel inicial mostra a data corrente no fuso da aplicação', async ({ page }) => {
    const formatar = ({ dia, mes, ano }: { dia: string; mes: string; ano: string }) =>
      `${dia}/${mes}/${ano}`;
    // Antes e depois da navegação: tolera a página renderizada exatamente na
    // virada da meia-noite, sem aceitar nenhuma outra data.
    const antes = formatar(hojeNoFusoDaAplicacao());
    await page.goto('/');
    const depois = formatar(hojeNoFusoDaAplicacao());
    const exibida = (await page.getByTestId('data-corrente').innerText()).trim();
    expect([antes, depois]).toContain(exibida);
  });
});
