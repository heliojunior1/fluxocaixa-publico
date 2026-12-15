"""Sobreposição de regras antes de salvar o mapeamento (automacao-lancamentos R34–R37).

Porte da implementação de referência: os itens ALTERADOS (novos ou com
qualificador, regra ou inversão diferentes do gravado) são comparados com os
demais itens do mapeamento numa amostra dos três últimos meses da staging do
exercício (do mês da última data menos dois, sem recuar antes de 1º de janeiro).
Cada par aparece uma vez. Só avisa: quem confirma grava.

Desvios deliberados (design da change): compara em qualquer sinal (no público a
linha que casa com 2+ itens vira ERRO no processamento — D3 do plano); regra
inválida não é listada aqui, porque o salvar já a recusa com a mensagem própria.
"""
from datetime import date

from dateutil.relativedelta import relativedelta
from sqlalchemy import func
from sqlalchemy.exc import DataError, OperationalError

from ...utils.formatters import reais  # noqa: F401  (reexportado: avisos de regra)
from ..validacao import RegraNegocioError
from .conferencia import (
    ERRO_NOS_DADOS,
    ConferenciaIndisponivelError,
    _base,
    _interseccoes,
    _Prazo,
    _rotulo_qualificador,
    _texto,
)

MESES_AMOSTRA = 3
TETO_SEGUNDOS = 20
INDISPONIVEL = ("Não foi possível verificar a sobreposição de regras. "
                "Deseja salvar mesmo assim?")


def inicio_da_amostra(fim: date, ano: int, meses: int = MESES_AMOSTRA) -> date:
    """Dia 1 do mês de `fim` menos (meses − 1), sem recuar antes de 1/1 do ano."""
    return max(date(ano, 1, 1), fim.replace(day=1) - relativedelta(months=meses - 1))


def _chave(item: dict) -> tuple:
    # texto EXATO, como `mapeamento_service._mudou` (o que suja o item no salvar)
    regra = item.get("txt_regra")
    return (str(item.get("seq_qualificador") or ""), regra if isinstance(regra, str) else "",
            str(item.get("ind_inversao_sinal") or "0"))




def itens_alterados(itens: list[dict], gravados: list) -> list[int]:
    """Posições dos itens novos ou diferentes do gravado (casa pelo identificador
    do item; sem ele, pelo qualificador, como a referência)."""
    por_seq = {g.seq_item_mapeamento: g for g in gravados}
    por_qualificador = {g.seq_qualificador: g for g in gravados}
    alterados = []
    for n, item in enumerate(itens):
        gravado = (por_seq.get(item.get("seq_item_mapeamento"))
                   or (None if item.get("seq_item_mapeamento")
                       else por_qualificador.get(item.get("seq_qualificador"))))
        if gravado is None or _chave(item) != (
                str(gravado.seq_qualificador), gravado.txt_regra or "",
                gravado.ind_inversao_sinal or "0"):
            alterados.append(n)
    return alterados


def verificar_sobreposicao(itens: list[dict], seq_mapeamento: int | None,
                           seq_sistema_origem: int, num_ano_exercicio: int) -> dict:
    """`{verificado, sem_dados, inicio_amostra, fim_amostra, pares}`.

    `verificado=False` quando não há o que comparar (nenhum item alterado ou
    alguma regra inválida — o salvar recusa com a mensagem própria). Banco fora
    ou teto de tempo → `ConferenciaIndisponivelError`.
    """
    from ...models.base import db
    from ...models.etl_staging import EtlStaging
    from ...models.item_mapeamento import RegraClassificacao
    from .filtros import carregar_filtros
    from .parser import parsear
    from .renderer import renderizar
    from .substituicao import carregar_termos

    resultado = {"verificado": False, "sem_dados": False, "inicio_amostra": None,
                 "fim_amostra": None, "pares": []}
    try:
        ano = int(num_ano_exercicio)
    except (TypeError, ValueError):
        return resultado
    if not 1 <= ano <= 9999:  # o salvar recusa com a mensagem própria
        return resultado
    # só os ativos do pedido, como o serviço de mapeamento e a referência
    itens = [i for i in itens if i.get("ind_status", "A") == "A"]
    gravados = (RegraClassificacao.query.filter_by(seq_mapeamento=seq_mapeamento, ind_status='A').all()
                if seq_mapeamento else [])
    alterados = itens_alterados(itens, gravados)
    if not alterados:
        return resultado

    prazo = _Prazo(TETO_SEGUNDOS)
    try:
        filtros, termos = carregar_filtros(), carregar_termos()
        predicados = []
        for item in itens:
            try:
                predicados.append(renderizar(parsear(_texto(item.get("txt_regra")), filtros,
                                                     termos=termos)))
            except RegraNegocioError:
                return resultado  # o salvar recusa com a mensagem da regra
        base = _base(int(seq_sistema_origem), ano)
        prazo.conferir()
        fim = base.with_entities(func.max(EtlStaging.dat_referencia)).scalar()
        resultado["verificado"] = True
        if fim is None:
            resultado["sem_dados"] = True
            return resultado
        inicio = inicio_da_amostra(fim, ano)
        resultado["inicio_amostra"], resultado["fim_amostra"] = inicio.isoformat(), fim.isoformat()
        amostra = base.filter(EtlStaging.dat_referencia.between(inicio, fim))

        vistos = set()
        for n in alterados:
            outros = [(m, predicados[m]) for m in range(len(itens))
                      if m != n and frozenset((n, m)) not in vistos]
            selecionadas = amostra.filter(predicados[n])
            prazo.conferir()
            try:  # a regra do item alterado sozinha: erro do dado nela é recusa (D5)
                selecionadas.with_entities(func.count()).scalar()
            except DataError as exc:
                db.session.rollback()
                raise RegraNegocioError(ERRO_NOS_DADOS) from exc
            achados = _interseccoes(selecionadas, outros, prazo)
            for m, comuns, valor in achados:
                vistos.add(frozenset((n, m)))
                resultado["pares"].append({
                    "qualificador_verificado": _rotulo_qualificador(itens[n].get("seq_qualificador")),
                    "qualificador_existente": _rotulo_qualificador(itens[m].get("seq_qualificador")),
                    "linhas": comuns, "valor": reais(valor),
                })
        return resultado
    except OperationalError as exc:
        db.session.rollback()
        raise ConferenciaIndisponivelError(INDISPONIVEL) from exc
    except ConferenciaIndisponivelError as exc:
        raise ConferenciaIndisponivelError(INDISPONIVEL) from exc
