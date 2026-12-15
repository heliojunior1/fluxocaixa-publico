"""Guarda estrutural: nada da organização de origem em arquivo versionado.

Spec infraestrutura-banco R19 (change higiene-de-codigo-aberto). Este
repositório é público e porta regras de uma implementação de referência; a
regra do `CLAUDE.md` ("não citar a organização de origem nem siglas de
sistemas internos") não tinha quem a vigiasse.

⚠️ Os termos estão guardados como HASH (16 primeiros dígitos do SHA-256 da
palavra normalizada): escrevê-los aqui faria da guarda a própria citação que
ela proíbe. A lista por extenso fica com o mantenedor, fora do repositório.
Para incluir um termo: `hashlib.sha256(termo_normalizado.encode()).hexdigest()[:16]`,
com o termo em minúsculas e sem acento.

Comparação por PALAVRA, sem maiúsculas nem acento; sublinhado, dígito,
pontuação e a fronteira do CamelCase separam palavras. Palavra maior que
contém o termo colado (`termoxyz`) não é apontada — falso positivo seria pior;
a revisão de cada change confere o diff por extenso. O NOME do arquivo também
é varrido.
"""
import ast
import hashlib
import re
import shutil
import subprocess
import sys
import tokenize
import unicodedata
from functools import lru_cache
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
ESTE_ARQUIVO = Path(__file__).resolve()

TERMOS_PROIBIDOS = frozenset({
    "11878191a91d5470",
    "8a10c2548a6ebbd5",
    "e84742c3495370a0",
    "fa822a2a83e4843a",
    "fb21dc2732004a1c",
    "3baa2bee63c33fee",
    "289daa5e2ddde93f",
})

# Bibliotecas de terceiros servidas pela aplicação: não são texto nosso.
FORA_DA_VARREDURA = ("src/fluxocaixa/static/vendor/",)

# Palavra = trecho só de LETRAS: sublinhado, dígito e qualquer pontuação
# separam (`TERMO_URL`, `termo2`, `termo-api`), e a fronteira minúscula →
# maiúscula também (`importarTermo`). Variável de ambiente e nome de função são
# exatamente onde uma portagem deixa rastro.
_LETRAS = re.compile(r"[^\W\d_]+", re.UNICODE)
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")


def _palavras(texto: str) -> list[str]:
    return [parte for trecho in _LETRAS.findall(texto) for parte in _CAMEL.split(trecho)]


