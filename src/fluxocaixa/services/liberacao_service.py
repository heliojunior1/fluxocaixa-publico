"""Ciclo de vida da liberação financeira (spec desembolso R1–R4).

Criação (rascunho) → confirmação → cancelamento, sempre com o livro de
eventos gravado NA MESMA transação do estado (D1 do change). O saldo
liberado pendente é derivado aqui — origem única, nunca persistido (D3).
Apropriar/estornar são operações internas (a UI chega na F7.1b).
"""
from datetime import date, timedelta
from decimal import Decimal

from ..auth.contexto import cod_pessoa_atual
from ..models import (
    FonteRecurso,
    AutorizacaoDesembolso,
    LiberacaoEvento,
    Orgao,
    PagamentoLiberacao,
    Qualificador,
)
from ..models.base import db
from ..models.liberacao import (
    APROPRIACAO,
    ESTORNO,
    EVENTO_CANCELAMENTO,
    EVENTO_CONFIRMACAO,
    EVENTO_CRIACAO,
    NATUREZA_DISCRICIONARIA,
    NATUREZAS,
    SITUACAO_CANCELADA,
    SITUACAO_CONFIRMADA,
    SITUACAO_RASCUNHO,
)
from .validacao import ConfirmacaoNecessariaError, RegraNegocioError
from ..utils import relogio


def _get_ou_erro(seq_liberacao: int) -> AutorizacaoDesembolso:
    liberacao = AutorizacaoDesembolso.query.get(seq_liberacao)
    if liberacao is None or liberacao.ind_status != 'A':
        raise RegraNegocioError("Liberação inexistente")
    return liberacao


def _evento(liberacao: AutorizacaoDesembolso, tipo: str, justificativa: str | None = None,
            referencia_snapshot: str | None = None) -> None:
    db.session.add(LiberacaoEvento(
        seq_liberacao=liberacao.seq_liberacao,
        cod_tipo_evento=tipo,
        dsc_justificativa=justificativa,
        dsc_referencia_snapshot=referencia_snapshot,
        dat_evento=relogio.hoje(),
        cod_pessoa_evento=cod_pessoa_atual(),
    ))


def criar_liberacao(
    dat_liberacao: date,
    cod_orgao: int,
    seq_qualificador: int,
    seq_fonte_recurso: int | None,
    val_liberacao: Decimal,
    dsc_liberacao: str | None = None,
    dsc_justificativa: str | None = None,
    cod_natureza_obrigacao: str = NATUREZA_DISCRICIONARIA,
    dsc_base_legal: str | None = None,
    dat_prevista_desembolso: date | None = None,
) -> AutorizacaoDesembolso:
    """Cria a liberação em RASCUNHO, com o evento de criação (R1/R2)."""
    orgao = Orgao.query.get(cod_orgao)
    if orgao is None or orgao.ind_status != 'A':
        raise RegraNegocioError("Órgão inexistente ou inativo")

    qualificador = Qualificador.query.get(seq_qualificador)
    if qualificador is None or qualificador.ind_status != 'A' or not qualificador.is_folha():
        raise RegraNegocioError("Liberação exige qualificador folha ativo")
    if qualificador.tipo_fluxo != 'despesa':
        raise RegraNegocioError("Liberação exige qualificador de despesa")

    # obrigatória e SEM default — pré-marcar seria classificação silenciosa
    if seq_fonte_recurso is None:
        raise RegraNegocioError("Fonte de recursos é obrigatória na liberação")
    fonte = FonteRecurso.query.get(seq_fonte_recurso)
    if fonte is None or fonte.ind_status != 'A':
        raise RegraNegocioError("Fonte de recursos inexistente ou inativa")

    if val_liberacao is None or Decimal(val_liberacao) <= 0:
        raise RegraNegocioError("Valor da liberação deve ser positivo")

    if cod_natureza_obrigacao not in NATUREZAS:
        raise RegraNegocioError("Natureza da obrigação inválida")

    liberacao = AutorizacaoDesembolso(
        dat_liberacao=dat_liberacao,
        dat_prevista_desembolso=dat_prevista_desembolso or dat_liberacao,
        cod_orgao=cod_orgao,
        seq_qualificador=seq_qualificador,
        seq_fonte_recurso=seq_fonte_recurso,
        val_liberacao=Decimal(val_liberacao).quantize(Decimal("0.01")),
        dsc_liberacao=(dsc_liberacao or "").strip() or None,
        dsc_justificativa=(dsc_justificativa or "").strip() or None,
        cod_natureza_obrigacao=cod_natureza_obrigacao,
        dsc_base_legal=(dsc_base_legal or "").strip() or None,
        cod_situacao=SITUACAO_RASCUNHO,
        ind_status='A',
        cod_pessoa_inclusao=cod_pessoa_atual(),
    )
    db.session.add(liberacao)
    db.session.flush()
    _evento(liberacao, EVENTO_CRIACAO)
    db.session.commit()
    return liberacao


