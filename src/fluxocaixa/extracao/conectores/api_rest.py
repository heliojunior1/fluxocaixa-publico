"""Conector de API REST configurável (spec R19).

Genérico e parametrizável: para cada conta da lista, resolve o `path_template`
e faz **apenas GET** na API, mapeando a resposta JSON pelo `json_layout`
(mapeamento pontilhado — R20). Autenticação OAUTH2/BEARER/BASIC; retry em 429,
renovação de token 1x em 401; só posição corrente (snapshot único). Uma API bancária
de saldos de fundos por conta é o caso de uso típico.

Transporte: `httpx` direto (sem proxy corporativo). Nos testes, um
`httpx.MockTransport` é injetado por `_TRANSPORT_TESTE` (seam de teste). Fora
dos testes, `TransporteConfinado` resolve o nome, valida todos os endereços e
envia ao endereço validado (R49) — nome que resolve para a rede interna não
recebe a requisição, nem por troca de DNS entre a validação e a conexão.
"""
import time
from base64 import b64encode
from string import Formatter
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..conector import ErroLinha, Janela, ResultadoTeste
from ..mapeamento_json import _DESTINOS_CRUS, LayoutApiRest, itens, mapear_item, tem_lista

AUTH_OAUTH2 = "OAUTH2"
AUTH_BEARER = "BEARER"
AUTH_BASIC = "BASIC"

_BACKOFFS = [2, 4, 8]           # 3 tentativas em 429
_PLACEHOLDERS_OK = {"agencia", "conta"}

# Seam de teste: quando definido, o cliente HTTP usa este transport.
_TRANSPORT_TESTE = None


class ContaAlvo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agencia: str
    conta: str


class ConfigApiRest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url_base: str
    path_template: str
    cod_banco: str
    autenticacao: str
    contas: list[ContaAlvo]
    timeout: int = 30
    # OAUTH2
    token_url: str | None = None
    client_id: str | None = None
    client_secret: str | None = Field(default=None, json_schema_extra={"secreto": True})
    scope: str | None = None
    # BEARER
    token: str | None = Field(default=None, json_schema_extra={"secreto": True})
    # BASIC
    usuario: str | None = None
    senha: str | None = Field(default=None, json_schema_extra={"secreto": True})

    @field_validator("autenticacao")
    @classmethod
    def _auth_valida(cls, v: str) -> str:
        if v not in (AUTH_OAUTH2, AUTH_BEARER, AUTH_BASIC):
            raise ValueError("autenticacao deve ser OAUTH2, BEARER ou BASIC")
        return v

    @field_validator("url_base", "token_url")
    @classmethod
    def _destino_confinado(cls, v: str | None) -> str | None:
        """Confina o destino (R23) — inclui a URL do token, não só a base.

        Deixar `token_url` de fora daria SSRF pela porta da autenticação: ela é
        chamada antes de qualquer coisa, e com credenciais.
        """
        if v:
            from ..confinamento import validar_url_externa

            validar_url_externa(v)
        return v

    @field_validator("path_template")
    @classmethod
    def _path_valido(cls, v: str) -> str:
        """Caminho RELATIVO à base (R48): começa por `/`, sem `..`, esquema,
        `@` nem barra invertida — senão o texto concatenado troca o host — e
        só os marcadores `{agencia}`/`{conta}`, sem atributo, índice ou
        formato (`{agencia.__class__}` leria o objeto)."""
        if not v.startswith("/") or v.startswith("//"):
            raise ValueError("path_template deve começar por '/' (caminho relativo à url_base)")
        if any(proibido in v for proibido in ("..", "://", "@", "\\")):
            raise ValueError("path_template não pode conter '..', esquema, '@' nem '\\'")
        try:
            partes = list(Formatter().parse(v))
        except ValueError:
            raise ValueError("path_template com chaves malformadas") from None
        for _texto, nome, formato, conversao in partes:
            if nome is None:
                continue
            if nome not in _PLACEHOLDERS_OK or formato or conversao:
                raise ValueError(
                    f"marcador '{{{nome}}}' não suportado: use só {{agencia}} e {{conta}}"
                )
        return v


