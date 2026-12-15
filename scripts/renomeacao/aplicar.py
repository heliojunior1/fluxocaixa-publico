"""Renomeação mecânica do código (change renomear-tabelas-e-permissoes, CH-61).

Uso: python scripts/renomeacao/aplicar.py [--verificar]
Lê scripts/renomeacao/mapas.json (tabelas, classes, permissões) e reescreve os
arquivos do repositório, fora das migrações anteriores à 0087. `--verificar`
só conta o que mudaria. Falha se encontrar código de permissão fora do mapa.
"""
import io
import json
import re
import subprocess
import sys
import tokenize
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
MAPAS = json.loads((Path(__file__).with_name("mapas.json")).read_text(encoding="utf-8"))
VELHO, NOVO = "fl" + "c_", "fluxo_"
TABELAS = {k[len(VELHO):]: v[len(NOVO):] for k, v in MAPAS["tabelas"].items()}
ORDEM = sorted(TABELAS, key=len, reverse=True)
CLASSES = MAPAS["classes"]
PERMISSOES = MAPAS["permissoes"]

SUFIXOS = {".py", ".html", ".js", ".ts", ".md", ".feature", ".yaml", ".yml", ".toml", ".txt",
           ".ini", ".cfg", ".sql", ".example", ".json", ".sh"}
EXCLUIDOS = re.compile(r"^(alembic/versions/00(0[1-9]|[1-7]\d|8[0-7])_|migrations/legacy/|"
                       r"src/tests/integration/test_migracao_00(0[1-9]|[1-7]\d|8[0-6])_|"
                       r"scripts/renomeacao/|e2e/package(-lock)?\.json|src/fluxocaixa/static/vendor/)")
_LETRA = re.compile(r"[A-Za-z0-9]")
_PERMISSAO = re.compile(r"\b" + "FC" + r"_[A-Z][A-Z0-9_]*\b")


def trocar_nomes(texto: str) -> str:
    """`flc_<tabela>…` → `fluxo_<tabela nova>…`, o maior nome de tabela vence;
    também dentro de nomes compostos (fk_flc_a_col_flc_b)."""
    saida, i = [], 0
    for alvo, maiusculo in ((VELHO, False), (VELHO.upper(), True)):
        pass
    while True:
        j_min, maiusculo = None, False
        for alvo, mai in ((VELHO, False), (VELHO.upper(), True)):
            j = texto.find(alvo, i)
            while j != -1 and j > 0 and _LETRA.match(texto[j - 1]):
                j = texto.find(alvo, j + 1)
            if j != -1 and (j_min is None or j < j_min):
                j_min, maiusculo = j, mai
        if j_min is None:
            saida.append(texto[i:])
            return "".join(saida)
        saida.append(texto[i:j_min])
        resto = texto[j_min + len(VELHO):]
        comparar = resto.lower() if maiusculo else resto
        escolhido = next((t for t in ORDEM if comparar.startswith(t)
                          and (len(comparar) == len(t) or not re.match(r"[a-z0-9]", comparar[len(t)]))), None)
        if escolhido is None:
            novo = NOVO
            consumido = 0
        else:
            novo = NOVO + TABELAS[escolhido]
            consumido = len(escolhido)
        saida.append(novo.upper() if maiusculo else novo)
        i = j_min + len(VELHO) + consumido


def trocar_classes_python(texto: str) -> str:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(texto).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return texto
    linhas = texto.splitlines(keepends=True)
    trocas = []
    significativos = [t for t in tokens if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT,
                                                          tokenize.INDENT, tokenize.DEDENT)]
    anterior = {id(t): significativos[i - 2:i] for i, t in enumerate(significativos)}
    largo = {id(t): significativos[max(0, i - 8):i] for i, t in enumerate(significativos)}

    def anterior_largo(tok):
        return largo.get(id(tok), [])
    for tok in tokens:
        if tok.type == tokenize.NAME and tok.string in CLASSES:
            trocas.append((tok.start, tok.end, CLASSES[tok.string]))
        elif tok.type == tokenize.STRING:
            novo = tok.string
            antes = [t.string for t in anterior.get(id(tok), [])]
            alvo_de_relacao = antes == ["relationship", "("] or (
                len(antes) == 2 and antes[1] == "," and any(
                    t.string in ("setattr", "getattr", "patch") for t in anterior_largo(tok)))
            for velho, nova in CLASSES.items():
                corpo = novo.strip("rbfuRBFU").strip("'\"")
                if corpo == velho and alvo_de_relacao:
                    novo = novo.replace(velho, nova)
                elif corpo != velho:
                    # `Classe.atributo` em primaryjoin/order_by de relationship
                    novo = re.sub(r"\b%s(?=\.[a-z_]\w*)" % velho, nova, novo)
            if novo != tok.string:
                trocas.append((tok.start, tok.end, novo))
    for (l1, c1), (l2, c2), novo in sorted(trocas, reverse=True):
        if l1 == l2:
            linha = linhas[l1 - 1]
            linhas[l1 - 1] = linha[:c1] + novo + linha[c2:]
        else:  # string multilinha: refaz o trecho inteiro
            inicio = linhas[l1 - 1][:c1]
            fim = linhas[l2 - 1][c2:]
            linhas[l1 - 1:l2] = [inicio + novo + fim]
    texto = "".join(linhas)

    def no_all(m):
        bloco = m.group(0)
        for velho, nova in CLASSES.items():
            bloco = re.sub(r"(['\"])%s\1" % velho, lambda q: q.group(1) + nova + q.group(1), bloco)
        return bloco
    return re.sub(r"__all__\s*=\s*[\[(].*?[\])]", no_all, texto, flags=re.DOTALL)


