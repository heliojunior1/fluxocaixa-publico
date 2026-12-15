"""Pagamentos do desembolso (spec desembolso R6–R8).

Criação/alteração/exclusão alinhadas às convenções e o fluxo de apropriação
pagamento↔liberação: candidatas do mesmo órgão/qualificador/fonte, estouro
proibido nos dois sentidos (pendente nunca negativo), estorno como
linha-evento e **fonte herdada da apropriação** (monofonte — nunca editada
diretamente no pagamento).
"""
from decimal import Decimal

from ..auth.contexto import cod_pessoa_atual
from ..domain import PagamentoCreate, PagamentoOut
from ..models import AutorizacaoDesembolso, Pagamento, PagamentoLiberacao
from ..models.base import db
from ..models.liberacao import APROPRIACAO, ESTORNO, SITUACAO_CONFIRMADA
from ..repositories import PagamentoRepository
from .liberacao_service import consumo_da_liberacao, consumo_por_liberacao
from .validacao import ConfirmacaoNecessariaError, RegraNegocioError
from ..utils import relogio


def list_pagamentos(repo: PagamentoRepository | None = None):
    repo = repo or PagamentoRepository()
    return repo.list_pagamentos(), repo.list_orgaos(), repo.list_qualificadores()


MSG_AUTOMATICA = ("Apropriação feita pelo documento de origem: ela acompanha o pagamento e não é "
                  "estornada manualmente.")
MSG_JA_ESTORNADA = "Esta apropriação já foi estornada."
MSG_DA_CARGA = "Pagamento vindo da carga não é alterado nem excluído pela tela."
MSG_DOCUMENTO_ORIGEM = "O documento de origem tem no máximo 60 caracteres."


def msg_ligado_ao_documento(orgao, documento) -> str:
    return f"Pagamento ligado ao documento {orgao}/{documento}: a apropriação é automática."


def _trava_do_lote():
    """desembolso R60 (CH-46b1): apropriar, estornar, sincronizar e cancelar
    liberação disputam a mesma trava da aprovação e da anulação do lote."""
    from .lote_documento_service import _trava

    return _trava()


def _documento_origem(valor) -> str | None:
    texto = valor.replace('\x00', '').strip() if isinstance(valor, str) else ''
    if len(texto) > 60:
        raise RegraNegocioError(MSG_DOCUMENTO_ORIGEM)
    return texto or None


def _get_ou_erro(seq_pagamento: int) -> Pagamento:
    pagamento = Pagamento.query.get(seq_pagamento)
    if pagamento is None or pagamento.ind_status != 'A':
        raise RegraNegocioError("Pagamento inexistente")
    return pagamento


def create_pagamento(data: PagamentoCreate, repo: PagamentoRepository | None = None) -> PagamentoOut:
    # Escrita NOVA exige qualificador; a coluna fica nullable pelo legado (R6)
    if data.seq_qualificador is None:
        raise RegraNegocioError("Pagamento exige qualificador")
    if data.val_pagamento is None or not Decimal(data.val_pagamento).is_finite() or Decimal(data.val_pagamento) <= 0:
        raise RegraNegocioError("Valor do pagamento deve ser positivo")
    if Decimal(data.val_pagamento) >= Decimal("1e16"):   # Numeric(18, 2): 16 dígitos inteiros (revisão R4)
        raise RegraNegocioError("Valor do pagamento acima do permitido.")
    data.cod_documento_origem = _documento_origem(data.cod_documento_origem)
    repo = repo or PagamentoRepository()
    pag = repo.create(data, cod_pessoa=cod_pessoa_atual())
    if pag.cod_documento_origem:
        sincronizar_pagamento(pag.seq_pagamento)
    return PagamentoOut(
        seq_pagamento=pag.seq_pagamento,
        dat_pagamento=pag.dat_pagamento,
        cod_orgao=pag.cod_orgao,
        seq_qualificador=pag.seq_qualificador,
        val_pagamento=pag.val_pagamento,
        dsc_pagamento=pag.dsc_pagamento,
    )


