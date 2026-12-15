"""Resolução de credenciais por referência de ambiente (spec R7, design D6).

Campos marcados como secretos no `schema_config` do conector
(`json_schema_extra={"secreto": True}`) aceitam o placeholder
`${NOME_DA_VARIAVEL}`. A resolução acontece numa CÓPIA do config, apenas no
momento da execução/teste de conexão — o valor resolvido nunca é persistido,
logado ou retornado por API. Mensagens de erro citam somente o NOME da
variável, nunca valores.

Só variáveis com o prefixo `EXTRACAO_CRED_` podem ser referenciadas
(extracao-configuravel R7, change endurecer-extracao): lista de permissão por
construção. Sem ela, quem mantém fonte apontava `${SECRET_KEY}` como token de
uma API própria e recebia a chave de sessão da aplicação.
"""
import os
import re

from pydantic import BaseModel

from ..services.validacao import RegraNegocioError

_PLACEHOLDER = re.compile(r"^\$\{([A-Z][A-Z0-9_]*)\}$")
# qualquer coisa com cara de referência, para a recusa não depender do formato
_REFERENCIA = re.compile(r"^\$\{(.*)\}$")
PREFIXO = "EXTRACAO_CRED_"


def msg_fora_do_prefixo(nome: str, campo: str) -> str:
    return (f"A variável '{nome}' não pode ser referenciada no campo '{campo}': use uma "
            f"variável com o prefixo {PREFIXO} (ex.: ${{{PREFIXO}{nome}}}).")


def _nome_permitido(valor: str, campo: str) -> str | None:
    """Nome da variável referenciada (com o prefixo), `None` se o valor é
    literal; recusa referência fora do prefixo."""
    m = _REFERENCIA.match(valor.strip())
    if not m:
        return None
    nome = m.group(1)
    if not (_PLACEHOLDER.match(valor.strip()) and nome.startswith(PREFIXO) and len(nome) > len(PREFIXO)):
        raise RegraNegocioError(msg_fora_do_prefixo(nome, campo))
    return nome


def validar_referencias(config: dict, schema: type[BaseModel]) -> None:
    """Recusa, nos campos secretos, referência a variável fora do prefixo."""
    for campo in sorted(campos_secretos(schema)):
        valor = (config or {}).get(campo)
        if isinstance(valor, str):
            _nome_permitido(valor, campo)


def campos_secretos(schema: type[BaseModel]) -> set[str]:
    """Nomes dos campos marcados com `json_schema_extra={"secreto": True}`."""
    secretos = set()
    for nome, campo in schema.model_fields.items():
        extra = campo.json_schema_extra
        if isinstance(extra, dict) and extra.get("secreto"):
            secretos.add(nome)
    return secretos


def resolver_config(config: dict, schema: type[BaseModel]) -> dict:
    """Devolve uma cópia do config com os `${VAR}` dos campos secretos resolvidos."""
    resolvido = dict(config)
    for campo in campos_secretos(schema):
        valor = resolvido.get(campo)
        if not isinstance(valor, str):
            continue
        nome_var = _nome_permitido(valor, campo)
        if nome_var is None:
            continue  # valor literal (ex.: ambiente de teste) — segue como está
        valor_env = os.environ.get(nome_var)
        if valor_env is None:
            raise RegraNegocioError(
                f"Variável de ambiente '{nome_var}' não definida "
                f"(referenciada no campo '{campo}' da fonte)"
            )
        resolvido[campo] = valor_env
    return resolvido
