"""Guarda: nomes de constraint/índice não colidem no PostgreSQL.

Change: serializar-gravacoes-por-exercicio (pré-requisito: rodar as
migrações em PostgreSQL). O PostgreSQL trunca identificador em 63
caracteres; dois nomes iguais nos 63 primeiros virariam o MESMO nome no banco
e a segunda criação falharia — ou, pior, um DROP acertaria o objeto errado.
"""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
_NOME = re.compile(r"['\"]((?:fk|uq|ix|ck|pk|ux)_[a-z0-9_]+)['\"]")


def _nomes_declarados() -> set[str]:
    fontes = list((RAIZ / "alembic" / "versions").glob("*.py"))
    fontes += list((RAIZ / "src" / "fluxocaixa" / "models").glob("*.py"))
    return {m.group(1) for f in fontes for m in _NOME.finditer(f.read_text(encoding="utf-8"))}


def _nomes_da_convencao() -> set[str]:
    from sqlalchemy.sql.naming import _constraint_name_for_table

    from fluxocaixa.models.base import Base
    import fluxocaixa.models  # noqa: F401 - registra todos os models

    nomes = set()
    for tabela in Base.metadata.sorted_tables:
        for objeto in list(tabela.constraints) + list(tabela.indexes):
            nome = objeto.name
            if not isinstance(nome, str):
                nome = _constraint_name_for_table(objeto, tabela)
            if nome:
                nomes.add(str(nome))
    return nomes


def test_nenhum_par_colide_nos_primeiros_63_caracteres(app):
    from fluxocaixa.models.base import LIMITE_IDENTIFICADOR_POSTGRESQL as LIMITE

    vistos: dict[str, str] = {}
    colisoes = []
    for nome in sorted(_nomes_declarados() | _nomes_da_convencao()):
        truncado = nome[:LIMITE]
        if truncado in vistos and vistos[truncado] != nome:
            colisoes.append(f"{vistos[truncado]} × {nome}")
        vistos.setdefault(truncado, nome)
    assert not colisoes, "\n".join(colisoes)


def test_postgresql_tolera_nome_longo_e_sqlite_nao_muda():
    from fluxocaixa.models.base import _engine_kwargs, opcoes_de_identificador

    assert opcoes_de_identificador("postgresql+psycopg2://u:s@h/b") == {
        "max_identifier_length": 128, "label_length": 63}
    assert opcoes_de_identificador("sqlite:///x.db") == {}
    assert "max_identifier_length" not in _engine_kwargs("sqlite:///x.db")
