"""Importação de saldos em lote (spec saldo-por-fundo R14/R15).

Orquestra `gravar_saldo` (F2.1) e `upsert_fundo_pendente` (F2.2), linha a
linha com sucesso parcial. Consumidores: extração embutida (F3.x), endpoint
HTTP de ingestão (R16) e importação CSV manual (F2.5).

Recuperação de falha no meio do lote: reimportar — a gravação é idempotente
por chave (versionamento por inativação), o mesmo modelo das cargas da referência.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from ..models import DomicilioBancario, FundoInvestimento, PosicaoFundo
from .fundo_service import upsert_fundo_pendente
from .origem_saldo import resolver_sistema, resolver_tipo
from .saldo_fundo_service import exigir_fundo_ativo, gravar_saldo
from .validacao import RegraNegocioError


@dataclass
class LinhaLote:
    cod_banco: str
    num_agencia: str
    num_conta: str
    cod_fundo: str
    dsc_fundo: str
    val_saldo: Decimal
    # saldo-por-fundo R26: None = NÃO INFORMADO (copia do saldo substituído);
    # zero informado é zero
    val_aplicacoes: Decimal | None = None
    val_resgates: Decimal | None = None
    dat_saldo: date | None = None  # default: data do lote


@dataclass
class ResultadoImportacaoLote:
    arquivo_origem: str | None = None
    linhas_inseridas: int = 0
    linhas_com_erro: int = 0
    fundos_auto_cadastrados: list = field(default_factory=list)
    detalhe_erros: list = field(default_factory=list)
    # saldo-por-fundo R26: linhas que COPIARAM aplicação ou resgate ≠ 0 do
    # saldo substituído (cópia de zeros não conta)
    saldos_com_movimentacao_mantida: int = 0
    # importacao-arquivos R16: resultado por arquivo da importação pela tela
    por_arquivo: list = field(default_factory=list)

    @property
    def falha_sistemica(self) -> bool:
        """Nenhuma linha entrou e há erros — problema de configuração/fonte."""
        return self.linhas_inseridas == 0 and self.linhas_com_erro > 0


def _resolver_conta(cache: dict, linha: LinhaLote) -> DomicilioBancario:
    chave = (
        (linha.cod_banco or "").strip(),
        (linha.num_agencia or "").strip(),
        (linha.num_conta or "").strip(),
    )
    if chave not in cache:
        cache[chave] = DomicilioBancario.query.filter_by(
            cod_banco=chave[0], num_agencia=chave[1], num_conta=chave[2]
        ).first()
    conta = cache[chave]
    if conta is None:
        raise RegraNegocioError(
            f"Conta bancária {chave[0]}/{chave[1]}/{chave[2]} não cadastrada"
        )
    return conta


def _informado_ou_anterior(informado, anterior) -> tuple[Decimal, bool]:
    """`(valor, copiou_nao_zero)`: o informado vence, inclusive zero; não
    informado copia o anterior (0 sem anterior)."""
    if informado is not None:
        return Decimal(informado), False
    if anterior is None:
        return Decimal(0), False
    anterior = Decimal(str(anterior))
    return anterior, anterior != 0


def importar_lote(
    linhas: list[LinhaLote],
    dat_saldo_lote: date,
    sigla_sistema: str | None = None,
    arquivo_origem: str | None = None,
) -> ResultadoImportacaoLote:
    """Processa o lote linha a linha, com sucesso parcial (R14)."""
    # Origem inválida é erro de CHAMADA — validada antes de qualquer linha
    sigla_tipo = 'AUTOMATIZADO' if sigla_sistema else 'IMPORTADO'
    resolver_tipo(sigla_tipo)
    resolver_sistema(sigla_tipo, sigla_sistema)

    resultado = ResultadoImportacaoLote(arquivo_origem=arquivo_origem)
    cache_contas: dict = {}

    for numero, linha in enumerate(linhas, start=1):
        try:
            conta = _resolver_conta(cache_contas, linha)

            cod_fundo = (linha.cod_fundo or "").strip()
            fundo = FundoInvestimento.query.filter_by(cod_fundo=cod_fundo).first()
            if fundo is None:
                fundo = upsert_fundo_pendente(cod_fundo, linha.dsc_fundo, sigla_sistema)
                resultado.fundos_auto_cadastrados.append(fundo.cod_fundo)
            exigir_fundo_ativo(fundo)

            dat_saldo = linha.dat_saldo or dat_saldo_lote
            val_saldo = Decimal(linha.val_saldo)
            anterior = PosicaoFundo.query.filter_by(
                seq_conta=conta.seq_conta, seq_fundo=fundo.seq_fundo, dat_saldo=dat_saldo,
                ind_status='A').first()
            aplicacoes, manteve_apl = _informado_ou_anterior(
                linha.val_aplicacoes, anterior.val_aplicacoes if anterior else None)
            resgates, manteve_resg = _informado_ou_anterior(
                linha.val_resgates, anterior.val_resgates if anterior else None)
            gravar_saldo(
                seq_conta=conta.seq_conta,
                seq_fundo=fundo.seq_fundo,
                dat_saldo=dat_saldo,
                val_saldo=val_saldo,
                val_aplicacoes=aplicacoes,
                val_resgates=resgates,
                sigla_tipo_origem=sigla_tipo,
                sigla_sistema_origem=sigla_sistema,
            )
            resultado.linhas_inseridas += 1
            if manteve_apl or manteve_resg:
                resultado.saldos_com_movimentacao_mantida += 1
        except (RegraNegocioError, InvalidOperation) as exc:
            mensagem = getattr(exc, "mensagem", None) or "Valor monetário inválido"
            resultado.linhas_com_erro += 1
            resultado.detalhe_erros.append({"linha": numero, "mensagem": mensagem})

    return resultado