def alterar_pagamento(seq_pagamento: int, val_pagamento: Decimal | None = None,
                      dsc_pagamento: str | None = None,
                      seq_qualificador: int | None = None) -> Pagamento:
    """Alteração com a trava do apropriado (R6)."""
    pagamento = _get_ou_erro(seq_pagamento)
    if pagamento.cod_origem == 'A':
        raise RegraNegocioError(MSG_DA_CARGA)
    if val_pagamento is not None:
        val_pagamento = Decimal(val_pagamento)
        if val_pagamento <= 0:
            raise RegraNegocioError("Valor do pagamento deve ser positivo")
        # o apropriado pelo documento se ajusta ao valor novo (sincronização)
        if val_pagamento < consumo_do_pagamento(seq_pagamento, origem='M'):
            raise RegraNegocioError(
                "Valor não pode ficar abaixo do total já apropriado")
        pagamento.val_pagamento = val_pagamento.quantize(Decimal("0.01"))
    if dsc_pagamento is not None:
        pagamento.dsc_pagamento = dsc_pagamento.strip() or None
    if seq_qualificador is not None:
        pagamento.seq_qualificador = seq_qualificador
    pagamento.dat_alteracao = relogio.hoje()
    pagamento.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    if pagamento.cod_documento_origem:
        sincronizar_pagamento(pagamento.seq_pagamento)
    return pagamento


def excluir_pagamento(seq_pagamento: int, confirmado: bool = False) -> Pagamento:
    """Exclusão LÓGICA, com trava de apropriação (R6)."""
    pagamento = _get_ou_erro(seq_pagamento)
    if pagamento.cod_origem == 'A':
        raise RegraNegocioError(MSG_DA_CARGA)
    if not confirmado:
        raise ConfirmacaoNecessariaError("Excluir pagamento exige confirmação explícita",
                                         operacao="excluir_pagamento")
    if consumo_do_pagamento(seq_pagamento, origem='M') > 0:
        raise RegraNegocioError(
            "Pagamento possui apropriações — estorne-as antes de excluir")
    pagamento.ind_status = 'I'
    pagamento.dat_alteracao = relogio.hoje()
    pagamento.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    if pagamento.cod_documento_origem:   # excluído: o apropriado pelo documento reabre
        sincronizar_pagamento(pagamento.seq_pagamento)
    return pagamento


# ---------------------------------------------------------------------------
# Apropriação (R7/R8)
# ---------------------------------------------------------------------------

def consumo_do_pagamento(seq_pagamento: int, origem: str | None = None) -> Decimal:
    """Σ apropriações − Σ estornos do pagamento (linhas-evento); com
    `origem`, só as manuais ('M') ou só as pelo documento ('D')."""
    total = Decimal("0.00")
    consulta = PagamentoLiberacao.query.filter_by(seq_pagamento=seq_pagamento)
    if origem is not None:
        consulta = consulta.filter_by(cod_origem_evento=origem)
    for evento in consulta.all():
        if evento.cod_tipo_evento == APROPRIACAO:
            total += Decimal(evento.val_apropriado)
        elif evento.cod_tipo_evento == ESTORNO:
            total -= Decimal(evento.val_apropriado)
    return total.quantize(Decimal("0.01"))


def candidatas_para(seq_pagamento: int) -> list[dict]:
    """Liberações candidatas: confirmadas, mesmo órgão/qualificador, com
    saldo, da fonte herdada (se houver) — mais antiga primeiro (R7/R8)."""
    pagamento = _get_ou_erro(seq_pagamento)
    if pagamento.seq_qualificador is None:
        return []  # legado sem qualificador não tem candidata (D1)

    q = (AutorizacaoDesembolso.query
         .filter_by(ind_status='A', cod_situacao=SITUACAO_CONFIRMADA,
                    cod_orgao=pagamento.cod_orgao,
                    seq_qualificador=pagamento.seq_qualificador)
         .order_by(AutorizacaoDesembolso.dat_liberacao))
    if pagamento.seq_fonte_recurso is not None:
        q = q.filter(AutorizacaoDesembolso.seq_fonte_recurso == pagamento.seq_fonte_recurso)

    candidatas = []
    liberacoes = q.all()
    consumos = consumo_por_liberacao(l.seq_liberacao for l in liberacoes)
    for liberacao in liberacoes:
        saldo = Decimal(liberacao.val_liberacao) - consumos.get(liberacao.seq_liberacao, Decimal("0.00"))
        if saldo > 0:
            candidatas.append({'liberacao': liberacao, 'saldo_restante': saldo})
    return candidatas


