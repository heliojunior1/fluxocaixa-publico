"""Unitários do endurecimento da extração (extracao-configuravel R7, R47–R50).

Change: endurecer-extracao (CH-57). Funções puras sobre configuração, URL e
consulta: a bateria de formas maliciosas cabe aqui, mais barata que no BDD.

Import de `fluxocaixa` é TARDIO (convenção da suíte).
"""
import socket

import pytest

# ----------------------------------------------------------------- R7 prefixo


@pytest.mark.parametrize("nome", [
    "SECRET_KEY", "DATABASE_URL", "SMTP_SENHA", "SMTP_PASSWORD",
    "ADMIN_INITIAL_PASSWORD", "EXTRACAO_PASTA_RAIZ", "EXTRACAO_HOSTS_PERMITIDOS",
    "TOKEN_API_BANCO",
])
def test_variavel_fora_do_prefixo_e_recusada(nome, monkeypatch):
    from fluxocaixa.extracao.conectores.api_rest import ConfigApiRest
    from fluxocaixa.extracao.credenciais import validar_referencias
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.setenv(nome, "valor-sensivel")
    with pytest.raises(RegraNegocioError) as erro:
        validar_referencias({"token": "${" + nome + "}"}, ConfigApiRest)
    assert str(erro.value) == (
        f"A variável '{nome}' não pode ser referenciada no campo 'token': use uma "
        f"variável com o prefixo EXTRACAO_CRED_ (ex.: ${{EXTRACAO_CRED_{nome}}}).")
    assert "valor-sensivel" not in str(erro.value)


def test_variavel_com_prefixo_e_valor_literal_passam():
    from fluxocaixa.extracao.conectores.api_rest import ConfigApiRest
    from fluxocaixa.extracao.credenciais import validar_referencias

    validar_referencias({"token": "${EXTRACAO_CRED_TOKEN}", "senha": "literal"}, ConfigApiRest)
    validar_referencias({"token": None}, ConfigApiRest)


def test_campo_que_nao_e_secreto_nao_e_resolvido_nem_recusado():
    from fluxocaixa.extracao.conectores.api_rest import ConfigApiRest
    from fluxocaixa.extracao.credenciais import validar_referencias

    # `usuario` não é secreto: o texto fica como está (nunca é resolvido)
    validar_referencias({"usuario": "${SECRET_KEY}"}, ConfigApiRest)


def test_resolver_tambem_recusa_fora_do_prefixo(monkeypatch):
    from fluxocaixa.extracao.conectores.api_rest import ConfigApiRest
    from fluxocaixa.extracao.credenciais import resolver_config
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.setenv("SECRET_KEY", "x")
    with pytest.raises(RegraNegocioError, match="prefixo EXTRACAO_CRED_"):
        resolver_config({"token": "${SECRET_KEY}"}, ConfigApiRest)


def test_resolver_com_prefixo_entrega_o_valor(monkeypatch):
    from fluxocaixa.extracao.conectores.api_rest import ConfigApiRest
    from fluxocaixa.extracao.credenciais import resolver_config

    monkeypatch.setenv("EXTRACAO_CRED_TOKEN", "abc")
    original = {"token": "${EXTRACAO_CRED_TOKEN}"}
    assert resolver_config(original, ConfigApiRest)["token"] == "abc"
    assert original["token"] == "${EXTRACAO_CRED_TOKEN}"


# ----------------------------------------------------------------- R48 rede


@pytest.mark.parametrize("url", [
    "ftp://api.exemplo.test/x",
    "file:///etc/passwd",
    "gopher://api.exemplo.test",
    "https://usuario:senha@api.exemplo.test",
    "https://api.exemplo.test?x=1",
    "https://api.exemplo.test#frag",
    "http://localhost:8000",
    "http://LOCALHOST.",
    "http://app.localhost",
    "http://localhost.localdomain",
    "http://ip6-localhost",
])
def test_url_externa_recusa_esquema_credencial_e_loopback(url, monkeypatch):
    from fluxocaixa.extracao.confinamento import VAR_HOSTS_PERMITIDOS, validar_url_externa
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.delenv(VAR_HOSTS_PERMITIDOS, raising=False)
    with pytest.raises(RegraNegocioError):
        validar_url_externa(url)


def test_url_externa_https_aceita():
    from fluxocaixa.extracao.confinamento import validar_url_externa

    assert validar_url_externa("https://api.exemplo.test/v1") == "https://api.exemplo.test/v1"


