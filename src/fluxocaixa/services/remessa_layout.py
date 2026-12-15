"""Layout do arquivo de remessa: validação e renderização (desembolso R69; CH-47b).

Módulo PURO (sem banco). O layout é uma lista ordenada de colunas, cada uma
com título, tipo (`T` texto, `N` número), um modelo de texto com campos entre
chaves (`{documento}`) para o modo individual, um modelo opcional para o modo
agrupado e um tamanho máximo opcional; mais o nome da aba, o cabeçalho, o modo
pré-selecionado e o critério de agrupamento.

⚠️ O modelo vem do usuário: NUNCA `str.format` com ele (acesso a atributo e
índice vaza objeto). `string.Formatter().parse` só separa literal e campo; a
substituição é manual e só aceita campo simples do catálogo.
"""
import json
import string

from .validacao import RegraNegocioError

CAMPOS_LOTE = ('lote', 'data_aprovacao', 'exercicio', 'finalidade')
CAMPOS_LINHA = ('orgao', 'nome_orgao', 'documento', 'fonte', 'classe_prioridade', 'natureza', 'natureza_pontos',
                'descricao_item', 'credor', 'nome_credor', 'complemento', 'data_programacao', 'competencia',
                'classe', 'tipo_obrigacao', 'tipo_documento', 'banco', 'agencia', 'conta', 'valor')
CAMPOS_AGRUPADO = ('documentos', 'quantidade')
CATALOGO = CAMPOS_LOTE + CAMPOS_LINHA + CAMPOS_AGRUPADO
NUMERICOS = ('valor', 'quantidade')
CRITERIOS = ('orgao', 'fonte', 'classe_prioridade', 'natureza', 'data_programacao', 'credor', 'competencia', 'classe')
CRITERIO_PADRAO = ('orgao', 'fonte', 'classe_prioridade', 'natureza', 'data_programacao')
# encurtados primeiro quando o texto passa do tamanho (a referência encurta só o descritivo)
DESCRITIVOS = ('descricao_item', 'nome_credor', 'finalidade')
INDIVIDUAL, AGRUPADO = 'I', 'A'
MODOS = {INDIVIDUAL: 'individual', AGRUPADO: 'agrupado'}
MAX_COLUNAS = 50
MAX_TITULO = 60
MAX_TAMANHO = 5000
MAX_MODELO = 2000
MAX_NOME = 100
LIMITE_CELULA = 32767   # a célula do XLSX não guarda mais que isso (o openpyxl corta em silêncio)
_PROIBIDOS_ABA = set('[]:*?/\\')

MSG_SEM_COLUNA = "Informe ao menos uma coluna no layout da remessa."
MSG_MUITAS_COLUNAS = f"O layout aceita no máximo {MAX_COLUNAS} colunas."
MSG_SEM_CRITERIO = "Informe ao menos um campo no critério de agrupamento."
MSG_MODO = "O modo da remessa deve ser I (individual) ou A (agrupado)."
MSG_NOME = f"Informe o nome do layout (até {MAX_NOME} caracteres)."
MSG_ABA = "O nome da aba deve ter de 1 a 31 caracteres, sem [ ] : * ? / \\."
MSG_COLUNAS_JSON = "As colunas do layout devem ser uma lista JSON de objetos."


def msg_campo_desconhecido(campo) -> str:
    return f"Campo desconhecido no layout: {campo}."


def msg_campo_simples(titulo) -> str:
    return f'O conteúdo da coluna "{titulo}" só pode usar campos simples, como {{documento}}.'


def msg_numerica(titulo) -> str:
    return f'A coluna numérica "{titulo}" deve conter só o campo {{valor}} ou {{quantidade}}.'


def msg_fora_do_criterio(titulo, campo) -> str:
    return (f'No modo agrupado, a coluna "{titulo}" usa o campo {campo}, que não faz parte do critério de '
            f'agrupamento.')


