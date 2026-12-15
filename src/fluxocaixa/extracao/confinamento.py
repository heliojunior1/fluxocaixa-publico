"""Confinamento de destino dos conectores (spec extracao-configuravel R23).

ORIGEM ÚNICA das duas guardas — sistema de arquivos e rede. Nenhum conector
reimplementa: o motivo é histórico e concreto. Em `ftp_arquivo`, `padrao_nome`
tinha guarda anti-traversal E revalidação do nome formatado, enquanto
`diretorio`, poucas linhas abaixo, só checava `..` — e caminho absoluto passava.
Não foi desleixo; foi cada campo ganhando a guarda que parecia certa no momento
em que foi escrito, sem um lugar que respondesse "o que este conector pode
alcançar?". Este módulo é esse lugar.
"""
import ipaddress
import os
import re
import socket
import unicodedata
from urllib.parse import unquote, urlsplit

from ..config import BASE_DIR
from ..services.validacao import RegraNegocioError

VAR_RAIZ = "EXTRACAO_PASTA_RAIZ"
VAR_HOSTS_PERMITIDOS = "EXTRACAO_HOSTS_PERMITIDOS"

# Nomes de serviço de metadados de nuvem: resolvem para link-local e entregam
# credenciais de instância. Bloqueados por nome porque o cadastro costuma trazer
# o nome, não o IP.
_HOSTS_METADADOS = {
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
    "metadata",
}

# Nomes de loopback: resolvem para o próprio servidor sem passar pela checagem
# de IP literal (change endurecer-extracao, R48).
_HOSTS_LOOPBACK = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}

# Dialetos SQLAlchemy que apontam para arquivo local em vez de servidor.
_DIALETOS_ARQUIVO = ("sqlite",)

_ESQUEMAS_WEB = ("http", "https")
# 100.64.0.0/10 (RFC 6598): fora de `is_private`, mas é rede de provedor e
# abriga serviço de metadados de nuvem
_FAIXA_COMPARTILHADA = ipaddress.ip_network("100.64.0.0/10")

# Parâmetros aceitos na query da URL SQL, por dialeto (R48): o dialeto repassa
# a query INTEIRA ao driver — `?dsn=hostaddr=…`, `?unix_socket=`, `?local_infile=`
# levariam a conexão a outro destino ou abririam leitura de arquivo.
_PARAMETROS_SQL = {
    "postgresql": {"sslmode", "connect_timeout", "application_name", "target_session_attrs"},
    "mysql": {"charset", "connect_timeout", "ssl_mode"},
    "mariadb": {"charset", "connect_timeout", "ssl_mode"},
    "oracle": {"service_name", "encoding", "nencoding"},
    "sqlite": {"mode", "uri"},
}
_PLACEHOLDER = re.compile(r"^\$\{[^}]*\}$")

# Seam de teste: resolução de nomes (R49). Os testes trocam por um resolvedor
# fixo; em produção é o do sistema.
_RESOLVER = socket.getaddrinfo


def raiz_pasta_local() -> str:
    """Raiz sob a qual todo caminho local de extração deve estar.

    Default dentro de `instance/` — seguro por construção; instalação que
    guarde os arquivos em outro lugar declara a raiz no ambiente.
    """
    configurada = os.getenv(VAR_RAIZ)
    if configurada:
        return os.path.realpath(configurada)
    return os.path.realpath(os.path.join(BASE_DIR, "instance", "extracao"))


def hosts_permitidos() -> set[str]:
    """Hosts internos autorizados explicitamente pela instalação.

    Extrair de host interno é o caso de uso PRINCIPAL de um órgão público (o
    ERP e o banco de referência vivem na intranet), então a saída não é
    proibir faixa privada — é exigir que a exceção seja declarada e auditável.
    """
    bruto = os.getenv(VAR_HOSTS_PERMITIDOS) or ""
    return {h.strip().lower() for h in bruto.split(",") if h.strip()}


def _sob_a_raiz(caminho_real: str, raiz: str) -> bool:
    try:
        return os.path.commonpath([caminho_real, raiz]) == raiz
    except ValueError:
        # drives diferentes no Windows — nunca está sob a raiz
        return False