def apropriar_pagamento(seq_pagamento: int,
                        apropriacoes: list[tuple[int, Decimal]]) -> Pagamento:
    """Aprova apropriações em lote — estouro PROIBIDO nos dois sentidos (R7)
    e fonte herdada da primeira liberação (R8)."""
    with _trava_do_lote():
        return _apropriar(seq_pagamento, apropriacoes)


def _apropriar(seq_pagamento, apropriacoes):
    pagamento = _get_ou_erro(seq_pagamento)
    if not apropriacoes:
        raise RegraNegocioError("Nenhuma apropriação informada")
    if pagamento.dat_cancelamento is not None:
        raise RegraNegocioError(MSG_CANCELADO)
    if PagamentoLiberacao.query.filter_by(seq_pagamento=seq_pagamento, cod_origem_evento='D').first():
        raise RegraNegocioError(msg_ligado_ao_documento(pagamento.cod_orgao, pagamento.cod_documento_origem))

    disponivel_pagamento = (Decimal(pagamento.val_pagamento)
                            - consumo_do_pagamento(seq_pagamento))

    for seq_liberacao, valor in apropriacoes:
        valor = Decimal(valor)
        if valor <= 0:
            raise RegraNegocioError("Valor apropriado deve ser positivo")

        liberacao = AutorizacaoDesembolso.query.get(seq_liberacao)
        if (liberacao is None or liberacao.ind_status != 'A'
                or liberacao.cod_situacao != SITUACAO_CONFIRMADA):
            raise RegraNegocioError("Liberação candidata inexistente ou não confirmada")
        if (liberacao.cod_orgao != pagamento.cod_orgao
                or liberacao.seq_qualificador != pagamento.seq_qualificador):
            raise RegraNegocioError(
                "Liberação não é candidata (órgão/qualificador diferentes)")
        # monofonte por herança (R8): a primeira estampa; as demais têm de bater
        if (pagamento.seq_fonte_recurso is not None
                and liberacao.seq_fonte_recurso != pagamento.seq_fonte_recurso):
            raise RegraNegocioError(
                "Pagamento é monofonte — liberação de fonte diferente da herdada")

        saldo_liberacao = (Decimal(liberacao.val_liberacao)
                           - consumo_da_liberacao(seq_liberacao))
        if valor > saldo_liberacao:
            raise RegraNegocioError(
                "Apropriação acima do saldo restante da liberação é proibida")
        if valor > disponivel_pagamento:
            raise RegraNegocioError(
                "Soma das apropriações excede o valor do pagamento")

        db.session.add(PagamentoLiberacao(
            seq_pagamento=seq_pagamento,
            seq_liberacao=seq_liberacao,
            cod_tipo_evento=APROPRIACAO,
            val_apropriado=valor.quantize(Decimal("0.01")),
            dat_evento=relogio.hoje(),
            cod_pessoa_evento=cod_pessoa_atual(),
        ))
        disponivel_pagamento -= valor
        if pagamento.seq_fonte_recurso is None:
            pagamento.seq_fonte_recurso = liberacao.seq_fonte_recurso

    pagamento.dat_alteracao = relogio.hoje()
    pagamento.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return pagamento


def estornar_apropriacao(seq_pagamento_liberacao: int) -> Pagamento:
    """Estorno = linha-evento 'E' que devolve saldo; zerar o consumo limpa a
    fonte herdada (R8). Edição/exclusão de apropriação não existem."""
    with _trava_do_lote():
        return _estornar(seq_pagamento_liberacao)


