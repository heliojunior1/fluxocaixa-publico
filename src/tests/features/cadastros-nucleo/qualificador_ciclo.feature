# language: pt
Funcionalidade: A hierarquia de qualificadores não admite ciclo
  Spec `cadastros-nucleo` R16/R18: o pai não muda na edição (como a referência),
  então reapontar — para si, para um descendente ou para outro ramo — é recusado;
  e toda travessia da árvore termina mesmo se a hierarquia já estiver ciclada
  (dado legado, importação, escrita direta).

  ⚠️ A sonda da F6.7 mediu o estado real: `nivel` e `path_completo` davam
  `RecursionError` (500), mas `get_root` e `tipo_fluxo` **TRAVAVAM** — laço
  `while`, sem exceção. Como produção roda `gunicorn --workers 1`, uma
  requisição nesse estado derrubava o app inteiro.

  Ramo "7.3" — fora das raízes 1/2, para um ciclo aqui não entrar nas
  varreduras de relatório de outros testes. Contenção, não higiene.

  # ------------------------------------------------------------ guarda (R18)

  Cenário: Apontar para si mesmo é recusado
    Dado o qualificador "7.3" chamado "Bloco Ciclo"
    Quando reaponto "7.3" para ele próprio
    Então recebo a recusa "O qualificador pai não pode ser alterado."
    E o qualificador "7.3" continua sem pai

  Cenário: Apontar para um descendente é recusado
    Dado a cadeia "7.3" → "7.3.1" → "7.3.1.1"
    Quando reaponto "7.3" para o descendente "7.3.1.1"
    Então recebo a recusa "O qualificador pai não pode ser alterado."
    E o qualificador "7.3" continua sem pai

  Cenário: Reapontamento entre ramos também é recusado
    Dado o qualificador "7.3" chamado "Bloco Ciclo"
    E o qualificador "7.4" chamado "Bloco Destino"
    Quando reaponto "7.3" para o ramo "7.4" com o código "7.3"
    Então recebo a recusa "O qualificador pai não pode ser alterado."
    E o qualificador "7.3" continua sem pai

  Cenário: Renumerar é recusado e a subárvore não muda
    Dado a cadeia "7.3" → "7.3.1"
    Quando renumero "7.3" para "7.5"
    Então recebo a recusa "O código do qualificador não pode ser alterado."
    E o qualificador "7.3.1" ainda existe

  # ------------------------------------------------------------ terminação

  Cenário: Travessia de hierarquia já ciclada não trava
    # Ciclo montado direto no banco — é o caso que a guarda NÃO alcança:
    # dado legado, importação, escrita direta.
    Dado uma hierarquia já ciclada no ramo "7.3"
    Quando consulto o nível do nó ciclado
    Então recebo erro de ciclo sem travar
    Quando consulto o caminho completo do nó ciclado
    Então recebo erro de ciclo sem travar
    Quando consulto a raiz do nó ciclado
    Então recebo erro de ciclo sem travar
    Quando consulto o tipo de fluxo do nó ciclado
    Então recebo erro de ciclo sem travar
    Quando consulto a categoria fiscal do nó ciclado
    Então recebo erro de ciclo sem travar
    Quando consulto os descendentes do nó ciclado
    Então recebo erro de ciclo sem travar
