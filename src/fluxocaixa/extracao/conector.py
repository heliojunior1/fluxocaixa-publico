"""Contrato de conector da extração embutida (spec extracao-configuravel R2).

Um conector é um plugin: declara `tipo` (chave do registry), `schema_config`
(modelo Pydantic que valida o `json_config` da fonte e marca campos secretos
com `json_schema_extra={"secreto": True}`), sabe testar conexão e extrair
linhas para uma janela de datas. Conectores de produção chegam nas features
F3.2 (FTP/arquivo), F3.3 (API REST) e F3.4 (banco SQL).
"""
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol, runtime_checkable

from pydantic import BaseModel


@dataclass(frozen=True)
class Janela:
    """Intervalo de datas de uma execução (inclusive nas duas pontas)."""

    data_inicio: date
    data_fim: date
    # exercício-alvo da extração (extracao R24): conector que filtra por
    # exercício (consulta SQL com `:ano`) recebe uma chamada por exercício
    # aberto; os demais o ignoram
    num_ano_exercicio: int | None = None


@dataclass
class LinhaExtraida:
    """Linha normalizada que o conector entrega ao núcleo (vira `LinhaLote`)."""

    cod_banco: str
    num_agencia: str
    num_conta: str
    cod_fundo: str
    dsc_fundo: str
    val_saldo: Decimal
    # saldo-por-fundo R26: None = não informado pela fonte (a carga copia do
    # saldo substituído)
    val_aplicacoes: Decimal | None = None
    val_resgates: Decimal | None = None
    dat_saldo: date | None = None  # default: data fim da janela
    # Linha crua da origem, preenchida quando o layout liga `capturar_atributos`
    # (destino LANCAMENTO → staging). O caminho de saldo ignora este campo.
    json_atributos: dict | None = None
    # extracao R24: exercício da linha na origem e data de REGISTRO
    # (contabilização). `dat_saldo` continua sendo a data do MOVIMENTO, que
    # vira a data do lançamento. Valores crus — coagidos na staging.
    num_ano_exercicio: object | None = None
    dat_registro: object | None = None
    # anulação de documento (extracao R31): a chave do documento e, na fonte
    # de anulações, o documento de anulação e a data de cancelamento
    cod_documento: object | None = None
    cod_documento_anulacao: object | None = None
    dat_cancelamento: object | None = None
    # importacao-arquivos R17: linha física no arquivo (motor de layout)
    numero_linha: int | None = None
    # posição contábil por conta (saldo-por-fundo R28): fonte, unidade gestora,
    # descritivos e os três valores — só no destino POSICAO_CONTABIL
    cod_fonte: object | None = None
    cod_unidade_gestora: object | None = None
    sgl_unidade_gestora: object | None = None
    nom_conta: object | None = None
    nom_fonte: object | None = None
    val_conta_corrente: Decimal | None = None
    val_aplicacao: Decimal | None = None
    val_total: Decimal | None = None
    # extracao R36: erro de coerção de um campo da posição — a linha segue ao
    # serviço com a chave e PROTEGE a posição gravada da inativação
    erro_previo: str | None = None
    # extracao R40: campos do documento a pagar, crus (o serviço valida)
    documento: dict | None = None


@dataclass
class ErroLinha:
    """Erro de conteúdo em UMA linha do arquivo — pontual, não aborta a extração.

    Conectores de arquivo (F3.2) emitem `ErroLinha` para linhas malformadas;
    `executar_fonte` soma-os aos erros do lote (spec R2/R3). Conectores que não
    produzem erros de linha (DEMO_MANUAL, ConectorFake) emitem só `LinhaExtraida`.
    """

    numero: int          # linha no arquivo (1-based, conta o header)
    arquivo: str         # nome do arquivo de origem
    mensagem: str        # motivo pt-BR, sem stack
    # aviso informativo (ex.: "API sem histórico"): vai ao detalhe da
    # execução, mas NÃO conta como erro (não incrementa qtd_linhas_erro)
    aviso: bool = False
    # extracao R33: dia do ARQUIVO recusado inteiro (a repescagem não conta
    # o dia como carregado)
    dia_recusado: date | None = None


@dataclass
class ResultadoTeste:
    ok: bool
    mensagem: str


@runtime_checkable
class Conector(Protocol):
    tipo: str
    schema_config: type[BaseModel]

    def testar_conexao(self, config: dict) -> ResultadoTeste:
        ...

    def extrair(
        self, config: dict, layout: dict | None, janela: Janela
    ) -> Iterable[LinhaExtraida | ErroLinha]:
        ...
