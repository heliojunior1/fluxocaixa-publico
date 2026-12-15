"""Data e hora dos TESTES, pelo relógio da aplicação (infraestrutura-banco R16).

Teste que monta "o dado de hoje" com a data da máquina e aplicação que
responde com a data do fuso da aplicação discordam entre a meia-noite de um e a
do outro — em CI, que roda em UTC, isso é das 21h às 0h de Brasília. Os testes
perguntam ao mesmo relógio que a aplicação.

⚠️ Import TARDIO de `fluxocaixa`, dentro das funções: este módulo é importado no
topo dos arquivos de teste, e importar a aplicação ali criaria o engine antes
de a fixture `app` fixar o `DATABASE_URL` (armadilha do CLAUDE.md).
"""


def hoje():
    from fluxocaixa.utils import relogio

    return relogio.hoje()


def agora():
    from fluxocaixa.utils import relogio

    return relogio.agora()
