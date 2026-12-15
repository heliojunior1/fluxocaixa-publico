"""Calendário bancário (spec cadastros-nucleo R33).

Change: criar-calendario-bancario. ORIGEM ÚNICA de "o banco abriu neste dia?":
dia NÃO útil = sábado, domingo ou data com feriado ATIVO marcado como bancário,
de qualquer abrangência. Feriado não bancário e feriado inativo não mudam nada.

As funções de consulta aceitam o conjunto de feriados já carregado
(`feriados_bancarios(inicio, fim)`): quem percorre muitas datas (DFC, janela de
recuperação) carrega uma vez e não consulta o banco dia a dia.
"""
from __future__ import annotations

from datetime import date, timedelta

from ..auth.contexto import cod_pessoa_atual
from ..models import Feriado
from ..models.base import db
from ..models.feriado import ABRANGENCIA_NACIONAL, ABRANGENCIAS
from ..utils import relogio
from .validacao import RegraNegocioError

# Janela da carga dos nacionais no boot: anda com o relógio
ANOS_ANTES, ANOS_DEPOIS = 2, 2
# Dia Nacional de Zumbi e da Consciência Negra: feriado nacional desde 2024
ANO_INICIO_CONSCIENCIA_NEGRA = 2024

_FIXOS = (
    (1, 1, "Confraternização Universal"),
    (4, 21, "Tiradentes"),
    (5, 1, "Dia do Trabalho"),
    (9, 7, "Independência do Brasil"),
    (10, 12, "Nossa Senhora Aparecida"),
    (11, 2, "Finados"),
    (11, 15, "Proclamação da República"),
    (12, 25, "Natal"),
)


# ------------------------------------------------------------------ datas