def msg_titulo(n) -> str:
    return f"O título da coluna {n} deve ter de 1 a {MAX_TITULO} caracteres."


def msg_tipo(titulo) -> str:
    return f'O tipo da coluna "{titulo}" deve ser T (texto) ou N (número).'


def msg_tamanho(titulo) -> str:
    return f'O tamanho máximo da coluna "{titulo}" deve ser um número inteiro de 1 a {MAX_TAMANHO}.'


def msg_conteudo(titulo) -> str:
    return f'Informe o conteúdo da coluna "{titulo}" (até {MAX_MODELO} caracteres).'


def msg_chave_sem_par(titulo) -> str:
    return f'O conteúdo da coluna "{titulo}" tem chave sem par: use {{{{ e }}}} para chave literal.'


def msg_criterio_desconhecido(campo) -> str:
    return f"Campo de agrupamento desconhecido: {campo}."


# ------------------------------------------------------------------ modelos


def _partes(modelo: str, titulo: str) -> list:
    """[(literal, campo ou None)] do modelo; recusa campo que não é simples."""
    try:
        partes = list(string.Formatter().parse(modelo))
    except ValueError:
        raise RegraNegocioError(msg_chave_sem_par(titulo)) from None
    saida = []
    for literal, campo, formato, conversao in partes:
        if campo is None:
            saida.append((literal, None))
            continue
        if formato or conversao or not campo.isidentifier():
            raise RegraNegocioError(msg_campo_simples(titulo))
        if campo not in CATALOGO:
            raise RegraNegocioError(msg_campo_desconhecido(campo))
        saida.append((literal, campo))
    return saida


def campos(modelo: str, titulo: str = "") -> list:
    """Campos usados no modelo, na ordem."""
    return [c for _l, c in _partes(modelo, titulo) if c is not None]


def renderizar(modelo: str, valores: dict) -> str:
    """Texto do modelo com os valores (campo ausente vira vazio)."""
    pedacos = []
    for literal, campo in _partes(modelo, ""):
        pedacos.append(literal)
        if campo is not None:
            valor = valores.get(campo)
            pedacos.append("" if valor is None else str(valor))
    return "".join(pedacos)


def renderizar_limitado(modelo: str, valores: dict, tamanho: int | None) -> tuple:
    """(texto, truncado): passa do tamanho → encurta os descritivos, depois corta."""
    tamanho = min(tamanho or LIMITE_CELULA, LIMITE_CELULA)
    texto = renderizar(modelo, valores)
    if len(texto) <= tamanho:
        return texto, False
    usados = set(campos(modelo))
    ajustados = dict(valores)
    excesso = len(texto) - tamanho
    for campo in DESCRITIVOS:
        if excesso <= 0:
            break
        if campo not in usados:
            continue
        atual = str(ajustados.get(campo) or "")
        corte = min(excesso, len(atual))
        ajustados[campo] = atual[:len(atual) - corte]
        texto = renderizar(modelo, ajustados)
        excesso = len(texto) - tamanho
    if excesso <= 0:
        return texto, False
    return texto[:tamanho], True


# ------------------------------------------------------------------ validação do layout


def _texto(valor) -> str:
    return valor.strip() if isinstance(valor, str) else ""


def _modelo(valor, titulo: str) -> str:
    if not isinstance(valor, str) or not valor or len(valor) > MAX_MODELO:
        raise RegraNegocioError(msg_conteudo(titulo))
    return valor


def _tamanho(valor, titulo: str) -> int | None:
    if valor in (None, ""):
        return None
    texto = str(valor).strip()
    if isinstance(valor, bool) or not (texto.isascii() and texto.isdigit()) or not 0 < int(texto) <= MAX_TAMANHO:
        raise RegraNegocioError(msg_tamanho(titulo))
    return int(texto)