def test_localhost_permitido_explicitamente_passa(monkeypatch):
    from fluxocaixa.extracao.confinamento import VAR_HOSTS_PERMITIDOS, validar_url_externa

    monkeypatch.setenv(VAR_HOSTS_PERMITIDOS, "localhost")
    validar_url_externa("http://localhost:8000")


@pytest.mark.parametrize("url", [
    "postgresql://u:p@/db?host=10.0.0.5",
    "postgresql://u:p@/db?host=api.exemplo.test,10.0.0.5",
    "postgresql://u:p@/db?hostaddr=127.0.0.1",
    "postgresql://u:p@/db?host=/var/run/postgresql",
    "postgresql://u:p@/db",
    "postgresql:///db",
    "mysql+pymysql://u:p@localhost/db",
    "oracle+oracledb://u:p@169.254.169.254:1521/?service_name=x",
])
def test_url_de_conexao_recusa_host_escondido_ou_ausente(url, monkeypatch):
    from fluxocaixa.extracao.confinamento import VAR_HOSTS_PERMITIDOS, validar_url_conexao
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.delenv(VAR_HOSTS_PERMITIDOS, raising=False)
    with pytest.raises(RegraNegocioError):
        validar_url_conexao(url)


def test_url_de_conexao_externa_e_placeholder_passam():
    from fluxocaixa.extracao.confinamento import validar_url_conexao

    validar_url_conexao("postgresql://u:p@banco.exemplo.test:5432/db")
    validar_url_conexao("${EXTRACAO_CRED_URL_ERP}")  # revalidada depois de resolvida (R47)


def test_url_de_conexao_invalida_nao_expoe_a_senha():
    from fluxocaixa.extracao.confinamento import validar_url_conexao
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as erro:
        validar_url_conexao("isso não é url :senha-secreta@")
    assert "senha-secreta" not in str(erro.value)


# ----------------------------------------------------------------- R48 API


@pytest.mark.parametrize("caminho", [
    "@outro.host/x", "//outro.host/x", "sem-barra/{conta}", "/a/../b", "/x://y",
    "/a\\b", "/c/{agencia.__class__}", "/c/{agencia[0]}", "/c/{conta!r}",
    "/c/{conta:>10}", "/c/{senha}", "/c/{}",
])
def test_path_template_inseguro_e_recusado(caminho):
    from pydantic import ValidationError

    from fluxocaixa.extracao.conectores.api_rest import ConfigApiRest

    with pytest.raises(ValidationError):
        ConfigApiRest.model_validate({
            "url_base": "https://api.exemplo.test", "path_template": caminho,
            "cod_banco": "001", "autenticacao": "BEARER", "contas": [],
        })


def test_path_template_valido_passa():
    from fluxocaixa.extracao.conectores.api_rest import ConfigApiRest

    ConfigApiRest.model_validate({
        "url_base": "https://api.exemplo.test", "path_template": "/contas/{agencia}/{conta}/saldos",
        "cod_banco": "001", "autenticacao": "BEARER", "contas": [],
    })


def test_url_da_conta_codifica_valores_e_mantem_o_host():
    from fluxocaixa.extracao.conectores.api_rest import _url_da_conta

    config = {"url_base": "https://api.exemplo.test/v1/", "path_template": "/c/{agencia}/{conta}"}
    url = _url_da_conta(config, "0001", "../x?y=1#z")
    assert url == "https://api.exemplo.test/v1/c/0001/..%2Fx%3Fy%3D1%23z"


def test_url_da_conta_recusa_destino_diferente_da_base():
    from fluxocaixa.extracao.conectores.api_rest import _url_da_conta
    from fluxocaixa.services.validacao import RegraNegocioError

    # base sem barra final + caminho com @ (defesa em profundidade: o
    # validador já recusa, mas config antiga gravada não passou por ele)
    config = {"url_base": "https://api.exemplo.test", "path_template": "@evil.test/{conta}"}
    with pytest.raises(RegraNegocioError):
        _url_da_conta(config, "1", "2")


# ----------------------------------------------------------------- R49 DNS


def _resolvedor(*enderecos):
    def resolver(host, porta, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (e, porta)) for e in enderecos]
    return resolver


def test_nome_que_resolve_para_interno_e_recusado(monkeypatch):
    from fluxocaixa.extracao import confinamento
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setattr(confinamento, "_RESOLVER", _resolvedor("93.184.216.34", "127.0.0.1"))
    with pytest.raises(RegraNegocioError, match="destino interno"):
        confinamento.resolver_host_validado("api.exemplo.test", 443)


