"""Saldos diários por período (change `relatorio-de-saldos-diarios-por-periodo`).

Spec relatorios R14–R16 (reescritos) — porte do relatório de saldos diários
da referência, com as adaptações registradas no design:

- período obrigatório (início e fim), no máximo 366 dias;
- filtros de conta, fundo e tipo de instrumento (só na visão por fundo),
  origem (filtrada ANTES do agrupamento), bancos e tipos de conta; conta
  visível = saldo de data anterior à inativação da conta;
- saldo inicial de cada (conta, fundo) = saldo ATIVO anterior do mesmo par,
  de QUALQUER data e de QUALQUER origem (o filtro de origem não muda o
  inicial); no primeiro dia da série é nulo ("-") e o rendimento também;
- rendimento = saldo − saldo inicial − aplicações + resgates (por fundo); o
  agregado soma os fundos da conta no dia;
- linha só em dia com saldo (sem preenchimento); divergência (só no
  agregado) = saldo registrado do dia seguinte − (inicial + entradas −
  saídas dos lançamentos); com filtro de origem fica nula;
- totais: saldo inicial = o da PRIMEIRA linha de cada série no período,
  saldo = o da ÚLTIMA; aplicações, resgates e rendimento somados;
- gráfico: uma série por conta (agregado) ou por (conta, fundo), até 10 (as
  maiores pelo último saldo), dias sem saldo sem ponto.

Cálculo em Decimal (2 casas); a consulta é parametrizada (a view agregada
continua servindo KPIs e outros relatórios).
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, case, false, func, or_

from ...models import (
    DomicilioBancario,
    FundoInvestimento,
    Movimento,
    PosicaoFundo,
    SistemaExterno,
    TipoInstrumento,
    CanalSaldo,
)
from ...models.base import db
from ..saldo_listagem_service import (
    MAIOR_ID,
    TIPO_NAO_CLASSIFICADO,
    rotulo_origem,
    validar_bancos,
    validar_tipos_conta,
)
from ..validacao import RegraNegocioError

_ZERO = Decimal("0.00")
MAX_DIAS_PERIODO = 366
DIAS_PADRAO = 30
POR_PAGINA = 20
MAX_SERIES_GRAFICO = 10

MSG_INICIO_OBRIGATORIO = "A data de início é obrigatória."
MSG_FIM_OBRIGATORIO = "A data de fim é obrigatória."
MSG_INICIO_DEPOIS_DO_FIM = "A data de início não pode ser posterior à data de fim."
MSG_PERIODO_LONGO = f"O período não pode passar de {MAX_DIAS_PERIODO} dias."


@dataclass
class FiltroSaldosDiarios:
    data_inicio: date | None = None
    data_fim: date | None = None
    visao: str = "agregado"
    seq_conta: int | None = None
    seq_fundo: int | None = None            # só na visão por fundo
    seq_tipo_instrumento: int | None = None  # só na visão por fundo
    origem: str | None = None
    bancos: list = field(default_factory=list)
    tipos_conta: list = field(default_factory=list)
    pagina: int = 1


def periodo_padrao(hoje: date) -> tuple[date, date]:
    """Últimos 30 dias, hoje incluído."""
    return hoje - timedelta(days=DIAS_PADRAO - 1), hoje


def validar_periodo(inicio: date | None, fim: date | None) -> None:
    if inicio is None:
        raise RegraNegocioError(MSG_INICIO_OBRIGATORIO)
    if fim is None:
        raise RegraNegocioError(MSG_FIM_OBRIGATORIO)
    if inicio > fim:
        raise RegraNegocioError(MSG_INICIO_DEPOIS_DO_FIM)
    if (fim - inicio).days + 1 > MAX_DIAS_PERIODO:
        raise RegraNegocioError(MSG_PERIODO_LONGO)


def _dec(valor) -> Decimal:
    return Decimal(str(valor if valor is not None else 0)).quantize(Decimal("0.01"))


def _data(valor) -> date:
    return date.fromisoformat(str(valor)[:10]) if isinstance(valor, str) else valor


def _somar(valores) -> Decimal | None:
    """Soma dos não nulos; todos nulos (ou nenhum) = nulo."""
    presentes = [v for v in valores if v is not None]
    return sum(presentes, _ZERO) if presentes else None


# --------------------------------------------------------------------------
# Consulta
# --------------------------------------------------------------------------

def _condicoes_escopo(f: FiltroSaldosDiarios) -> list:
    """Contas e fundos alcançados (sem datas nem origem)."""
    s, c = PosicaoFundo, DomicilioBancario
    cond = [s.ind_status == "A"]
    if f.seq_conta:
        cond.append(s.seq_conta == f.seq_conta)
    if f.bancos:
        cond.append(c.cod_banco.in_(f.bancos))
    if f.tipos_conta:
        seqs = [int(t) for t in f.tipos_conta if t != TIPO_NAO_CLASSIFICADO]
        alternativas = [c.seq_tipo_conta.in_(seqs)] if seqs else []
        if TIPO_NAO_CLASSIFICADO in f.tipos_conta:
            alternativas.append(c.seq_tipo_conta.is_(None))
        cond.append(or_(*alternativas) if alternativas else false())
    if f.visao == "fundo":
        # fundo e tipo de instrumento só na visão por fundo (como a referência)
        if f.seq_fundo:
            cond.append(s.seq_fundo == f.seq_fundo)
        if f.seq_tipo_instrumento:
            cond.append(FundoInvestimento.seq_tipo_instrumento == f.seq_tipo_instrumento)
    return cond


def _base(*colunas):
    s = PosicaoFundo
    return (db.session.query(*colunas)
            .join(DomicilioBancario, DomicilioBancario.seq_conta == s.seq_conta)
            .join(FundoInvestimento, FundoInvestimento.seq_fundo == s.seq_fundo))


def _filtro_de_origem(origem: str | None):
    """Predicado em Python sobre a linha; None = sem filtro (vazio ou
    desconhecido, como a listagem de saldos); sigla fora do cadastro não
    traz nada."""
    if not origem:
        return None
    tipos = {t.txt_sigla: t.seq_tipo_origem_saldo for t in CanalSaldo.query.all()}
    tipo, _, sigla = origem.partition(":")
    if tipo in ("MANUAL", "IMPORTADO") and not sigla and tipo in tipos:
        seq_tipo = tipos[tipo]
        return lambda r: r.seq_tipo_origem == seq_tipo
    if tipo == "AUTOMATIZADO" and sigla and tipo in tipos:
        seq_tipo = tipos[tipo]
        sistema = SistemaExterno.query.filter_by(txt_sigla=sigla).first()
        seq_sis = sistema.seq_sistema_origem if sistema else -1
        return lambda r: r.seq_tipo_origem == seq_tipo and r.seq_sistema_origem == seq_sis
    return None


def _linhas_por_fundo(f: FiltroSaldosDiarios, casa_origem) -> list[dict]:
    """Linhas (conta, fundo, dia) do período com o saldo inicial do par."""
    s = PosicaoFundo
    cond = _condicoes_escopo(f)
    periodo = (_base(s).filter(and_(*cond), s.dat_saldo >= f.data_inicio,
                               s.dat_saldo <= f.data_fim).all())
    # último saldo ATIVO de cada par antes do início — de qualquer origem
    ultimo = (_base(s.seq_conta.label("c"), s.seq_fundo.label("f"),
                    func.max(s.dat_saldo).label("d"))
              .filter(and_(*cond), s.dat_saldo < f.data_inicio)
              .group_by(s.seq_conta, s.seq_fundo).subquery())
    anteriores = {
        (r.seq_conta, r.seq_fundo): _dec(r.val_saldo)
        for r in db.session.query(s.seq_conta, s.seq_fundo, s.val_saldo).join(
            ultimo, and_(s.seq_conta == ultimo.c.c, s.seq_fundo == ultimo.c.f,
                         s.dat_saldo == ultimo.c.d)).filter(s.ind_status == "A")
    }
    contas = {c.seq_conta: c for c in DomicilioBancario.query.filter(
        DomicilioBancario.seq_conta.in_({r.seq_conta for r in periodo}))} if periodo else {}
    fundos = {x.seq_fundo: x for x in FundoInvestimento.query.filter(
        FundoInvestimento.seq_fundo.in_({r.seq_fundo for r in periodo}))} if periodo else {}
    tipos = {t.seq_tipo_origem_saldo: t.txt_sigla for t in CanalSaldo.query.all()}
    sistemas = {x.seq_sistema_origem: x.txt_sigla for x in SistemaExterno.query.all()}
    instrumentos = {t.seq_tipo_instrumento: t.txt_sigla for t in TipoInstrumento.query.all()}

    saida = []
    anterior_do_par: dict = dict(anteriores)
    for r in sorted(periodo, key=lambda x: (x.seq_conta, x.seq_fundo, _data(x.dat_saldo))):
        par = (r.seq_conta, r.seq_fundo)
        inicial = anterior_do_par.get(par)
        saldo = _dec(r.val_saldo)
        anterior_do_par[par] = saldo  # o LAG vale antes dos filtros abaixo
        conta, dia = contas[r.seq_conta], _data(r.dat_saldo)
        if not conta.aceita_movimento_em(dia):
            continue  # conta vale até a véspera da inativação
        if casa_origem is not None and not casa_origem(r):
            continue
        aplicacoes, resgates = _dec(r.val_aplicacoes), _dec(r.val_resgates)
        fundo = fundos[r.seq_fundo]
        saida.append({
            "data": dia, "conta": conta, "fundo": fundo,
            "tipo_instrumento": instrumentos.get(fundo.seq_tipo_instrumento, ""),
            "liquidez_imediata": fundo.ind_liquidez_imediata == "S",
            "dat_vencimento": fundo.dat_vencimento,
            "saldo_inicial": inicial,
            "aplicacoes": aplicacoes, "resgates": resgates,
            "rendimento": (saldo - inicial - aplicacoes + resgates
                           if inicial is not None else None),
            "saldo": saldo,
            "seq_tipo_origem": r.seq_tipo_origem,
            "seq_sistema_origem": r.seq_sistema_origem,
            "origem": rotulo_origem(tipos.get(r.seq_tipo_origem),
                                    sistemas.get(r.seq_sistema_origem)),
        })
    return saida


def _movimento_por_conta_e_dia(contas: set, inicio: date, fim: date) -> dict:
    """{(conta, dia): (entradas, saídas)} numa consulta agrupada."""
    if not contas:
        return {}
    sinal = Movimento.valor_com_sinal
    linhas = (db.session.query(
        Movimento.seq_conta, Movimento.dat_lancamento,
        func.sum(case((sinal > 0, sinal), else_=0)).label("entradas"),
        func.sum(case((sinal < 0, -sinal), else_=0)).label("saidas"))
        .filter(Movimento.ind_status == "A", Movimento.seq_conta.in_(contas),
                Movimento.dat_lancamento >= inicio, Movimento.dat_lancamento <= fim)
        .group_by(Movimento.seq_conta, Movimento.dat_lancamento).all())
    return {(r.seq_conta, _data(r.dat_lancamento)): (_dec(r.entradas), _dec(r.saidas))
            for r in linhas}


def _registrado_por_fundo_e_dia(contas: set, inicio: date, fim: date) -> dict:
    """Saldo registrado ativo por (conta, fundo, dia) — conta visível no dia."""
    if not contas:
        return {}
    s, c = PosicaoFundo, DomicilioBancario
    linhas = (db.session.query(s.seq_conta, s.seq_fundo, s.dat_saldo, s.val_saldo)
              .join(c, c.seq_conta == s.seq_conta)
              .filter(s.ind_status == "A", s.seq_conta.in_(contas),
                      or_(c.dat_inativacao.is_(None), s.dat_saldo < c.dat_inativacao),
                      s.dat_saldo >= inicio, s.dat_saldo <= fim).all())
    return {(r.seq_conta, r.seq_fundo, _data(r.dat_saldo)): _dec(r.val_saldo) for r in linhas}


def _dia_seguinte(dia: date) -> date | None:
    return dia + timedelta(days=1) if dia < date.max else None


def _agregar(por_fundo: list[dict], f: FiltroSaldosDiarios, com_origem: bool) -> list[dict]:
    grupos: dict = defaultdict(list)
    for linha in por_fundo:
        grupos[(linha["conta"].seq_conta, linha["data"])].append(linha)
    contas = {c for c, _ in grupos}
    movimento = _movimento_por_conta_e_dia(contas, f.data_inicio, f.data_fim)
    registrados = _registrado_por_fundo_e_dia(
        contas, _dia_seguinte(f.data_inicio) or f.data_inicio,
        _dia_seguinte(f.data_fim) or f.data_fim)
    saida = []
    for (seq_conta, dia), linhas in grupos.items():
        origens = {(x["seq_tipo_origem"], x["seq_sistema_origem"]) for x in linhas}
        inicial = _somar(x["saldo_inicial"] for x in linhas)
        entradas, saidas = movimento.get((seq_conta, dia), (_ZERO, _ZERO))
        saldo_final = (inicial or _ZERO) + entradas - saidas
        # dia seguinte dos MESMOS fundos da linha (fundo que nasce depois não
        # é divergência); fundo no primeiro dia da série não tem inicial, e a
        # comparação não faz sentido
        amanha = _dia_seguinte(dia)
        seguintes = [registrados.get((seq_conta, x["fundo"].seq_fundo, amanha)) for x in linhas]
        comparavel = (amanha is not None and not com_origem
                      and all(x["saldo_inicial"] is not None for x in linhas)
                      and any(v is not None for v in seguintes))
        seguinte = sum((v for v in seguintes if v is not None), _ZERO) if comparavel else None
        saida.append({
            "data": dia, "conta": linhas[0]["conta"],
            "saldo_inicial": inicial,
            "aplicacoes": sum((x["aplicacoes"] for x in linhas), _ZERO),
            "resgates": sum((x["resgates"] for x in linhas), _ZERO),
            "rendimento": _somar(x["rendimento"] for x in linhas),
            "saldo": sum((x["saldo"] for x in linhas), _ZERO),
            "origem": linhas[0]["origem"] if len(origens) == 1 else None,
            "entradas": entradas, "saidas": saidas, "saldo_final": saldo_final,
            # com filtro de origem o saldo é parcial e os lançamentos não têm
            # origem: a comparação não faz sentido
            "divergencia": seguinte - saldo_final if seguinte is not None else None,
        })
    return saida


# --------------------------------------------------------------------------
# Totais, gráfico e página
# --------------------------------------------------------------------------

def _chave_serie(linha: dict, visao: str):
    if visao == "fundo":
        return (linha["conta"].seq_conta, linha["fundo"].seq_fundo)
    return linha["conta"].seq_conta


def _series(linhas: list[dict], visao: str) -> dict:
    series: dict = defaultdict(list)
    for linha in sorted(linhas, key=lambda x: x["data"]):
        series[_chave_serie(linha, visao)].append(linha)
    return series


def _totais(series: dict) -> dict:
    """Inicial da primeira linha e saldo da última de cada série; o resto soma."""
    totais = {"saldo_inicial": _ZERO, "aplicacoes": _ZERO, "resgates": _ZERO,
              "rendimento": _ZERO, "saldo": _ZERO}
    for linhas in series.values():
        totais["saldo_inicial"] += linhas[0]["saldo_inicial"] or _ZERO
        totais["saldo"] += linhas[-1]["saldo"]
        for linha in linhas:
            totais["aplicacoes"] += linha["aplicacoes"]
            totais["resgates"] += linha["resgates"]
            totais["rendimento"] += linha["rendimento"] or _ZERO
    return totais


def _nome_da_conta(conta) -> str:
    nome = f"{conta.cod_banco}/{conta.num_agencia}/{conta.num_conta}"
    return f"{nome} — {conta.dsc_conta}" if conta.dsc_conta else nome


def _grafico(series: dict, f: FiltroSaldosDiarios) -> dict:
    dias = [f.data_inicio + timedelta(days=i)
            for i in range((f.data_fim - f.data_inicio).days + 1)]
    escolhidas = sorted(series.items(),
                        key=lambda item: (-item[1][-1]["saldo"], str(item[0])))[:MAX_SERIES_GRAFICO]
    saida = []
    for _, linhas in escolhidas:
        primeira = linhas[0]
        if f.visao == "fundo":
            nome = (f"{primeira['fundo'].cod_fundo} — {primeira['fundo'].dsc_fundo} "
                    f"({primeira['conta'].cod_banco}/{primeira['conta'].num_agencia}/"
                    f"{primeira['conta'].num_conta})")
        else:
            nome = _nome_da_conta(primeira["conta"])
        pontos = {x["data"]: float(x["saldo"]) for x in linhas}
        saida.append({"nome": nome, "dados": [pontos.get(d) for d in dias]})
    return {"labels": [d.isoformat() for d in dias], "series": saida,
            "exibidas": len(saida), "total": len(series)}


def _ordem_da_tabela(linha: dict):
    conta = linha["conta"]
    fundo = linha.get("fundo")
    return (-linha["data"].toordinal(), conta.cod_banco or "", conta.num_agencia or "",
            conta.num_conta or "", fundo.cod_fundo if fundo is not None else "")


def get_saldos_diarios_data(f: FiltroSaldosDiarios) -> dict:
    """Relatório de saldos diários por período (agregado ou por fundo)."""
    f.visao = "fundo" if (f.visao or "").lower() == "fundo" else "agregado"
    validar_periodo(f.data_inicio, f.data_fim)
    f.bancos = validar_bancos(f.bancos)
    f.tipos_conta = validar_tipos_conta(f.tipos_conta)
    for valor, rotulo in ((f.seq_conta, "conta"), (f.seq_fundo, "fundo"),
                          (f.seq_tipo_instrumento, "tipo de instrumento")):
        if valor is not None and not 0 < valor <= MAIOR_ID:
            raise RegraNegocioError(f"Identificador de {rotulo} inválido: {valor}.")

    casa_origem = _filtro_de_origem(f.origem)
    por_fundo = _linhas_por_fundo(f, casa_origem)
    # totais pelas séries (conta, fundo) nos DOIS modos: o saldo total coincide
    # entre os modos também em período de vários dias
    totais = _totais(_series(por_fundo, "fundo"))
    linhas = (_agregar(por_fundo, f, com_origem=casa_origem is not None)
              if f.visao == "agregado" else por_fundo)
    series = _series(linhas, f.visao)

    linhas.sort(key=_ordem_da_tabela)
    total = len(linhas)
    paginas = max(1, -(-total // POR_PAGINA))
    pagina = min(max(1, f.pagina or 1), paginas)
    return {
        "visao": f.visao,
        "linhas": linhas[(pagina - 1) * POR_PAGINA:pagina * POR_PAGINA],
        "total_linhas": total,
        "pagina": pagina,
        "paginas": paginas,
        "totais": totais,
        "grafico": _grafico(series, f),
        "filtro_de_origem": casa_origem is not None,
    }