def _estornar(seq_pagamento_liberacao):
    apropriacao = db.session.get(PagamentoLiberacao, seq_pagamento_liberacao)
    if apropriacao is None or apropriacao.cod_tipo_evento != APROPRIACAO:
        raise RegraNegocioError("Apropriação inexistente")
    if apropriacao.cod_origem_evento == 'D':
        raise RegraNegocioError(MSG_AUTOMATICA)
    pagamento = _get_ou_erro(apropriacao.seq_pagamento)
    # estorno duplo (defeito antigo): o líquido manual do par tem de cobrir a linha
    liquido = Decimal(0)
    for evento in PagamentoLiberacao.query.filter_by(seq_pagamento=apropriacao.seq_pagamento,
                                                     seq_liberacao=apropriacao.seq_liberacao,
                                                     cod_origem_evento='M'):
        liquido += Decimal(evento.val_apropriado) * (1 if evento.cod_tipo_evento == APROPRIACAO else -1)
    if liquido < Decimal(apropriacao.val_apropriado):
        raise RegraNegocioError(MSG_JA_ESTORNADA)

    db.session.add(PagamentoLiberacao(
        seq_pagamento=apropriacao.seq_pagamento,
        seq_liberacao=apropriacao.seq_liberacao,
        cod_tipo_evento=ESTORNO,
        val_apropriado=apropriacao.val_apropriado,
        dat_evento=relogio.hoje(),
        cod_pessoa_evento=cod_pessoa_atual(),
    ))
    db.session.flush()
    if consumo_do_pagamento(pagamento.seq_pagamento) == 0:
        pagamento.seq_fonte_recurso = None
    pagamento.dat_alteracao = relogio.hoje()
    pagamento.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return pagamento


def apropriacoes_do(seq_pagamento: int) -> list[PagamentoLiberacao]:
    return (PagamentoLiberacao.query
            .filter_by(seq_pagamento=seq_pagamento)
            .order_by(PagamentoLiberacao.seq_pagamento_liberacao)
            .all())



# ---------------------------------------------------------------------------
# Apropriação pelo documento de origem (desembolso R58–R60, CH-46b1)
# ---------------------------------------------------------------------------

def liberacoes_do_documento(cod_orgao: int, cod_documento: str) -> list:
    """Liberações confirmadas e ativas geradas pelo lote para o documento."""
    from ..models import LoteDocumentoItem

    return (AutorizacaoDesembolso.query.join(LoteDocumentoItem,
                                 LoteDocumentoItem.seq_lote_documento_item == AutorizacaoDesembolso.seq_lote_documento_item)
            .filter(LoteDocumentoItem.cod_orgao == cod_orgao, LoteDocumentoItem.cod_documento == cod_documento,
                    AutorizacaoDesembolso.ind_status == 'A', AutorizacaoDesembolso.cod_situacao == SITUACAO_CONFIRMADA)
            .order_by(AutorizacaoDesembolso.seq_liberacao).all())


def devolucoes_do_pagamento(pagamento) -> tuple:
    """(Σ devoluções ativas que citam o número do pagamento no órgão, data da
    mais recente) — desembolso R62."""
    from sqlalchemy import func

    from ..models import DevolucaoPagamento as D

    if not pagamento.cod_documento:
        return Decimal(0), None
    total, ultima = (db.session.query(func.coalesce(func.sum(D.val_devolucao), 0), func.max(D.dat_devolucao))
                     .filter(D.cod_orgao == pagamento.cod_orgao, D.cod_documento_pagamento == pagamento.cod_documento,
                             D.ind_status == 'A').one())
    if isinstance(ultima, str):
        from datetime import date as _date

        ultima = _date.fromisoformat(ultima[:10])
    return Decimal(str(total or 0)), ultima


def _liquido_pelo_documento(seq_pagamento: int) -> dict:
    """{seq_liberacao: líquido das linhas 'D' do pagamento}."""
    liquidos: dict = {}
    for evento in PagamentoLiberacao.query.filter_by(seq_pagamento=seq_pagamento, cod_origem_evento='D'):
        sinal = 1 if evento.cod_tipo_evento == APROPRIACAO else -1
        liquidos[evento.seq_liberacao] = liquidos.get(evento.seq_liberacao, Decimal(0)) + sinal * Decimal(
            evento.val_apropriado)
    return liquidos