def test_nome_publico_devolve_o_endereco_validado(monkeypatch):
    from fluxocaixa.extracao import confinamento

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setattr(confinamento, "_RESOLVER", _resolvedor("93.184.216.34"))
    assert confinamento.resolver_host_validado("api.exemplo.test", 443) == "93.184.216.34"


def test_host_permitido_nao_e_resolvido(monkeypatch):
    from fluxocaixa.extracao import confinamento

    monkeypatch.setenv(confinamento.VAR_HOSTS_PERMITIDOS, "erp.intranet")

    def nao_chamar(*a, **k):
        raise AssertionError("não deveria resolver")

    monkeypatch.setattr(confinamento, "_RESOLVER", nao_chamar)
    assert confinamento.resolver_host_validado("erp.intranet", 443) == "erp.intranet"


def test_nome_sem_resolucao_e_erro_de_negocio(monkeypatch):
    from fluxocaixa.extracao import confinamento
    from fluxocaixa.services.validacao import RegraNegocioError

    def falha(*a, **k):
        raise socket.gaierror("sem nome")

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setattr(confinamento, "_RESOLVER", falha)
    with pytest.raises(RegraNegocioError, match="não foi resolvido"):
        confinamento.resolver_host_validado("nao-existe.exemplo.test", 443)


def test_transporte_confinado_envia_ao_ip_validado_com_host_original(monkeypatch):
    import httpx

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores.api_rest import TransporteConfinado

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setattr(confinamento, "_RESOLVER", _resolvedor("93.184.216.34"))
    vistos = []

    def responder(request):
        vistos.append(request)
        return httpx.Response(200, json={"ok": True})

    transporte = TransporteConfinado(interno=httpx.MockTransport(responder))
    with httpx.Client(transport=transporte) as cliente:
        assert cliente.get("https://api.exemplo.test/v1/x?a=1").json() == {"ok": True}
    requisicao = vistos[0]
    assert requisicao.url.host == "93.184.216.34"
    assert requisicao.url.path == "/v1/x" and requisicao.url.query == b"a=1"
    assert requisicao.headers["Host"] == "api.exemplo.test"
    assert requisicao.extensions["sni_hostname"] == "api.exemplo.test"


def test_transporte_confinado_recusa_rebinding_para_interno(monkeypatch):
    import httpx

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores.api_rest import TransporteConfinado
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setattr(confinamento, "_RESOLVER", _resolvedor("169.254.169.254"))
    transporte = TransporteConfinado(interno=httpx.MockTransport(lambda r: httpx.Response(200)))
    with httpx.Client(transport=transporte) as cliente, pytest.raises(RegraNegocioError):
        cliente.get("http://api.exemplo.test/x")


# ----------------------------------------------------------------- R50 SQL


@pytest.mark.parametrize("query", [
    "SELECT 1; DROP TABLE x",
    "SELECT 1;\nSELECT 2",
    "WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x",
    "WITH x AS (UPDATE t SET a = 1 RETURNING *) SELECT * FROM x",
    "SELECT * INTO nova FROM t",
    "SELECT 1 /* ; */ ; INSERT INTO t VALUES (1)",
    "SELECT $$x$$",
    "select pg_sleep(1); copy t to '/tmp/x'",
    "SELECT 1 FROM t FOR UPDATE; LOCK TABLE t",
    "DELETE FROM t",
    "PRAGMA writable_schema = 1",
])
def test_consulta_que_escreve_ou_encadeia_e_recusada(query):
    from fluxocaixa.extracao.conectores.banco_sql import consulta_somente_leitura

    with pytest.raises(ValueError):
        consulta_somente_leitura(query)


@pytest.mark.parametrize("query", [
    "SELECT 'DELETE' AS acao, \"update\" FROM t",
    "-- carga\nSELECT * FROM t WHERE d BETWEEN :data_inicio AND :data_fim",
    "WITH base AS (SELECT 1 AS n) SELECT n FROM base;",
    "SELECT 'it''s' AS x",
])
def test_consulta_de_leitura_e_aceita(query):
    from fluxocaixa.extracao.conectores.banco_sql import consulta_somente_leitura

    assert consulta_somente_leitura(query) == query


def test_dialeto_sem_modo_somente_leitura_e_recusado():
    from pydantic import ValidationError

    from fluxocaixa.extracao.conectores.banco_sql import ConfigBancoSql

    with pytest.raises(ValidationError, match="somente leitura"):
        ConfigBancoSql.model_validate({
            "url_conexao": "mssql+pyodbc://u:p@banco.exemplo.test/db",
            "query": "SELECT 1", "cod_banco": "001"})


