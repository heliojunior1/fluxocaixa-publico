"""Conector de arquivo FTP/SFTP/pasta local (spec R15).

Genérico e parametrizável: para cada dia da janela monta o nome do arquivo
(`padrao_nome` com data), obtém o conteúdo pelo protocolo e delega ao motor
de parser (`parser_arquivo`). Arquivo ausente no dia é evento esperado
(fim de semana/feriado) — pula sem falhar. Credenciais só como `${VAR}`
(resolvidas por `executar_fonte` antes de chamar `extrair`).

Comportamento usual de servidores FTP: resposta 550 = arquivo ausente.
`paramiko` (SFTP) é importado tardiamente — só onera quem usa SFTP.
"""
import os
from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..conector import ErroLinha, Janela, LinhaExtraida, ResultadoTeste
from ..parser_arquivo import LayoutArquivo, ParserArquivoError, parsear

PROTOCOLO_FTP = "FTP"
PROTOCOLO_SFTP = "SFTP"
PROTOCOLO_PASTA_LOCAL = "PASTA_LOCAL"


class ArquivoAusente(Exception):
    """Arquivo do dia não existe na origem — evento esperado, não falha."""


def _validar_padrao_nome(v: str) -> str:
    # só um nome de arquivo: sem "..", sem separador de caminho (um "/" no meio
    # passava no cadastro e derrubava a execução no dia do fallback)
    if ".." in v or "/" in v or "\\" in v:
        raise ValueError("padrao_nome deve ser só o nome do arquivo (sem '..' nem '/')")
    try:
        v.format(date(2000, 1, 2))
    except Exception:  # {0.foo}, {0[1]}, chave sem argumento... (antes: 500)
        raise ValueError(f"padrao_nome inválido: '{v}' (use, por exemplo, {{:%Y%m%d}})") from None
    return v


def _tem_data(padrao: str) -> bool:
    """O padrão muda com o dia? (nome com data × nome fixo)"""
    try:
        return padrao.format(date(2000, 1, 2)) != padrao.format(date(2000, 1, 3))
    except Exception:
        return False


def _chave_diretorio(diretorio: str, protocolo: str) -> str:
    """Para comparar candidatos: caminho resolvido (local) ou sem a barra
    final (remoto)."""
    if protocolo == PROTOCOLO_PASTA_LOCAL:
        return os.path.realpath(diretorio)
    return diretorio.rstrip("/") or "/"


class CandidatoArquivo(BaseModel):
    """extracao R34: candidato alternativo (diretório + padrão de nome)."""

    model_config = ConfigDict(extra="forbid")

    diretorio: str
    padrao_nome: str

    @field_validator("padrao_nome")
    @classmethod
    def _sem_traversal(cls, v: str) -> str:
        return _validar_padrao_nome(v)


class ConfigFtpArquivo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocolo: str = Field(description="FTP, SFTP ou PASTA_LOCAL")
    host: str | None = Field(default=None, description="Host (FTP/SFTP)")
    porta: int | None = Field(default=None, description="Porta (FTP/SFTP)")
    usuario: str | None = Field(default=None, description="Usuário (FTP/SFTP)")
    senha: str | None = Field(
        default=None, json_schema_extra={"secreto": True},
        description="Senha — referencie por ${EXTRACAO_CRED_NOME}",
    )
    diretorio: str = Field(description="Diretório remoto ou pasta local")
    padrao_nome: str = Field(
        description="Nome do arquivo com data, ex.: {:%Y%m%d}_0001_EXTRATO.csv",
    )
    # extracao R34: candidatos tentados DEPOIS do par acima, em ordem; só a
    # AUSÊNCIA do arquivo faz passar ao próximo
    alternativas: list[CandidatoArquivo] = Field(
        default_factory=list, max_length=4,
        description='Até 4 candidatos alternativos, em ordem de prioridade (JSON): '
                    '[{"diretorio": "...", "padrao_nome": "..."}]. Mesmo layout.',
    )

    @field_validator("protocolo")
    @classmethod
    def _protocolo_valido(cls, v: str) -> str:
        if v not in (PROTOCOLO_FTP, PROTOCOLO_SFTP, PROTOCOLO_PASTA_LOCAL):
            raise ValueError("protocolo deve ser FTP, SFTP ou PASTA_LOCAL")
        return v

    @field_validator("padrao_nome")
    @classmethod
    def _sem_traversal_nome(cls, v: str) -> str:
        return _validar_padrao_nome(v)

    @model_validator(mode="after")
    def _candidatos_coerentes(self):
        """Confinamento por candidato SÓ em pasta local (diretório remoto de
        FTP/SFTP não é caminho do servidor — antes era recusado); repetido e
        mistura de padrão com data e nome fixo são recusados."""
        diretorios = [self.diretorio] + [c.diretorio for c in self.alternativas]
        if self.protocolo == PROTOCOLO_PASTA_LOCAL:
            from ..confinamento import validar_diretorio_local

            for diretorio in diretorios:
                validar_diretorio_local(diretorio)
        elif any(".." in (d or "") for d in diretorios):
            raise ValueError("o diretório remoto não pode conter '..'")
        pares = [(_chave_diretorio(self.diretorio, self.protocolo), self.padrao_nome)] + [
            (_chave_diretorio(c.diretorio, self.protocolo), c.padrao_nome) for c in self.alternativas]
        if len(set(pares)) != len(pares):
            raise ValueError("candidato repetido (mesmo diretório e padrão de nome)")
        if len({_tem_data(p) for _, p in pares}) > 1:
            raise ValueError("os candidatos misturam padrão com data e nome fixo")
        return self

    @field_validator("host")
    @classmethod
    def _host_externo(cls, v: str | None) -> str | None:
        if v:
            from ..confinamento import validar_host_externo

            validar_host_externo(v)
        return v


