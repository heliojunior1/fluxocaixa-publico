"""Limpeza de texto livre vindo da origem (relatorios R30).

O texto da linha de staging (observação, histórico, documento) vem cru da
origem e pode ter caracteres de controle. Limpa NA LEITURA (a staging é a
área bruta de pouso; as regras a consultam como veio). ⚠️ O texto pode ter
dado pessoal: nunca vai para log nem para mensagem de exceção.
"""
import unicodedata


def limpar_controle(valor) -> str | None:
    """Controle (Cc), formatação invisível (Cf, ex.: inversão de direção) e
    surrogate isolado (Cs, que derrubaria o JSON) viram espaço; apara; vazio
    vira `None`."""
    if valor is None:
        return None
    texto = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Cs") else c
                    for c in str(valor)).strip()
    return texto or None