@pytest.mark.parametrize("valor", [0, 3601, -5])
def test_timeout_fora_da_faixa_e_recusado(valor):
    from pydantic import ValidationError

    from fluxocaixa.extracao.conectores.banco_sql import ConfigBancoSql

    with pytest.raises(ValidationError):
        ConfigBancoSql.model_validate({
            "url_conexao": "sqlite:///:memory:", "query": "SELECT 1", "cod_banco": "001",
            "timeout_segundos": valor})


def test_timeout_padrao_e_300():
    from fluxocaixa.extracao.conectores.banco_sql import ConfigBancoSql

    config = ConfigBancoSql.model_validate(
        {"url_conexao": "sqlite:///:memory:", "query": "SELECT 1", "cod_banco": "001"})
    assert config.timeout_segundos == 300


def _banco_sqlite(tmp_path, monkeypatch):
    import sqlite3

    from fluxocaixa.extracao import confinamento

    monkeypatch.setenv(confinamento.VAR_RAIZ, str(tmp_path))
    caminho = tmp_path / "origem.db"
    con = sqlite3.connect(caminho)
    con.execute("CREATE TABLE t (n INTEGER)")
    con.execute("INSERT INTO t VALUES (1)")
    con.commit()
    con.close()
    return caminho


def test_conexao_de_leitura_impede_escrita_no_sqlite(tmp_path, monkeypatch):
    import sqlalchemy as sa

    from fluxocaixa.extracao.conectores.banco_sql import conexao_leitura

    caminho = _banco_sqlite(tmp_path, monkeypatch)
    config = {"url_conexao": f"sqlite:///{caminho}", "timeout_segundos": 30}
    with conexao_leitura(config) as conn:
        assert conn.execute(sa.text("SELECT n FROM t")).scalar() == 1
        with pytest.raises(sa.exc.OperationalError):
            conn.execute(sa.text("INSERT INTO t VALUES (2)"))
    import sqlite3

    assert sqlite3.connect(caminho).execute("SELECT count(*) FROM t").fetchone()[0] == 1


def test_consulta_que_passa_do_tempo_e_interrompida_no_sqlite(tmp_path, monkeypatch):
    import sqlalchemy as sa

    from fluxocaixa.extracao.conectores import banco_sql

    caminho = _banco_sqlite(tmp_path, monkeypatch)
    monkeypatch.setattr(banco_sql, "_PASSOS_DO_RELOGIO", 1)
    lenta = ("WITH RECURSIVE r(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM r) "
             "SELECT count(*) FROM r")
    config = {"url_conexao": f"sqlite:///{caminho}", "timeout_segundos": 1}
    with banco_sql.conexao_leitura(config) as conn, pytest.raises(sa.exc.OperationalError):
        conn.execute(sa.text(lenta)).scalar()


def test_teste_de_conexao_nao_expoe_url_nem_senha():
    from fluxocaixa.extracao.conectores.banco_sql import ConectorBancoSql

    resultado = ConectorBancoSql().testar_conexao(
        {"url_conexao": "postgresql+naoexiste://usuario:senha-secreta@banco.exemplo.test/db"})
    assert resultado.ok is False
    assert "senha-secreta" not in resultado.mensagem
    assert "usuario" not in resultado.mensagem


def test_falha_do_driver_vira_so_o_tipo(tmp_path, monkeypatch):
    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores.banco_sql import ConectorBancoSql

    monkeypatch.setenv(confinamento.VAR_RAIZ, str(tmp_path))
    resultado = ConectorBancoSql().testar_conexao(
        {"url_conexao": f"sqlite:///{tmp_path}/nao/existe/origem.db?mode=ro&uri=true"})
    assert resultado.ok is False
    assert resultado.mensagem == ("Falha ao conectar ao banco externo (OperationalError). "
                                  "Detalhe no log do servidor.")
    assert str(tmp_path) not in resultado.mensagem


def test_url_invalida_na_execucao_vira_mensagem_sem_a_url():
    from fluxocaixa.extracao.conectores.banco_sql import conexao_leitura
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as erro:
        with conexao_leitura({"url_conexao": "nao-e-url://u:senha-secreta@x"}):
            pass
    assert str(erro.value) == "URL de conexão inválida."


# ------------------------------------------- revisão da CH-57 (1ª rodada)


