import { expect, test } from '@playwright/test';
import { STORAGE_STATE_ADMIN } from '../consts';

// controle-acesso R11 (change higiene-de-codigo-aberto): os relatórios com
// gráfico abrem sem recurso bloqueado pela CSP, sem requisição a outro host, e
// o gráfico usa a biblioteca servida pela aplicação. Antes, os cinco abaixo
// pediam o Chart.js a um CDN; a CSP bloqueava e o console registrava a
// violação a cada abertura.
// `desenhaAoAbrir`: o backtest só cria o gráfico depois que o usuário executa
// a avaliação; os demais desenham com os dados do carregamento.
const RELATORIOS = [
  { caminho: '/relatorios/backtest', desenhaAoAbrir: false },
  { caminho: '/relatorios/resumo', desenhaAoAbrir: true },
  { caminho: '/relatorios/controle-despesa', desenhaAoAbrir: true },
  { caminho: '/relatorios/ldo-orcamento', desenhaAoAbrir: true },
  { caminho: '/relatorios/previsao-receita', desenhaAoAbrir: true },
];

test.describe('relatórios sem recurso externo', () => {
  test.use({ storageState: STORAGE_STATE_ADMIN });

  for (const { caminho, desenhaAoAbrir } of RELATORIOS) {
    test(`${caminho} abre só com recursos da aplicação`, async ({ page, baseURL }) => {
      const violacoes: string[] = [];
      const hostsExternos: string[] = [];
      const hostDaAplicacao = new URL(baseURL!).host;

      page.on('console', (msg) => {
        const texto = msg.text();
        if (/Content Security Policy|Refused to (load|execute|apply)/i.test(texto)) {
          violacoes.push(texto);
        }
      });
      page.on('pageerror', (err) => violacoes.push(`pageerror: ${err.message}`));
      page.on('request', (req) => {
        const url = new URL(req.url());
        if (url.protocol.startsWith('http') && url.host !== hostDaAplicacao) {
          hostsExternos.push(req.url());
        }
      });

      await page.goto(caminho);
      await page.waitForLoadState('networkidle');

      expect(violacoes, `violações de CSP em ${caminho}`).toEqual([]);
      expect(hostsExternos, `requisições a outro host em ${caminho}`).toEqual([]);
      expect(await page.evaluate(() => typeof (window as any).Chart)).toBe('function');
      if (desenhaAoAbrir) {
        // O <canvas> já vem no HTML estático: o que prova o desenho é haver
        // um gráfico do Chart.js associado a ele.
        await page.waitForFunction(() => {
          const Chart = (window as any).Chart;
          return Array.from(document.querySelectorAll('canvas')).some((c) => Chart.getChart(c));
        });
      }
    });
  }
});
