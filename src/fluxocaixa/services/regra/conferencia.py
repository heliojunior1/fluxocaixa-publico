"""Conferência da regra de um item num mês (automacao-lancamentos R29–R32).

A pedido, sem gravar,
para UM item do mapeamento como está na tela (inclusive o que não foi salvo)
e UM mês do exercício — quantidade, valor total (com a inversão do item),
amostra dos maiores valores e sobreposição com os outros itens.

Recorte de toda consulta: sistema de origem + exercício do mapeamento +
`val_referencia <> 0` + mês da `dat_referencia` (a data do movimento, que vira
a data do lançamento). Só expressões SQLAlchemy; o mês é FAIXA de datas.

Desvios deliberados (design da change): a sobreposição compara com TODOS os
outros itens com regra válida, sem o corte por inversão de sinal (no público a
linha que casa com 2+ itens dá erro em qualquer sinal); sem "camada" no
resultado (o parser é a validação); a amostra mostra data, valor e atributos
(a staging não tem colunas fixas por tipo).
"""
import calendar
import re
import time
from datetime import date
from decimal import Decimal

from sqlalchemy import case, func
from sqlalchemy.exc import DataError, OperationalError

from ..validacao import RegraNegocioError

TAMANHO_AMOSTRA = 20
TETO_SEGUNDOS = 20

MAPEAMENTO_OBRIGATORIO = "O mapeamento a conferir é obrigatório."
ITEM_FORA_DA_LISTA = "O item a conferir não está na lista de itens do mapeamento."
MES_MALFORMADO = "O mês deve ser informado no formato aaaa-MM."
ITEM_VAZIO = "A lista de itens do mapeamento tem um item vazio."
REGRA_OBRIGATORIA = "O campo texto da regra do item é obrigatório."
EXERCICIO_OBRIGATORIO = "O campo exercício é obrigatório."
SISTEMA_OBRIGATORIO = "O campo sistema de origem é obrigatório."
INDISPONIVEL = "Não foi possível conferir a regra agora. Tente de novo."
ERRO_NOS_DADOS = "A regra não pôde ser aplicada aos dados da staging (tipo de valor incompatível)."

_MES = re.compile(r"^(\d{4})-(\d{2})$")


def mensagem_mes_fora(ano: int) -> str:
    return f"O mês informado não pertence ao exercício {ano} do mapeamento."


class ConferenciaIndisponivelError(Exception):
    """Banco fora ou teto de tempo estourado: a regra NÃO é inválida (503)."""

    def __init__(self, mensagem: str = INDISPONIVEL):
        super().__init__(mensagem)
        self.mensagem = mensagem


# --------------------------------------------------------------------------
# Funções puras
# --------------------------------------------------------------------------

def ler_mes(mes: str | None, ano: int) -> tuple[int, int] | None:
    if mes is None or str(mes).strip() == "":
        return None
    casado = _MES.match(str(mes).strip())
    if not casado or not 1 <= int(casado.group(2)) <= 12:
        raise RegraNegocioError(MES_MALFORMADO)
    if int(casado.group(1)) != ano:
        raise RegraNegocioError(mensagem_mes_fora(ano))
    return int(casado.group(1)), int(casado.group(2))


def mes_padrao(meses_com_dados: list[int], ano: int, hoje: date) -> int | None:
    """O último mês com dados ANTERIOR ao corrente; senão o
    corrente, se tiver dados. Público: exercício todo no futuro (massa de
    teste, planejamento) cai no último mês com dados — "sem dados" seria falso.
    """
    if not meses_com_dados:
        return None
    anteriores = [m for m in meses_com_dados if (ano, m) < (hoje.year, hoje.month)]
    if anteriores:
        return max(anteriores)
    if ano == hoje.year and hoje.month in meses_com_dados:
        return hoje.month
    return max(meses_com_dados)


def _faixa(ano: int, mes: int) -> tuple[date, date]:
    return date(ano, mes, 1), date(ano, mes, calendar.monthrange(ano, mes)[1])


def _dinheiro(valor) -> Decimal:
    return Decimal(valor or 0).quantize(Decimal("0.01"))


# --------------------------------------------------------------------------
# Consulta
# --------------------------------------------------------------------------