@pytest.mark.parametrize("query", [
    "SELECT $x$ ' $x$ ; COMMIT; DELETE FROM vitima; SELECT $x$ ' $x$",
    "SELECT E'\\'' ; COMMIT; DELETE FROM vitima; SELECT E'\\''",
    "SELECT 1 /* /* */ ' */ ; COMMIT; DROP TABLE t; -- '",
    "SELECT 'sem fim",
    "SELECT 1 /* sem fim",
    "SELECT 1 /*! INTO OUTFILE '/tmp/x' */",
    "SELECT 5--1 INTO OUTFILE '/tmp/x'",
    "SELECT 1 # '\n INTO OUTFILE '/tmp/x'",
    "SELECT `coluna` FROM t",
    "SELECT 1 -- x\r; COMMIT; BEGIN READ WRITE; DELETE FROM vitima; COMMIT",
    "SELECT 1 -- x\r DELETE FROM vitima",
    "SELECT 1 /*M! INTO OUTFILE '/tmp/x' */",
    "SELECT 1 /*m!100000 INTO OUTFILE '/tmp/x' */",
    "SELECT 5--\u00a0 INTO OUTFILE '/tmp/x' FROM (SELECT 1 AS \u00a0) t",
    "SELECT 5--\x1f INTO OUTFILE '/tmp/x'",
    "WITH FUNCTION f RETURN NUMBER IS BEGIN RETURN 1; END SELECT f, q'[ ' ]' FROM dual",
    "SELECT nq'[x]' FROM dual",
    "SELECT 'a;b' AS c",
    "SELECT * FROM t; -- comentário depois do ponto e vírgula",
    "SELECT 1 AS a\x00 FROM vitima",
    "SELECT 1\x0b FROM t",
])
def test_consulta_que_diverge_entre_dialetos_e_recusada(query):
    from fluxocaixa.extracao.conectores.banco_sql import consulta_somente_leitura

    with pytest.raises(ValueError):
        consulta_somente_leitura(query)


@pytest.mark.parametrize("url", [
    "postgresql://u:p@banco.exemplo.test:5432/db?dsn=hostaddr%3D127.0.0.1",
    "postgresql://u:p@banco.exemplo.test/db?service=x",
    "postgresql://u:p@banco.exemplo.test/db?options=-c%20x%3D1",
    "mysql+pymysql://u:p@banco.exemplo.test/db?unix_socket=/tmp/mysql.sock",
    "mysql+pymysql://u:p@banco.exemplo.test/db?local_infile=1",
    "mysql+pymysql://u:p@banco.exemplo.test/db?client_flag=65536",
    "oracle+oracledb://u:p@banco.exemplo.test:1521/?https_proxy=10.0.0.5",
    "postgresql://u:p@banco.exemplo.test,10.0.0.5/db",
])
def test_parametro_ou_host_fora_da_lista_e_recusado(url):
    from fluxocaixa.extracao.confinamento import validar_url_conexao
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError):
        validar_url_conexao(url)


def test_parametros_permitidos_passam():
    from fluxocaixa.extracao.confinamento import validar_url_conexao

    validar_url_conexao("postgresql://u:p@banco.exemplo.test/db?sslmode=require&connect_timeout=5")
    validar_url_conexao("oracle+oracledb://u:p@banco.exemplo.test:1521/?service_name=xe")


@pytest.mark.parametrize("host", [
    "100.100.100.200", "100.64.0.1", "ⓛocalhost", "127。0。0。1", "%31%32%37.0.0.1",
])
def test_faixa_compartilhada_e_formas_disfarcadas_sao_internas(host, monkeypatch):
    from fluxocaixa.extracao.confinamento import VAR_HOSTS_PERMITIDOS, validar_host_externo
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.delenv(VAR_HOSTS_PERMITIDOS, raising=False)
    with pytest.raises(RegraNegocioError):
        validar_host_externo(host)


def test_cliente_nao_segue_redirecionamento_e_usa_o_transporte_confinado(monkeypatch):
    from fluxocaixa.extracao.conectores import api_rest

    monkeypatch.setattr(api_rest, "_TRANSPORT_TESTE", None)
    with api_rest._cliente({"timeout": 5}) as cliente:
        assert cliente.follow_redirects is False
        assert isinstance(cliente._transport, api_rest.TransporteConfinado)


def test_host_permitido_nao_passa_pelo_proxy(monkeypatch):
    import httpx

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores.api_rest import TransporteConfinado

    monkeypatch.setenv(confinamento.VAR_HOSTS_PERMITIDOS, "erp.interno")
    direto = []
    transporte = TransporteConfinado(
        interno=httpx.MockTransport(lambda r: direto.append(r) or httpx.Response(200)),
        proxies={"http": "http://proxy.exemplo.test:3128"})
    transporte._por_proxy["http://proxy.exemplo.test:3128"] = httpx.MockTransport(
        lambda r: pytest.fail("host permitido não deveria ir ao proxy"))
    with httpx.Client(transport=transporte) as cliente:
        assert cliente.get("http://erp.interno/x").status_code == 200
    assert len(direto) == 1


