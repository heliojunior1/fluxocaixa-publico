"""Programação de desembolso — cotas do decreto (spec desembolso R21–R22)."""
from decimal import Decimal

from ..auth.contexto import cod_pessoa_atual
from ..models import Orgao, ProgramacaoDesembolso
from ..models.base import db
from .validacao import RegraNegocioError
from ..utils import relogio

ZERO = Decimal("0.00")


MSG_QUALIFICADOR = "Qualificador da cota inexistente ou inativo."
MSG_QUALIFICADOR_DESPESA = "O qualificador da cota precisa ser de despesa."
MSG_QUALIFICADOR_PLANO = "O qualificador da cota não é do plano de {ano}."
MSG_FONTE = "Fonte de recurso da cota inexistente ou inativa."
MSG_COEXISTENCIA = ("O órgão {orgao} tem cota global e cota detalhada em {mes:02d}/{ano}: "
                    "as duas somam no previsto.")


_SEQ_MAXIMO = 2 ** 31 - 1


def _chave_logica(qualificador, fonte) -> tuple:
    """(raiz do qualificador, código da fonte) — estável entre exercícios."""
    raiz = (qualificador.cod_rubrica_raiz or qualificador.seq_qualificador) if qualificador else None
    return raiz, (fonte.codigo_completo if fonte else None)


def fonte_do_ano(codigo: str, num_ano: int):
    """Fonte ativa de `codigo` vigente no ano; sem ela, a de maior vigência
    até o ano; sem nenhuma anterior, a mais próxima depois. None se não há."""
    from ..models import FonteRecurso

    candidatas = [f for f in FonteRecurso.query.filter_by(ind_status='A').all()
                  if f.codigo_completo == codigo]
    if not candidatas:
        return None
    ate = [f for f in candidatas if f.num_exercicio_vigencia <= num_ano]
    if ate:
        return max(ate, key=lambda f: f.num_exercicio_vigencia)
    return min(candidatas, key=lambda f: f.num_exercicio_vigencia)


def _validar_qualificador(seq_qualificador: int | None, num_ano: int):
    if seq_qualificador is None:
        return None
    from ..models import Qualificador
    from .qualificador_service import resolver_exercicio_do_plano

    if not 0 < seq_qualificador <= _SEQ_MAXIMO:
        raise RegraNegocioError(MSG_QUALIFICADOR)
    q = db.session.get(Qualificador, seq_qualificador)
    if q is None or q.ind_status != 'A':
        raise RegraNegocioError(MSG_QUALIFICADOR)
    if q.tipo_fluxo != 'despesa':
        raise RegraNegocioError(MSG_QUALIFICADOR_DESPESA)
    plano = resolver_exercicio_do_plano(num_ano)
    if q.num_ano_exercicio != plano:
        raise RegraNegocioError(MSG_QUALIFICADOR_PLANO.format(ano=num_ano))
    return q


def _validar_fonte(seq_fonte_recurso: int | None):
    if seq_fonte_recurso is None:
        return None
    from ..models import FonteRecurso

    if not 0 < seq_fonte_recurso <= _SEQ_MAXIMO:
        raise RegraNegocioError(MSG_FONTE)
    fonte = db.session.get(FonteRecurso, seq_fonte_recurso)
    if fonte is None or fonte.ind_status != 'A':
        raise RegraNegocioError(MSG_FONTE)
    return fonte


