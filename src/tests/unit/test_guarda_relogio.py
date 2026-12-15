"""Guarda estrutural: ninguém pergunta a data ao sistema operacional.

Spec infraestrutura-banco R18 (change centralizar-relogio-e-fuso).

Analisa a ÁRVORE SINTÁTICA, não o texto: (1) menção em comentário ou docstring
("antes usava `date.today()`") não é uso, e varredura textual obrigaria a
reescrever a história do código para passar; (2) apelido de import
(`from datetime import date as _date` + `_date.today()`) é uso, e varredura
por nome deixaria passar.
"""
import ast
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
PACOTE = RAIZ / "src" / "fluxocaixa"
MIGRACOES = RAIZ / "alembic" / "versions"
MODULO_DO_RELOGIO = PACOTE / "utils" / "relogio.py"

_CLASSES = {"date", "datetime"}
_PERGUNTAS = {"today", "now", "utcnow", "fromtimestamp", "utcfromtimestamp"}
# time.X() lê o relógio quando chamado SEM o instante (strftime com só o formato)
_TIME_SEM_INSTANTE = {"localtime": 0, "gmtime": 0, "ctime": 0, "asctime": 0, "strftime": 1}
_FUNC_SQL = {"now", "current_date", "current_timestamp", "localtimestamp", "localtime"}
_SQL_RELOGIO = re.compile(r"\b(CURRENT_DATE|CURRENT_TIMESTAMP|LOCALTIMESTAMP)\b|\bnow\s*\(\s*\)",
                          re.IGNORECASE)
_LITERAL_RELOGIO = {"today", "now"}


def _apelidos(arvore: ast.AST) -> dict[str, set[str]]:
    """Nomes ligados, por import, a: classes date/datetime, módulos datetime,
    time, pandas e numpy."""
    nomes = {"classes": set(), "datetime": set(), "time": set(), "pandas": set(),
             "numpy": set(), "timestamp": set()}
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom) and no.module == "datetime":
            for nome in no.names:
                if nome.name in _CLASSES:
                    nomes["classes"].add(nome.asname or nome.name)
        elif isinstance(no, ast.ImportFrom) and no.module == "pandas":
            for nome in no.names:
                if nome.name == "Timestamp":
                    nomes["timestamp"].add(nome.asname or nome.name)
        elif isinstance(no, ast.Import):
            for nome in no.names:
                if nome.name in ("datetime", "time", "pandas", "numpy"):
                    nomes[nome.name].add(nome.asname or nome.name)
    return nomes


def _docstrings(arvore: ast.AST) -> set[int]:
    ids = set()
    for no in ast.walk(arvore):
        corpo = getattr(no, "body", None)
        if isinstance(corpo, list) and corpo and isinstance(corpo[0], ast.Expr) \
                and isinstance(corpo[0].value, ast.Constant):
            ids.add(id(corpo[0].value))
    return ids


def _e_nome(no, nomes) -> bool:
    return isinstance(no, ast.Name) and no.id in nomes


def usos_proibidos(texto: str) -> list[ast.AST]:
    """Nós que leem o relógio fora do módulo do relógio, ou que fixam o relógio."""
    arvore = ast.parse(texto)
    ap = _apelidos(arvore)
    docstrings = _docstrings(arvore)
    achados = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Attribute):
            alvo = no.value
            if no.attr in _PERGUNTAS:
                if _e_nome(alvo, ap["classes"]) or _e_nome(alvo, ap["timestamp"]):
                    achados.append(no)
                elif (isinstance(alvo, ast.Attribute) and alvo.attr in _CLASSES
                      and _e_nome(alvo.value, ap["datetime"])):
                    achados.append(no)
                elif (isinstance(alvo, ast.Attribute) and alvo.attr == "Timestamp"
                      and _e_nome(alvo.value, ap["pandas"])):
                    achados.append(no)
            elif no.attr == "fixar" and _e_nome(alvo, {"relogio"}):
                achados.append(no)
            if no.attr in _FUNC_SQL and (
                    _e_nome(alvo, {"func"})
                    or (isinstance(alvo, ast.Attribute) and alvo.attr == "func")):
                achados.append(no)
        elif isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute):
            f = no.func
            if (f.attr in _TIME_SEM_INSTANTE and _e_nome(f.value, ap["time"])
                    and len(no.args) == _TIME_SEM_INSTANTE[f.attr]):
                achados.append(no)
            elif (no.args and isinstance(no.args[0], ast.Constant)
                  and str(no.args[0].value).strip().lower() in _LITERAL_RELOGIO
                  and ((f.attr == "to_datetime" and _e_nome(f.value, ap["pandas"]))
                       or (f.attr == "datetime64" and _e_nome(f.value, ap["numpy"])))):
                achados.append(no)
        elif isinstance(no, ast.ImportFrom) and (no.module or "").endswith("relogio"):
            if any(n.name == "fixar" for n in no.names):
                achados.append(no)
        elif (isinstance(no, ast.Constant) and isinstance(no.value, str)
              and id(no) not in docstrings and _SQL_RELOGIO.search(no.value)):
            achados.append(no)
    return sorted(achados, key=lambda n: (n.lineno, n.col_offset))