def test_com_proxy_so_a_validacao_estatica_sem_resolver(monkeypatch):
    import httpx

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores.api_rest import TransporteConfinado
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)

    def sem_dns(*a, **k):
        raise AssertionError("com proxy, quem resolve é o proxy")

    monkeypatch.setattr(confinamento, "_RESOLVER", sem_dns)
    proxy = "http://proxy.exemplo.test:3128"
    vistos = []
    transporte = TransporteConfinado(interno=httpx.MockTransport(lambda r: httpx.Response(500)),
                                     proxies={"https": proxy})
    transporte._por_proxy[proxy] = httpx.MockTransport(lambda r: vistos.append(r) or httpx.Response(200))
    with httpx.Client(transport=transporte) as cliente:
        assert cliente.get("https://api.exemplo.test/x").status_code == 200
        with pytest.raises(RegraNegocioError):
            cliente.get("https://169.254.169.254/latest")
    assert len(vistos) == 1


def test_ftp_conecta_no_endereco_validado(monkeypatch):
    import ftplib

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores import ftp_arquivo

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setattr(confinamento, "_RESOLVER", _resolvedor("93.184.216.34"))
    conectados = []

    class _Ftp:
        def connect(self, host, port, timeout):
            conectados.append(host)
            raise OSError("parar aqui")

        def close(self):
            pass

    monkeypatch.setattr(ftplib, "FTP", _Ftp)
    with pytest.raises(OSError):
        ftp_arquivo._baixar_ftp({"host": "ftp.exemplo.test", "diretorio": "/"}, "x.csv")
    assert conectados == ["93.184.216.34"]


def test_ftp_com_nome_que_resolve_para_interno_nao_conecta(monkeypatch):
    import ftplib

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores import ftp_arquivo
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setattr(confinamento, "_RESOLVER", _resolvedor("127.0.0.1"))
    class _Ftp:
        def connect(self, *a, **k):
            pytest.fail("não deveria conectar")

        def close(self):
            pass

    monkeypatch.setattr(ftplib, "FTP", _Ftp)
    with pytest.raises(RegraNegocioError):
        ftp_arquivo._baixar_ftp({"host": "ftp.exemplo.test", "diretorio": "/"}, "x.csv")


def test_mensagem_de_totais_nao_ecoa_o_dado_da_origem():
    from fluxocaixa.extracao.conectores.banco_sql import data_do_periodo

    with pytest.raises(ValueError) as erro:
        data_do_periodo("root:x:0:0:segredo")
    assert "segredo" not in str(erro.value)


# ------------------------------------------- mutação (fechamento da CH-57)


def test_resolvedor_recebe_nome_normalizado_porta_e_tipo(monkeypatch):
    from fluxocaixa.extracao import confinamento

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    chamadas = []

    def resolver(*args):
        chamadas.append(args)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 8443))]

    monkeypatch.setattr(confinamento, "_RESOLVER", resolver)
    confinamento.resolver_host_validado("API.Exemplo.Test.", 8443)
    assert chamadas == [("api.exemplo.test", 8443, 0, socket.SOCK_STREAM)]


@pytest.mark.parametrize("resposta", [[], socket.gaierror("x")])
def test_nome_sem_endereco_tem_mensagem_exata(monkeypatch, resposta):
    from fluxocaixa.extracao import confinamento
    from fluxocaixa.services.validacao import RegraNegocioError

    def resolver(*a):
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setattr(confinamento, "_RESOLVER", resolver)
    with pytest.raises(RegraNegocioError) as erro:
        confinamento.resolver_host_validado("sem.exemplo.test", 443)
    assert str(erro.value) == "O host sem.exemplo.test não foi resolvido."


def test_endereco_ipv6_com_zona_interno_e_recusado(monkeypatch):
    from fluxocaixa.extracao import confinamento
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setattr(confinamento, "_RESOLVER", lambda *a: [
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("fe80::1%en0", 443, 0, 4))])
    with pytest.raises(RegraNegocioError, match="destino interno"):
        confinamento.resolver_host_validado("api.exemplo.test", 443)


