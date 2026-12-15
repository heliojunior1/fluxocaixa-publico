"""Gera alembic/versions/0087_renomear_tabelas_e_permissoes.py com os mapas
congelados (CH-61). Uso: gerar_migracao.py <banco sqlite na 0086> <repo>."""
import json
import pprint
import re
import sqlite3
import sys
from pathlib import Path

banco, repo = sys.argv[1], Path(sys.argv[2])
sys.path.insert(0, str(repo / "scripts" / "renomeacao"))
import aplicar  # noqa: E402

con = sqlite3.connect(banco)
TABELAS, VIEWS, INDICES, CONSTRAINTS = {}, {}, {}, []
for tipo, nome, tabela, sql in con.execute("select type, name, tbl_name, sql from sqlite_master"):
    if nome == "alembic_version" or nome.startswith("sqlite_"):
        continue
    novo = aplicar.trocar_nomes(nome)
    if tipo == "table":
        TABELAS[nome] = novo
        for c in re.findall(r'CONSTRAINT\s+"?(\w+)"?', sql or ""):
            if aplicar.trocar_nomes(c) != c:
                CONSTRAINTS.append((nome, c, aplicar.trocar_nomes(c)))
    elif tipo == "view":
        VIEWS[nome] = novo
    elif tipo == "index" and sql and novo != nome:
        INDICES[nome] = novo
assert all(v.startswith("fluxo_") for v in TABELAS.values()), "tabela sem o prefixo novo"
assert len(set(TABELAS.values())) == len(TABELAS)
PERMISSOES = json.loads((repo / "scripts/renomeacao/mapas.json").read_text())["permissoes"]

modelo = (Path(__file__).with_name("modelo_0087.txt")).read_text()  # ao lado deste script
corpo = modelo.replace("#TABELAS#", pprint.pformat(TABELAS, width=110, sort_dicts=True)) \
    .replace("#VIEWS#", pprint.pformat(VIEWS, width=110)) \
    .replace("#INDICES#", pprint.pformat(INDICES, width=110)) \
    .replace("#CONSTRAINTS#", pprint.pformat(sorted(CONSTRAINTS), width=110)) \
    .replace("#PERMISSOES#", pprint.pformat(PERMISSOES, width=110))
(repo / "alembic/versions/0087_renomear_tabelas_e_permissoes.py").write_text(corpo, encoding="utf-8")
print(len(TABELAS), "tabelas,", len(VIEWS), "views,", len(INDICES), "índices,", len(CONSTRAINTS), "constraints,",
      len(PERMISSOES), "permissões")