class TransporteConfinado(httpx.BaseTransport):
    """Envia cada requisição ao endereço validado do host (R49): resolve,
    recusa se QUALQUER endereço for interno e reescreve a URL para o IP,
    mantendo `Host` e o nome do TLS (`sni_hostname`)."""

    def __init__(self, interno: httpx.BaseTransport | None = None,
                 proxies: dict | None = None):
        self._interno = interno or httpx.HTTPTransport()
        self._proxies = proxies if proxies is not None else _proxies_do_ambiente()
        self._por_proxy: dict[str, httpx.BaseTransport] = {}

    def _proxy_para(self, url: httpx.URL) -> str | None:
        from urllib.request import proxy_bypass

        proxy = self._proxies.get(url.scheme)
        if not proxy or proxy_bypass(url.host):
            return None
        return proxy

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        from ..confinamento import resolver_host_validado

        from ..confinamento import host_permitido, validar_host_externo

        host = request.url.host
        proxy = None if host_permitido(host) else self._proxy_para(request.url)
        if proxy:
            # pelo proxy corporativo (HTTP(S)_PROXY): quem resolve e conecta é
            # o proxy, então aqui só a forma estática (loopback, metadados, IP
            # interno); o confinamento do destino passa a ser a ACL do proxy
            validar_host_externo(host)
            if proxy not in self._por_proxy:
                self._por_proxy[proxy] = httpx.HTTPTransport(proxy=proxy)
            return self._por_proxy[proxy].handle_request(request)
        ip = resolver_host_validado(host, request.url.port or (443 if request.url.scheme == "https" else 80))
        if ip != host:
            request.headers["Host"] = request.url.netloc.decode("ascii").rsplit("@", 1)[-1]
            request.extensions = {**request.extensions, "sni_hostname": host}
            request.url = request.url.copy_with(host=ip)
        return self._interno.handle_request(request)

    def close(self) -> None:
        self._interno.close()
        for transporte in self._por_proxy.values():
            transporte.close()


def _proxies_do_ambiente() -> dict:
    """`HTTP_PROXY`/`HTTPS_PROXY` do ambiente, como o httpx faria sozinho (o
    transporte próprio desliga a leitura automática); `NO_PROXY` é honrado
    por `proxy_bypass`."""
    from urllib.request import getproxies

    return {k: v for k, v in getproxies().items() if k in ("http", "https")}


def _cliente(config: dict) -> httpx.Client:
    kwargs = {"timeout": config.get("timeout", 30), "follow_redirects": False}
    kwargs["transport"] = _TRANSPORT_TESTE if _TRANSPORT_TESTE is not None else TransporteConfinado()
    return httpx.Client(**kwargs)


def _url_da_conta(config: dict, agencia: str, conta: str) -> str:
    """URL da conta (R48): valores codificados para caminho e destino final
    com o MESMO esquema, host e porta da `url_base`."""
    from ...services.validacao import RegraNegocioError

    base = config["url_base"].rstrip("/")
    caminho = config["path_template"].format(
        agencia=quote(str(agencia), safe=""), conta=quote(str(conta), safe=""))
    url = base + caminho
    try:
        final, origem = httpx.URL(url), httpx.URL(base)
    except httpx.InvalidURL:
        raise RegraNegocioError("A URL da conta é inválida.") from None
    if (final.scheme, final.host, final.port) != (origem.scheme, origem.host, origem.port) \
            or final.userinfo:
        raise RegraNegocioError("O caminho da fonte desvia para outro destino.")
    return url