@pytest.mark.parametrize("url, porta", [
    ("https://api.exemplo.test/x", 443), ("http://api.exemplo.test/x", 80),
    ("https://api.exemplo.test:8443/x", 8443),
])
def test_transporte_resolve_com_a_porta_do_esquema(monkeypatch, url, porta):
    import httpx

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores.api_rest import TransporteConfinado

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    portas = []
    monkeypatch.setattr(confinamento, "_RESOLVER", lambda h, p, *a: portas.append(p) or [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", p))])
    transporte = TransporteConfinado(interno=httpx.MockTransport(lambda r: httpx.Response(200)), proxies={})
    with httpx.Client(transport=transporte) as cliente:
        cliente.get(url)
    assert portas == [porta]


def test_transporte_do_proxy_e_criado_com_o_endereco_do_proxy(monkeypatch):
    import httpx

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores import api_rest

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    criados = []

    class _Http:
        def __init__(self, proxy=None):
            criados.append(proxy)

        def handle_request(self, request):
            return httpx.Response(200)

        def close(self):
            pass

    monkeypatch.setattr(api_rest.httpx, "HTTPTransport", _Http)
    transporte = api_rest.TransporteConfinado(interno=httpx.MockTransport(lambda r: httpx.Response(500)),
                                              proxies={"https": "http://proxy.exemplo.test:3128"})
    with httpx.Client(transport=transporte) as cliente:
        assert cliente.get("https://api.exemplo.test/a").status_code == 200
        assert cliente.get("https://api.exemplo.test/b").status_code == 200
    assert criados == ["http://proxy.exemplo.test:3128"]  # um por proxy, reaproveitado


def test_no_proxy_leva_ao_caminho_direto(monkeypatch):
    import httpx

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores.api_rest import TransporteConfinado

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    monkeypatch.setenv("no_proxy", "api.exemplo.test")
    monkeypatch.setattr(confinamento, "_RESOLVER", lambda *a: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))])
    direto = []
    transporte = TransporteConfinado(interno=httpx.MockTransport(lambda r: direto.append(r) or httpx.Response(200)),
                                     proxies={"https": "http://proxy.exemplo.test:3128"})
    with httpx.Client(transport=transporte) as cliente:
        cliente.get("https://api.exemplo.test/x")
    assert direto[0].url.host == "93.184.216.34"


def test_proxies_do_ambiente_so_http_e_https(monkeypatch):
    import urllib.request

    from fluxocaixa.extracao.conectores import api_rest

    monkeypatch.setattr(urllib.request, "getproxies", lambda: {
        "http": "http://p1.test:1", "https": "http://p2.test:2", "ftp": "http://p3.test:3"})
    assert api_rest._proxies_do_ambiente() == {"http": "http://p1.test:1", "https": "http://p2.test:2"}


def test_cliente_usa_o_timeout_da_config_e_o_transporte_de_teste(monkeypatch):
    import httpx

    from fluxocaixa.extracao.conectores import api_rest

    falso = httpx.MockTransport(lambda r: httpx.Response(200))
    monkeypatch.setattr(api_rest, "_TRANSPORT_TESTE", falso)
    with api_rest._cliente({"timeout": 7}) as cliente:
        assert cliente.timeout == httpx.Timeout(7)
        assert cliente._transport is falso
    monkeypatch.setattr(api_rest, "_TRANSPORT_TESTE", None)
    with api_rest._cliente({}) as cliente:
        assert cliente.timeout == httpx.Timeout(30)


def test_url_da_conta_codifica_a_barra_da_agencia_e_tira_so_barras_da_base():
    from fluxocaixa.extracao.conectores.api_rest import _url_da_conta

    config = {"url_base": "https://api.exemplo.test/vX/", "path_template": "/c/{agencia}/{conta}"}
    assert _url_da_conta(config, "00/01", "2") == "https://api.exemplo.test/vX/c/00%2F01/2"


@pytest.mark.parametrize("config, mensagem", [
    ({"url_base": "https://api.exemplo.test", "path_template": ".outro.test/{conta}"},
     "O caminho da fonte desvia para outro destino."),
    ({"url_base": "https://api.exemplo.test:abc", "path_template": "/c/{conta}"},
     "A URL da conta é inválida."),
])
def test_url_da_conta_mensagens(config, mensagem):
    from fluxocaixa.extracao.conectores.api_rest import _url_da_conta
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as erro:
        _url_da_conta(config, "1", "2")
    assert str(erro.value) == mensagem


