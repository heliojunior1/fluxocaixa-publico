"""Saúde das cargas pela data do dado (extracao-configuravel R38–R39, CH-43).

O frescor olha o DADO que a fonte trouxe, não a hora da execução: uma
extração que roda todo dia e não traz o D-1 está atrasada. A data esperada é
o dia útil anterior a hoje, recuada pela defasagem da fonte em dias úteis; o
atraso é o número de dias úteis entre a última data do dado e a esperada.

Data do dado por destino (design D1):
- SALDO_FUNDO: maior `dat_saldo` ativo do sistema de origem da fonte; com
  MAIS DE UMA fonte ativa no sistema, limitado pela última janela com linhas
  da própria fonte (o saldo não guarda a fonte — uma fonte parada não se
  esconde atrás da outra);
- LANCAMENTO: maior `coalesce(dat_registro, dat_referencia)` da staging da
  fonte até hoje (a chave da reextração; movimento futuro não conta);
- POSICAO_CONTABIL: maior `dat_posicao` ativa da fonte;
- DOCUMENTO_PAGAR: data do último cabeçalho da posição da fonte (vazia conta);
- ANULACAO: anulação é EVENTO — fim da janela da última execução concluída
  (SUCESSO, PARCIAL ou SEM_DADOS): dia sem anulação não é atraso.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from ..models.base import db
from ..utils import relogio

OK, AMARELO, VERMELHO = 'OK', 'AMARELO', 'VERMELHO'
GRAVIDADE = {OK: 0, AMARELO: 1, VERMELHO: 2}


def data_esperada(fonte, hoje: date, feriados: set | None = None) -> date:
    from .calendario_bancario_service import dia_util_anterior

    esperada = dia_util_anterior(hoje, feriados)
    for _ in range(max(0, fonte.num_defasagem_dias or 0)):
        esperada = dia_util_anterior(esperada, feriados)
    return esperada


def _como_data(valor):
    if valor is None or isinstance(valor, date) and not isinstance(valor, datetime):
        return valor
    if isinstance(valor, datetime):
        return valor.date()
    return date.fromisoformat(str(valor)[:10])


CONCLUIDAS = ('SUCESSO', 'PARCIAL', 'SEM_DADOS')


def _janela_da_fonte(fonte, com_linhas: bool):
    from sqlalchemy import func

    from ..models.extracao import ExecucaoExtracao

    consulta = db.session.query(func.max(ExecucaoExtracao.dat_janela_fim)).filter(
        ExecucaoExtracao.seq_fonte_extracao == fonte.seq_fonte_extracao)
    if com_linhas:
        consulta = consulta.filter(ExecucaoExtracao.qtd_linhas_inseridas > 0)
    else:
        consulta = consulta.filter(ExecucaoExtracao.cod_status.in_(CONCLUIDAS))
    return _como_data(consulta.scalar())


def ultima_data(fonte, hoje: date | None = None) -> date | None:
    from sqlalchemy import func

    from ..models import EtlStaging, PosicaoContabilConta, PosicaoFundo
    from ..models.extracao import (
        DESTINO_LANCAMENTO, DESTINO_POSICAO_CONTABIL, DESTINO_SALDO_FUNDO, FonteExtracao,
    )

    hoje = hoje or relogio.hoje()
    if fonte.cod_destino == DESTINO_SALDO_FUNDO:
        valor = _como_data(db.session.query(func.max(PosicaoFundo.dat_saldo))
                           .filter(PosicaoFundo.seq_sistema_origem == fonte.seq_sistema_origem,
                                   PosicaoFundo.ind_status == 'A').scalar())
        irmas = FonteExtracao.query.filter(FonteExtracao.seq_sistema_origem == fonte.seq_sistema_origem,
                                           FonteExtracao.cod_destino == DESTINO_SALDO_FUNDO,
                                           FonteExtracao.ind_status == 'A').count()
        if valor is not None and irmas > 1:
            propria = _janela_da_fonte(fonte, com_linhas=True)
            valor = None if propria is None else min(valor, propria)
        return valor
    if fonte.cod_destino == DESTINO_LANCAMENTO:
        data = func.coalesce(EtlStaging.dat_registro, EtlStaging.dat_referencia)
        return _como_data(db.session.query(func.max(data))
                          .filter(EtlStaging.seq_fonte_extracao == fonte.seq_fonte_extracao, data <= hoje).scalar())
    if fonte.cod_destino == 'DOCUMENTO_PAGAR':   # desembolso R28: o último cabeçalho (vazio conta)
        from .documento_pagar_service import ultima_posicao

        return ultima_posicao(hoje, fonte.seq_fonte_extracao)
    if fonte.cod_destino == DESTINO_POSICAO_CONTABIL:
        return _como_data(db.session.query(func.max(PosicaoContabilConta.dat_posicao))
                          .filter(PosicaoContabilConta.seq_fonte_extracao == fonte.seq_fonte_extracao,
                                  PosicaoContabilConta.ind_status == 'A').scalar())
    if fonte.cod_destino == 'PAGAMENTO':   # extracao R42: a maior data de pagamento da fonte
        from ..models import Pagamento

        return _como_data(db.session.query(func.max(Pagamento.dat_pagamento))
                          .filter(Pagamento.seq_fonte_extracao == fonte.seq_fonte_extracao,
                                  Pagamento.ind_status == 'A', Pagamento.dat_pagamento <= hoje).scalar())
    if fonte.cod_destino == 'DEVOLUCAO':   # extracao R43: a maior data de devolução da fonte
        from ..models import DevolucaoPagamento

        return _como_data(db.session.query(func.max(DevolucaoPagamento.dat_devolucao))
                          .filter(DevolucaoPagamento.seq_fonte_extracao == fonte.seq_fonte_extracao,
                                  DevolucaoPagamento.ind_status == 'A',
                                  DevolucaoPagamento.dat_devolucao <= hoje).scalar())
    if fonte.cod_destino == 'LIBERACAO_ORIGEM':   # extracao R44: a maior data de registro da fonte
        from ..models import LiberacaoOrigem

        return _como_data(db.session.query(func.max(LiberacaoOrigem.dat_registro))
                          .filter(LiberacaoOrigem.seq_fonte_extracao == fonte.seq_fonte_extracao,
                                  LiberacaoOrigem.ind_status == 'A', LiberacaoOrigem.dat_registro <= hoje).scalar())
    if fonte.cod_destino == 'REPASSE':   # extracao R46: o último dia do mês mais recente carregado
        import calendar

        from ..models import RepasseMensal

        ano_mes = (db.session.query(RepasseMensal.num_ano, func.max(RepasseMensal.num_mes))
                   .filter(RepasseMensal.seq_fonte_extracao == fonte.seq_fonte_extracao,
                           RepasseMensal.ind_status == 'A')
                   .group_by(RepasseMensal.num_ano).order_by(RepasseMensal.num_ano.desc()).first())
        if not ano_mes:
            return None
        ultimo = date(ano_mes[0], ano_mes[1], calendar.monthrange(ano_mes[0], ano_mes[1])[1])
        return min(ultimo, hoje)
    return _janela_da_fonte(fonte, com_linhas=False)   # ANULACAO: evento


def dias_uteis_de_atraso(ultima: date | None, esperada: date, feriados: set | None = None) -> int | None:
    """Dias úteis em (última, esperada]; 0 se em dia; None sem dado."""
    from .calendario_bancario_service import eh_dia_util, feriados_bancarios

    if ultima is None:
        return None
    if ultima >= esperada:
        return 0
    feriados = feriados if feriados is not None else feriados_bancarios(ultima, esperada)
    dias, dia = 0, ultima + timedelta(days=1)
    while dia <= esperada:
        dias += eh_dia_util(dia, feriados)
        dia += timedelta(days=1)
    return dias


def estado(atraso: int | None) -> str:
    if atraso is None or atraso >= 2:
        return VERMELHO
    return AMARELO if atraso == 1 else OK


def _ultima_execucao(fonte):
    from ..models.extracao import ExecucaoExtracao

    return (ExecucaoExtracao.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao)
            .order_by(ExecucaoExtracao.dat_inicio_execucao.desc(), ExecucaoExtracao.seq_execucao_extracao.desc())
            .first())


def _feriados_da_consulta(hoje: date) -> set:
    """Feriados carregados UMA vez por consulta (90 dias para trás cobrem a
    defasagem e o atraso usuais; o cálculo recarrega se precisar de mais)."""
    from .calendario_bancario_service import feriados_bancarios

    return set(feriados_bancarios(hoje - timedelta(days=90), hoje))


def avaliar(fonte, hoje: date | None = None, feriados: set | None = None) -> dict:
    hoje = hoje or relogio.hoje()
    feriados = feriados if feriados is not None else _feriados_da_consulta(hoje)
    esperada = data_esperada(fonte, hoje, feriados)
    ultima = ultima_data(fonte, hoje)
    atraso = dias_uteis_de_atraso(ultima, esperada, feriados if ultima and ultima >= hoje - timedelta(days=90)
                                  else None)
    execucao = _ultima_execucao(fonte)
    inicio = execucao.dat_inicio_execucao if execucao else None
    if isinstance(inicio, str):
        inicio = datetime.fromisoformat(inicio)
    return {
        'seq_fonte_extracao': fonte.seq_fonte_extracao, 'nome': fonte.nom_fonte, 'destino': fonte.cod_destino,
        'data_esperada': esperada.isoformat(), 'ultima_data': ultima.isoformat() if ultima else None,
        'dias_atraso': atraso, 'estado': estado(atraso),
        'ultima_execucao': inicio.isoformat(sep=' ', timespec='seconds') if inicio else None,
        'status_ultima_execucao': execucao.cod_status if execucao else None,
    }


def consultar(hoje: date | None = None) -> dict:
    """Saúde por fonte ativa, do pior estado para o melhor, depois pelo nome."""
    from ..models.extracao import FonteExtracao

    hoje = hoje or relogio.hoje()
    feriados = _feriados_da_consulta(hoje)
    cargas = [avaliar(f, hoje, feriados) for f in FonteExtracao.query.filter_by(ind_status='A')]
    cargas.sort(key=lambda c: (-GRAVIDADE[c['estado']], (c['nome'] or '').lower()))
    return {'data_referencia': hoje.isoformat(), 'cargas': cargas}


def pior_do_destino(destino: str, hoje: date | None = None) -> dict | None:
    """A fonte ativa do destino em pior estado (KPIs, relatorios R7); None sem fonte."""
    from ..models.extracao import FonteExtracao

    hoje = hoje or relogio.hoje()
    feriados = _feriados_da_consulta(hoje)
    avaliacoes = [avaliar(f, hoje, feriados)
                  for f in FonteExtracao.query.filter_by(ind_status='A', cod_destino=destino)]
    if not avaliacoes:
        return None
    return max(avaliacoes, key=lambda c: (GRAVIDADE[c['estado']], c['dias_atraso'] is None, c['dias_atraso'] or 0))