def trocar_classes_prosa(texto: str) -> str:
    """Em documentação: só dentro de crases (nome de classe citado como código)."""
    def em_crases(m):
        trecho = m.group(0)
        for velho, nova in CLASSES.items():
            trecho = re.sub(r"\b%s\b" % velho, nova, trecho)
        return trecho
    return re.sub(r"`[^`\n]+`", em_crases, texto)


VERBOS = {"CONS": "consultar", "INS": "incluir", "ALT": "alterar", "DEL": "excluir", "EXC": "excluir",
          "MANT": "manter", "IMP": "importar", "EXP": "exportar", "EXEC": "executar", "VIS": "visualizar",
          "EXI": "exibir", "CONF": "confirmar", "ATIVAR": "reativar", "INF": "informar", "REC": "reconhecer",
          "REL": "emitir", "ADMIN": "administrar"}
_P = "FC" + "_"
_PROSA_AGRUPADA = re.compile(r"\b" + _P + r"((?:(?!FC/)[A-Z]+/)+(?!FC_)[A-Z]+)_([A-Z0-9_]+)\b")
# `FC_CONS/FC_IMP_X` (prefixo repetido no grupo) vira `FC_CONS/IMP_X` antes da conversão
_PREFIXO_REPETIDO = re.compile(r"\b(" + _P + r"(?:[A-Z]+/)+)" + _P + r"(?=[A-Z]+(?:_[A-Z]|/))")
_PROSA_MISTA = re.compile(r"\b" + _P + r"([A-Z]+)/([a-z0-9_]+)\.([a-z]+)\b")
_PROSA_CURINGA = re.compile(r"\b" + _P + r"\*_([A-Z0-9_]+)\b")
_PROSA_VERBO = re.compile(r"\b" + _P + r"([A-Z]+)\b(?!_)")
_PROSA_TODOS = re.compile(r"\b" + _P + r"\*(?!_)")


def _verbo(sigla: str) -> str:
    return VERBOS.get(sigla, sigla.lower())


def trocar_classes_em_representacao(texto: str) -> str:
    """`<Classe chave>` (repr gravado em fixture golden)."""
    for velho, nova in CLASSES.items():
        texto = re.sub(r"<%s(?=[ >])" % velho, "<" + nova, texto)
    return texto


def trocar_permissoes_em_prosa(texto: str) -> str:
    """Citações compactas da documentação: `CONS/MANT/IMP_DOTACAO` (com o
    prefixo antigo) vira `dotacao.consultar/manter/importar`, o verbo solto
    vira `*.<verbo>` e o curinga `*_MAPEAMENTO` vira `mapeamento.*`."""
    while _PREFIXO_REPETIDO.search(texto):
        texto = _PREFIXO_REPETIDO.sub(r"\1", texto)
    texto = _PROSA_AGRUPADA.sub(lambda m: m.group(2).lower() + "." + "/".join(
        _verbo(v) for v in m.group(1).split("/")), texto)
    texto = _PROSA_MISTA.sub(lambda m: f"{m.group(2)}.{_verbo(m.group(1))}/{m.group(2)}.{m.group(3)}", texto)
    texto = _PROSA_CURINGA.sub(lambda m: m.group(1).lower() + ".*", texto)
    texto = texto.replace(_P + "<VERBO>_<RECURSO>", "<recurso>.<acao>").replace(_P + "...", "recurso.acao")
    texto = _PROSA_TODOS.sub("recurso.acao", texto)
    return _PROSA_VERBO.sub(lambda m: "*." + _verbo(m.group(1)), texto)


def trocar_permissoes(texto: str, faltando: set) -> str:
    def troca(m):
        codigo = m.group(0)
        if codigo in PERMISSOES:
            return PERMISSOES[codigo]
        resto = codigo[len(_P):]
        verbo = next((v for v in sorted(VERBOS, key=len, reverse=True) if resto.startswith(v + "_")), None)
        if verbo and len(resto) > len(verbo) + 1 and not resto.endswith("_"):
            # código citado em documento e ainda não catalogado: mesma regra do mapa
            return resto[len(verbo) + 1:].lower() + "." + VERBOS[verbo]
        faltando.add(codigo)
        return codigo
    return _PERMISSAO.sub(troca, texto)


def arquivos():
    saida = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                           cwd=RAIZ, capture_output=True, text=True, check=True).stdout.split()
    for rel in saida:
        caminho = RAIZ / rel
        if caminho.is_file() and caminho.suffix in SUFIXOS and not EXCLUIDOS.match(rel):
            yield rel, caminho


def main(verificar: bool) -> int:
    faltando, mudados, contagem = set(), [], {}
    for rel, caminho in arquivos():
        texto = caminho.read_text(encoding="utf-8")
        novo = trocar_nomes(texto)
        novo = trocar_classes_python(novo) if caminho.suffix == ".py" else (
            trocar_classes_prosa(novo) if caminho.suffix == ".md" else novo)
        if rel.startswith("src/tests/fixtures/"):
            novo = trocar_classes_em_representacao(novo)
        novo = trocar_permissoes(trocar_permissoes_em_prosa(novo), faltando)
        if novo != texto:
            mudados.append(rel)
            pasta = rel.split("/")[0]
            contagem[pasta] = contagem.get(pasta, 0) + 1
            if not verificar:
                caminho.write_text(novo, encoding="utf-8")
    for pasta, n in sorted(contagem.items()):
        print(f"{pasta}: {n} arquivo(s)")
    if faltando:
        print("Códigos de permissão fora do mapa:", ", ".join(sorted(faltando)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main("--verificar" in sys.argv))
