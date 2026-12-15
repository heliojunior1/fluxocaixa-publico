"""Gravação de saldo por (conta, fundo, dia) — spec saldo-por-fundo R3/R4.

Invariantes:
- versionamento por inativação: a linha ativa da chave é inativada e uma nova
  é inserida — NUNCA UPDATE de valores nem DELETE físico;
- coerência tipo × sistema de origem (RegraNegocioError);
- `Decimal` de ponta a ponta.

Este serviço é o bloco que o `importar_lote` (F2.3) consome.
"""
from datetime import date
from decimal import Decimal

from ..auth.contexto import cod_pessoa_atual
from ..models import DomicilioBancario, FundoInvestimento, PosicaoFundo
from ..models.base import db
from .origem_saldo import resolver_sistema as _resolver_sistema
from .origem_saldo import resolver_tipo as _resolver_tipo
from .validacao import RegraNegocioError
from ..utils import relogio

# saldo-por-fundo R25 (CH-21, mensagens literais da referência)
MSG_SO_MOVIMENTACAO = "Em saldo de origem automatizada, só aplicações e resgates podem ser alterados."
MSG_AUTOMATIZADO_NAO_EXCLUI = "Saldo de origem automatizada não pode ser excluído."
MSG_DUPLICADO = "Já existe saldo ativo para esta conta, fundo e data."
MSG_FUNDO_INATIVO = "O fundo informado está inativo."


def eh_automatizado(saldo) -> bool:
    """Origem AUTOMATIZADO (carga com sistema de origem). IMPORTADO (CSV, API
    sem origem) e MANUAL seguem livres, como na referência."""
    from ..models import CanalSaldo

    tipo = db.session.get(CanalSaldo, saldo.seq_tipo_origem)
    return tipo is not None and tipo.txt_sigla == 'AUTOMATIZADO'


def exigir_fundo_ativo(fundo) -> None:
    if fundo is not None and fundo.ind_status != 'A':
        raise RegraNegocioError(MSG_FUNDO_INATIVO)


def gravar_saldo(
    seq_conta: int,
    seq_fundo: int,
    dat_saldo: date,
    val_saldo: Decimal,
    val_aplicacoes: Decimal = Decimal(0),
    val_resgates: Decimal = Decimal(0),
    sigla_tipo_origem: str = 'MANUAL',
    sigla_sistema_origem: str | None = None,
    origem_de: PosicaoFundo | None = None,
) -> PosicaoFundo:
    """Grava o saldo da chave, preservando o histórico por inativação.

    `origem_de`: a edição repete tipo e sistema da linha substituída SEM
    revalidar a situação do sistema (sistema inativado depois não impede
    corrigir aplicações e resgates — saldo-por-fundo R25)."""
    if origem_de is not None:
        seq_tipo, seq_sistema = origem_de.seq_tipo_origem, origem_de.seq_sistema_origem
    else:
        tipo = _resolver_tipo(sigla_tipo_origem)
        sistema = _resolver_sistema(sigla_tipo_origem, sigla_sistema_origem)
        seq_tipo = tipo.seq_tipo_origem_saldo
        seq_sistema = sistema.seq_sistema_origem if sistema else None

    conta = DomicilioBancario.query.get(seq_conta)
    if conta is None:
        raise RegraNegocioError("Conta bancária inexistente")
    # conta vale até a véspera da inativação (cadastros-nucleo R34)
    from .conta_bancaria_service import exigir_conta_aceita

    exigir_conta_aceita(conta, dat_saldo)
    if FundoInvestimento.query.get(seq_fundo) is None:
        raise RegraNegocioError("Fundo inexistente")

    ativa = PosicaoFundo.query.filter_by(
        seq_conta=seq_conta, seq_fundo=seq_fundo, dat_saldo=dat_saldo, ind_status='A'
    ).first()
    if ativa is not None:
        ativa.ind_status = 'I'
        ativa.dat_alteracao = relogio.hoje()
        ativa.cod_pessoa_alteracao = cod_pessoa_atual()

    novo = PosicaoFundo(
        seq_conta=seq_conta,
        seq_fundo=seq_fundo,
        dat_saldo=dat_saldo,
        val_saldo=Decimal(val_saldo),
        val_aplicacoes=Decimal(val_aplicacoes),
        val_resgates=Decimal(val_resgates),
        seq_tipo_origem=seq_tipo,
        seq_sistema_origem=seq_sistema,
        ind_status='A',
        cod_pessoa_inclusao=cod_pessoa_atual(),
    )
    db.session.add(novo)
    db.session.commit()
    return novo


def inativar_saldo(seq_conta: int, seq_fundo: int, dat_saldo: date) -> bool:
    """Inativa a linha ativa da chave sem inserir substituta (spec R19).

    O "excluir" da tela — preserva o histórico. Retorna True se inativou algo.
    """
    ativa = PosicaoFundo.query.filter_by(
        seq_conta=seq_conta, seq_fundo=seq_fundo, dat_saldo=dat_saldo, ind_status='A'
    ).first()
    if ativa is None:
        return False
    if eh_automatizado(ativa):
        raise RegraNegocioError(MSG_AUTOMATIZADO_NAO_EXCLUI)
    ativa.ind_status = 'I'
    ativa.dat_alteracao = relogio.hoje()
    ativa.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return True