class _Prazo:
    def __init__(self, segundos: float):
        self.limite = time.monotonic() + segundos

    def conferir(self):
        if time.monotonic() > self.limite:
            raise ConferenciaIndisponivelError()


def _base(seq_sistema_origem: int, ano: int):
    from ...models.base import db
    from ...models.etl_staging import EtlStaging
    from ...models.extracao import FonteExtracao

    return (db.session.query(EtlStaging)
            .join(FonteExtracao,
                  FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
            .filter(FonteExtracao.seq_sistema_origem == seq_sistema_origem,
                    EtlStaging.num_ano_exercicio == ano,
                    EtlStaging.val_referencia != 0))


def _validar_pedido(itens, posicao, seq_sistema_origem, ano):
    if itens is None:
        raise RegraNegocioError(MAPEAMENTO_OBRIGATORIO)
    if ano in (None, "", 0):
        raise RegraNegocioError(EXERCICIO_OBRIGATORIO)
    if seq_sistema_origem in (None, "", 0):
        raise RegraNegocioError(SISTEMA_OBRIGATORIO)
    if any(not isinstance(i, dict) or not i for i in itens):
        raise RegraNegocioError(ITEM_VAZIO)
    if not isinstance(posicao, int) or not 0 <= posicao < len(itens):
        raise RegraNegocioError(ITEM_FORA_DA_LISTA)
    if not _texto(itens[posicao].get("txt_regra")):
        raise RegraNegocioError(REGRA_OBRIGATORIA)


def _texto(valor) -> str:
    """A regra como texto (pedido forjado com número não vira 500)."""
    return valor.strip() if isinstance(valor, str) else ""



def _rotulo_qualificador(seq) -> str:
    from ...models.base import db
    from ...models.qualificador import Qualificador

    try:
        q = db.session.get(Qualificador, int(seq))
    except (TypeError, ValueError):
        q = None
    return f"{q.num_qualificador} {q.dsc_qualificador}" if q else "(sem qualificador)"


def _somas(selecionadas, outros):
    from ...models.etl_staging import EtlStaging

    colunas = []
    for _outro, pred in outros:
        colunas += [func.sum(case((pred, 1), else_=0)),
                    func.sum(case((pred, EtlStaging.val_referencia), else_=0))]
    return selecionadas.with_entities(*colunas).one()


def _interseccoes(selecionadas, outros, prazo):
    """`[(outro, linhas em comum, valor)]` com comuns > 0, numa consulta só.
    Se a regra de um OUTRO item falha nos dados (ex.: literal que não converte
    no PostgreSQL), ela sai da comparação e a consulta é refeita sem ela, um
    item por vez — não acusa o item conferido (R31; a referência faz igual)."""
    from ...models.base import db

    if not outros:
        return []
    prazo.conferir()
    try:
        somas = _somas(selecionadas, outros)
        pares = [(o, int(somas[2 * n] or 0), somas[2 * n + 1]) for n, (o, _p) in enumerate(outros)]
    except DataError:
        db.session.rollback()
        pares = []
        for par in outros:
            prazo.conferir()
            try:
                somas = _somas(selecionadas, [par])
            except DataError:
                db.session.rollback()
                continue
            pares.append((par[0], int(somas[0] or 0), somas[1]))
    return [p for p in pares if p[1]]


def conferir_regra(itens: list[dict], posicao: int, seq_sistema_origem: int,
                   num_ano_exercicio: int, mes: str | None = None,
                   hoje: date | None = None, teto_segundos: float = TETO_SEGUNDOS) -> dict:
    """Resultado da conferência (sem gravar). Recusa de formato levanta
    `RegraNegocioError`; banco fora/teto → `ConferenciaIndisponivelError`;
    regra inválida volta como `situacao='INVALIDA'`, sem ler os dados."""
    from ...models.base import db
    from ...models.etl_staging import EtlStaging
    from ...utils import relogio
    from .filtros import carregar_filtros
    from .parser import parsear
    from .renderer import renderizar
    from .substituicao import carregar_termos

    _validar_pedido(itens, posicao, seq_sistema_origem, num_ano_exercicio)
    ano = int(num_ano_exercicio)
    mes_pedido = ler_mes(mes, ano)
    item = itens[posicao]
    prazo = _Prazo(teto_segundos)

    resultado = {
        "situacao": "VALIDA", "motivo": None, "mes": None, "meses_com_dados": [],
        "ultima_carga": None, "sem_dados": False, "quantidade": None,
        "valor_total": None, "amostra": [], "sobreposicoes": [],
    }
    try:
        filtros, termos = carregar_filtros(), carregar_termos()
        try:
            predicado = renderizar(parsear(_texto(item["txt_regra"]), filtros, termos=termos))
        except RegraNegocioError as exc:
            resultado.update(situacao="INVALIDA", motivo=exc.mensagem)
            return resultado

        base = _base(int(seq_sistema_origem), ano)
        inicio_ano, fim_ano = date(ano, 1, 1), date(ano, 12, 31)
        prazo.conferir()
        mes_col = func.extract("month", EtlStaging.dat_referencia)
        meses = (base.filter(EtlStaging.dat_referencia.between(inicio_ano, fim_ano))
                 .with_entities(mes_col).group_by(mes_col).all())
        meses_com_dados = sorted(int(m) for (m,) in meses if m is not None)
        prazo.conferir()
        ultima = base.with_entities(func.max(EtlStaging.dat_inclusao)).scalar()
        resultado["meses_com_dados"] = meses_com_dados
        resultado["ultima_carga"] = ultima.isoformat() if ultima else None

        alvo = (mes_pedido[1] if mes_pedido
                else mes_padrao(meses_com_dados, ano, hoje or relogio.hoje()))
        if alvo is not None:
            resultado["mes"] = f"{ano:04d}-{alvo:02d}"
        if alvo is None or alvo not in meses_com_dados:
            resultado["sem_dados"] = True
            return resultado

        do_mes = base.filter(EtlStaging.dat_referencia.between(*_faixa(ano, alvo)))
        selecionadas = do_mes.filter(predicado)
        prazo.conferir()
        qtd, soma = selecionadas.with_entities(
            func.count(), func.coalesce(func.sum(EtlStaging.val_referencia), 0)).one()
        sinal = -1 if str(item.get("ind_inversao_sinal") or "0") == "1" else 1
        resultado["quantidade"] = int(qtd)
        resultado["valor_total"] = str(_dinheiro(soma) * sinal)

        if qtd:
            prazo.conferir()
            linhas = (selecionadas.order_by(func.abs(EtlStaging.val_referencia).desc(),
                                            EtlStaging.dat_referencia,
                                            EtlStaging.seq_etl_staging)
                      .limit(TAMANHO_AMOSTRA).all())
            resultado["amostra"] = [{
                "seq_etl_staging": ln.seq_etl_staging,
                "dat_referencia": ln.dat_referencia.isoformat() if ln.dat_referencia else None,
                "val_referencia": str(_dinheiro(ln.val_referencia)),
                "atributos": ln.json_atributos or {},
            } for ln in linhas]

            outros = []
            for i, outro in enumerate(itens):
                if i == posicao or not _texto(outro.get("txt_regra")) \
                        or outro.get("ind_status", "A") != "A":
                    continue  # item inativo não concorre pela linha
                try:  # regra inválida de outro item não acusa o conferido
                    outros.append((outro, renderizar(parsear(_texto(outro["txt_regra"]),
                                                             filtros, termos=termos))))
                except RegraNegocioError:
                    continue
            verificado = _rotulo_qualificador(item.get("seq_qualificador"))
            for outro, comuns, valor in _interseccoes(selecionadas, outros, prazo):
                resultado["sobreposicoes"].append({
                    "qualificador_verificado": verificado,
                    "qualificador_existente": _rotulo_qualificador(outro.get("seq_qualificador")),
                    "linhas": comuns,
                    "valor": str(_dinheiro(valor)),
                })
        return resultado
    except DataError:
        db.session.rollback()
        resultado.update(situacao="INVALIDA", motivo=ERRO_NOS_DADOS, quantidade=None,
                         valor_total=None, amostra=[], sobreposicoes=[])
        return resultado
    except OperationalError as exc:
        db.session.rollback()
        raise ConferenciaIndisponivelError() from exc