def registrar_cota(num_ano: int, num_mes: int, cod_orgao: int,
                   val_cota: Decimal, dsc_referencia_ato: str,
                   seq_qualificador: int | None = None,
                   seq_fonte_recurso: int | None = None,
                   commit: bool = True) -> ProgramacaoDesembolso:
    """Revisão INATIVA a anterior da mesma chave e insere (R21). Com
    `commit=False`, quem chama fecha a transação (planilha: tudo ou nada)."""
    if not (1 <= num_mes <= 12):
        raise RegraNegocioError("Mês da cota inválido")
    if Decimal(val_cota) <= 0:
        raise RegraNegocioError("Valor da cota deve ser positivo")
    if not (dsc_referencia_ato or "").strip():
        raise RegraNegocioError("Referência do ato (decreto/portaria) é obrigatória")
    orgao = Orgao.query.get(cod_orgao)
    if orgao is None or orgao.ind_status != 'A':
        raise RegraNegocioError("Órgão inexistente ou inativo")
    qualificador = _validar_qualificador(seq_qualificador, num_ano)
    fonte = _validar_fonte(seq_fonte_recurso)
    # a fonte é versionada por vigência: a cota guarda a do código vigente no
    # ano, para a mesma fonte lógica nunca virar duas cotas (revisão D5)
    if fonte is not None:
        fonte = fonte_do_ano(fonte.codigo_completo, num_ano)
        seq_fonte_recurso = fonte.seq_fonte_recurso

    # R21: chave (ano, mês, órgão, qualificador, fonte) pela IDENTIDADE LÓGICA —
    # raiz do qualificador e código da fonte. Os seq mudam na abertura do
    # exercício e entre vigências; comparar seq deixava duas cotas ativas
    chave = _chave_logica(qualificador, fonte)
    for anterior in ProgramacaoDesembolso.query.filter_by(
            num_ano=num_ano, num_mes=num_mes, cod_orgao=cod_orgao, ind_status='A').all():
        if _chave_logica(anterior.qualificador, anterior.fonte_recurso) == chave:
            anterior.ind_status = 'I'
            anterior.dat_alteracao = relogio.hoje()
            anterior.cod_pessoa_alteracao = cod_pessoa_atual()

    cota = ProgramacaoDesembolso(
        num_ano=num_ano, num_mes=num_mes, cod_orgao=cod_orgao,
        seq_qualificador=seq_qualificador, seq_fonte_recurso=seq_fonte_recurso,
        val_cota=Decimal(val_cota).quantize(Decimal("0.01")),
        dsc_referencia_ato=dsc_referencia_ato.strip()[:120],
        ind_status='A', cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(cota)
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return cota


def cotas_do_mes(num_ano: int, num_mes: int) -> Decimal:
    """Σ das cotas ativas do (ano, mês) — a precedência do previsto (R22)."""
    total = ZERO
    for cota in ProgramacaoDesembolso.query.filter_by(
            num_ano=num_ano, num_mes=num_mes, ind_status='A').all():
        total += Decimal(cota.val_cota)
    return total.quantize(Decimal("0.01"))


def meses_programados(num_ano: int) -> set[int]:
    return {c.num_mes for c in ProgramacaoDesembolso.query.filter_by(
        num_ano=num_ano, ind_status='A').all()}


def visao_anual(num_ano: int) -> list[dict]:
    """Cota × liberado × pago por órgão, mês a mês (R22) — o único recorte
    por órgão legítimo do previsto (a programação TEM órgão)."""
    from ..models import AutorizacaoDesembolso
    from ..models.liberacao import SITUACAO_CONFIRMADA
    from .liberacao_service import consumo_por_liberacao

    por_orgao: dict = {}
    consumos = consumo_por_liberacao()
    for cota in ProgramacaoDesembolso.query.filter_by(
            num_ano=num_ano, ind_status='A').all():
        orgao = por_orgao.setdefault(cota.cod_orgao, {
            'cota': {m: ZERO for m in range(1, 13)},
            'liberado': {m: ZERO for m in range(1, 13)},
            'pago': {m: ZERO for m in range(1, 13)},
        })
        orgao['cota'][cota.num_mes] += Decimal(cota.val_cota)

    for liberacao in AutorizacaoDesembolso.query.filter_by(
            ind_status='A', cod_situacao=SITUACAO_CONFIRMADA).all():
        if liberacao.dat_liberacao.year != num_ano:
            continue
        orgao = por_orgao.setdefault(liberacao.cod_orgao, {
            'cota': {m: ZERO for m in range(1, 13)},
            'liberado': {m: ZERO for m in range(1, 13)},
            'pago': {m: ZERO for m in range(1, 13)},
        })
        mes = liberacao.dat_liberacao.month
        orgao['liberado'][mes] += Decimal(liberacao.val_liberacao)
        orgao['pago'][mes] += consumos.get(liberacao.seq_liberacao, ZERO)

    return [
        {'cod_orgao': cod, **dados}
        for cod, dados in sorted(por_orgao.items())
    ]


def avisos_de_coexistencia(num_ano: int) -> list[str]:
    """D4: cota global (sem qualificador e sem fonte) e cota detalhada do
    mesmo órgão e mês somam no previsto (R22) — aviso, não bloqueio."""
    tipos: dict = {}
    for cota in ProgramacaoDesembolso.query.filter_by(num_ano=num_ano, ind_status='A').all():
        global_ = cota.seq_qualificador is None and cota.seq_fonte_recurso is None
        tipos.setdefault((cota.cod_orgao, cota.num_mes), set()).add(global_)
    return [MSG_COEXISTENCIA.format(orgao=f"{orgao:06d}", mes=mes, ano=num_ano)
            for (orgao, mes), t in sorted(tipos.items()) if t == {True, False}]


def grade(num_ano: int) -> dict:
    """Linhas ativas do ano por CÓDIGO (os seq mudam por exercício):
    `{'linhas': [(mes, qualificador, fonte, orgao, valor)], 'lido_em': ...}`.
    Sem qualificador ou fonte, `""`. Lê qualificador e fonte inativos para não
    perder cota histórica (CH-39a D3)."""
    from ..models import FonteRecurso, Qualificador

    linhas = []
    for cota, num_q, fonte in (
            db.session.query(ProgramacaoDesembolso, Qualificador.num_qualificador, FonteRecurso)
            .outerjoin(Qualificador, Qualificador.seq_qualificador == ProgramacaoDesembolso.seq_qualificador)
            .outerjoin(FonteRecurso,
                       FonteRecurso.seq_fonte_recurso == ProgramacaoDesembolso.seq_fonte_recurso)
            .filter(ProgramacaoDesembolso.num_ano == num_ano,
                    ProgramacaoDesembolso.ind_status == 'A')
            .order_by(ProgramacaoDesembolso.num_mes, ProgramacaoDesembolso.cod_orgao).all()):
        linhas.append((cota.num_mes, num_q or "", fonte.codigo_completo if fonte else "",
                       str(cota.cod_orgao), Decimal(cota.val_cota).quantize(Decimal("0.01"))))
    return {'linhas': linhas, 'lido_em': relogio.agora()}


def opcoes(num_ano: int) -> dict:
    """Códigos com cota no ano, ordenados e sem repetição (para os filtros do
    método de previsão)."""
    linhas = grade(num_ano)['linhas']
    return {
        'qualificadores': sorted({q for _, q, _, _, _ in linhas if q}),
        'fontes': sorted({f for _, _, f, _, _ in linhas if f}),
        'orgaos': sorted({o for _, _, _, o, _ in linhas}, key=int),
    }
