"""Importação de lançamentos por planilha (importacao-arquivos R9–R15).

Porte da implementação de referência (change
`importar-lancamentos-com-previa-fiel-e-substituicao`). Uma ÚNICA análise
serve a prévia e a confirmação — a confirmação refaz a análise do mesmo
arquivo, sob a trava dos exercícios da competência, antes de gravar:

- arquivo `.csv` UTF-8, separador `;`, cabeçalho fixo (`CABECALHO`), lido por
  POSIÇÃO; o cabeçalho é conferido tolerando BOM, aspas, caixa, espaços e `;`
  sobrando no fim;
- linha em branco é ignorada; a numeração segue a do arquivo (a partir de 2);
- data `dd/mm/aaaa` estrita; valor no formato brasileiro estrito; tipo `C`/`D`;
- qualificador pelo CÓDIGO, no plano que vale para o ano da data;
- conta (banco, agência, domicílio) obrigatória e JÁ cadastrada (nunca criada);
- linha fora da competência não é erro: é contada à parte;
- todos os motivos da linha, na ordem conta, data, exercício, valor,
  qualificador, tipo (erro de data encerra a linha);
- linha válida igual (conta, data, valor, tipo, qualificador) a lançamento
  ATIVO de origem Manual ou Importado SUBSTITUI: o existente é inativado e o
  novo entra como Importado; automático nunca é substituído.

Desvio deliberado do público: o valor é sempre POSITIVO (o sinal é do tipo C/D).
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from io import StringIO

from ..models import DomicilioBancario, Movimento, OrigemLancamento, Qualificador, db
from ..utils import relogio
from .validacao import RegraNegocioError

CABECALHO = ("DATA", "QUALIFICADOR", "BANCO", "AGENCIA", "DOMICILIO", "TIPO_LANCAMENTO", "VALOR")
NOME_DO_MODELO = "modelo_importacao_lancamentos.csv"
MAX_ALGARISMOS_INTEIROS = 16

# Mensagens literais da referência
CABECALHO_FORA_DO_MODELO = ("Cabeçalho do arquivo diferente do modelo de importação. "
                            "Baixe o modelo e mantenha a primeira linha.")
ARQUIVO_COM_ASPAS_SEM_FECHAR = ("Não foi possível ler o arquivo: há uma linha com aspas sem "
                                "fechar. Corrija o arquivo e envie de novo.")
ARQUIVO_VAZIO = "O arquivo está vazio."
FORMATO_INVALIDO = "Formato de arquivo inválido."
ARQUIVO_COM_ERROS = "Não é possível realizar importação de arquivo com erros."
SEM_LINHA_VALIDA = "Não há linhas válidas para importar na competência informada."
INICIO_MAIOR_QUE_FIM = "A data de início não pode ser maior que a data fim."
DATA_NAO_INFORMADA = "Data não informada."
VALOR_NAO_INFORMADO = "Valor não informado."
VALOR_ZERO = "O valor do lançamento não pode ser zero."
VALOR_EXCEDE = "O valor do lançamento deve ter no máximo 16 algarismos antes da vírgula."
CONTA_INCOMPLETA = "Dados de conta incompletos."
CONTA_NAO_ENCONTRADA = "Conta não encontrada."
QUALIFICADOR_OBRIGATORIO = "Qualificador Financeiro obrigatório."
QUALIFICADOR_NAO_ENCONTRADO = "Qualificador Financeiro não encontrado."
QUALIFICADOR_INATIVO = "O qualificador financeiro informado está inativo."
QUALIFICADOR_NAO_FOLHA = ("Apenas qualificadores folha de qualquer nível podem ser "
                          "associados a um lançamento.")
TIPO_NAO_INFORMADO = "Tipo Lançamento não informado."
TIPO_INVALIDO = "Tipo Lançamento inválido! Use apenas C ou D."
# Público (valor positivo; o sinal é do tipo) — sem equivalente na referência
VALOR_NEGATIVO = "O valor do lançamento deve ser positivo — o tipo (C/D) é que define o sinal."
# Público: a codificação do arquivo é UTF-8
ARQUIVO_ILEGIVEL = "Não foi possível ler o arquivo: use a codificação UTF-8."
# Público: outros erros de leitura (não são "aspas sem fechar")
ARQUIVO_MAL_FORMADO = "Não foi possível ler o arquivo. Corrija o arquivo e envie de novo."
# Público: a referência não limita; aqui cada ano é uma trava no PostgreSQL
MAX_ANOS_COMPETENCIA = 10
COMPETENCIA_LONGA = f"A competência deve ter no máximo {MAX_ANOS_COMPETENCIA} anos."

_DATA_BR = re.compile(r"[0-9]{2}/[0-9]{2}/[0-9]{4}")
# número no formato brasileiro, como na referência: `1000`, `1000,5`, `1.234,56` — `1234.56` e `1.000` não
_NUMERO_BR = re.compile(r"-?(?:[0-9]+(?:,[0-9]{1,2})?|[0-9]{1,3}(?:\.[0-9]{3})+,[0-9]{2})")


# --------------------------------------------------------------- funções puras

def exigir_competencia(inicio: date, fim: date) -> None:
    if inicio > fim:
        raise RegraNegocioError(INICIO_MAIOR_QUE_FIM)
    if fim.year - inicio.year >= MAX_ANOS_COMPETENCIA:
        raise RegraNegocioError(COMPETENCIA_LONGA)


def mensagem_data_invalida(texto: str) -> str:
    return f'Data "{texto}" inválida: use uma data existente no formato dd/MM/aaaa.'


def mensagem_valor_invalido(texto: str) -> str:
    return (f'Valor "{texto}" em formato inválido: use vírgula decimal e, se houver ponto de '
            'milhar, duas casas decimais (ex.: 1234,56 ou 1.234,56).')


def mensagem_exercicio_fechado(ano: int) -> str:
    return f"O exercício {ano} está fechado. Reabra o exercício para alterar."


def ler_data_br(texto: str) -> date:
    """`dd/mm/aaaa` estrito (31/02 é recusado)."""
    texto = (texto or "").strip()
    if not texto:
        raise RegraNegocioError(DATA_NAO_INFORMADA)
    if _DATA_BR.fullmatch(texto):
        try:
            return datetime.strptime(texto, "%d/%m/%Y").date()
        except ValueError:
            pass
    raise RegraNegocioError(mensagem_data_invalida(texto))


def ler_numero_br(texto: str) -> Decimal:
    """Formato brasileiro estrito (como na referência); devolve com sinal."""
    texto = (texto or "").strip()
    if not texto:
        raise RegraNegocioError(VALOR_NAO_INFORMADO)
    if not _NUMERO_BR.fullmatch(texto):
        raise RegraNegocioError(mensagem_valor_invalido(texto))
    return Decimal(texto.replace(".", "").replace(",", "."))


def _normalizar_celula(c: str) -> str:
    return (c or "").replace("﻿", "").strip().strip('"').strip().upper()


def conferir_cabecalho(campos: list[str]) -> None:
    """Igual ao modelo, tolerando BOM, aspas, caixa, espaços e `;` no fim."""
    normalizados = [_normalizar_celula(c) for c in campos]
    while normalizados and normalizados[-1] == "":
        normalizados.pop()
    if tuple(normalizados) != CABECALHO:
        raise RegraNegocioError(CABECALHO_FORA_DO_MODELO)


def ler_arquivo(content: bytes, filename: str) -> list[tuple[int, list[str]]]:
    """Linhas de dados `(número no arquivo, campos)`; recusa o arquivo inteiro
    por formato, codificação, aspas sem fechar, cabeçalho ou vazio."""
    if not (filename or "").lower().endswith(".csv"):
        raise RegraNegocioError(FORMATO_INVALIDO)
    try:
        texto = content.decode("utf-8")
    except UnicodeDecodeError:
        raise RegraNegocioError(ARQUIVO_ILEGIVEL) from None
    # fim de linha só `\r` (a referência lê); o `csv` do Python não
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    try:
        linhas = list(csv.reader(StringIO(texto), delimiter=";", quotechar='"', strict=True,
                                 skipinitialspace=True))  # ignora brancos no início do campo
    except csv.Error as exc:
        aspas = "unexpected end of data" in str(exc) or "EOF" in str(exc)
        raise RegraNegocioError(ARQUIVO_COM_ASPAS_SEM_FECHAR if aspas
                                else ARQUIVO_MAL_FORMADO) from None
    if not linhas:
        raise RegraNegocioError(ARQUIVO_VAZIO)
    conferir_cabecalho(linhas[0])
    dados = []
    for numero, campos in enumerate(linhas[1:], start=2):
        if all(not (c or "").strip() for c in campos[:7]):
            continue  # linha em branco ou `;;;;;;` não conta (colunas além da 7ª não contam)
        dados.append((numero, [(c or "").strip() for c in campos] + [""] * (7 - len(campos))))
    if not dados:
        raise RegraNegocioError(ARQUIVO_VAZIO)
    return dados


# ------------------------------------------------------------------- análise

@dataclass
class LinhaAnalisada:
    numero: int
    campos: list
    motivos: list = field(default_factory=list)
    dat_lancamento: date | None = None
    valor: Decimal | None = None
    cod_tipo: str | None = None
    qualificador: Qualificador | None = None
    conta: DomicilioBancario | None = None
    substituir: list = field(default_factory=list)  # seq dos lançamentos que inativa


@dataclass
class Analise:
    validas: list
    rejeitadas: list
    fora_da_competencia: int
    total_linhas: int

    @property
    def valor_validas(self) -> Decimal:
        return sum((linha.valor for linha in self.validas), Decimal("0.00"))

    @property
    def valor_rejeitadas(self) -> Decimal:
        return sum((linha.valor for linha in self.rejeitadas if linha.valor is not None),
                   Decimal("0.00"))

    @property
    def rejeitadas_sem_valor(self) -> int:
        return sum(1 for linha in self.rejeitadas if linha.valor is None)

    @property
    def substituidos(self) -> int:
        # lançamentos DISTINTOS (linhas iguais no arquivo casam os mesmos)
        return len({seq for linha in self.validas for seq in linha.substituir})

    def resumo(self) -> dict:
        return {
            "total_linhas": self.total_linhas, "fora_da_competencia": self.fora_da_competencia,
            "validas": len(self.validas), "valor_validas": str(self.valor_validas),
            "rejeitadas": len(self.rejeitadas), "valor_rejeitadas": str(self.valor_rejeitadas),
            "rejeitadas_sem_valor": self.rejeitadas_sem_valor, "substituidos": self.substituidos,
        }


class _Resolvedor:
    """Mapas montados uma vez por análise (sem N+1)."""

    def __init__(self):
        from .qualificador_service import _resolver_entre, exercicios_com_plano

        self._resolver = _resolver_entre
        self._planos = exercicios_com_plano()
        self.contas = {(c.cod_banco.strip(), c.num_agencia.strip(), c.num_conta.strip()): c
                       for c in DomicilioBancario.query.all()}
        self._qualificadores: dict = {}
        self._fechados: dict = {}

    def qualificador(self, codigo: str, ano: int):
        plano = self._resolver(self._planos, ano)
        chave = (plano, codigo)
        if chave not in self._qualificadores:
            candidatos = Qualificador.query.filter_by(num_qualificador=codigo,
                                                      num_ano_exercicio=plano).all()
            # o ATIVO tem preferência (referência)
            candidatos.sort(key=lambda q: (q.ind_status != 'A', -q.seq_qualificador))
            self._qualificadores[chave] = candidatos[0] if candidatos else None
        return self._qualificadores[chave]

    def fechado(self, ano: int) -> bool:
        from .exercicio_service import fechado

        if ano not in self._fechados:
            self._fechados[ano] = fechado(ano, fresca=True)
        return self._fechados[ano]


def _analisar_linha(numero: int, campos: list, inicio: date, fim: date, r: _Resolvedor):
    """`LinhaAnalisada` ou `None` (fora da competência)."""
    data_txt, codigo, banco, agencia, domicilio, tipo_txt, valor_txt = campos[:7]
    linha = LinhaAnalisada(numero, campos)
    try:
        linha.dat_lancamento = ler_data_br(data_txt)
    except RegraNegocioError as exc:
        linha.motivos.append(exc.mensagem)  # erro de data encerra a linha
        try:
            linha.valor = ler_numero_br(valor_txt)  # só para os totais (R12)
        except RegraNegocioError:
            pass
        return linha
    if not (inicio <= linha.dat_lancamento <= fim):
        return None  # fora da competência: não é erro, é contado à parte

    # conta
    if not (banco and agencia and domicilio):
        linha.motivos.append(CONTA_INCOMPLETA)
    else:
        conta = r.contas.get((banco, agencia, domicilio))
        if conta is None:
            linha.motivos.append(CONTA_NAO_ENCONTRADA)
        elif not conta.aceita_movimento_em(linha.dat_lancamento):
            from .conta_bancaria_service import exigir_conta_aceita

            try:
                exigir_conta_aceita(conta, linha.dat_lancamento)
            except RegraNegocioError as exc:
                linha.motivos.append(exc.mensagem)
        else:
            linha.conta = conta
    # exercício
    if r.fechado(linha.dat_lancamento.year):
        linha.motivos.append(mensagem_exercicio_fechado(linha.dat_lancamento.year))
    # valor
    try:
        valor = ler_numero_br(valor_txt)
        linha.valor = valor
        if valor == 0:
            linha.motivos.append(VALOR_ZERO)
        elif valor < 0:
            linha.motivos.append(VALOR_NEGATIVO)
        elif len(str(abs(valor)).split(".")[0].lstrip("0")) > MAX_ALGARISMOS_INTEIROS:
            linha.motivos.append(VALOR_EXCEDE)
    except RegraNegocioError as exc:
        linha.motivos.append(exc.mensagem)
    # qualificador (código, no plano que vale para o ano da data)
    if not codigo:
        linha.motivos.append(QUALIFICADOR_OBRIGATORIO)
    else:
        q = r.qualificador(codigo, linha.dat_lancamento.year)
        if q is None:
            linha.motivos.append(QUALIFICADOR_NAO_ENCONTRADO)
        elif q.ind_status != 'A':
            linha.motivos.append(QUALIFICADOR_INATIVO)
        elif not q.is_folha():
            linha.motivos.append(QUALIFICADOR_NAO_FOLHA)
        else:
            linha.qualificador = q
    # tipo
    if not tipo_txt:
        linha.motivos.append(TIPO_NAO_INFORMADO)
    elif tipo_txt not in ("C", "D"):
        linha.motivos.append(TIPO_INVALIDO)
    else:
        linha.cod_tipo = tipo_txt
    return linha


def _origens_substituiveis() -> list[int]:
    from .dominio_lancamento import ORIGEM_MANUAL, resolver_origem

    importado = OrigemLancamento.query.filter_by(dsc_origem_lancamento='Importado').first()
    return [resolver_origem(ORIGEM_MANUAL).cod_origem_lancamento] + (
        [importado.cod_origem_lancamento] if importado else [])


def analisar(content: bytes, filename: str, inicio: date, fim: date) -> Analise:
    """A análise da PRÉVIA e da CONFIRMAÇÃO (a mesma)."""
    exigir_competencia(inicio, fim)
    dados = ler_arquivo(content, filename)
    from .preprocessamento import MAX_LINHAS

    if len(dados) > MAX_LINHAS:  # o arquivo inteiro, antes de analisar
        raise RegraNegocioError(f"Arquivo excede o limite de {MAX_LINHAS} linhas")
    resolvedor = _Resolvedor()
    validas, rejeitadas, fora = [], [], 0
    for numero, campos in dados:
        linha = _analisar_linha(numero, campos, inicio, fim, resolvedor)
        if linha is None:
            fora += 1
        elif linha.motivos:
            rejeitadas.append(linha)
        else:
            validas.append(linha)
    if validas:
        origens = _origens_substituiveis()
        for linha in validas:
            # todos os ATIVOS iguais, de origem Manual ou Importado (automático nunca)
            linha.substituir = [l.seq_lancamento for l in Movimento.query.filter(
                Movimento.ind_status == 'A',
                Movimento.cod_origem_lancamento.in_(origens),
                Movimento.seq_conta == linha.conta.seq_conta,
                Movimento.dat_lancamento == linha.dat_lancamento,
                Movimento.val_lancamento == linha.valor,
                Movimento.cod_tipo_lancamento == linha.cod_tipo,
                Movimento.seq_qualificador == linha.qualificador.seq_qualificador,
            ).all()]
    return Analise(validas, rejeitadas, fora, len(dados))


def confirmar(content: bytes, filename: str, inicio: date, fim: date,
              somente_validas: bool = False) -> dict:
    """Refaz a análise SOB A TRAVA dos exercícios da competência e grava numa
    transação: inativa os substituídos e inclui os novos como Importado."""
    from ..auth.contexto import cod_pessoa_atual
    from .exercicio_service import exigir_aberto, travar_anos, travar_importacao_lancamentos

    exigir_competencia(inicio, fim)
    try:
        # trava ANTES de reanalisar (R15): a da importação (exclusiva — duas
        # confirmações simultâneas não dobram) e a do exercício (compartilhada)
        anos_da_competencia = range(inicio.year, fim.year + 1)
        travar_importacao_lancamentos(anos_da_competencia)
        travar_anos(anos_da_competencia)
        analise = analisar(content, filename, inicio, fim)
        if analise.rejeitadas and not somente_validas:
            raise RegraNegocioError(ARQUIVO_COM_ERROS)
        if not analise.validas:
            raise RegraNegocioError(SEM_LINHA_VALIDA)
        anos = {linha.dat_lancamento.year for linha in analise.validas}
        substituidos = sorted({seq for linha in analise.validas for seq in linha.substituir})
        if substituidos:
            anos |= {l.dat_lancamento.year for l in Movimento.query.filter(
                Movimento.seq_lancamento.in_(substituidos)).all()}
        for ano in sorted(anos):
            exigir_aberto(ano, "importar lançamento")
        importado = OrigemLancamento.query.filter_by(dsc_origem_lancamento='Importado').first()
        if importado is None:
            raise RegraNegocioError("Origem 'Importado' não encontrada no sistema")
        autor, hoje = cod_pessoa_atual(), relogio.hoje()
        for lanc in (Movimento.query.filter(Movimento.seq_lancamento.in_(substituidos)).all()
                     if substituidos else []):
            lanc.ind_status = 'I'
            lanc.dat_alteracao = hoje
            lanc.cod_pessoa_alteracao = autor
        for linha in analise.validas:
            db.session.add(Movimento(
                dat_lancamento=linha.dat_lancamento,
                seq_qualificador=linha.qualificador.seq_qualificador,
                val_lancamento=linha.valor, cod_tipo_lancamento=linha.cod_tipo,
                cod_origem_lancamento=importado.cod_origem_lancamento,
                seq_conta=linha.conta.seq_conta, cod_pessoa_inclusao=autor, ind_status='A'))
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return {"sucesso": len(analise.validas), "substituidos": len(substituidos),
            "rejeitadas": len(analise.rejeitadas)}


def modelo_csv() -> bytes:
    """O modelo para baixar: só o cabeçalho."""
    return (";".join(CABECALHO) + "\r\n").encode("utf-8")