def _normalizar(palavra: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", palavra)
    return "".join(c for c in sem_acento if not unicodedata.combining(c)).lower()


def _hash(palavra: str) -> str:
    return hashlib.sha256(_normalizar(palavra).encode("utf-8")).hexdigest()[:16]


def termos_da_origem(arquivo: Path) -> list[str]:
    """Ocorrências em `arquivo`, como `caminho:linha` (sem repetir o termo)."""
    bruto = arquivo.read_bytes()
    if b"\0" in bruto[:8192]:  # binário
        return []
    texto = bruto.decode("utf-8", errors="replace")
    return [
        f"{arquivo}:{numero}"
        for numero, linha in enumerate(texto.splitlines(), 1)
        if any(_hash(p) in TERMOS_PROIBIDOS for p in _palavras(linha))
    ]


def caminho_com_termo(caminho_relativo: str) -> bool:
    return any(_hash(p) in TERMOS_PROIBIDOS for p in _palavras(caminho_relativo))


# Análise por PARÁGRAFO (linhas não vazias contíguas), não por linha: comentário
# e docstring quebram a frase em várias linhas, e "porte de" numa linha com o
# nome na seguinte escaparia. O achado aponta a primeira linha do parágrafo.
_FIM_DE_FRASE = re.compile(r"[.;!?](?:\s|$)")


def _paragrafos(texto: str):
    bloco, inicio = [], 0
    for numero, linha in enumerate(texto.splitlines(), 1):
        if linha.strip():
            if not bloco:
                inicio = numero
            bloco.append(linha.strip())
        elif bloco:
            yield inicio, " ".join(bloco)
            bloco = []
    if bloco:
        yield inicio, " ".join(bloco)


def _prosa_do_python(texto: str) -> str:
    """Só comentários e docstrings, cada um na sua linha. Em código,
    "referência" é nome de variável e de coluna; e string comum (SQL, mensagem)
    colada ao comentário vizinho inventaria frases."""
    linhas = [""] * (texto.count("\n") + 2)
    try:
        tokens = list(tokenize.generate_tokens(iter(texto.splitlines(keepends=True)).__next__))
        arvore = ast.parse(texto)
    except (tokenize.TokenError, SyntaxError, IndentationError, ValueError):
        return texto
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            linhas[tok.start[0] - 1] = tok.string.lstrip("#").strip()
    for no in ast.walk(arvore):
        if not isinstance(no, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        corpo = no.body[0] if no.body else None
        if isinstance(corpo, ast.Expr) and isinstance(getattr(corpo, "value", None), ast.Constant) \
                and isinstance(corpo.value.value, str):
            for deslocamento, parte in enumerate(corpo.value.value.split("\n")):
                linha = corpo.lineno - 1 + deslocamento
                if linha < len(linhas) and parte.strip():
                    linhas[linha] = (linhas[linha] + " " + parte.strip()).strip()
    return "\n".join(linhas)


@lru_cache(maxsize=None)
def _texto_em_cache(caminho: str, tamanho: int, modificado: float) -> str | None:
    arquivo = Path(caminho)
    bruto = arquivo.read_bytes()
    if b"\0" in bruto[:8192]:  # binário
        return None
    texto = bruto.decode("utf-8", errors="replace")
    return _prosa_do_python(texto) if arquivo.suffix == ".py" else texto


def _texto(arquivo: Path) -> str | None:
    estado = arquivo.stat()
    return _texto_em_cache(str(arquivo), estado.st_size, estado.st_mtime)


def _achados(arquivo: Path, regra) -> list[str]:
    texto = _texto(arquivo)
    if texto is None:
        return []
    return [f"{arquivo}:{inicio}" for inicio, paragrafo in _paragrafos(texto)
            if regra(paragrafo, arquivo)]


# Comparação com a implementação de referência que descreve COMO ela monta,
# valida ou grava ("lá a regra é SQL cru", "não valida", "o banco de lá trata
# '' como NULL", "lá trunca depois de escapar") é roteiro de ataque contra ela.
# O porte explica o desenho DAQUI e o motivo; a referência não entra na mesma
# frase que esses temas.
_REFERENCIA = re.compile(r"\breferencia\b")
_TEMA_SENSIVEL = re.compile(
    r"\b(sql|oracle|curinga|injecao|concatenad\w*|sem parser|sem validacao"
    r"|nao valida\w*|nao verifica\w*|to_char|insert|escap\w*"
    r"|carimbo|dropou|ignorad[oa] silenciosamente)\b|\bmax\(")


def _compara_sensivel(paragrafo: str, _arquivo=None) -> bool:
    return any(_REFERENCIA.search(frase) and _TEMA_SENSIVEL.search(frase)
               for frase in _FIM_DE_FRASE.split(_normalizar(paragrafo)))


def comparacoes_sensiveis(arquivo: Path) -> list[str]:
    """Parágrafos que citam a referência junto de tema de consulta/validação."""
    return _achados(arquivo, _compara_sensivel)


# Citação a ARTEFATO da implementação de referência (infraestrutura-banco
# R21): classe ou método de lá, código de regra, linha, arquivo-fonte, API
# numerada, a pilha de lá. "Porte da referência" em termos gerais pode. A
# regra para identificador é "não existe AQUI": nome citado que o projeto não
# define nem usa (Python, templates, JS, e2e) nem é biblioteca conhecida.
_SEMPRE = (
    re.compile(r"\b\w*" + "Service" + r"Impl\w*"),
    re.compile(r"\b" + "RN" + r"-(?:[A-Z]{2,5}\b|\d+)"),
    re.compile(r"\bapi\s*(?:#|n[º°o]\.?)\s*\d+", re.IGNORECASE),
    re.compile(r"\b(?:java|jdk|dags?)\b", re.IGNORECASE),
)
_FALA_DA_REFERENCIA = re.compile(r"\b(referencia|porte|portad[oa]s?|portagem|la)\b")
_CRASE = re.compile(r"`([A-Za-z][A-Za-z0-9]*[a-z][A-Z][A-Za-z0-9]*)(?:\.\w+)*(?:\([^`]*\))?`")
_CLASSE_METODO = re.compile(r"\b([A-Z][a-z]+[A-Za-z0-9]*)\.[a-z][A-Za-z0-9]*\b")
_CHAMADA = re.compile(r"\b([a-z]+[A-Z][A-Za-z0-9]*)\(")
_CAMEL_NU = re.compile(r"\b([A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+)\b")
_CAMEL_MINUSCULO = re.compile(r"(?<!\\)\b([a-z]+[A-Z][A-Za-z0-9]*)\b")
_ARQUIVO_FONTE = re.compile(r"\b[\w.-]+\.(?:java|ts|sql|xml)\b")
_LINHA_DE_FONTE = re.compile(r"`:\d+(?:[-–]\d+)?`|\brefer[eê]ncia\s*:\d+")
_SUFIXOS_CODIGO = (".ts", ".js", ".html")

# Bibliotecas, produtos e formas que aparecem em prosa e não são do projeto.
NOMES_DE_FORA = frozenset({
    "PostgreSQL", "SQLite", "JavaScript", "TypeScript", "FastAPI", "SQLAlchemy",
    "OpenSpec", "GitHub", "GitLab", "OAuth", "OpenAPI", "LibreOffice", "MySQL",
    "MariaDB", "SonarQube", "NumPy", "SciPy", "macOS", "iOS", "PyPI", "CamelCase",
    "camelCase", "PowerShell", "HttpOnly", "SameSite", "UvicornWorker", "QueuePool",
    "OpenMP", "AsyncEngine", "PyCharm", "AppConfig", "DevTools", "Render",
    "Activate", "AutoAddPolicy", "XGBoostError", "anyOf", "oneOf", "allOf",
})
_FONTES_DE_NOMES = ("docs/**/*.html", "templates/**/*.html", "src/fluxocaixa/static/js/**/*.js",
                    "e2e/**/*.ts", "e2e/*.json")
# comentários de JS e de template não contam: nome citado ali não se autoriza
_COMENTARIO_WEB = re.compile(r"<!--.*?-->|\{#.*?#\}|/\*.*?\*/|(?<![:'\"])//[^\n]*", re.DOTALL)
_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@lru_cache(maxsize=1)
def identificadores_do_projeto() -> frozenset:
    """Nomes que o projeto define ou usa: Python (AST de `src`, `alembic`,
    `scripts`, `e2e`), embutidos, e os símbolos de templates, JS e e2e."""
    import builtins

    nomes = set(dir(builtins)) | NOMES_DE_FORA
    for base in ("src", "alembic", "scripts", "e2e"):
        for caminho in (RAIZ / base).rglob("*.py"):
            if "node_modules" in caminho.parts:
                continue
            try:
                arvore = ast.parse(caminho.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for no in ast.walk(arvore):
                if isinstance(no, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    nomes.add(no.name)
                elif isinstance(no, ast.Name):
                    nomes.add(no.id)
                elif isinstance(no, ast.Attribute):
                    nomes.add(no.attr)
                elif isinstance(no, ast.arg):
                    nomes.add(no.arg)
                elif isinstance(no, ast.alias):
                    nomes.update((no.asname or no.name).split("."))
                elif isinstance(no, ast.Dict):
                    # chave de JSON do contrato (resposta de API, schema)
                    nomes.update(k.value for k in no.keys if isinstance(k, ast.Constant)
                                 and isinstance(k.value, str))
                elif isinstance(no, ast.Subscript) and isinstance(no.slice, ast.Constant) \
                        and isinstance(no.slice.value, str):
                    nomes.add(no.slice.value)
    for padrao in _FONTES_DE_NOMES:
        for caminho in RAIZ.glob(padrao):
            if caminho.is_file() and "node_modules" not in caminho.parts:
                conteudo = caminho.read_text(encoding="utf-8", errors="replace")
                nomes.update(_TOKEN.findall(_COMENTARIO_WEB.sub(" ", conteudo)))
    return frozenset(nomes)


@lru_cache(maxsize=1)
def arquivos_do_projeto() -> frozenset:
    """Nomes de arquivo do próprio repositório (`x.spec.ts` daqui pode ser citado)."""
    saida = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                           cwd=RAIZ, capture_output=True, text=True).stdout
    return frozenset(Path(c).name for c in saida.split())


def _cita_artefato(paragrafo: str, arquivo: Path | None = None) -> bool:
    if any(rx.search(paragrafo) for rx in _SEMPRE):
        return True
    conhecidos = identificadores_do_projeto()
    prosa = arquivo is None or not str(arquivo).endswith(_SUFIXOS_CODIGO)
    for frase in _FIM_DE_FRASE.split(paragrafo):
        if any(m.group(1) not in conhecidos for m in _CRASE.finditer(frase)):
            return True
        if prosa and any(m.group(1) not in conhecidos
                         for rx in (_CLASSE_METODO, _CHAMADA) for m in rx.finditer(frase)):
            return True
        if not _FALA_DA_REFERENCIA.search(_normalizar(frase)):
            continue
        if any(m.group(0) not in arquivos_do_projeto() for m in _ARQUIVO_FONTE.finditer(frase)):
            return True
        if _LINHA_DE_FONTE.search(frase):
            return True
        if any(m.group(1) not in conhecidos for m in _CAMEL_NU.finditer(frase)):
            return True
        if prosa and any(m.group(1) not in conhecidos for m in _CAMEL_MINUSCULO.finditer(frase)):
            return True
    return False


def citacoes_da_referencia(arquivo: Path) -> list[str]:
    """Parágrafos que identificam artefato da implementação de referência."""
    return _achados(arquivo, _cita_artefato)


def _arquivos_versionados() -> list[Path]:
    if shutil.which("git") is None or not (RAIZ / ".git").exists():
        pytest.skip("sem git: não há repositório versionado para conferir")
    saida = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=RAIZ, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    return [
        RAIZ / caminho for caminho in saida
        if not caminho.startswith(FORA_DA_VARREDURA) and (RAIZ / caminho).is_file()
    ]


def _amostra(tmp_path, texto: str) -> Path:
    arquivo = tmp_path / "amostra.py"
    arquivo.write_text(texto, encoding="utf-8")
    return arquivo


TERMO_FICTICIO = "alfaficticio"


@pytest.fixture
def termo(monkeypatch):
    """Lista trocada por um termo FICTÍCIO: os casos sintéticos não precisam
    de nenhum termo real (nem reconstruído)."""
    monkeypatch.setattr(sys.modules[__name__], "TERMOS_PROIBIDOS",
                        frozenset({_hash(TERMO_FICTICIO)}))
    return TERMO_FICTICIO


def test_termo_em_comentario_e_apontado_com_arquivo_e_linha(tmp_path, termo):
    arquivo = _amostra(tmp_path, f"x = 1\n# ajuste feito pela {termo} local\n")
    assert termos_da_origem(arquivo) == [f"{arquivo}:2"]


def test_maiusculas_e_acento_sao_ignorados(tmp_path, termo):
    acentuado = termo.upper().replace("A", "Á", 1)
    arquivo = _amostra(tmp_path, f"Texto da {acentuado}.\n")
    assert len(termos_da_origem(arquivo)) == 1


def test_palavra_maior_que_contem_o_termo_nao_e_apontada(tmp_path, termo):
    arquivo = _amostra(tmp_path, f"super{termo}ista = 1\n")
    assert termos_da_origem(arquivo) == []


def test_termo_em_identificador_e_apontado(tmp_path, termo):
    linhas = [f"{termo.upper()}_BASE_URL = 1", f"def importar_{termo}_csv(): ...",
              f"cliente{termo.capitalize()} = 2", f"{termo}2 = 3", f"url = '{termo}-api'"]
    arquivo = _amostra(tmp_path, "\n".join(linhas) + "\n")
    assert len(termos_da_origem(arquivo)) == len(linhas)


def test_termo_no_nome_do_arquivo_e_apontado(tmp_path, termo):
    assert caminho_com_termo(f"src/adaptadores/{termo}_leitor.py")
    assert not caminho_com_termo("src/adaptadores/leitor.py")


def test_binario_nao_e_varrido(tmp_path, termo):
    arquivo = tmp_path / "imagem.png"
    arquivo.write_bytes(b"\x89PNG\0\0" + termo.encode())
    assert termos_da_origem(arquivo) == []


def test_a_guarda_nao_cita_os_termos():
    assert termos_da_origem(ESTE_ARQUIVO) == []


def test_repositorio_sem_termos_da_origem():
    achados = []
    for arquivo in _arquivos_versionados():
        if caminho_com_termo(str(arquivo.relative_to(RAIZ))):
            achados.append(f"{arquivo}:0 (nome do arquivo)")
        achados += termos_da_origem(arquivo)
    assert not achados, (
        "Arquivo versionado cita a organização de origem ou sistema interno "
        "dela (infraestrutura-banco R19) — troque por 'o ente', 'a tesouraria' "
        "ou 'implementação de referência':\n" + "\n".join(achados))


def test_comparacao_sensivel_com_a_referencia_e_apontada(tmp_path):
    arquivo = _amostra(tmp_path, (
        "x = 1\n\n"
        "# Na referência a regra é SQL cru, sem validação.\n\n"
        "# O Oracle da referência trata vazio como nulo.\n"))
    assert comparacoes_sensiveis(arquivo) == [f"{arquivo}:3", f"{arquivo}:5"]


def test_referencia_em_outra_frase_ou_coluna_nao_e_apontada(tmp_path):
    arquivo = _amostra(tmp_path, (
        "# Como a referência, a tela pede confirmação. O renderer não monta SQL.\n"
        "WHERE dat_referencia = :d  -- SQL\n"))
    assert comparacoes_sensiveis(arquivo) == []


def test_repositorio_sem_comparacao_sensivel_com_a_referencia():
    achados = [
        ocorrencia
        for arquivo in _arquivos_versionados()
        if arquivo != ESTE_ARQUIVO
        for ocorrencia in comparacoes_sensiveis(arquivo)
    ]
    assert not achados, (
        "frase que descreve como a referência monta/valida consulta — "
        "reescrever explicando só o desenho daqui:\n" + "\n".join(achados))


_CLASSE = "Lote" + "Service" + "Impl"
_REGRA = "RN" + "-ABC-001"
_FICTICIA = "Calculadora" + "Inexistente"
_METODO = "metodo" + "Inexistente"


@pytest.mark.parametrize("texto", [
    f"# Porte de `{_CLASSE}` da referência.",
    f"# fora de contexto: {_CLASSE}",
    f"# regra {_REGRA}: não pode",
    "# orientação da referência (" + "RN" + "-LAN)",
    "# derivado dos documentos, como em Lote" + "Util.java da referência",
    "# porte da série de previsao-grade" + ".util.ts da referência",
    "# derivado dos documentos (referência `:" + "10-20`)",
    f"# porte de `{_FICTICIA}`: soma",
    f"# como `{_METODO}` da referência",
    f"# (como `{_FICTICIA}.projetada`)",
    f"# {_FICTICIA}.projetada devolve o total",
    "# o laço usa ate.minus" + "Days(15)",
    f"# porte de\n# {_FICTICIA} na linha seguinte",
    f"# porte de\n# `{_METODO}` na linha seguinte",
    "# a API " + "#99 é o caso típico",
    "# a API n" + "º 99 é o caso típico",
    "# o modelo " + "Ja" + "va de lá",
    "# como as " + "DA" + "Gs da rotina",
    "# regra " + "RN" + "-12 do documento",
    "# igual ao Foo" + "Resource de lá",
])
def test_citacao_de_artefato_da_referencia_e_apontada(tmp_path, texto):
    arquivo = _amostra(tmp_path, f"x = 1\n\n{texto}\n")
    assert citacoes_da_referencia(arquivo) == [f"{arquivo}:3"]


@pytest.mark.parametrize("texto", [
    "# Porte da implementação de referência: a fila é única.",
    "# como na referência, `identificadores_do_projeto` decide",
    "# porte de `LancamentoRepository` (classe daqui)",
    f"# {_FICTICIA} sem falar de origem",
    "# ver arquivo.py:391-459 e a regra RN05 do documento",
    "# código 123456 de teste",
    "# banco PostgreSQL ou SQLite, porte da referência",
    "# a porta 5432 do servidor",
    "# deploy no Render.com",
    "# em paridade de poder de compra, o Ipca" + "Acumulado sobe",
])
def test_citacao_legitima_nao_e_apontada(tmp_path, texto):
    arquivo = _amostra(tmp_path, f"{texto}\n")
    assert citacoes_da_referencia(arquivo) == []


@pytest.mark.parametrize("texto", [
    "def f(referencia, meta):\n    return max(referencia, meta)\n",
    "# Bloqueio judicial exige a referência do processo.\n",
    "# O PostgreSQL TRUNCA o identificador em toda referência.\n",
])
def test_referencia_de_dominio_nao_e_comparacao_sensivel(tmp_path, texto):
    assert comparacoes_sensiveis(_amostra(tmp_path, texto)) == []


def test_comentario_acima_de_sql_de_codigo_nao_vira_frase(tmp_path):
    arquivo = _amostra(tmp_path, 'x = 1  # a referência usa\ny = "SELECT max(a) FROM t"\n')
    assert comparacoes_sensiveis(arquivo) == []


def test_python_com_erro_de_sintaxe_e_varrido_inteiro(tmp_path):
    arquivo = _amostra(tmp_path, "def (\n# a referência monta SQL cru\n")
    assert comparacoes_sensiveis(arquivo) == [f"{arquivo}:1"]


def test_comparacao_sensivel_quebrada_em_duas_linhas_e_apontada(tmp_path):
    arquivo = _amostra(tmp_path, "x = 1\n\n# A referência usa uma função\n# que é do Oracle.\n")
    assert comparacoes_sensiveis(arquivo) == [f"{arquivo}:3"]


@pytest.mark.parametrize("texto", [
    "# a referência trunca depois de escapar",
    "# na referência a inversão é ignorada silenciosamente na despesa",
    "# a referência pega MAX(dat) da staging",
])
def test_comparacao_sobre_defeito_da_referencia_e_apontada(tmp_path, texto):
    arquivo = _amostra(tmp_path, f"{texto}\n")
    assert comparacoes_sensiveis(arquivo) == [f"{arquivo}:1"]


def test_repositorio_sem_citacao_de_artefato_da_referencia():
    achados = [
        ocorrencia
        for arquivo in _arquivos_versionados()
        if arquivo != ESTE_ARQUIVO
        for ocorrencia in citacoes_da_referencia(arquivo)
    ]
    assert not achados, (
        "Cita artefato da implementação de referência (classe, método, código "
        "de regra, linha, unidade, API numerada) — infraestrutura-banco R21; "
        "descreva só a regra daqui. Se for biblioteca ou produto de fora, "
        "acrescente o nome a NOMES_DE_FORA:\n" + "\n".join(achados))


def test_banco_e_cache_de_ferramenta_fora_do_git():
    saida = subprocess.run(["git", "ls-files", "instance", ".ruff_cache"],
                           cwd=RAIZ, capture_output=True, text=True, check=True).stdout
    assert saida.strip() == ""
    ignorados = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "instance/*.db*" in ignorados and ".ruff_cache/" in ignorados
