"""Listagem de saldos com filtros, paginação e ordenação (saldo-por-fundo R27).

Change `filtrar-e-paginar-listagem-de-saldos` (porte da consulta de saldos da
referência). Consulta PARAMETRIZADA sobre `fluxo_posicao_fundo` — a view
agregada (`vw_fluxo_saldo_conta_agregado`) não aceita filtro antes do
agrupamento e continua servindo relatórios e KPIs.

- origem filtrada ANTES do agrupamento (com filtro, a linha nunca é mista);
  origem consolidada em branco (None) quando mista;
- situação: ativos (padrão), inativos, todos — em "todos" o agregado agrupa
  também pela situação (não soma ativo com inativo), ativos primeiro;
- conta visível: saldo de data anterior à inativação da conta;
- bancos (até 100), tipos de conta (`sem` = não classificada), conta, fundo,
  período; 20 por página, página além da última cai na última.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, case, false, func, or_

from ..models import DomicilioBancario, FundoInvestimento, PosicaoFundo, SistemaExterno, CanalSaldo
from ..models.base import db
from .validacao import RegraNegocioError

POR_PAGINA = 20
MAXIMO_DE_BANCOS = 100
MSG_MAXIMO_DE_BANCOS = f"Informe no máximo {MAXIMO_DE_BANCOS} bancos no filtro de saldos."
SITUACOES = ("ativo", "inativo", "todos")
TIPO_NAO_CLASSIFICADO = "sem"

# campo da tela → visões em que ordena (desconhecido cai no padrão: data desc)
ORDENAVEIS_AGREGADO = ("data", "conta", "saldo", "aplicacoes", "resgates", "origem", "situacao")
ORDENAVEIS_FUNDO = ORDENAVEIS_AGREGADO + ("fundo",)


@dataclass
class FiltroSaldos:
    visao: str = "agregado"
    seq_conta: int | None = None
    seq_fundo: int | None = None
    data_inicio: date | None = None
    data_fim: date | None = None
    origem: str | None = None
    situacao: str = "ativo"
    bancos: list = field(default_factory=list)   # vazio = todos
    tipos_conta: list = field(default_factory=list)  # vazio = todos
    ordem: str = "data"
    direcao: str = "desc"
    pagina: int = 1


@dataclass
class PaginaSaldos:
    linhas: list
    total: int
    pagina: int
    paginas: int


# --------------------------------------------------------------------------
# Opções dos filtros
# --------------------------------------------------------------------------

def _tipos_de_origem() -> dict:
    return {t.txt_sigla: t.seq_tipo_origem_saldo for t in CanalSaldo.query.all()}


def rotulo_origem(sigla_tipo: str | None, sigla_sistema: str | None) -> str | None:
    """Mesmo rótulo da view e do relatório; None = origem mista."""
    if sigla_tipo is None:
        return None
    if sigla_tipo == "AUTOMATIZADO":
        return f"Automatizado - {sigla_sistema}"
    return {"MANUAL": "Manual", "IMPORTADO": "Importado"}.get(sigla_tipo, sigla_tipo)


def opcoes_origem() -> list[tuple[str, str]]:
    """Manual, Importado e um item por sistema que TEM saldo gravado (de
    qualquer situação) — o cadastro de sistemas também tem sistemas só de
    mapeamento/extração, que não trazem saldo."""
    opcoes = [("MANUAL", "Manual"), ("IMPORTADO", "Importado")]
    seqs = {s for (s,) in db.session.query(PosicaoFundo.seq_sistema_origem).distinct()
            if s is not None}
    if seqs:
        for sistema in SistemaExterno.query.filter(
                SistemaExterno.seq_sistema_origem.in_(seqs)).order_by(SistemaExterno.txt_sigla):
            descricao = f" — {sistema.dsc_sistema_origem}" if sistema.dsc_sistema_origem else ""
            opcoes.append((f"AUTOMATIZADO:{sistema.txt_sigla}",
                           f"Automatizado - {sistema.txt_sigla}{descricao}"))
    return opcoes


def opcoes_banco() -> list[tuple[str, str]]:
    """Bancos das contas cadastradas, sem repetição, pelo código."""
    from .catalogo_bancos import rotulo_do_banco

    codigos = sorted({(c or "").strip() for (c,) in db.session.query(DomicilioBancario.cod_banco).distinct()
                      if (c or "").strip()}, key=lambda c: (c.zfill(3), c))
    return [(c, rotulo_do_banco(c)) for c in codigos]


MAIOR_ID = 2_147_483_647


def validar_tipos_conta(tipos) -> list[str]:
    """`sem` ou número (só 0-9 ASCII, dentro da faixa do id)."""
    vistos = []
    for tipo in tipos or []:
        tipo = (tipo or "").strip()
        if not tipo:
            continue
        if tipo != TIPO_NAO_CLASSIFICADO and not (
                tipo.isascii() and tipo.isdigit() and int(tipo) <= MAIOR_ID):
            raise RegraNegocioError(f"Tipo de conta inválido: {tipo}.")
        if tipo not in vistos:
            vistos.append(tipo)
    return vistos


def validar_bancos(bancos) -> list[str]:
    """Só dígitos, sem vazios nem repetidos; até 100 (mensagem da referência)."""
    vistos = []
    for codigo in bancos or []:
        codigo = (codigo or "").strip()
        if not codigo:
            continue
        if not (codigo.isascii() and codigo.isdigit()):
            raise RegraNegocioError(f"Código de banco inválido: {codigo}.")
        if codigo not in vistos:
            vistos.append(codigo)
    if len(vistos) > MAXIMO_DE_BANCOS:
        raise RegraNegocioError(MSG_MAXIMO_DE_BANCOS)
    return vistos


# --------------------------------------------------------------------------
# Consulta
# --------------------------------------------------------------------------

def _condicoes(f: FiltroSaldos) -> list:
    s, c = PosicaoFundo, DomicilioBancario
    cond = [
        # conta visível: vale até a véspera da inativação (cadastros-nucleo R34)
        or_(c.dat_inativacao.is_(None), s.dat_saldo < c.dat_inativacao),
    ]
    if f.situacao == "ativo":
        cond.append(s.ind_status == "A")
    elif f.situacao == "inativo":
        cond.append(s.ind_status == "I")
    if f.seq_conta:
        cond.append(s.seq_conta == f.seq_conta)
    if f.seq_fundo and f.visao == "fundo":
        # fundo só na visão por fundo (como a referência): no agregado somaria
        # só um fundo sem nenhum controle visível do filtro
        cond.append(s.seq_fundo == f.seq_fundo)
    if f.data_inicio:
        cond.append(s.dat_saldo >= f.data_inicio)
    if f.data_fim:
        cond.append(s.dat_saldo <= f.data_fim)
    if f.bancos:
        cond.append(c.cod_banco.in_(f.bancos))
    if f.tipos_conta:
        seqs = [int(t) for t in f.tipos_conta if t != TIPO_NAO_CLASSIFICADO]
        alternativas = [c.seq_tipo_conta.in_(seqs)] if seqs else []
        if TIPO_NAO_CLASSIFICADO in f.tipos_conta:
            alternativas.append(c.seq_tipo_conta.is_(None))
        cond.append(or_(*alternativas) if alternativas else false())
    cond.extend(_condicao_origem(f.origem))
    return cond


def _condicao_origem(origem: str | None) -> list:
    """MANUAL | IMPORTADO | AUTOMATIZADO:<sigla>; desconhecido não filtra
    (como a referência e o padrão de situação do público); sigla fora do
    cadastro não traz nada."""
    if not origem:
        return []
    tipos = _tipos_de_origem()
    tipo, _, sigla = origem.partition(":")
    if tipo in ("MANUAL", "IMPORTADO") and not sigla and tipo in tipos:
        return [PosicaoFundo.seq_tipo_origem == tipos[tipo]]
    if tipo == "AUTOMATIZADO" and sigla and tipo in tipos:
        sistema = SistemaExterno.query.filter_by(txt_sigla=sigla).first()
        return [PosicaoFundo.seq_tipo_origem == tipos[tipo],
                PosicaoFundo.seq_sistema_origem == (sistema.seq_sistema_origem if sistema else -1)]
    return []


def _direcao(coluna, desc: bool):
    return coluna.desc() if desc else coluna.asc()


def listar(f: FiltroSaldos) -> PaginaSaldos:
    if f.situacao not in SITUACOES:
        f.situacao = "ativo"
    f.bancos = validar_bancos(f.bancos)
    f.tipos_conta = validar_tipos_conta(f.tipos_conta)
    return _listar_fundo(f) if f.visao == "fundo" else _listar_agregado(f)


def _paginar(consulta, f: FiltroSaldos):
    total = consulta.order_by(None).count()
    paginas = max(1, -(-total // POR_PAGINA))
    pagina = min(max(1, f.pagina or 1), paginas)
    return consulta.offset((pagina - 1) * POR_PAGINA).limit(POR_PAGINA).all(), total, pagina, paginas


def _siglas():
    tipos = {t.seq_tipo_origem_saldo: t.txt_sigla for t in CanalSaldo.query.all()}
    sistemas = {s.seq_sistema_origem: s.txt_sigla for s in SistemaExterno.query.all()}
    return tipos, sistemas


def _listar_agregado(f: FiltroSaldos) -> PaginaSaldos:
    s, c = PosicaoFundo, DomicilioBancario
    todos = f.situacao == "todos"
    tipo_min, tipo_max = func.min(s.seq_tipo_origem), func.max(s.seq_tipo_origem)
    sis_min, sis_max = func.min(func.coalesce(s.seq_sistema_origem, 0)), func.max(
        func.coalesce(s.seq_sistema_origem, 0))
    mista = or_(tipo_min != tipo_max, sis_min != sis_max)
    colunas = [s.seq_conta, s.dat_saldo,
               func.sum(s.val_saldo).label("val_saldo"),
               func.sum(s.val_aplicacoes).label("val_aplicacoes"),
               func.sum(s.val_resgates).label("val_resgates"),
               tipo_min.label("tipo_min"), tipo_max.label("tipo_max"),
               sis_min.label("sis_min"), sis_max.label("sis_max")]
    agrupar = [s.seq_conta, s.dat_saldo, c.cod_banco, c.num_agencia, c.num_conta]
    if todos:
        colunas.append(s.ind_status)
        agrupar.append(s.ind_status)
    consulta = (db.session.query(*colunas).join(c, c.seq_conta == s.seq_conta)
                .filter(and_(*_condicoes(f))).group_by(*agrupar))
    desc = f.direcao != "asc"
    chaves = {
        "data": [_direcao(s.dat_saldo, desc)],
        "conta": [_direcao(c.cod_banco, desc), _direcao(c.num_agencia, desc),
                  _direcao(c.num_conta, desc)],
        "saldo": [_direcao(func.sum(s.val_saldo), desc)],
        "aplicacoes": [_direcao(func.sum(s.val_aplicacoes), desc)],
        "resgates": [_direcao(func.sum(s.val_resgates), desc)],
        # mista (branco) sempre por último, nos dois bancos
        "origem": [case((mista, 1), else_=0).asc(), _direcao(tipo_min, desc), _direcao(sis_min, desc)],
    }
    if todos:
        # crescente = inativos primeiro (como a referência); o padrão desc põe ativos antes
        chaves["situacao"] = [_direcao(s.ind_status, not desc)]
    ordem = chaves.get(f.ordem) or chaves["data"]
    # desempate estável: data desc, conta, ativos primeiro
    desempate = [s.dat_saldo.desc(), s.seq_conta.asc()] + ([s.ind_status.asc()] if todos else [])
    linhas, total, pagina, paginas = _paginar(consulta.order_by(*ordem, *desempate), f)
    contas = {x.seq_conta: x for x in DomicilioBancario.query.filter(
        DomicilioBancario.seq_conta.in_({r.seq_conta for r in linhas}))} if linhas else {}
    tipos, sistemas = _siglas()
    saida = []
    for r in linhas:
        unica = r.tipo_min == r.tipo_max and r.sis_min == r.sis_max
        origem = (rotulo_origem(tipos.get(r.tipo_min), sistemas.get(r.sis_min)) if unica else None)
        situacao = (r.ind_status if todos else ("A" if f.situacao == "ativo" else "I"))
        saida.append({
            "seq_conta": r.seq_conta, "conta": contas.get(r.seq_conta),
            "dat_saldo": _data(r.dat_saldo),
            "val_saldo": _dec(r.val_saldo), "val_aplicacoes": _dec(r.val_aplicacoes),
            "val_resgates": _dec(r.val_resgates), "origem": origem,
            "situacao": situacao,
        })
    return PaginaSaldos(saida, total, pagina, paginas)


def _listar_fundo(f: FiltroSaldos) -> PaginaSaldos:
    s, c = PosicaoFundo, DomicilioBancario
    consulta = (db.session.query(s, c, FundoInvestimento).join(c, c.seq_conta == s.seq_conta)
                .join(FundoInvestimento, FundoInvestimento.seq_fundo == s.seq_fundo).filter(and_(*_condicoes(f))))
    desc = f.direcao != "asc"
    chaves = {
        "data": [_direcao(s.dat_saldo, desc)],
        "conta": [_direcao(c.cod_banco, desc), _direcao(c.num_agencia, desc),
                  _direcao(c.num_conta, desc)],
        "fundo": [_direcao(FundoInvestimento.cod_fundo, desc)],
        "saldo": [_direcao(s.val_saldo, desc)],
        "aplicacoes": [_direcao(s.val_aplicacoes, desc)],
        "resgates": [_direcao(s.val_resgates, desc)],
        "origem": [_direcao(s.seq_tipo_origem, desc),
                   _direcao(func.coalesce(s.seq_sistema_origem, 0), desc)],
        "situacao": [_direcao(s.ind_status, not desc)],
    }
    ordem = chaves.get(f.ordem) or chaves["data"]
    # desempate determinístico até a linha (inativas repetem a chave)
    desempate = [s.dat_saldo.desc(), s.seq_conta.asc(), s.seq_fundo.asc(),
                 s.ind_status.asc(), s.seq_saldo_conta_fundo.desc()]
    linhas, total, pagina, paginas = _paginar(consulta.order_by(*ordem, *desempate), f)
    tipos, sistemas = _siglas()
    saida = []
    for saldo, conta, fundo in linhas:
        sigla_tipo = tipos.get(saldo.seq_tipo_origem)
        saida.append({
            "seq_conta": saldo.seq_conta, "conta": conta,
            "seq_fundo": saldo.seq_fundo, "fundo": fundo,
            "dat_saldo": saldo.dat_saldo, "val_saldo": _dec(saldo.val_saldo),
            "val_aplicacoes": _dec(saldo.val_aplicacoes), "val_resgates": _dec(saldo.val_resgates),
            "origem": rotulo_origem(sigla_tipo, sistemas.get(saldo.seq_sistema_origem)),
            "automatizado": sigla_tipo == "AUTOMATIZADO",
            "situacao": saldo.ind_status,
        })
    return PaginaSaldos(saida, total, pagina, paginas)


def _dec(valor) -> Decimal:
    return Decimal(str(valor if valor is not None else 0)).quantize(Decimal("0.01"))


def _data(valor):
    return date.fromisoformat(str(valor)[:10]) if isinstance(valor, str) else valor