def confirmar_liberacao(seq_liberacao: int,
                        referencia_snapshot: str | None = None,
                        confirmado: bool = False) -> AutorizacaoDesembolso:
    """rascunho → confirmada, com evento (R2) e teto da LOA (R18).

    Exceder o autorizado do qualificador é ALERTA consciente, nunca bloqueio:
    sem `confirmado=true` recusa citando o excedente; com ele, confirma e o
    evento registra o excedente. O teto é a dotação atualizada quando houver
    (F8.1); sem dotação, a LOA."""
    from .previsto_loa_service import excedente_do_teto

    liberacao = _get_ou_erro(seq_liberacao)
    if liberacao.cod_situacao != SITUACAO_RASCUNHO:
        raise RegraNegocioError("Só liberação em rascunho pode ser confirmada")

    justificativas = []
    excedente = excedente_do_teto(liberacao)
    if excedente is not None:
        if not confirmado:
            raise ConfirmacaoNecessariaError(
                "Liberação excede o autorizado do exercício em "
                f"R$ {excedente} — confirme explicitamente para prosseguir",
                operacao="confirmar_liberacao_acima_do_autorizado",
                impacto={"excedente": str(excedente)})
        justificativas.append(f"Teto do autorizado excedido em R$ {excedente}")

    # F8.4 (R23–R24): gates pelo liquidado não pago — SÓ quando o recorte tem
    # liquidação importada; a liberação INDIVIDUAL é comparada com o estoque
    # (que já é líquido dos P — abater as confirmadas dupla-contaria)
    from .execucao_orcamentaria_service import (
        fontes_do_liquidado,
        liquidado_nao_pago_do,
    )

    ano = liberacao.dat_liberacao.year
    estoque = liquidado_nao_pago_do(ano, liberacao.cod_orgao,
                                    liberacao.seq_qualificador)
    if estoque is not None:
        excedente_liquidado = Decimal(liberacao.val_liberacao) - estoque
        if excedente_liquidado > 0:
            if not confirmado:
                raise ConfirmacaoNecessariaError(
                    "Liberação excede o liquidado não pago do órgão em "
                    f"R$ {excedente_liquidado.quantize(Decimal('0.01'))} — "
                    "confirme explicitamente para prosseguir",
                    operacao="confirmar_liberacao_acima_do_liquidado",
                    impacto={"excedente": str(excedente_liquidado.quantize(Decimal('0.01')))})
            justificativas.append(
                "Liquidado não pago excedido em "
                f"R$ {excedente_liquidado.quantize(Decimal('0.01'))}")
        fontes = fontes_do_liquidado(ano, liberacao.cod_orgao,
                                     liberacao.seq_qualificador)
        if fontes and liberacao.seq_fonte_recurso not in fontes:
            if not confirmado:
                raise ConfirmacaoNecessariaError(
                    "Fonte da liberação diverge das fontes do liquidado não "
                    "pago do órgão — confirme explicitamente para prosseguir",
                    operacao="confirmar_liberacao_fonte_divergente")
            justificativas.append("Fonte divergente do liquidado não pago")

    liberacao.cod_situacao = SITUACAO_CONFIRMADA
    liberacao.dat_alteracao = relogio.hoje()
    liberacao.cod_pessoa_alteracao = cod_pessoa_atual()
    _evento(liberacao, EVENTO_CONFIRMACAO,
            justificativa=" · ".join(justificativas) or None,
            referencia_snapshot=referencia_snapshot)
    db.session.commit()
    return liberacao


def msg_liberacao_de_lote(lote) -> str:
    return f"Liberação gerada pelo lote {lote}: anule o documento pelo lote."


def devolver_a_rascunho(seq_liberacao: int) -> None:
    """Não existe (R2) — confirmada não volta a rascunho."""
    raise RegraNegocioError("Liberação confirmada não volta a rascunho")


def cancelar_liberacao(seq_liberacao: int, justificativa: str | None = None,
                       confirmado: bool = False) -> AutorizacaoDesembolso:
    """rascunho/confirmada → cancelada, com evento e justificativa (R2); sob
    a trava do lote (desembolso R60): não corre com uma apropriação."""
    from .lote_documento_service import _trava

    with _trava():
        return _cancelar_liberacao(seq_liberacao, justificativa, confirmado)


