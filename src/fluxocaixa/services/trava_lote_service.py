"""Trava do lote de documentos pelo caixa (desembolso R54–R57, CH-46a).

Porte da implementação de referência:

    limite = caixa do banco na véspera
           − liberado e ainda não pago até a véspera
           − lotes pendentes de outros
           − obrigatórias pendentes fora do lote   (só se o lote tem discricionária)
    limite = min(limite, teto da conta única)       (só se houver teto)

O caixa é o saldo inicial bancário do DFC na coluna de hoje (mesma regra de
posição por conta, grupo padrão do DFC). Fora daqui, nada recalcula a trava:
o lote chama `componentes` + `calcular_limite` e grava o retrato.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..utils import relogio
from ..utils.formatters import reais

PARAMETRO_TRAVA = 'TRAVAR_LOTE_PELO_CAIXA'
ZERO = Decimal("0.00")

MSG_ACIMA = "O total passa do limite da trava. Tire documentos para continuar."


def msg_sem_posicao(dia: date) -> str:
    return f"Sem posição bancária em {dia:%d/%m/%Y}: o caixa foi considerado zero."


def msg_incompleta(dia: date, quantidade: int) -> str:
    return f"Posição bancária incompleta em {dia:%d/%m/%Y}: {quantidade} conta(s) sem posição ficaram fora do caixa."


@dataclass
class Componentes:
    data_referencia: date
    tipo_posicao: str
    caixa: Decimal
    teto: Decimal | None
    liberado_aberto: Decimal
    lotes_pendentes: Decimal
    obrigatorias_fora: Decimal
    avisos: list = field(default_factory=list)


def calcular_limite(c: Componentes, desconta_obrigatorias: bool) -> Decimal:
    """D1 — função pura."""
    limite = c.caixa - c.liberado_aberto - c.lotes_pendentes
    if desconta_obrigatorias:
        limite -= c.obrigatorias_fora
    if c.teto is not None and limite > c.teto:
        limite = c.teto
    return limite.quantize(Decimal("0.01"))


def msg_excede(valor: Decimal, limite: Decimal, c: Componentes, desconta_obrigatorias: bool) -> str:
    partes = (f"caixa do banco {reais(c.caixa)} - liberado em aberto {reais(c.liberado_aberto)} - "
              f"lotes pendentes {reais(c.lotes_pendentes)}")
    if desconta_obrigatorias:
        partes += f" - obrigatórias pendentes fora do lote {reais(c.obrigatorias_fora)}"
    if c.teto is not None:
        partes += f", teto da conta única {reais(c.teto)}"
    return (f"Lote de {reais(valor)} excede o limite de {reais(limite)} ({partes}) "
            f"na posição de {c.data_referencia:%d/%m/%Y}.")


# ------------------------------------------------------------------ parâmetro

def _parametro():
    from ..models import ParametroDesembolso as P

    return (P.query.filter_by(cod_parametro=PARAMETRO_TRAVA, ind_status='A').filter(P.cod_grupo.is_(None))
            .order_by(P.seq_parametro_desembolso.desc()).first())


def trava_ligada() -> bool:
    """D6: ausente = ligada."""
    linha = _parametro()
    return linha is None or Decimal(linha.val_parametro) != 0


def definir_trava(ligada: bool) -> None:
    """Mudança com trilha: inativa a linha vigente e insere outra."""
    from ..models import ParametroDesembolso as P

    linha, pessoa, hoje = _parametro(), cod_pessoa_atual(), relogio.hoje()
    if linha is not None:
        linha.ind_status = 'I'
        linha.dat_alteracao, linha.cod_pessoa_alteracao = hoje, pessoa
    db.session.add(P(cod_parametro=PARAMETRO_TRAVA, cod_grupo=None, val_parametro=Decimal(int(ligada)),
                     ind_status='A', dat_inclusao=hoje, cod_pessoa_inclusao=pessoa))
    db.session.commit()


# ------------------------------------------------------------------ componentes

def data_de_referencia(corte: date | None = None) -> date:
    """Véspera de hoje; com corte de mês encerrado, o último dia daquele mês."""
    hoje = relogio.hoje()
    if corte is not None:
        ultimo = date(corte.year, corte.month, calendar.monthrange(corte.year, corte.month)[1])
        if ultimo < hoje:
            return ultimo
    return hoje - timedelta(days=1)


def _caixa(dia: date) -> tuple:
    """(valor, tipo, avisos): o saldo inicial bancário do DFC daquela data."""
    from .classificacao_conta_service import contas_do_filtro_de_saldo
    from .relatorio.dfc_saldo_inicial import SEM_POSICAO
    from .relatorio.dfc_service import _carregar_saldos_por_data

    _sigla, contas = contas_do_filtro_de_saldo(None, None)
    coluna = _carregar_saldos_por_data([dia], dia + timedelta(days=1), contas)[0]
    avisos = []
    if coluna.valor is None or coluna.tipo == SEM_POSICAO:
        avisos.append(msg_sem_posicao(dia))
    elif coluna.contas_sem_posicao:
        avisos.append(msg_incompleta(dia, len(coluna.contas_sem_posicao)))
    return (Decimal(coluna.valor or 0).quantize(Decimal("0.01")), coluna.tipo, avisos)


def _teto(dia: date) -> Decimal | None:
    """Saldo contábil da única conta única ativa na última posição até a
    data (até um ano antes); None sem conta única exata ou sem posição."""
    from ..models import PosicaoContabilConta as P
    from .classificacao_conta_service import contas_ativas_do_tipo
    from .documento_pagar_service import _norm_conta

    contas = contas_ativas_do_tipo("CONTA_UNICA")
    if len(contas) != 1:
        return None
    banco = (contas[0].cod_banco or '').strip()
    chave = (_norm_conta(contas[0].num_agencia), _norm_conta(contas[0].num_conta))
    por_dia: dict = {}
    for linha in (P.query.filter(P.ind_status == 'A', P.dat_posicao <= dia,
                                 P.dat_posicao > dia - timedelta(days=366))
                  .order_by(P.dat_posicao.desc())):
        if (_norm_conta(linha.num_agencia), _norm_conta(linha.num_conta)) != chave or (
                banco and (linha.cod_banco or '').strip() != banco):   # revisão R2: o banco também
            continue
        if por_dia and linha.dat_posicao not in por_dia:
            break
        por_dia[linha.dat_posicao] = por_dia.get(linha.dat_posicao, ZERO) + Decimal(linha.val_total)
    return next(iter(por_dia.values())).quantize(Decimal("0.01")) if por_dia else None


def _lotes_pendentes(excluir_lote: int | None) -> Decimal:
    from sqlalchemy import func

    from ..models import LoteDocumento as L
    from ..models import LoteDocumentoItem as I

    consulta = (db.session.query(func.coalesce(func.sum(I.val_documento), 0))
                .join(L, L.seq_lote_documento == I.seq_lote_documento)
                .filter(L.cod_situacao == 'P', L.ind_status == 'A', I.ind_status == 'A', I.cod_situacao != 'A'))
    if excluir_lote is not None:
        consulta = consulta.filter(L.seq_lote_documento != excluir_lote)
    return Decimal(str(consulta.scalar() or 0)).quantize(Decimal("0.01"))


def _obrigatorias_fora(excluir_chaves) -> Decimal:
    """Documentos obrigatórios (tipo do primeiro item) da posição vigente,
    fora de lote vivo, fora do pedido e que não são de outra conta."""
    from ..models import DocumentoPagar as D
    from ..models import LoteDocumentoItem as I
    from .documento_pagar_service import ultima_posicao
    from .fila_documentos_service import _ORDEM_ITENS

    dia = ultima_posicao(relogio.hoje())
    if dia is None:
        return ZERO
    vivos = {(o, d) for o, d in db.session.query(I.cod_orgao, I.cod_documento).filter(I.ind_vivo == 'S')}
    fora = set(excluir_chaves or ())
    documentos: dict = {}
    for item in (D.query.filter(D.dat_posicao == dia, D.ind_status == 'A')
                 .order_by(D.cod_orgao, D.cod_documento, *(getattr(D, c) for c in _ORDEM_ITENS))):
        chave = (item.cod_orgao, item.cod_documento)
        doc = documentos.get(chave)
        if doc is None:
            doc = documentos[chave] = {'tipo': item.cod_tipo_obrigacao, 'valor': ZERO, 'outra': False}
        doc['valor'] += Decimal(item.val_documento)
        doc['outra'] = doc['outra'] or item.ind_outra_conta == 'S'
    # documento de valor não positivo não reduz o compromisso (revisão M1): sem
    # piso, uma obrigatória negativa subiria o limite acima do caixa
    total = sum((max(d['valor'], ZERO) for chave, d in documentos.items()
                 if d['tipo'] == 'O' and not d['outra'] and chave not in vivos and chave not in fora), ZERO)
    return total.quantize(Decimal("0.01"))


def componentes(excluir_lote: int | None = None, excluir_chaves=(), corte: date | None = None,
                liberado_aberto: Decimal | None = None) -> Componentes:
    """D2. `excluir_lote`: o próprio lote (inclusão, retirada, aprovação);
    `excluir_chaves`: as chaves do pedido (registro, inclusão); `liberado_aberto`:
    valor já calculado com a mesma regra (painel)."""
    from .liberacao_service import saldo_liberado_pendente

    dia = data_de_referencia(corte)
    caixa, tipo, avisos = _caixa(dia)
    return Componentes(data_referencia=dia, tipo_posicao=tipo, caixa=caixa, teto=_teto(dia),
                       # o painel (CH-48b) passa o valor já calculado por órgão × fonte
                       liberado_aberto=(saldo_liberado_pendente(ate=dia) if liberado_aberto is None
                                        else liberado_aberto),
                       lotes_pendentes=_lotes_pendentes(excluir_lote),
                       obrigatorias_fora=_obrigatorias_fora(excluir_chaves), avisos=avisos)


def gravar_retrato(lote, momento: str, c: Componentes, limite: Decimal) -> None:
    """D3: grava os componentes e o limite no lote (`registro` ou `aprovacao`)."""
    for nome, valor in (('dat_referencia_caixa', c.data_referencia), ('cod_tipo_posicao', c.tipo_posicao),
                        ('val_caixa', c.caixa), ('val_teto', c.teto), ('val_liberado_aberto', c.liberado_aberto),
                        ('val_lotes_pendentes', c.lotes_pendentes), ('val_obrigatorias_fora', c.obrigatorias_fora),
                        ('val_limite', limite)):
        setattr(lote, f'{nome}_{momento}', valor)


def conferir(valor: Decimal, tem_discricionaria: bool, c: Componentes) -> tuple:
    """(limite, cabe)."""
    limite = calcular_limite(c, tem_discricionaria)
    return limite, Decimal(valor) <= limite