def _sincronizar(pagamento: Pagamento, datas_fato: dict | None = None) -> None:
    """D2: idempotente — o líquido 'D' do pagamento vai ao desejado, distribuído
    pelas liberações do documento na ordem, cada uma até o saldo; nunca
    negativo. Desejado = valor − o que o pagamento já consumiu À MÃO (revisão
    A1: manual + documento nunca passam do valor), ou zero se cancelado/excluído."""
    liquidos = _liquido_pelo_documento(pagamento.seq_pagamento)
    if not pagamento.cod_documento_origem and not any(v > 0 for v in liquidos.values()):
        return
    liberacoes = (liberacoes_do_documento(pagamento.cod_orgao, pagamento.cod_documento_origem)
                  if pagamento.cod_documento_origem else [])
    pessoa = cod_pessoa_atual()
    # documento de origem trocado (ou retirado): o que ficou em liberações de
    # outro documento volta inteiro (CH-46b2 — a carga pode mudar a origem)
    do_documento = {l.seq_liberacao for l in liberacoes}
    for liberacao_seq, liquido in list(liquidos.items()):
        if liberacao_seq not in do_documento and liquido > 0:
            db.session.add(PagamentoLiberacao(
                seq_pagamento=pagamento.seq_pagamento, seq_liberacao=liberacao_seq, cod_tipo_evento=ESTORNO,
                val_apropriado=liquido.quantize(Decimal("0.01")), dat_evento=relogio.hoje(),
                cod_pessoa_evento=pessoa, cod_origem_evento='D'))
            liquidos[liberacao_seq] = Decimal(0)
    atual = sum(liquidos.values(), Decimal(0))
    cancelado = pagamento.dat_cancelamento is not None or pagamento.ind_status != 'A'
    manual = consumo_do_pagamento(pagamento.seq_pagamento, origem='M')
    devolvido, _ultima = devolucoes_do_pagamento(pagamento)
    # devolução reabre uma vez só (desembolso R62, CH-46c): sai do desejado;
    # de pagamento cancelado não muda nada (o desejado já é zero)
    desejado = Decimal(0) if cancelado else max(Decimal(pagamento.val_pagamento) - manual - devolvido, Decimal(0))

    def linha(liberacao_seq, tipo, valor, data):
        db.session.add(PagamentoLiberacao(seq_pagamento=pagamento.seq_pagamento, seq_liberacao=liberacao_seq,
                                          cod_tipo_evento=tipo, val_apropriado=valor.quantize(Decimal("0.01")),
                                          dat_evento=data, cod_pessoa_evento=pessoa, cod_origem_evento='D'))

    if desejado > atual and liberacoes:
        falta = desejado - atual
        consumos = consumo_por_liberacao(l.seq_liberacao for l in liberacoes)
        for liberacao in liberacoes:
            saldo = Decimal(liberacao.val_liberacao) - consumos.get(liberacao.seq_liberacao, Decimal(0))
            parte = min(saldo, falta)
            if parte > 0:
                # nunca antes da liberação (revisão M3: o controle de liberações
                # da conferência ficaria negativo entre o pagamento e a aprovação)
                linha(liberacao.seq_liberacao, APROPRIACAO, parte,
                      max(pagamento.dat_pagamento, liberacao.dat_liberacao))
                falta -= parte
            if falta <= 0:
                break
    elif desejado < atual:
        sobra = atual - desejado
        # a data do FATO que reduz: cancelamento, ou a devolução informada pela
        # carga de devoluções (`datas_fato`); o resto, hoje — e nunca antes do
        # pagamento (revisão M2 da CH-46c)
        if cancelado:
            data = pagamento.dat_cancelamento or relogio.hoje()
        elif datas_fato and pagamento.seq_pagamento in datas_fato:
            data = max(datas_fato[pagamento.seq_pagamento], pagamento.dat_pagamento)
        else:
            data = relogio.hoje()
        for liberacao_seq in sorted(liquidos, reverse=True):
            parte = min(liquidos[liberacao_seq], sobra)
            if parte > 0:
                linha(liberacao_seq, ESTORNO, parte, data)
                sobra -= parte
            if sobra <= 0:
                break
    db.session.flush()
    # herança (R8 estendida, revisão M6): a fonte acompanha o que o documento
    # consome hoje — única, ou nenhuma; a rubrica só preenche o que falta
    if manual == 0:
        liquidos = _liquido_pelo_documento(pagamento.seq_pagamento)
        usadas = [l for l in liberacoes if liquidos.get(l.seq_liberacao, 0) > 0]
        fontes = {l.seq_fonte_recurso for l in usadas}
        pagamento.seq_fonte_recurso = fontes.pop() if len(fontes) == 1 else None
        rubricas = {l.seq_qualificador for l in usadas}
        if pagamento.seq_qualificador is None and len(rubricas) == 1:
            pagamento.seq_qualificador = rubricas.pop()