def _cancelar_liberacao(seq_liberacao: int, justificativa: str | None, confirmado: bool) -> AutorizacaoDesembolso:
    liberacao = _get_ou_erro(seq_liberacao)
    if liberacao.cod_situacao == SITUACAO_CANCELADA:
        raise RegraNegocioError("Liberação já está cancelada")
    if liberacao.seq_lote_documento_item is not None:
        # desembolso R53: o documento do lote ficaria "liberado" sem liberação
        from ..models import LoteDocumentoItem

        item = db.session.get(LoteDocumentoItem, liberacao.seq_lote_documento_item)
        raise RegraNegocioError(msg_liberacao_de_lote(item.seq_lote_documento if item else '?'))

    if liberacao.cod_situacao == SITUACAO_CONFIRMADA:
        if not confirmado:
            raise ConfirmacaoNecessariaError(
                "Cancelar liberação confirmada exige confirmação explícita",
                operacao="cancelar_liberacao_confirmada")
        if consumo_da_liberacao(seq_liberacao) > 0:
            raise RegraNegocioError(
                "Liberação possui apropriações — estorne-as antes de cancelar")

    liberacao.cod_situacao = SITUACAO_CANCELADA
    liberacao.dat_alteracao = relogio.hoje()
    liberacao.cod_pessoa_alteracao = cod_pessoa_atual()
    _evento(liberacao, EVENTO_CANCELAMENTO,
            justificativa=(justificativa or "").strip() or None)
    db.session.commit()
    return liberacao


# ---------------------------------------------------------------------------
# Apropriação (interno — a UI/regra de candidatas chega na F7.1b)
# ---------------------------------------------------------------------------

def consumo_da_liberacao(seq_liberacao: int) -> Decimal:
    """Consumo = Σ apropriações − Σ estornos (linhas-evento, nunca coluna)."""
    total = Decimal("0.00")
    for evento in PagamentoLiberacao.query.filter_by(seq_liberacao=seq_liberacao).all():
        if evento.cod_tipo_evento == APROPRIACAO:
            total += Decimal(evento.val_apropriado)
        elif evento.cod_tipo_evento == ESTORNO:
            total -= Decimal(evento.val_apropriado)
    return total.quantize(Decimal("0.01"))


def consumo_por_liberacao(seqs=None, ate: date | None = None) -> dict:
    """{seq_liberacao: consumo} numa consulta agrupada (desembolso R51,
    CH-45d): com uma liberação por documento do lote, a leitura por linha de
    `consumo_da_liberacao` virava uma consulta por liberação. Sem `seqs`, de
    todas; liberação sem evento fica fora (consumo zero)."""
    from sqlalchemy import case, func

    sinal = case((PagamentoLiberacao.cod_tipo_evento == APROPRIACAO, PagamentoLiberacao.val_apropriado),
                 (PagamentoLiberacao.cod_tipo_evento == ESTORNO, -PagamentoLiberacao.val_apropriado), else_=0)
    consulta = db.session.query(PagamentoLiberacao.seq_liberacao, func.sum(sinal))
    if ate is not None:
        # desembolso R54: consumo pela data do PAGAMENTO (o caixa da véspera já
        # sentiu o que foi pago até ela, mesmo apropriado depois) — revisão M2;
        # o estorno cai na mesma data e anula a apropriação em todas as datas
        from ..models import Pagamento

        from sqlalchemy import and_, or_

        # o estorno PELO DOCUMENTO (cancelamento na origem, CH-46b1) vale da
        # data dele em diante: o caixa da véspera ainda não viu o dinheiro voltar
        consulta = (consulta.join(Pagamento, Pagamento.seq_pagamento == PagamentoLiberacao.seq_pagamento)
                    .filter(or_(and_(PagamentoLiberacao.cod_origem_evento == 'D',
                                     PagamentoLiberacao.cod_tipo_evento == ESTORNO,
                                     PagamentoLiberacao.dat_evento <= ate),
                                and_(or_(PagamentoLiberacao.cod_origem_evento != 'D',
                                         PagamentoLiberacao.cod_tipo_evento != ESTORNO),
                                     Pagamento.dat_pagamento <= ate))))
    saida: dict = {}
    if seqs is not None:
        seqs = list(seqs)
        if not seqs:
            return saida
        partes = [seqs[i:i + 500] for i in range(0, len(seqs), 500)]
    else:
        partes = [None]
    for parte in partes:
        filtrada = consulta if parte is None else consulta.filter(PagamentoLiberacao.seq_liberacao.in_(parte))
        for seq, total in filtrada.group_by(PagamentoLiberacao.seq_liberacao):
            saida[seq] = Decimal(str(total or 0)).quantize(Decimal("0.01"))
    return saida