def ler_colunas(texto) -> list:
    """Colunas do formulário (JSON) → lista de dicionários, sem validar o conteúdo."""
    if isinstance(texto, list):
        colunas = texto
    else:
        try:
            colunas = json.loads(texto) if isinstance(texto, str) and texto.strip() else []
        except ValueError:
            raise RegraNegocioError(MSG_COLUNAS_JSON) from None
    if not isinstance(colunas, list) or not all(isinstance(c, dict) for c in colunas):
        raise RegraNegocioError(MSG_COLUNAS_JSON)
    return colunas


def ler_criterio(valor) -> list:
    itens = valor if isinstance(valor, list) else (valor or "").split(",") if isinstance(valor, str) else []
    criterio = []
    for item in itens:
        campo = _texto(item) if isinstance(item, str) else ""
        if not campo:
            continue
        if campo not in CRITERIOS:
            raise RegraNegocioError(msg_criterio_desconhecido(campo[:40]))
        if campo not in criterio:
            criterio.append(campo)
    if not criterio:
        raise RegraNegocioError(MSG_SEM_CRITERIO)
    return criterio


def validar(dados: dict) -> dict:
    """Layout normalizado (R69) ou RegraNegocioError com a primeira recusa."""
    nome = _texto(dados.get('nom_layout'))
    if not nome or len(nome) > MAX_NOME:
        raise RegraNegocioError(MSG_NOME)
    aba = _texto(dados.get('nom_aba')) or "Remessa"
    if len(aba) > 31 or _PROIBIDOS_ABA & set(aba) or aba.startswith("'") or aba.endswith("'"):
        raise RegraNegocioError(MSG_ABA)
    modo = _texto(dados.get('cod_modo_padrao')) or INDIVIDUAL
    if modo not in MODOS:
        raise RegraNegocioError(MSG_MODO)
    criterio = ler_criterio(dados.get('agrupamento'))
    colunas = ler_colunas(dados.get('colunas'))
    if not colunas:
        raise RegraNegocioError(MSG_SEM_COLUNA)
    if len(colunas) > MAX_COLUNAS:
        raise RegraNegocioError(MSG_MUITAS_COLUNAS)
    permitidos_agrupado = set(CAMPOS_LOTE) | set(criterio) | {'valor', 'documentos', 'quantidade'}
    saida = []
    for n, coluna in enumerate(colunas, 1):
        titulo = _texto(coluna.get('titulo'))
        if not titulo or len(titulo) > MAX_TITULO:
            raise RegraNegocioError(msg_titulo(n))
        tipo = _texto(coluna.get('tipo')) or 'T'
        if tipo not in ('T', 'N'):
            raise RegraNegocioError(msg_tipo(titulo))
        conteudo = _modelo(coluna.get('conteudo'), titulo)
        agrupado_bruto = coluna.get('conteudo_agrupado')
        agrupado = None if agrupado_bruto in (None, "") else _modelo(agrupado_bruto, titulo)
        usados = campos(conteudo, titulo)
        usados_agrupado = campos(agrupado, titulo) if agrupado is not None else usados
        if tipo == 'N':
            for modelo, usados_modelo in ((conteudo, usados), (agrupado, usados_agrupado)):
                if modelo is not None and (len(usados_modelo) != 1 or modelo != "{" + usados_modelo[0] + "}"
                                           or usados_modelo[0] not in NUMERICOS):
                    raise RegraNegocioError(msg_numerica(titulo))
        fora = next((c for c in usados_agrupado if c not in permitidos_agrupado), None)
        if fora is not None:
            raise RegraNegocioError(msg_fora_do_criterio(titulo, fora))
        saida.append({'titulo': titulo, 'tipo': tipo, 'conteudo': conteudo, 'conteudo_agrupado': agrupado,
                      'tamanho': _tamanho(coluna.get('tamanho'), titulo)})
    return {'nom_layout': nome, 'nom_aba': aba, 'ind_cabecalho': 'N' if dados.get('ind_cabecalho') in ('N', False)
            else 'S', 'cod_modo_padrao': modo, 'colunas': saida, 'agrupamento': criterio}
