"""Guarda de nomenclatura do banco e das permissões (infraestrutura-banco R22,
controle-acesso R30; change renomear-tabelas-e-permissoes, CH-61).

As tabelas usam `fluxo_*` e as permissões `recurso.acao`. Os nomes anteriores
só podem aparecer nas migrações e testes de migração anteriores à 0087 (que
são histórico), na própria 0087 (a ponte) e nas ferramentas da renomeação.
Os prefixos antigos são montados por partes: escrevê-los aqui seria a citação
que a guarda proíbe.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[3]
ESTE_ARQUIVO = Path(__file__).resolve()
PREFIXO_TABELA = "fl" + "c_"
PREFIXO_PERMISSAO = "F" + "C_"
_ANTIGO = re.compile(r"(?<![A-Za-z0-9])(" + PREFIXO_TABELA + r"|" + PREFIXO_TABELA.upper() + r")")
_PERMISSAO_ANTIGA = re.compile(r"\b" + PREFIXO_PERMISSAO + r"[A-Z<*]")
_HISTORICO = re.compile(r"^(alembic/versions/00(0[1-9]|[1-7]\d|8[0-7])_|migrations/legacy/|"
                        r"src/tests/integration/test_migracao_00(0[1-9]|[1-7]\d|8[0-7])_|"
                        r"scripts/renomeacao/|src/fluxocaixa/static/vendor/|e2e/package)")
_CODIGO = re.compile(r"^[a-z0-9_]+\.[a-z]+$")


def nomes_antigos(texto: str) -> list[int]:
    return [n for n, linha in enumerate(texto.splitlines(), 1)
            if _ANTIGO.search(linha) or _PERMISSAO_ANTIGA.search(linha)]


def _versionados():
    if shutil.which("git") is None or not (RAIZ / ".git").exists():
        pytest.skip("sem git: não há repositório versionado para conferir (cópia da mutação)")
    saida = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                           cwd=RAIZ, capture_output=True, text=True, check=True).stdout.splitlines()
    for rel in saida:
        caminho = RAIZ / rel
        if caminho.is_file() and not _HISTORICO.match(rel) and caminho.resolve() != ESTE_ARQUIVO:
            yield rel, caminho


def test_guarda_acusa_os_prefixos_antigos():
    amostra = (f"SELECT * FROM {PREFIXO_TABELA}lancamento\nix_{PREFIXO_TABELA}x\n"
               f"requer('{PREFIXO_PERMISSAO}CONS_X')\nfluxo_movimento lancamento.consultar\n")
    assert nomes_antigos(amostra) == [1, 2, 3]


def test_nenhum_nome_antigo_fora_do_historico():
    achados = []
    for rel, caminho in _versionados():
        bruto = caminho.read_bytes()
        if b"\0" in bruto[:8192]:
            continue
        achados += [f"{rel}:{n}" for n in nomes_antigos(bruto.decode("utf-8", errors="replace"))]
    assert not achados, ("Nome anterior à renomeação (infraestrutura-banco R22) — use fluxo_* e "
                         "recurso.acao:\n" + "\n".join(achados))


def test_toda_tabela_tem_o_prefixo_novo(app):
    from fluxocaixa.models.base import Base

    fora = sorted(t for t in Base.metadata.tables if not t.startswith("fluxo_"))
    assert not fora, fora


def test_todo_codigo_do_catalogo_e_recurso_acao():
    from fluxocaixa.auth.catalogo import PERMISSOES

    fora = [c for c, _ in PERMISSOES if not (_CODIGO.match(c) and len(c) <= 60)]
    assert not fora, fora


# argumentos com até um nível de parêntese aninhado: requer_alguma(f(), "x.y")
_CHAMADA = re.compile(r"\b(?:requer(?:_alguma)?|tem_permissao|_pode)\(((?:[^()]|\([^()]*\))*)\)")
_LITERAL = re.compile(r"['\"]([^'\"]*)['\"]")
#: tabela de tipos de importação: ("tipo": ("<permissão>", "/rota"))
_TIPO_IMPORTACAO = re.compile(r"\(\s*['\"]([^'\"]+)['\"],\s*['\"]/")


def permissoes_citadas(texto: str, tuplas: bool = True) -> set:
    """Todo literal passado às funções de checagem (fora `request`) e o código
    das tuplas de importação — inclusive o que não tem o formato recurso.acao,
    para que um código digitado errado também seja recusado."""
    citadas = {lit for args in _CHAMADA.findall(texto) for lit in _LITERAL.findall(args)}
    return citadas | (set(_TIPO_IMPORTACAO.findall(texto)) if tuplas else set())


def test_guarda_pega_codigo_fora_do_formato():
    amostra = ("requer('Xyz.consultar') _pode(request, 'x.consultar2') "
               "tem_permissao(request, \"a.b\") {'t': ('y.importar', '/r')} requer_alguma(f(), 'z.manter')")
    assert permissoes_citadas(amostra) == {"Xyz.consultar", "x.consultar2", "a.b", "y.importar", "z.manter"}


def test_toda_permissao_citada_existe_no_catalogo():
    from fluxocaixa.auth.catalogo import PERMISSOES

    catalogo = {c for c, _ in PERMISSOES}
    citadas = set()
    for caminho in list((RAIZ / "src/fluxocaixa").rglob("*.py")) + list((RAIZ / "templates").rglob("*.html")):
        # tuplas de tipo de importação só nas rotas (o conector SQL tem tuplas de texto)
        citadas |= permissoes_citadas(caminho.read_text(encoding="utf-8"), tuplas="/web/" in caminho.as_posix())
    assert len(citadas) > 50 and not (citadas - catalogo), sorted(citadas - catalogo)


def test_classe_do_model_segue_o_nome_da_tabela(app):
    """D3: `fluxo_<nome>` ↔ classe `<Nome>` em CamelCase."""
    from fluxocaixa.models.base import Base

    fora = []
    for mapper in Base.registry.mappers:
        tabela = mapper.local_table.name
        esperado = "".join(p.capitalize() for p in tabela.removeprefix("fluxo_").split("_"))
        if mapper.class_.__name__ != esperado:
            fora.append(f"{mapper.class_.__name__} ({tabela})")
    assert not fora, fora


@pytest.mark.parametrize("codigo", ["lancamento.consultar", "relatorio_dfc.emitir", "banco.administrar"])
def test_codigos_conhecidos_existem(codigo):
    from fluxocaixa.auth.catalogo import PERMISSOES

    assert codigo in {c for c, _ in PERMISSOES}
