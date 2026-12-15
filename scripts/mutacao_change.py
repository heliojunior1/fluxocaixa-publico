#!/usr/bin/env python3
"""Mutação no fechamento de uma change (mutmut), numa cópia isolada do repositório.

Uso (da raiz do repositório):

    .venv/bin/python scripts/mutacao_change.py \\
        --fonte src/fluxocaixa/services/fila_documentos_service.py \\
        --testes src/tests/unit/test_fila_documentos.py \\
                 src/tests/features/steps/test_fila_documentos_steps.py

- `--fonte`: os módulos que a change criou ou mudou de forma relevante.
- `--testes`: os testes da change (unitários e BDD) — não a suíte inteira.

O script copia o repositório para uma pasta temporária (sem `.git`, `instance`
nem `e2e/.data`), aponta o `.venv` original por link simbólico, escreve a
seção `[tool.mutmut]` SÓ na cópia e roda `mutmut run` lá: o working tree não
ganha `mutants/` nem config, e uma suíte rodando no repositório não é
perturbada. No fim imprime o placar e o diff de cada sobrevivente.

Sobrevivente vira teste novo ou fica registrado como EQUIVALENTE (com o
motivo) no relatório de revisão da change. Saída 0 sem sobreviventes; 1 com.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXCLUIR = (".venv", ".git", "node_modules", "e2e/.data", "instance", "mutants", "test.db")


def _lista_toml(valores) -> str:
    return "[" + ", ".join('"' + str(v).replace("\\", "/").replace('"', '\\"') + '"' for v in valores) + "]"


def _copiar(destino: Path) -> None:
    def ignorar(pasta, nomes):
        rel = Path(pasta).relative_to(RAIZ)
        return [n for n in nomes if (rel / n).as_posix() in EXCLUIR or n in ("__pycache__", ".pytest_cache")]

    shutil.copytree(RAIZ, destino, ignore=ignorar, symlinks=True)
    (destino / ".venv").symlink_to(RAIZ / ".venv")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fonte", nargs="+", required=True, help="módulos a mutar (caminhos a partir da raiz)")
    parser.add_argument("--testes", nargs="+", required=True, help="testes da change (unitários e BDD)")
    parser.add_argument("--manter", action="store_true", help="não apaga a cópia no fim (para inspecionar)")
    args = parser.parse_args(argv)

    for caminho in (*args.fonte, *args.testes):
        if not (RAIZ / caminho.split("::")[0]).exists():
            parser.error(f"não existe: {caminho}")
    mutmut = RAIZ / ".venv" / "bin" / "mutmut"
    if not mutmut.exists():
        parser.error("mutmut não instalado: uv pip install --python .venv/bin/python -r requirements-dev.txt")

    copia = Path(tempfile.mkdtemp(prefix="mutacao-change-")) / "repo"
    print(f"cópia isolada: {copia}", flush=True)
    _copiar(copia)
    config = "\n".join([
        "", "[tool.mutmut]",
        f"source_paths = {_lista_toml(args.fonte)}",
        f"pytest_add_cli_args_test_selection = {_lista_toml(args.testes)}",
        'pytest_add_cli_args = ["-p", "no:cacheprovider", "-W", "ignore"]',
        # o app sobe nos testes: templates, migrações e o pacote inteiro vão junto
        'also_copy = ["templates", "alembic", "alembic.ini", "src"]', ""])
    with open(copia / "pyproject.toml", "a", encoding="utf-8") as arq:
        arq.write(config)

    env = {**os.environ, "TZ": "UTC"}
    try:
        execucao = subprocess.run([str(mutmut), "run"], cwd=copia, env=env, capture_output=True, text=True)
        if execucao.returncode != 0 and "Failed to run clean test" in execucao.stdout + execucao.stderr:
            # 1ª rodada numa cópia sem test.db: a rodada limpa do mutmut pode
            # tropeçar na criação do banco; a segunda, com o banco pronto, roda
            execucao = subprocess.run([str(mutmut), "run"], cwd=copia, env=env, capture_output=True, text=True)
        placar = [l for l in re.split(r"[\r\n]", execucao.stdout) if "/" in l and "🎉" in l]
        print(placar[-1].strip() if placar else execucao.stdout[-2000:], flush=True)
        if execucao.returncode != 0:
            print(execucao.stderr[-4000:], file=sys.stderr)
            return 2
        resultados = subprocess.run([str(mutmut), "results"], cwd=copia, env=env, capture_output=True,
                                    text=True).stdout
        sobreviventes = [l.split(":")[0].strip() for l in resultados.splitlines()
                         if l.strip().endswith((": survived", ": no tests", ": timeout", ": suspicious"))]
        if not sobreviventes:
            print("nenhum sobrevivente")
            return 0
        print(f"\n{len(sobreviventes)} mutante(s) sem morte — cada um vira teste ou equivalente registrado:\n")
        for nome in sobreviventes:
            situacao = next((l.split(":")[-1].strip() for l in resultados.splitlines() if nome in l), "")
            diff = subprocess.run([str(mutmut), "show", nome], cwd=copia, env=env, capture_output=True,
                                  text=True).stdout
            print(f"## {nome} ({situacao})\n{diff.strip()}\n", flush=True)
        return 1
    finally:
        if not args.manter:
            shutil.rmtree(copia.parent, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