def ocorrencias(arquivo: Path, *, eh_o_relogio: bool = False) -> list[str]:
    """Usos proibidos em `arquivo`, como `caminho:linha: trecho`."""
    if eh_o_relogio:
        return []
    texto = arquivo.read_text(encoding="utf-8")
    linhas = texto.splitlines()
    return [f"{arquivo}:{no.lineno}: {linhas[no.lineno - 1].strip()}"
            for no in usos_proibidos(texto)]


def _varrer(*pastas: Path) -> list[str]:
    achados = []
    for pasta in pastas:
        for arquivo in sorted(pasta.rglob("*.py")):
            achados += ocorrencias(arquivo, eh_o_relogio=arquivo == MODULO_DO_RELOGIO)
    return achados


def test_chamada_direta_e_apontada_com_arquivo_e_linha(tmp_path):
    arquivo = tmp_path / "servico.py"
    arquivo.write_text(
        "from datetime import date\n\n"
        "def vencido(d):\n"
        "    return d < date.today()\n",
        encoding="utf-8",
    )
    achados = ocorrencias(arquivo)
    assert len(achados) == 1
    assert f"{arquivo}:4:" in achados[0]


def test_valor_padrao_de_coluna_e_apontado(tmp_path):
    arquivo = tmp_path / "modelo.py"
    arquivo.write_text(
        "from datetime import datetime\n"
        "dat_inclusao = Column(DateTime, default=datetime.now)\n",
        encoding="utf-8",
    )
    assert len(ocorrencias(arquivo)) == 1


def test_fixar_o_relogio_fora_de_teste_e_apontado(tmp_path):
    arquivo = tmp_path / "rota.py"
    arquivo.write_text("with relogio.fixar(instante):\n    pass\n", encoding="utf-8")
    assert len(ocorrencias(arquivo)) == 1


def test_apelido_de_import_e_apontado(tmp_path):
    arquivo = tmp_path / "apelido.py"
    arquivo.write_text(
        "import datetime as dt\n"
        "from datetime import date as _date\n"
        "a = _date.today()\n"
        "b = dt.datetime.now()\n",
        encoding="utf-8",
    )
    assert len(ocorrencias(arquivo)) == 2


def test_mencao_em_comentario_e_docstring_nao_e_uso(tmp_path):
    arquivo = tmp_path / "historia.py"
    arquivo.write_text(
        '"""Antes usava date.today() e quebrava na virada."""\n'
        "# datetime.now() aqui seria o fuso do servidor\n"
        "x = 'date.today()'\n",
        encoding="utf-8",
    )
    assert ocorrencias(arquivo) == []


def _arquivo(tmp_path, codigo: str) -> Path:
    arquivo = tmp_path / "amostra.py"
    arquivo.write_text(codigo, encoding="utf-8")
    return arquivo


def test_outras_formas_de_ler_o_relogio_sao_apontadas(tmp_path):
    casos = {
        "from datetime import datetime\nimport time\nx = datetime.fromtimestamp(time.time())\n": 1,
        "import time\nx = time.localtime()\ny = time.strftime('%Y')\n": 2,
        "import pandas as pd\nx = pd.Timestamp.now()\ny = pd.to_datetime('today')\n": 2,
        "import numpy as np\nx = np.datetime64('today')\n": 1,
        "from sqlalchemy import func\nx = func.now()\ny = func.current_date()\n": 2,
        "q = \"UPDATE t SET dat_inclusao = CURRENT_DATE\"\n": 1,
        "from ..utils.relogio import fixar\n": 1,
    }
    for codigo, esperado in casos.items():
        assert len(ocorrencias(_arquivo(tmp_path, codigo))) == esperado, codigo


def test_usos_legitimos_de_tempo_nao_sao_apontados(tmp_path):
    """Durações e formatação de um instante DADO não leem o relógio."""
    codigo = (
        "import time\nimport pandas as pd\n"
        "inicio = time.monotonic()\nagora = time.time()\n"
        "texto = time.strftime('%Y', time.localtime(agora))\n"
        "d = pd.to_datetime('2026-03-10')\n"
        "def f():\n    \"\"\"Antes usava CURRENT_DATE.\"\"\"\n"
    )
    assert ocorrencias(_arquivo(tmp_path, codigo)) == []


def test_codigo_da_aplicacao_usa_so_o_relogio_unico():
    achados = _varrer(PACOTE, MIGRACOES)
    assert not achados, (
        "Data/hora obtida direto do sistema operacional — use "
        "fluxocaixa.utils.relogio (hoje()/agora()):\n" + "\n".join(achados))