def saldo_liberado_pendente(seq_fonte_recurso: int | None = None,
                            cod_orgao: int | None = None,
                            seq_qualificador: int | None = None,
                            ate: date | None = None) -> Decimal:
    """Pendente = Σ confirmadas − consumo (R3). Derivado — ORIGEM ÚNICA.

    Rascunhos e canceladas ficam fora. Enquanto a F7.1b não existir, o número
    É o total liberado não baixado (a tela rotula).
    """
    q = AutorizacaoDesembolso.query.filter_by(ind_status='A', cod_situacao=SITUACAO_CONFIRMADA)
    if seq_fonte_recurso is not None:
        q = q.filter(AutorizacaoDesembolso.seq_fonte_recurso == seq_fonte_recurso)
    if cod_orgao is not None:
        q = q.filter(AutorizacaoDesembolso.cod_orgao == cod_orgao)
    if seq_qualificador is not None:
        q = q.filter(AutorizacaoDesembolso.seq_qualificador == seq_qualificador)

    liberacoes = q.all()
    consumos = consumo_por_liberacao((l.seq_liberacao for l in liberacoes), ate=ate)
    total = Decimal("0.00")
    for liberacao in liberacoes:
        aberto = Decimal(liberacao.val_liberacao) - consumos.get(liberacao.seq_liberacao, Decimal("0.00"))
        # com `ate` (trava do lote, R54): por liberação, nunca negativo
        total += max(aberto, Decimal("0.00")) if ate is not None else aberto
    return total.quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# Visão semanal (R4)
# ---------------------------------------------------------------------------

def semana_util_de(referencia: date) -> list[date]:
    """Segunda a sexta da semana da data de referência."""
    segunda = referencia - timedelta(days=referencia.weekday())
    return [segunda + timedelta(days=i) for i in range(5)]


def visao_semanal(referencia: date) -> dict:
    """Liberações da semana útil agrupadas por natureza (não gerenciável ×
    discricionária) → órgão, com totais por dia e por semana."""
    dias = semana_util_de(referencia)
    # desembolso R65 (CH-46c): sábado e domingo entram só quando há liberação
    # neles (aprovação de lote no fim de semana não some da grade)
    domingo = dias[0] + timedelta(days=6)
    liberacoes = (AutorizacaoDesembolso.query
                  .filter(AutorizacaoDesembolso.ind_status == 'A',
                          AutorizacaoDesembolso.cod_situacao != SITUACAO_CANCELADA,
                          AutorizacaoDesembolso.dat_liberacao >= dias[0],
                          AutorizacaoDesembolso.dat_liberacao <= domingo)
                  .order_by(AutorizacaoDesembolso.dat_liberacao)
                  .all())
    dias = dias + sorted({l.dat_liberacao for l in liberacoes if l.dat_liberacao.weekday() >= 5})

    # desembolso R53: liberações de lote viram UMA linha por lote × órgão × dia
    from types import SimpleNamespace

    from ..models import LoteDocumentoItem

    itens_lote = {i.seq_lote_documento_item: i.seq_lote_documento for i in LoteDocumentoItem.query.filter(
        LoteDocumentoItem.seq_lote_documento_item.in_(
            {l.seq_lote_documento_item for l in liberacoes if l.seq_lote_documento_item}))} if any(
        l.seq_lote_documento_item for l in liberacoes) else {}
    grupos: dict = {}
    totais_dia = {d: Decimal("0.00") for d in dias}
    agregadas: dict = {}
    for liberacao in liberacoes:
        chave_grupo = 'nao_gerenciavel' if liberacao.nao_gerenciavel else 'discricionaria'
        grupo = grupos.setdefault(chave_grupo, {})
        orgao = grupo.setdefault(liberacao.cod_orgao, [])
        totais_dia[liberacao.dat_liberacao] += Decimal(liberacao.val_liberacao)
        if liberacao.seq_lote_documento_item is None:
            orgao.append(liberacao)
            continue
        lote = itens_lote.get(liberacao.seq_lote_documento_item)
        chave = (chave_grupo, lote, liberacao.cod_orgao, liberacao.dat_liberacao)
        linha = agregadas.get(chave)
        if linha is None:
            linha = agregadas[chave] = SimpleNamespace(
                seq_lote=lote, cod_orgao=liberacao.cod_orgao, dat_liberacao=liberacao.dat_liberacao,
                val_liberacao=Decimal("0.00"), documentos=set(), nao_gerenciavel=liberacao.nao_gerenciavel)
            orgao.append(linha)
        linha.val_liberacao += Decimal(liberacao.val_liberacao)
        linha.documentos.add(liberacao.seq_lote_documento_item)

    return {
        'dias': dias,
        'grupos': grupos,
        'totais_dia': totais_dia,
        'total_semana': sum(totais_dia.values(), Decimal("0.00")),
    }