def _sincronizar_documento(cod_orgao: int, cod_documento: str, datas_fato: dict | None = None) -> None:
    """Todos os pagamentos do documento (revisão M1): o saldo que um
    cancelamento ou uma redução reabre vai para quem ainda não está coberto.
    Primeiro os que devolvem, depois os que tomam, na ordem do pagamento."""
    pagamentos = (Pagamento.query.filter(Pagamento.cod_orgao == cod_orgao,
                                         Pagamento.cod_documento_origem == cod_documento)
                  .order_by(Pagamento.dat_pagamento, Pagamento.seq_pagamento).all())
    for _passada in range(2):
        for pagamento in pagamentos:
            _sincronizar(pagamento, datas_fato)
        db.session.flush()
    _fechar_anulados(cod_orgao, cod_documento)


MSG_REABERTA = "Parcela reaberta depois da anulação do documento"


def _fechar_anulados(cod_orgao: int, cod_documento: str) -> None:
    """Documento já ANULADO no lote cujo consumo caiu (pagamento cancelado,
    reduzido, excluído ou devolvido depois da anulação): a parcela reaberta
    é anulada de novo — reduz ao consumido ou cancela (revisão M1 da CH-46d;
    sem isso ela ficava presa no "liberado em aberto")."""
    from ..models import LoteDocumentoItem
    from .lote_documento_service import _cancelar, _reduzir

    liberacoes = (AutorizacaoDesembolso.query.join(LoteDocumentoItem,
                                       LoteDocumentoItem.seq_lote_documento_item == AutorizacaoDesembolso.seq_lote_documento_item)
                  .filter(LoteDocumentoItem.cod_orgao == cod_orgao, LoteDocumentoItem.cod_documento == cod_documento,
                          LoteDocumentoItem.cod_situacao == 'A', AutorizacaoDesembolso.ind_status == 'A',
                          AutorizacaoDesembolso.cod_situacao == SITUACAO_CONFIRMADA).all())
    if not liberacoes:
        return
    consumos = consumo_por_liberacao(l.seq_liberacao for l in liberacoes)
    pessoa = cod_pessoa_atual()
    _cancelar([l for l in liberacoes if consumos.get(l.seq_liberacao, Decimal(0)) <= 0], MSG_REABERTA, pessoa)
    _reduzir([l for l in liberacoes if 0 < consumos.get(l.seq_liberacao, Decimal(0)) < Decimal(l.val_liberacao)],
             consumos, MSG_REABERTA, pessoa)
    db.session.flush()


def sincronizar_pagamento(seq_pagamento: int) -> None:
    """D2 sob a trava do lote, numa transação: o documento do pagamento inteiro."""
    with _trava_do_lote():
        pagamento = db.session.get(Pagamento, seq_pagamento)
        if pagamento is None or not pagamento.cod_documento_origem:
            return
        try:
            _sincronizar_documento(pagamento.cod_orgao, pagamento.cod_documento_origem)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise


def sincronizar_documentos(chaves) -> list:
    """Documentos aprovados num lote: sincroniza os pagamentos que os citam.
    Falha num documento não derruba os outros nem a aprovação já gravada
    (revisão M2): fica registrada e se acerta no próximo fato do pagamento.
    Devolve os documentos que falharam."""
    import logging

    falhas = []
    for orgao, documento in dict.fromkeys(chaves):
        try:
            with _trava_do_lote():
                _sincronizar_documento(orgao, documento)
                db.session.commit()
        except Exception:   # noqa: BLE001 — registrado; a aprovação já está gravada
            db.session.rollback()
            logging.getLogger(__name__).exception("Falha ao apropriar pelo documento %s/%s", orgao, documento)
            falhas.append((orgao, documento))
    return falhas


MSG_CANCELADO = "Pagamento cancelado não recebe apropriação."


def cancelar_pagamento(seq_pagamento: int, data=None) -> Pagamento:
    """Cancelamento na origem: grava a data (a primeira vale) e reabre a
    parcela pelo documento, numa transação sob a trava (R59; revisão M5)."""
    with _trava_do_lote():
        pagamento = _get_ou_erro(seq_pagamento)
        if pagamento.dat_cancelamento is None:
            pagamento.dat_cancelamento = data or relogio.hoje()
            pagamento.dat_alteracao, pagamento.cod_pessoa_alteracao = relogio.hoje(), cod_pessoa_atual()
        try:
            if pagamento.cod_documento_origem:
                _sincronizar_documento(pagamento.cod_orgao, pagamento.cod_documento_origem)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
    return pagamento