def pascoa(ano: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher, calendário gregoriano)."""
    a = ano % 19
    b, c = divmod(ano, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mes, dia = divmod(h + l_ - 7 * m + 114, 31)
    return date(ano, mes, dia + 1)


def feriados_nacionais(ano: int) -> list[tuple[date, str]]:
    """Feriados nacionais em que o banco não abre: fixos + móveis pela Páscoa."""
    p = pascoa(ano)
    datas = [(date(ano, mes, dia), dsc) for mes, dia, dsc in _FIXOS]
    if ano >= ANO_INICIO_CONSCIENCIA_NEGRA:
        datas.append((date(ano, 11, 20), "Dia Nacional de Zumbi e da Consciência Negra"))
    datas += [
        (p - timedelta(days=48), "Carnaval (segunda-feira)"),
        (p - timedelta(days=47), "Carnaval (terça-feira)"),
        (p - timedelta(days=2), "Sexta-feira Santa"),
        (p + timedelta(days=60), "Corpus Christi"),
    ]
    # Datas que coincidem (Sexta-feira Santa em 21/04 — 2000, 2079, 2152…)
    # viram UM feriado com as duas descrições: dois nacionais ativos na mesma
    # data violariam a unicidade e inativar um deixaria o dia ainda fechado.
    por_data: dict[date, list[str]] = {}
    for dia, dsc in datas:
        por_data.setdefault(dia, []).append(dsc)
    return sorted((dia, " / ".join(dscs)) for dia, dscs in por_data.items())


# --------------------------------------------------------------- consulta


def feriados_bancarios(inicio: date, fim: date) -> set[date]:
    """Datas com feriado ativo bancário no intervalo fechado [inicio, fim]."""
    linhas = (db.session.query(Feriado.dat_feriado)
              .filter(Feriado.dat_feriado >= inicio, Feriado.dat_feriado <= fim,
                      Feriado.ind_status == 'A', Feriado.ind_bancario == 'S')
              .all())
    return {d for (d,) in linhas}


def _feriados(feriados, inicio: date, fim: date) -> set[date]:
    return feriados if feriados is not None else feriados_bancarios(inicio, fim)


def eh_dia_util(dia: date, feriados: set[date] | None = None) -> bool:
    if dia.weekday() >= 5:
        return False
    return dia not in _feriados(feriados, dia, dia)


def dia_util_anterior(dia: date, feriados: set[date] | None = None) -> date:
    """Último dia útil ANTES de `dia` (exclusivo).

    Sem conjunto informado, carrega os feriados em janelas de 31 dias para
    trás, quantas forem precisas: sequência longa de dias sem expediente
    (calamidade cadastrada dia a dia) não pode cair fora da janela."""
    informado = feriados is not None
    janela_inicio = dia - timedelta(days=31)
    if not informado:
        feriados = set(feriados_bancarios(janela_inicio, dia))
    atual = dia - timedelta(days=1)
    while not eh_dia_util(atual, feriados):
        atual -= timedelta(days=1)
        if not informado and atual < janela_inicio:
            novo_inicio = janela_inicio - timedelta(days=31)
            feriados |= feriados_bancarios(novo_inicio, janela_inicio)
            janela_inicio = novo_inicio
    return atual


def dias_uteis(inicio: date, fim: date, feriados: set[date] | None = None) -> list[date]:
    """Dias úteis do intervalo fechado [inicio, fim]; vazio se inicio > fim."""
    if inicio > fim:
        return []
    feriados = _feriados(feriados, inicio, fim)
    total = (fim - inicio).days + 1
    return [d for d in (inicio + timedelta(days=i) for i in range(total))
            if eh_dia_util(d, feriados)]


def so_dias_nao_uteis_entre(inicio: date, fim: date,
                            feriados: set[date] | None = None) -> bool:
    """Todo dia em (inicio, fim] é não útil? Intervalo vazio responde sim.

    É a pergunta do encadeamento de saldo: a última posição de `inicio` vale
    até `fim` só se o banco não abriu em nenhum dia no meio."""
    if fim <= inicio:
        return True
    feriados = _feriados(feriados, inicio + timedelta(days=1), fim)
    dia = inicio + timedelta(days=1)
    while dia <= fim:  # para no PRIMEIRO dia útil (conta parada há anos: 1 passo)
        if eh_dia_util(dia, feriados):
            return False
        dia += timedelta(days=1)
    return True


# --------------------------------------------------------------- cadastro


def _normalizar(dat_feriado, dsc_feriado, cod_abrangencia) -> tuple[date, str, str]:
    if not isinstance(dat_feriado, date):
        raise RegraNegocioError("Data do feriado inválida")
    dsc = (dsc_feriado or "").strip()
    if not dsc:
        raise RegraNegocioError("Descrição do feriado é obrigatória")
    if len(dsc) > 100:
        raise RegraNegocioError("Descrição do feriado tem mais de 100 caracteres")
    abr = (cod_abrangencia or "").strip().upper()
    if abr not in ABRANGENCIAS:
        raise RegraNegocioError(
            f"Abrangência '{cod_abrangencia}' inválida — use N (nacional), "
            "E (estadual) ou M (municipal)")
    return dat_feriado, dsc, abr


def _exigir_unico(dat_feriado: date, abr: str, ignorar=None) -> None:
    q = Feriado.query.filter_by(dat_feriado=dat_feriado, cod_abrangencia=abr, ind_status='A')
    if ignorar is not None:
        q = q.filter(Feriado.seq_feriado != ignorar)
    if q.first() is not None:
        raise RegraNegocioError(
            f"Já existe feriado {ABRANGENCIAS[abr].lower()} ativo em "
            f"{dat_feriado.strftime('%d/%m/%Y')}")


def validar_feriado(dat_feriado, dsc_feriado, cod_abrangencia) -> tuple[date, str, str]:
    """Validações da inclusão — usadas também pela prévia da importação."""
    dat, dsc, abr = _normalizar(dat_feriado, dsc_feriado, cod_abrangencia)
    _exigir_unico(dat, abr)
    return dat, dsc, abr


def criar_feriado(dat_feriado: date, dsc_feriado: str, cod_abrangencia: str,
                  bancario: bool = True, commit: bool = True) -> Feriado:
    dat, dsc, abr = validar_feriado(dat_feriado, dsc_feriado, cod_abrangencia)
    feriado = Feriado(dat_feriado=dat, dsc_feriado=dsc, cod_abrangencia=abr,
                      ind_bancario='S' if bancario else 'N', ind_status='A',
                      cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(feriado)
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return feriado


def _get_ou_erro(seq_feriado: int) -> Feriado:
    feriado = db.session.get(Feriado, seq_feriado)
    if feriado is None:
        raise RegraNegocioError("Feriado inexistente")
    return feriado


def inativar_feriado(seq_feriado: int) -> Feriado:
    feriado = _get_ou_erro(seq_feriado)
    if feriado.ind_status != 'A':
        raise RegraNegocioError("O feriado já está inativo")
    feriado.ind_status = 'I'
    feriado.dat_alteracao = relogio.hoje()
    feriado.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return feriado


def reativar_feriado(seq_feriado: int) -> Feriado:
    feriado = _get_ou_erro(seq_feriado)
    if feriado.ind_status == 'A':
        raise RegraNegocioError("O feriado já está ativo")
    _exigir_unico(feriado.dat_feriado, feriado.cod_abrangencia, ignorar=seq_feriado)
    feriado.ind_status = 'A'
    feriado.dat_alteracao = relogio.hoje()
    feriado.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return feriado


def listar_feriados(ano: int | None = None, status: str | None = None) -> list[Feriado]:
    q = Feriado.query
    if ano:
        q = q.filter(Feriado.dat_feriado >= date(ano, 1, 1),
                     Feriado.dat_feriado <= date(ano, 12, 31))
    if status in ('ativo', 'inativo'):
        q = q.filter(Feriado.ind_status == ('A' if status == 'ativo' else 'I'))
    return q.order_by(Feriado.dat_feriado, Feriado.cod_abrangencia).all()


def garantir_feriados_nacionais(anos=None, session=None) -> int:
    """Carga idempotente dos nacionais. NÃO altera nem reativa o que existe: o
    ente que inativou ou corrigiu um feriado não o vê voltar no próximo boot.
    Devolve quantos criou."""
    session = session or db.session
    if anos is None:
        corrente = relogio.hoje().year
        anos = range(corrente - ANOS_ANTES, corrente + ANOS_DEPOIS + 1)
    criados = 0
    for ano in anos:
        existentes = {
            d for (d,) in session.query(Feriado.dat_feriado).filter(
                Feriado.cod_abrangencia == ABRANGENCIA_NACIONAL,
                Feriado.dat_feriado >= date(ano, 1, 1),
                Feriado.dat_feriado <= date(ano, 12, 31)).all()
        }
        for dia, dsc in feriados_nacionais(ano):
            if dia in existentes:
                continue
            session.add(Feriado(dat_feriado=dia, dsc_feriado=dsc[:100],
                                cod_abrangencia=ABRANGENCIA_NACIONAL, ind_bancario='S',
                                ind_status='A', cod_pessoa_inclusao=1))
            existentes.add(dia)
            criados += 1
    session.commit()
    return criados