def validar_diretorio_local(diretorio: str) -> str:
    """Devolve o caminho real do diretório, exigindo que esteja sob a raiz.

    Usa `realpath`, não inspeção textual: um symlink DENTRO da raiz apontando
    para `/etc` não contém `..` e passaria por qualquer checagem de string.
    """
    if not diretorio:
        raise RegraNegocioError("Informe o diretório da fonte.")
    raiz = raiz_pasta_local()
    real = os.path.realpath(diretorio)
    if not _sob_a_raiz(real, raiz):
        raise RegraNegocioError(
            f"O diretório da fonte deve estar dentro da raiz de extração "
            f"({raiz}). Mova os arquivos para lá ou ajuste {VAR_RAIZ}."
        )
    return real


def _como_ip(host: str):
    """Interpreta o host como endereço IP, incluindo as formas legadas.

    `ipaddress` é estrito e recusa `127.1`, `0x7f000001` e `2130706433` — mas
    navegadores, curl e a própria `socket` resolvem as três para 127.0.0.1.
    Aceitar só a forma canônica deixaria o bypass mais conhecido de fora.

    `inet_aton` é conversão textual pura; NÃO faz DNS (ver design D3 — resolver
    nome na validação seria TOCTOU e quebraria rede fechada).
    """
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        return ipaddress.ip_address(socket.inet_ntoa(socket.inet_aton(host)))
    except (OSError, ValueError):
        return None


def _ip_interno(host: str) -> bool:
    endereco = _como_ip(host)
    if endereco is None:
        return False
    if endereco.version == 6 and endereco.ipv4_mapped is not None:
        # ::ffff:127.0.0.1 é loopback disfarçado de IPv6
        endereco = endereco.ipv4_mapped
    return (
        endereco.is_loopback
        or endereco.is_private
        or endereco.is_link_local      # inclui 169.254.169.254 (metadados)
        or endereco.is_multicast
        or endereco.is_reserved
        or endereco.is_unspecified     # 0.0.0.0 alcança o loopback em vários SOs
        or endereco in _FAIXA_COMPARTILHADA  # 100.64/10: CGNAT e metadados de nuvem
    )


def _normalizar_host(host: str) -> str:
    """Forma canônica para comparar: percent-decoding, NFKC (ⓛocalhost,
    127。0。0。1) e IDNA — a mesma que o resolvedor vai usar."""
    texto = unicodedata.normalize("NFKC", unquote(host or "")).strip().strip("[]").lower()
    texto = texto.rstrip(".")
    try:
        return texto.encode("idna").decode("ascii")
    except UnicodeError:
        return texto


def validar_host_externo(host: str | None, *, campo: str = "host") -> str:
    """Recusa destino interno, salvo se declarado em `EXTRACAO_HOSTS_PERMITIDOS`."""
    if not host:
        raise RegraNegocioError(f"Informe o {campo} da fonte.")
    normalizado = _normalizar_host(host)
    if normalizado in hosts_permitidos():
        return host
    loopback = normalizado in _HOSTS_LOOPBACK or normalizado.endswith(".localhost")
    if loopback or normalizado in _HOSTS_METADADOS or _ip_interno(normalizado):
        raise RegraNegocioError(
            f"O {campo} aponta para um destino interno ({host}). "
            f"Se a extração é de um host da rede interna, declare-o em "
            f"{VAR_HOSTS_PERMITIDOS}."
        )
    return host


def validar_url_externa(url: str | None, *, campo: str = "url") -> str:
    """Valida uma URL de rede (API REST, token de OAuth): só http/https, sem
    usuário, query nem fragmento, e host fora da rede interna (R23, R48)."""
    if not url:
        raise RegraNegocioError(f"Informe a {campo} da fonte.")
    try:
        partes = urlsplit(url)
        partes.port  # porta inválida levanta aqui
    except ValueError:
        raise RegraNegocioError(f"A {campo} da fonte não é uma URL válida.") from None
    if partes.scheme.lower() not in _ESQUEMAS_WEB:
        raise RegraNegocioError(f"A {campo} da fonte deve usar http ou https.")
    if partes.username is not None or partes.password is not None or "@" in partes.netloc:
        raise RegraNegocioError(f"A {campo} da fonte não pode trazer usuário ou senha.")
    if partes.query or partes.fragment or url.rstrip().endswith(("?", "#")):
        raise RegraNegocioError(f"A {campo} da fonte não pode ter parâmetros nem fragmento.")
    if not partes.hostname:
        raise RegraNegocioError(f"A {campo} da fonte não contém host válido.")
    validar_host_externo(partes.hostname, campo=campo)
    return url