def _formatar_nome(padrao: str, dia: date) -> str:
    nome = padrao.format(dia)
    # Defesa em profundidade: o nome formatado deve ser um basename simples.
    if os.sep in nome or (os.altsep and os.altsep in nome) or ".." in nome:
        raise ValueError(f"nome de arquivo inválido após formatação: '{nome}'")
    return nome


# --------------------------------------------------------------------------
# Backends por protocolo — retornam bytes ou levantam ArquivoAusente
# --------------------------------------------------------------------------

def _endereco(config: dict, porta_padrao: int) -> str:
    """Endereço validado do host (extracao R49): resolve e confere todos os
    endereços; a conexão vai a ele, sem nova resolução."""
    from ..confinamento import resolver_host_validado

    return resolver_host_validado(config["host"], int(config.get("porta") or porta_padrao))


def _baixar_local(config: dict, nome: str) -> bytes:
    caminho = os.path.join(config["diretorio"], nome)
    try:
        with open(caminho, "rb") as f:
            return f.read()
    except FileNotFoundError as exc:
        raise ArquivoAusente(nome) from exc


def _baixar_ftp(config: dict, nome: str) -> bytes:
    from ftplib import FTP, error_perm
    from io import BytesIO

    ftp = FTP()
    conectado = False
    try:
        ftp.connect(host=_endereco(config, 21), port=int(config.get("porta") or 21), timeout=30)
        conectado = True
        ftp.login(user=config.get("usuario") or "", passwd=config.get("senha") or "")
        ftp.cwd(config["diretorio"])
        bio = BytesIO()
        try:
            ftp.retrbinary(f"RETR {nome}", bio.write)
        except error_perm as exc:
            if str(exc).startswith("550"):
                raise ArquivoAusente(nome) from exc
            raise
        return bio.getvalue()
    finally:
        if conectado:
            try:
                ftp.quit()
            except Exception:
                ftp.close()


def _baixar_sftp(config: dict, nome: str) -> bytes:
    import paramiko  # import tardio — só onera o caminho SFTP

    transport = None
    try:
        transport = paramiko.Transport((_endereco(config, 22), int(config.get("porta") or 22)))
        transport.connect(username=config.get("usuario"), password=config.get("senha"))
        sftp = paramiko.SFTPClient.from_transport(transport)
        caminho = config["diretorio"].rstrip("/") + "/" + nome
        try:
            with sftp.open(caminho, "rb") as f:
                return f.read()
        except FileNotFoundError as exc:
            raise ArquivoAusente(nome) from exc
    finally:
        if transport is not None:
            transport.close()


_BACKENDS = {
    PROTOCOLO_PASTA_LOCAL: _baixar_local,
    PROTOCOLO_FTP: _baixar_ftp,
    PROTOCOLO_SFTP: _baixar_sftp,
}