def test_engine_valida_host_e_porta_so_em_dialeto_de_servidor(monkeypatch, tmp_path):
    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores import banco_sql
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.delenv(confinamento.VAR_HOSTS_PERMITIDOS, raising=False)
    chamadas = []
    monkeypatch.setattr(confinamento, "_RESOLVER", lambda *a: chamadas.append(a[:2]) or [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 5433))])
    engine, dialeto = banco_sql._engine("postgresql://u:p@banco.exemplo.test:5433/db")
    engine.dispose()
    assert (dialeto, chamadas) == ("postgresql", [("banco.exemplo.test", 5433)])
    chamadas.clear()
    engine, dialeto = banco_sql._engine(f"sqlite:///{tmp_path}/x.db")
    engine.dispose()
    assert (dialeto, chamadas) == ("sqlite", [])
    with pytest.raises(RegraNegocioError) as erro:
        banco_sql._engine("mssql+pyodbc://u:p@banco.exemplo.test/db")
    assert str(erro.value) == "O dialeto mssql não tem modo somente leitura suportado."


def test_teste_de_conexao_ok_e_recusa_de_negocio(tmp_path, monkeypatch):
    from fluxocaixa.extracao.conectores.banco_sql import ConectorBancoSql

    caminho = _banco_sqlite(tmp_path, monkeypatch)
    ok = ConectorBancoSql().testar_conexao({"url_conexao": f"sqlite:///{caminho}"})
    assert (ok.ok, ok.mensagem) == (True, "Conexão SQL OK")
    recusa = ConectorBancoSql().testar_conexao({"url_conexao": "mssql+pyodbc://u:p@banco.exemplo.test/db"})
    assert (recusa.ok, recusa.mensagem) == (False, "O dialeto mssql não tem modo somente leitura suportado.")


def test_falha_do_driver_vai_ao_log_com_tipo_e_origem(tmp_path, monkeypatch, caplog):
    import logging

    from fluxocaixa.extracao import confinamento
    from fluxocaixa.extracao.conectores.banco_sql import ConectorBancoSql

    monkeypatch.setenv(confinamento.VAR_RAIZ, str(tmp_path))
    with caplog.at_level(logging.WARNING, logger="fluxocaixa.extracao.conectores.banco_sql"):
        ConectorBancoSql().testar_conexao(
            {"url_conexao": f"sqlite:///{tmp_path}/nao/existe/o.db?mode=ro&uri=true"})
    assert [r.getMessage() for r in caplog.records] == [
        "Teste de conexão SQL falhou: OperationalError "
        "(OperationalError: unable to open database file)"]


def test_prefixo_sem_nome_e_recusado():
    from fluxocaixa.extracao.conectores.api_rest import ConfigApiRest
    from fluxocaixa.extracao.credenciais import validar_referencias
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="prefixo EXTRACAO_CRED_"):
        validar_referencias({"token": "${EXTRACAO_CRED_}"}, ConfigApiRest)


def _config_api(**extra):
    base = {"url_base": "https://api.exemplo.test", "path_template": "/c/{conta}", "cod_banco": "001",
            "contas": [], "autenticacao": "BEARER", "token": "t"}
    base.update(extra)
    return base


@pytest.mark.parametrize("config, resposta, esperado", [
    (_config_api(), None, (True, "Autenticação OK")),
    (_config_api(autenticacao="OAUTH2", token_url="https://auth.exemplo.test/token", client_id="c",
                 client_secret="s"), (200, {"access_token": "abc"}), (True, "Autenticação OK")),
    (_config_api(autenticacao="OAUTH2", token_url="https://auth.exemplo.test/token", client_id="c",
                 client_secret="s"), (200, {"access_token": ""}), (False, "Não foi possível obter token")),
    (_config_api(autenticacao="OAUTH2", token_url="https://auth.exemplo.test/token", client_id="c",
                 client_secret="s"), (401, {}), (False, "OAuth falhou: HTTP 401")),
])
def test_teste_de_conexao_da_api(monkeypatch, config, resposta, esperado):
    import httpx

    from fluxocaixa.extracao.conectores import api_rest

    pedidos = []

    def responder(request):
        pedidos.append(request)
        codigo, corpo = resposta
        return httpx.Response(codigo, json=corpo)

    monkeypatch.setattr(api_rest, "_TRANSPORT_TESTE", httpx.MockTransport(responder))
    resultado = api_rest.ConectorApiRest().testar_conexao(config)
    assert (resultado.ok, resultado.mensagem) == esperado
    if config["autenticacao"] == "OAUTH2":
        assert pedidos[0].method == "POST" and pedidos[0].url.host == "auth.exemplo.test"
        assert pedidos[0].headers["Authorization"] == "Basic Yzpz"  # c:s
        assert pedidos[0].content == b"grant_type=client_credentials"
    else:
        assert pedidos == []  # BEARER: nada a consultar