def _autenticar(cliente: httpx.Client, config: dict) -> str | None:
    """Devolve o Bearer token (OAUTH2/BEARER) ou None (BASIC usa header próprio)."""
    modo = config["autenticacao"]
    if modo == AUTH_BEARER:
        return config.get("token")
    if modo == AUTH_OAUTH2:
        cred = f"{config.get('client_id', '')}:{config.get('client_secret', '')}".encode()
        headers = {
            "Authorization": "Basic " + b64encode(cred).decode(),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        body = "grant_type=client_credentials"
        if config.get("scope"):
            body += f"&scope={config['scope']}"
        resp = cliente.post(config["token_url"], content=body, headers=headers)
        if resp.status_code != 200:
            raise RuntimeError(f"OAuth falhou: HTTP {resp.status_code}")
        return resp.json()["access_token"]
    return None  # BASIC


def _headers(config: dict, token: str | None) -> dict:
    if config["autenticacao"] == AUTH_BASIC:
        cred = f"{config.get('usuario', '')}:{config.get('senha', '')}".encode()
        return {"Authorization": "Basic " + b64encode(cred).decode()}
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


def _get_saldo(cliente: httpx.Client, config: dict, url: str, token: str | None) -> dict:
    """GET com renovação de token 1x em 401 e backoff em 429. Só GET."""
    tentativa = 0
    renovou = False
    while True:
        resp = cliente.get(url, headers=_headers(config, token))
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code == 401 and not renovou and config["autenticacao"] == AUTH_OAUTH2:
            token = _autenticar(cliente, config)
            renovou = True
            continue
        if resp.status_code == 429 and tentativa < len(_BACKOFFS):
            time.sleep(_BACKOFFS[tentativa])
            tentativa += 1
            continue
        raise RuntimeError(f"GET {url} retornou HTTP {resp.status_code}")


class ConectorApiRest:
    tipo = "API_REST"
    layout_kind = "MAPEAMENTO"
    tem_historico = False  # extracao R35: posição corrente (sem alerta de janela)
    schema_config = ConfigApiRest
    schema_layout = LayoutApiRest

    def testar_conexao(self, config: dict) -> ResultadoTeste:
        try:
            with _cliente(config) as cliente:
                token = _autenticar(cliente, config)
            if config["autenticacao"] == AUTH_OAUTH2 and not token:
                return ResultadoTeste(ok=False, mensagem="Não foi possível obter token")
            return ResultadoTeste(ok=True, mensagem="Autenticação OK")
        except Exception as exc:  # falha de conexão é resultado, não crash
            return ResultadoTeste(ok=False, mensagem=str(exc))

    def extrair(self, config: dict, layout: dict | None, janela: Janela):
        layout = layout or {}
        lista_path = layout.get("lista_path")
        # extracao R36: layout de posição contábil (mapeia a fonte) traz a data
        # da posição por linha — não é snapshot
        posicao = any(isinstance(c, dict) and c.get("destino") == "cod_fonte"
                      for c in layout.get("campos", []))
        documentos = any(isinstance(c, dict) and c.get("destino") in _DESTINOS_CRUS
                         for c in layout.get("campos", []))
        with _cliente(config) as cliente:
            token = _autenticar(cliente, config)
            for alvo in config["contas"]:
                agencia, conta = alvo["agencia"], alvo["conta"]
                try:
                    url = _url_da_conta(config, agencia, conta)
                    resposta = _get_saldo(cliente, config, url, token)
                except Exception as exc:
                    yield ErroLinha(numero=0, arquivo=f"conta {conta}", mensagem=str(exc))
                    continue
                if documentos and not tem_lista(resposta, lista_path):
                    yield ErroLinha(numero=0, arquivo=f"conta {conta}",
                                    mensagem=f"a resposta não traz a lista '{lista_path}'")
                    continue
                for item in itens(resposta, lista_path):
                    linha = mapear_item(item, layout, cod_banco=config["cod_banco"],
                                        agencia=agencia, conta=conta)
                    # Snapshot: API não tem histórico → data = fim da janela
                    # (na carga de saldos o serviço aplica a defasagem da fonte —
                    # extracao R35); lançamento/anulação seguem como antes
                    if hasattr(linha, "val_saldo") and not posicao:
                        linha.dat_saldo = janela.data_fim
                    yield linha
        # Aviso (não-erro) quando a janela cobre mais de um dia
        if janela.data_fim != janela.data_inicio and not posicao:
            yield ErroLinha(
                numero=0, arquivo="", aviso=True,
                mensagem="API sem histórico — snapshot único na data final da janela "
                         "(menos a defasagem, na fonte de saldos)",
            )