class ConectorFtpArquivo:
    tipo = "FTP_ARQUIVO"
    layout_kind = "ARQUIVO"
    schema_config = ConfigFtpArquivo
    schema_layout = LayoutArquivo  # valida o json_layout no cadastro (serviço)

    def testar_conexao(self, config: dict) -> ResultadoTeste:
        """Testa o diretório principal e o de cada alternativa (extracao R34)."""
        diretorios = [config.get("diretorio")] + [
            c.get("diretorio") for c in (config.get("alternativas") or []) if isinstance(c, dict)]
        mensagens = []
        for diretorio in dict.fromkeys(diretorios):
            resultado = self._testar_diretorio({**config, "diretorio": diretorio})
            if not resultado.ok:
                return resultado
            mensagens.append(resultado.mensagem)
        return ResultadoTeste(ok=True, mensagem=mensagens[0] if len(mensagens) == 1 else
                              f"{mensagens[0]} ({len(mensagens)} diretórios)")

    def _testar_diretorio(self, config: dict) -> ResultadoTeste:
        protocolo = config.get("protocolo")
        try:
            if protocolo == PROTOCOLO_PASTA_LOCAL:
                if not os.path.isdir(config["diretorio"]):
                    return ResultadoTeste(ok=False, mensagem=f"Pasta não encontrada: {config['diretorio']}")
                return ResultadoTeste(ok=True, mensagem="Pasta acessível")
            if protocolo == PROTOCOLO_FTP:
                from ftplib import FTP

                ftp = FTP()
                ftp.connect(host=_endereco(config, 21), port=int(config.get("porta") or 21), timeout=30)
                ftp.login(user=config.get("usuario") or "", passwd=config.get("senha") or "")
                ftp.cwd(config["diretorio"])
                ftp.quit()
                return ResultadoTeste(ok=True, mensagem="Conexão FTP OK")
            if protocolo == PROTOCOLO_SFTP:
                import paramiko

                transport = paramiko.Transport((_endereco(config, 22), int(config.get("porta") or 22)))
                transport.connect(username=config.get("usuario"), password=config.get("senha"))
                sftp = paramiko.SFTPClient.from_transport(transport)
                sftp.listdir(config["diretorio"])
                transport.close()
                return ResultadoTeste(ok=True, mensagem="Conexão SFTP OK")
        except Exception as exc:  # falha de conexão é resultado, não crash
            return ResultadoTeste(ok=False, mensagem=str(exc))
        return ResultadoTeste(ok=False, mensagem=f"Protocolo desconhecido: {protocolo}")

    def extrair(self, config: dict, layout: dict | None, janela: Janela):
        backend = _BACKENDS[config["protocolo"]]
        # padrão SEM data (nome fixo): o mesmo arquivo serviria a todos os dias
        # da janela — lido UMA vez, com a data de referência dentro da janela
        nome_fixo = (_formatar_nome(config["padrao_nome"], janela.data_inicio)
                     == _formatar_nome(config["padrao_nome"], janela.data_fim)
                     and janela.data_inicio != janela.data_fim)
        candidatos = [(config["diretorio"], config["padrao_nome"])] + [
            (c["diretorio"], c["padrao_nome"]) for c in (config.get("alternativas") or [])]
        dia = janela.data_fim if nome_fixo else janela.data_inicio
        while dia <= janela.data_fim:
            # extracao R34: o primeiro candidato ENCONTRADO é lido; só a
            # ausência passa ao próximo; dia sem arquivo só se todos faltarem
            conteudo = nome = None
            for posicao, (diretorio, padrao) in enumerate(candidatos):
                nome = _formatar_nome(padrao, dia)
                try:
                    conteudo = backend({**config, "diretorio": diretorio}, nome)
                    break
                except ArquivoAusente:
                    continue
            if conteudo is None:
                dia += timedelta(days=1)
                continue  # dia sem arquivo é esperado — pula
            if posicao > 0:
                # só a posição e o nome (o caminho do servidor não vai ao
                # detalhe da execução)
                yield ErroLinha(numero=0, arquivo=nome, aviso=True, mensagem=(
                    f"lido o candidato alternativo {posicao + 1}: "
                    "o prioritário não estava disponível"))
            try:
                # extracao R33: o arquivo do dia é validado inteiro (data de
                # referência = o dia); recusado vira erro DESSE arquivo — antes a
                # exceção derrubava a janela inteira e perdia os dias bons
                if nome_fixo:
                    emitidos = list(parsear(conteudo, layout or {}, nome,
                                            periodo=(janela.data_inicio, janela.data_fim)))
                else:
                    emitidos = list(parsear(conteudo, layout or {}, nome, dia_esperado=dia))
                    # extracao R35: arquivo DATADO (padrão de nome com data) sem
                    # data por linha = o dia do arquivo (antes caía no fim da
                    # janela); arquivo de nome fixo segue sem data (defasagem)
                    if _tem_data(padrao):
                        for item in emitidos:
                            if isinstance(item, LinhaExtraida) and item.dat_saldo is None:
                                item.dat_saldo = dia
            except ParserArquivoError as exc:
                mensagem = str(exc)
                if mensagem.startswith(f"{nome}: "):  # o detalhe já prefixa o arquivo
                    mensagem = mensagem[len(nome) + 2:]
                emitidos = [ErroLinha(numero=0, arquivo=nome, mensagem=mensagem, dia_recusado=dia)]
            yield from emitidos
            dia += timedelta(days=1)