def hosts_da_url_sql(url) -> list[str]:
    """Hosts que a URL SQLAlchemy alcança: o da autoridade e os de `?host=` e
    `?hostaddr=` (o driver do PostgreSQL usa a query quando a autoridade não
    tem host)."""
    hosts = [url.host] if url.host else []
    for chave in ("host", "hostaddr"):
        valor = url.query.get(chave)
        for item in (valor if isinstance(valor, tuple) else (valor,)):
            hosts += [h.strip() for h in str(item or "").split(",") if h.strip()]
    return hosts


def host_permitido(host: str) -> bool:
    """Host declarado em `EXTRACAO_HOSTS_PERMITIDOS` (comparação normalizada)."""
    return _normalizar_host(host) in hosts_permitidos()


def resolver_host_validado(host: str, porta: int | None) -> str:
    """Resolve o nome e valida TODOS os endereços (R49): devolve o primeiro,
    para a conexão ir a ele sem nova resolução. Host permitido volta como
    está, sem resolver."""
    normalizado = _normalizar_host(host)
    if normalizado in hosts_permitidos():
        return host
    validar_host_externo(host)
    if _como_ip(normalizado) is not None:
        return normalizado
    try:
        enderecos = _RESOLVER(normalizado, porta, 0, socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise RegraNegocioError(f"O host {host} não foi resolvido.") from None
    ips = [e[4][0] for e in enderecos]
    if not ips:
        raise RegraNegocioError(f"O host {host} não foi resolvido.")
    for ip in ips:
        if _ip_interno(ip):  # `ipaddress` entende a zona IPv6 (fe80::1%en0)
            raise RegraNegocioError(
                f"O host {host} resolve para um destino interno. Se a extração é de "
                f"um host da rede interna, declare-o em {VAR_HOSTS_PERMITIDOS}.")
    return ips[0]


def validar_url_conexao(url: str | None) -> str:
    """Valida a URL SQLAlchemy de um banco externo (R23, R48).

    Dialeto de arquivo (SQLite) é leitura de arquivo local com outra roupa —
    obedece ao MESMO confinamento do sistema de arquivos, senão fecharíamos a
    porta da frente e deixaríamos a dos fundos aberta. Dialeto de servidor
    passa por todos os hosts que a URL alcança (`make_url`, não `urlsplit`: o
    host pode vir na query); sem host ou com socket local é recusado.
    Referência `${...}` é validada depois de resolvida (R47).
    """
    if not url:
        raise RegraNegocioError("Informe a URL de conexão da fonte.")
    if _PLACEHOLDER.match(url.strip()):
        return url
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import ArgumentError

    try:
        partes = make_url(url)
    except (ArgumentError, ValueError):
        raise RegraNegocioError("URL de conexão inválida.") from None
    dialeto = partes.get_backend_name().lower()
    permitidos = _PARAMETROS_SQL.get(dialeto, set())
    fora = sorted(set(partes.query) - permitidos)
    if fora:
        raise RegraNegocioError(
            f"Parâmetro não permitido na URL de conexão: {', '.join(fora)} "
            f"(aceitos para {dialeto}: {', '.join(sorted(permitidos)) or 'nenhum'}).")

    if dialeto in _DIALETOS_ARQUIVO:
        caminho = partes.database or ""
        if not caminho or caminho == ":memory:":
            return url
        validar_diretorio_local(os.path.dirname(os.path.abspath(caminho)) or ".")
        return url

    hosts = hosts_da_url_sql(partes)
    if not hosts:
        raise RegraNegocioError("Informe o host na URL de conexão.")
    for host in hosts:
        if host.startswith("/"):
            raise RegraNegocioError("A URL de conexão não pode apontar para um socket local.")
        if "," in host or (":" in host.strip("[]") and _como_ip(host.strip("[]")) is None):
            raise RegraNegocioError("Informe um único host na URL de conexão.")
        validar_host_externo(host, campo="URL de conexão")
    return url


__all__ = [
    "VAR_HOSTS_PERMITIDOS",
    "VAR_RAIZ",
    "hosts_da_url_sql",
    "hosts_permitidos",
    "raiz_pasta_local",
    "resolver_host_validado",
    "validar_diretorio_local",
    "validar_host_externo",
    "validar_url_conexao",
    "validar_url_externa",
]
