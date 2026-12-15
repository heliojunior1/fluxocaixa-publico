"""Conector de banco SQL externo (spec R21).

Consulta um banco SQL externo (Oracle, PostgreSQL, etc.) com uma
query parametrizável e traz os saldos para o modelo por fundo. Genérico: URL
SQLAlchemy, query com **bind parameters** (`:data_inicio`/`:data_fim`/`:ano`
— nunca substituição textual), streaming em lotes e mapeamento coluna→campo
(reusa `mapeamento_json`).

Somente leitura em duas camadas (R50, change endurecer-extracao): a consulta é
UMA instrução de leitura (análise léxica que ignora literais e comentários) e
toda conexão abre transação somente leitura pelo dialeto, com tempo máximo.
Dialeto sem modo somente leitura suportado é recusado. Função com efeito não é
pega pela análise léxica — é a transação que a barra; recomendável ainda usar
um usuário de banco só com leitura.

Sem dependência nova: SQLAlchemy já é dependência; o driver do banco externo
(oracledb, pymysql, pyodbc, ...) é instalado pelo usuário conforme o dialeto.
Destino SALDO_FUNDO apenas — LANCAMENTO (staging, sinal contábil) é da Fase 4.
"""
import logging
import re
import time
from contextlib import contextmanager

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..conector import Janela, ResultadoTeste
from ..mapeamento_json import LayoutApiRest, mapear_item

logger = logging.getLogger(__name__)

# Bind parameters que o conector fornece a partir da janela.
_BINDS_DISPONIVEIS = ("data_inicio", "data_fim", "ano")
_INICIO_LEITURA = ("SELECT", "WITH")
_PALAVRAS_DE_ESCRITA = frozenset({
    "INSERT", "UPDATE", "DELETE", "MERGE", "DROP", "ALTER", "CREATE", "TRUNCATE",
    "GRANT", "REVOKE", "INTO", "CALL", "EXEC", "EXECUTE", "COPY", "LOCK", "ATTACH",
    "PRAGMA", "VACUUM",
})
# dialeto → instruções que abrem a transação somente leitura
_DIALETOS_LEITURA = {
    "sqlite": (),  # PRAGMA query_only na conexão crua
    "postgresql": ("SET TRANSACTION READ ONLY",),
    "oracle": ("SET TRANSACTION READ ONLY",),
    "mysql": ("SET SESSION TRANSACTION READ ONLY",),
    "mariadb": ("SET SESSION TRANSACTION READ ONLY",),
}
# instruções da VM do SQLite entre duas olhadas no relógio (seam de teste)
_PASSOS_DO_RELOGIO = 10_000


def _esqueleto(query: str) -> str:
    """A consulta sem comentários, literais `'...'` e identificadores `"..."`:
    o que sobra é o que o banco executa como comando.

    ESTRITO de propósito (revisão da CH-57): onde os dialetos divergem sobre
    o que é literal ou comentário — dollar-quoting, barra invertida (E'...'
    no PostgreSQL, escape no MySQL), comentário aninhado, `/*!` executável e
    `#` do MySQL, `--` sem espaço, crase, literal ou comentário sem fim —, a
    consulta é recusada em vez de interpretada: qualquer divergência entre
    este analisador e o servidor esconderia uma segunda instrução."""
    # `;` só no FIM, contado no texto CRU (inclusive dentro de literal ou
    # comentário): sem `;` o servidor não separa instruções, qualquer que seja
    # a divergência léxica que ainda reste (2ª revisão: `\r` encerra `--` no
    # PostgreSQL e não aqui)
    if ";" in query.rstrip().rstrip(";"):
        raise ValueError("a consulta deve ser uma instrução só, sem ';' no meio (somente leitura)")
    for proibido, motivo in (("$", "$ (dollar-quoting)"), ("\\", "barra invertida"),
                             ("#", "#"), ("`", "crase"), ("/*!", "/*!"), ("/*m!", "/*M!")):
        if proibido in query.lower():
            raise ValueError(f"a consulta não pode conter {motivo}")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", query):
        # NUL trunca a consulta no driver: o validado e o executado divergiriam
        raise ValueError("a consulta não pode conter caracteres de controle")
    if re.search(r"\r(?!\n)", query):
        raise ValueError("a consulta não pode conter quebra de linha \\r solta")
    if re.search(r"(?i)(?<![A-Za-z0-9_])n?q'", query):
        raise ValueError("a consulta não pode usar literal q'...' (Oracle)")
    saida, i, n = [], 0, len(query)
    while i < n:
        c = query[i]
        if query.startswith("--", i):
            if i + 2 < n and query[i + 2] not in " \t\n\r":
                raise ValueError("comentário -- deve ser seguido de espaço")
            fim = query.find("\n", i)
            i = n if fim < 0 else fim
            saida.append(" ")
        elif query.startswith("/*", i):
            fim = query.find("*/", i + 2)
            if fim < 0 or "/*" in query[i + 2:fim]:
                raise ValueError("comentário /* */ sem fim ou aninhado")
            i = fim + 2
            saida.append(" ")
        elif c in "'\"":
            j = i + 1
            while True:
                if j >= n:
                    raise ValueError("literal ou identificador entre aspas sem fim")
                if query[j] == c and j + 1 < n and query[j + 1] == c:
                    j += 2  # aspas dobradas = aspa literal
                    continue
                if query[j] == c:
                    break
                j += 1
            i = j + 1
            saida.append(" x ")
        else:
            saida.append(c)
            i += 1
    return "".join(saida)


