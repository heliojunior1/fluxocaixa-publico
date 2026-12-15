"""Catálogo embutido de bancos (saldo-por-fundo R27 — change filtrar-e-paginar-listagem-de-saldos).

Só rótulo de exibição: nomes públicos pelos códigos de compensação. Não há
cadastro de bancos — as opções do filtro saem das contas cadastradas e o
código desconhecido vira "Banco NNN".
"""

BANCOS = {
    "001": "Banco do Brasil",
    "003": "Banco da Amazônia",
    "004": "Banco do Nordeste",
    "021": "Banestes",
    "033": "Santander",
    "037": "Banpará",
    "041": "Banrisul",
    "047": "Banese",
    "070": "BRB",
    "077": "Banco Inter",
    "104": "Caixa Econômica Federal",
    "237": "Bradesco",
    "260": "Nu Pagamentos",
    "341": "Itaú Unibanco",
    "748": "Sicredi",
    "756": "Sicoob",
}


def normalizar(codigo: str | None) -> str:
    """Código só para o rótulo: com três dígitos (`1` e `001` são o mesmo banco)."""
    codigo = (codigo or "").strip()
    return codigo.zfill(3) if codigo.isdigit() else codigo


def nome_do_banco(codigo: str | None) -> str:
    codigo = normalizar(codigo)
    if not codigo:
        return "Banco não informado"
    return BANCOS.get(codigo, f"Banco {codigo}")


def rotulo_do_banco(codigo: str | None) -> str:
    """"001 — Banco do Brasil"; desconhecido "Banco 999"."""
    normal = normalizar(codigo)
    nome = nome_do_banco(codigo)
    return f"{normal} — {nome}" if normal in BANCOS else nome