def consulta_somente_leitura(query: str) -> str:
    """UMA instrução de leitura (R50): começa por SELECT/WITH, no máximo um
    `;` final e nenhuma palavra de escrita fora de literal/identificador."""
    esqueleto = _esqueleto(query).strip()
    if not esqueleto.upper().startswith(_INICIO_LEITURA):
        raise ValueError("query deve começar com SELECT ou WITH (somente leitura)")
    palavras = set(re.findall(r"[A-Za-z_]+", esqueleto.upper()))
    proibidas = sorted(palavras & _PALAVRAS_DE_ESCRITA)
    if proibidas:
        raise ValueError(
            f"a consulta não pode conter {', '.join(proibidas)} (somente leitura); "
            "nome de coluna com essa palavra vai entre aspas duplas")
    return query


class ConfigBancoSql(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # URL SQLAlchemy contém credenciais → secreta (${VAR})
    url_conexao: str = Field(json_schema_extra={"secreto": True})
    query: str
    # conferência de totais (extracao R30), opcional: SELECT com as colunas
    # `mes` (1–12) e `total`, com os mesmos binds da consulta principal
    query_totais: str | None = None
    # extracao R37 (posição contábil): SELECT que devolve, na primeira coluna
    # da primeira linha, o dia 1 do período contábil aberto mais antigo; a
    # janela padrão recua até ele. Bind disponível: `:data_fim` (hoje)
    query_periodo_aberto: str | None = Field(
        default=None,
        description=("Opcional, só para posição contábil: SELECT cuja primeira coluna traz a data "
                     "inicial do período contábil aberto mais antigo (a menor entre as linhas; "
                     "AAAA-MM-DD ou dd/mm/aaaa). Inclua os meses fechados ou reabertos há poucos "
                     "dias. Binds: :data_fim (hoje)."))
    cod_banco: str
    batch_size: int = 5000
    # R50: tempo máximo de cada consulta (cancelada pelo banco ou pelo driver)
    timeout_segundos: int = Field(default=300, ge=1, le=3600)

    @field_validator("query_periodo_aberto")
    @classmethod
    def _periodo_somente_leitura(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return cls._somente_leitura(v)

    @field_validator("query_totais")
    @classmethod
    def _totais_somente_leitura(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None  # opcional: sem ela a fonte não confere totais
        return cls._somente_leitura(v)

    @field_validator("query")
    @classmethod
    def _somente_leitura(cls, v: str) -> str:
        return consulta_somente_leitura(v)

    @field_validator("url_conexao")
    @classmethod
    def _destino_confinado(cls, v: str) -> str:
        """Confina o destino (R23): host interno e SQLite fora da raiz.

        `sqlite:////caminho/qualquer.db` é leitura de arquivo local com outra
        roupa — fechar só o conector de arquivo deixaria a porta dos fundos.
        """
        from ..confinamento import validar_url_conexao

        validar_url_conexao(v)
        if not v.strip().startswith("${"):
            dialeto = sa.engine.make_url(v).get_backend_name().lower()
            if dialeto not in _DIALETOS_LEITURA:
                raise ValueError(
                    f"o dialeto {dialeto} não tem modo somente leitura suportado "
                    f"(use {', '.join(sorted(_DIALETOS_LEITURA))})")
        return v

    @field_validator("batch_size")
    @classmethod
    def _batch_positivo(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("batch_size deve ser positivo")
        return v


_DATA_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?")
_DATA_BR = re.compile(r"(\d{2})/(\d{2})/(\d{4})(?: \d{2}:\d{2}(?::\d{2})?)?")


def data_do_periodo(valor):
    """Data da consulta do período aberto: `date`/`datetime` do driver, ou
    texto INTEIRO em AAAA-MM-DD ou dd/mm/aaaa (hora opcional, ignorada).
    Número e texto com sobra são inválidos."""
    from datetime import date, datetime

    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip() if isinstance(valor, str) else None
    casado = _DATA_ISO.fullmatch(texto or "") or _DATA_BR.fullmatch(texto or "")
    try:
        if casado is not None and casado.re is _DATA_ISO:
            return date(int(casado.group(1)), int(casado.group(2)), int(casado.group(3)))
        if casado is not None:
            return date(int(casado.group(3)), int(casado.group(2)), int(casado.group(1)))
    except ValueError:
        pass
    raise ValueError("data inválida na consulta do período aberto (use AAAA-MM-DD ou dd/mm/aaaa)")


def _montar_stmt(query: str, janela: Janela):
    """`text(query)` com bind params — só os que a query referencia."""
    valores = {
        "data_inicio": janela.data_inicio,
        "data_fim": janela.data_fim,
        # extracao R24: o exercício-alvo da chamada; sem ele, o ano do fim
        "ano": janela.num_ano_exercicio or janela.data_fim.year,
    }
    usados = {p: valores[p] for p in _BINDS_DISPONIVEIS if f":{p}" in query}
    stmt = sa.text(query)
    if usados:
        stmt = stmt.bindparams(**usados)
    return stmt


def _engine(url_conexao: str):
    """Engine do banco externo; URL inválida vira mensagem sem a URL (que
    traz a senha) e servidor tem o host validado na hora de conectar (R49)."""
    from ...services.validacao import RegraNegocioError
    from ..confinamento import hosts_da_url_sql, resolver_host_validado

    try:
        url = sa.engine.make_url(url_conexao)
        dialeto = url.get_backend_name().lower()
        if dialeto not in _DIALETOS_LEITURA:
            raise RegraNegocioError(f"O dialeto {dialeto} não tem modo somente leitura suportado.")
        if dialeto != "sqlite":
            for host in hosts_da_url_sql(url):
                resolver_host_validado(host, url.port)
        return sa.create_engine(url), dialeto
    except sa.exc.ArgumentError:
        raise RegraNegocioError("URL de conexão inválida.") from None


def _abrir_leitura(conn, dialeto: str, timeout: int) -> None:
    """Transação somente leitura e tempo máximo, pelo dialeto (R50)."""
    if dialeto == "sqlite":
        crua = conn.connection.driver_connection
        crua.execute("PRAGMA query_only = ON")
        prazo = time.monotonic() + timeout
        crua.set_progress_handler(lambda: 1 if time.monotonic() > prazo else 0, _PASSOS_DO_RELOGIO)
        return
    if dialeto == "postgresql":
        # a SESSÃO também fica somente leitura (defesa em profundidade): por
        # SET, não por `options` de conexão, que poolers recusam
        conn.execute(sa.text("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"))
    for instrucao in _DIALETOS_LEITURA[dialeto]:
        conn.execute(sa.text(instrucao))
    milissegundos = int(timeout * 1000)
    if dialeto == "postgresql":
        conn.execute(sa.text(f"SET LOCAL statement_timeout = {milissegundos}"))
    elif dialeto in ("mysql", "mariadb"):
        if getattr(conn.dialect, "is_mariadb", False):
            conn.execute(sa.text(f"SET SESSION max_statement_time = {timeout}"))
        else:
            conn.execute(sa.text(f"SET SESSION MAX_EXECUTION_TIME = {milissegundos}"))
    elif dialeto == "oracle":
        crua = conn.connection.driver_connection
        if hasattr(crua, "call_timeout"):
            crua.call_timeout = milissegundos


@contextmanager
def conexao_leitura(config: dict, *, stream: bool = False):
    """Conexão ao banco externo em transação somente leitura (R50)."""
    engine, dialeto = _engine(config["url_conexao"])
    try:
        with engine.connect() as conn:
            # a transação de leitura abre ANTES do streaming: no PostgreSQL o
            # streaming usa cursor de servidor, onde SET TRANSACTION não roda
            _abrir_leitura(conn, dialeto, int(config.get("timeout_segundos") or 300))
            try:
                yield conn.execution_options(stream_results=True) if stream else conn
            finally:
                conn.rollback()
                if dialeto == "sqlite":
                    crua = conn.connection.driver_connection
                    crua.set_progress_handler(None, 0)
                    crua.execute("PRAGMA query_only = OFF")
    finally:
        engine.dispose()


class ConectorBancoSql:
    tipo = "BANCO_SQL"
    layout_kind = "MAPEAMENTO"
    schema_config = ConfigBancoSql
    schema_layout = LayoutApiRest  # mapeamento coluna→campo (caminho = coluna)

    def usa_exercicio(self, config: dict) -> bool:
        """A consulta filtra pelo exercício (`:ano`) — então a execução a
        roda uma vez por exercício aberto (extracao R24)."""
        return ":ano" in (config.get("query") or "")

    def testar_conexao(self, config: dict) -> ResultadoTeste:
        """Só o tipo da falha na tela (R50): o texto do driver e a URL trazem
        host, usuário e às vezes a senha; o detalhe vai ao log, sem a URL."""
        from ...services.validacao import RegraNegocioError

        try:
            with conexao_leitura(config) as conn:
                conn.execute(sa.select(1))  # `SELECT 1 FROM DUAL` no Oracle
            return ResultadoTeste(ok=True, mensagem="Conexão SQL OK")
        except RegraNegocioError as exc:
            return ResultadoTeste(ok=False, mensagem=str(exc))
        except Exception as exc:  # driver ausente / recusada / tempo esgotado
            origem = getattr(exc, "orig", None)
            logger.warning("Teste de conexão SQL falhou: %s %s", type(exc).__name__,
                           f"({type(origem).__name__}: {origem})" if origem is not None else "")
            return ResultadoTeste(
                ok=False,
                mensagem=f"Falha ao conectar ao banco externo ({type(exc).__name__}). "
                         "Detalhe no log do servidor.")

    def inicio_periodo_aberto(self, config: dict, hoje):
        """Data inicial do período contábil aberto mais antigo pela
        `query_periodo_aberto` (extracao R37): a MENOR data entre as linhas
        devolvidas (primeira coluna), ou `None` sem a consulta ou sem data.
        Falha na consulta PROPAGA (a execução fica ERRO: cair para a janela
        curta deixaria posições acumuladas erradas em silêncio)."""
        consulta = config.get("query_periodo_aberto")
        if not (consulta or "").strip():
            return None
        with conexao_leitura(config) as conn:
            linhas = conn.execute(_montar_stmt(consulta, Janela(hoje, hoje))).all()
        datas = [data_do_periodo(linha[0]) for linha in linhas if linha and linha[0] is not None]
        return min(datas) if datas else None

    def totais_mensais(self, config: dict, janela: Janela):
        """`{mes: total}` da origem pela `query_totais` (extracao R30), ou
        `None` sem a consulta. Mês fora de 1–12 é ignorado."""
        from decimal import Decimal

        consulta = config.get("query_totais")
        if not (consulta or "").strip():
            return None
        with conexao_leitura(config) as conn:
            linhas = conn.execute(_montar_stmt(consulta, janela)).mappings().all()
        ano = janela.num_ano_exercicio or janela.data_fim.year
        totais = {}
        for linha in linhas:
            chaves = {k.lower(): v for k, v in dict(linha).items()}
            if "mes" not in chaves or "total" not in chaves:
                # resposta sem as colunas: falha da conferência (vai ao log),
                # nunca origem zero com cara de dado apurado
                raise ValueError("a consulta de totais deve devolver as colunas mes e total")
            bruto = chaves["mes"]
            if bruto is None:
                continue  # documento sem data na origem: não tem mês a conferir
            texto = str(bruto).strip()
            if re.fullmatch(r"\d{4}-\d{2}", texto):
                if int(texto[:4]) != ano:
                    continue  # outro exercício: não é deste
                mes = int(texto[5:])
            elif re.fullmatch(r"\d{1,2}", texto):
                mes = int(texto)
            else:
                # o valor vindo da origem não vai para a mensagem (o detalhe
                # da execução é exibido): só o formato esperado
                raise ValueError("mês inválido na consulta de totais (use 1–12 ou AAAA-MM)")
            try:
                total = Decimal(str(chaves["total"] if chaves["total"] is not None else 0))
            except ArithmeticError:  # decimal.InvalidOperation: total não numérico
                raise ValueError("total inválido na consulta de totais (use um número)") from None
            if 1 <= mes <= 12:
                totais[mes] = totais.get(mes, Decimal(0)) + total
        return totais

    def extrair(self, config: dict, layout: dict | None, janela: Janela):
        layout = layout or {}
        stmt = _montar_stmt(config["query"], janela)
        # Erro de query/conexão propaga → execução ERRO (falha da fonte, não
        # de uma linha); erro de mapeamento por linha vira ErroLinha pontual.
        with conexao_leitura(config, stream=True) as conn:
            result = conn.execute(stmt)
            for row in result.yield_per(config.get("batch_size", 5000)):
                yield mapear_item(
                    dict(row._mapping), layout,
                    cod_banco=config["cod_banco"], agencia="", conta="",
                )
