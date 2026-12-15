"""DFC (Demonstração de Fluxo de Caixa) service - Cash Flow Statement.

Estratégia Projetado (spec relatorios R9–R13, F5.2): a árvore realizada é
montada como sempre e a projeção do cenário é aplicada como PÓS-PROCESSO —
folhas recebem o projetado, pais são recompostos em pós-ordem, totais e
saldos recalculados. Mês fechado nunca é tocado (R9). Quando a estratégia é
Projetado, o relatório ganha uma coluna TOTAIS (a visão mensal de mês aberto
projeta o TOTAL do mês — dias zerados — e precisa de onde exibi-lo, como na
referência); no Realizado o layout permanece o de sempre.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import extract

from ...models import Movimento, Qualificador
from ...repositories import qualificador_repository
from ...repositories.lancamento_repository import LancamentoRepository
from ...utils.constants import DAY_ABBR_PT, MONTH_ABBR_PT, MONTH_NAME_PT
from ..validacao import RegraNegocioError
from .dfc_saldo_inicial import POSICAO_INCOMPLETA, PROJETADO_ENCADEADO, SEM_POSICAO
from ...utils import relogio

ROTULO_LINHA_SINTETICA = "Projeção do cenário (não detalhada)"


def _data(valor) -> date:
    return date.fromisoformat(str(valor)[:10]) if isinstance(valor, str) else valor


def _carregar_saldos_iniciais(vesperas: list, hoje: date, contas_do_saldo: set | None):
    return _carregar_saldos_por_data(vesperas, hoje, contas_do_saldo)


def _referencias_do_extrato(periodo: str, ano: int, datas_colunas: list, ontem: date) -> list:
    """Data do extrato de cada coluna (relatorios R25): mensal = o próprio dia;
    anual = o último dia do mês — no mês corrente, ontem (a última posição
    disponível). Mês futuro devolve o último dia, que passa do limite."""
    if periodo == "mes":
        return list(datas_colunas)
    saida = []
    for inicio in datas_colunas:
        fim = date(ano, inicio.month, calendar.monthrange(ano, inicio.month)[1])
        saida.append(ontem if inicio <= ontem < fim else fim)
    return saida


def _carregar_saldos_por_data(vesperas: list, hoje: date, contas_do_saldo: set | None):
    """Lê em lote o que o motor puro precisa (relatorios R24): contas,
    posições por (conta, dia) na faixa das vésperas + a última anterior de
    cada conta, feriados bancários e — só se alguma conta encadeia — os
    lançamentos por (conta, dia) desde a menor última posição encadeável."""
    from sqlalchemy import and_, func

    from ...models import DomicilioBancario, PosicaoFundo
    from ...models.base import db
    from ..calendario_bancario_service import feriados_bancarios
    from ..catalogo_bancos import nome_do_banco
    from .dfc_saldo_inicial import ContaDfc, calcular_saldos_por_data, inicio_dos_lancamentos

    consulta_contas = DomicilioBancario.query
    if contas_do_saldo is not None:
        consulta_contas = consulta_contas.filter(DomicilioBancario.seq_conta.in_(contas_do_saldo or [-1]))
    contas = {c.seq_conta: ContaDfc(c.seq_conta, c.cod_banco or "", nome_do_banco(c.cod_banco),
                                    c.num_agencia or "", c.num_conta or "", c.dsc_conta,
                                    c.dat_inativacao)
              for c in consulta_contas}
    primeiro, ultimo = min(vesperas), max(vesperas)
    s = PosicaoFundo
    filtro_contas = ([s.seq_conta.in_(list(contas) or [-1])] if contas_do_saldo is not None else [])
    posicoes: dict = {}
    for seq, dia, valor in (db.session.query(s.seq_conta, s.dat_saldo, func.sum(s.val_saldo))
                            .filter(s.ind_status == "A", s.dat_saldo >= primeiro,
                                    s.dat_saldo <= ultimo, *filtro_contas)
                            .group_by(s.seq_conta, s.dat_saldo)):
        posicoes.setdefault(seq, []).append((_data(dia), Decimal(str(valor))))
    ultima = (db.session.query(s.seq_conta.label("c"), func.max(s.dat_saldo).label("d"))
              .filter(s.ind_status == "A", s.dat_saldo < primeiro, *filtro_contas)
              .group_by(s.seq_conta).subquery())
    for seq, dia, valor in (db.session.query(s.seq_conta, s.dat_saldo, func.sum(s.val_saldo))
                            .join(ultima, and_(s.seq_conta == ultima.c.c, s.dat_saldo == ultima.c.d))
                            .filter(s.ind_status == "A")
                            .group_by(s.seq_conta, s.dat_saldo)):
        posicoes.setdefault(seq, []).append((_data(dia), Decimal(str(valor))))
    for lista in posicoes.values():
        lista.sort()
    menor = min([lista[0][0] for lista in posicoes.values()] + [primeiro])
    feriados = feriados_bancarios(menor, ultimo)
    inicio = inicio_dos_lancamentos(vesperas, posicoes, contas, feriados, hoje)
    lancamentos: dict = {}
    if inicio is not None:
        for seq, dia, valor in (db.session.query(
                Movimento.seq_conta, Movimento.dat_lancamento,
                func.sum(Movimento.valor_com_sinal))
                .filter(Movimento.ind_status == "A", Movimento.seq_conta.isnot(None),
                        *([Movimento.seq_conta.in_(list(contas) or [-1])]
                          if contas_do_saldo is not None else []),
                        Movimento.dat_lancamento >= inicio, Movimento.dat_lancamento <= ultimo)
                .group_by(Movimento.seq_conta, Movimento.dat_lancamento)):
            lancamentos[(seq, _data(dia))] = Decimal(str(valor))
    return calcular_saldos_por_data(vesperas, posicoes, lancamentos, contas, feriados, hoje)


def _e_projetado(estrategia: str | None) -> bool:
    return (estrategia or "").strip().lower() == "projetado"


def get_dfc_data(
    periodo: str,
    ano_selecionado: int,
    mes_selecionado: int | None,
    meses_selecionados: list[int],
    estrategia: str,
    cenario_selecionado_id: int | None,
    contas_do_saldo: set | None = None,
) -> dict:
    """Get DFC (Cash Flow Statement) data.

    Args:
        periodo: 'mes' or 'ano'
        ano_selecionado: Year to analyze
        mes_selecionado: Month if periodo='mes' (1-12)
        meses_selecionados: List of months if periodo='ano'
        estrategia: 'realizado' or 'projetado'
        cenario_selecionado_id: Scenario ID if strategy is 'projetado'

    Returns:
        Dictionary with DFC hierarchical data and totals
    """
    hoje = relogio.hoje()
    projetado = _e_projetado(estrategia)
    if projetado and not cenario_selecionado_id:
        raise RegraNegocioError(
            "Selecione um cenário de previsão para a estratégia Projetado."
        )

    if periodo == "mes":
        col_range = range(
            1, calendar.monthrange(ano_selecionado, mes_selecionado)[1] + 1
        )
        extractor = extract("day", Movimento.dat_lancamento)
    else:
        col_range = range(1, 13)
        extractor = extract("month", Movimento.dat_lancamento)

    # Initialize repositories
    lancamento_repo = LancamentoRepository()

    # relatorios R24: a data da coluna e a véspera dela (mensal: D-1; anual:
    # último dia do mês anterior). O saldo inicial de cada coluna é a posição
    # bancária REAL da véspera, por conta — não encadeia o período
    if periodo == "mes":
        datas_colunas = [date(ano_selecionado, mes_selecionado, d) for d in col_range]
    else:
        datas_colunas = [date(ano_selecionado, m, 1) for m in col_range]
    vesperas = [d - timedelta(days=1) for d in datas_colunas]

    # Get actual lancamentos using repository
    if periodo == "mes":
        resultados_reais = lancamento_repo.get_grouped_by_qualificador_and_period(
            ano=ano_selecionado,
            mes=mes_selecionado,
            groupby_column=extract("day", Movimento.dat_lancamento)
        )
    else:
        # Get results with month grouping, filtered by selected months
        resultados_reais = lancamento_repo.get_grouped_by_qualificador_and_period(
            ano=ano_selecionado,
            meses=meses_selecionados,
            groupby_column=extractor
        )

    valores_reais = {}
    for seq, col, total in resultados_reais:
        # CH-31: a árvore trafega em Decimal (float só na fronteira da tela)
        valores_reais.setdefault(seq, {})[int(col)] = Decimal(str(total or 0)).quantize(Decimal("0.01"))

    # R20: quais qualificadores têm projeção endereçada a si. Resolvido ANTES
    # da árvore porque `build_node` precisa saber se um nó-pai tem movimento
    # próprio mesmo sem lançamentos — o caso da folha que virou pai depois de a
    # versão ter sido publicada.
    seqs_com_projecao: set = set()
    if projetado and cenario_selecionado_id:
        if _meses_abertos(periodo, ano_selecionado, mes_selecionado, hoje):
            from .dfc_projecao import resolver_projecao

            mapa_previo, _origem_previa = resolver_projecao(
                cenario_selecionado_id, ano_selecionado
            )
            seqs_com_projecao = {
                seq for (seq, _t, _m), valor in mapa_previo.items()
                if seq is not None and valor
            }

    def _tem_projecao_propria(seq) -> bool:
        return seq in seqs_com_projecao

    # Build hierarchical tree from root qualificadores.
    # F10.4 (R28): a árvore é a do PLANO RESOLVIDO do ano do relatório — com
    # dois exercícios vivos, misturar planos duplicaria cada nó.
    from ..qualificador_service import resolver_exercicio_do_plano

    qualificadores_root = qualificador_repository.get_root_qualificadores(
        resolver_exercicio_do_plano(ano_selecionado))

    def build_node(q: Qualificador) -> dict:
        """Recursively build DFC node with values and children."""
        proprios = [
            valores_reais.get(q.seq_qualificador, {}).get(c, 0) for c in col_range
        ]
        proj_flags = [False] * len(proprios)

        children = [build_node(f) for f in q.filhos if f.ind_status == "A"]

        # ⚠️ R20: nó que tem FILHOS e movimento PRÓPRIO ganha uma linha filha
        # com a sua parcela, e passa a ser a soma dos filhos — em vez de somar
        # o próprio por dentro.
        #
        # Motivo: `_recompor_pais` (estratégia Projetado) SUBSTITUI o pai pela
        # soma dos filhos. Com a parcela embutida, ela sumia nos meses
        # fechados. Materializá-la como filho torna o invariante "pai é a soma
        # dos filhos" VERDADEIRO POR CONSTRUÇÃO, e `_recompor_pais` não precisa
        # de exceção alguma.
        #
        # E como a linha é FOLHA, `_projetar_folhas` a alcança e lê a projeção
        # endereçada ao próprio nó — que antes ficava no mapa sem ser lida
        # (acontece quando uma folha vira pai depois da versão publicada).
        tem_proprio = any(proprios) or _tem_projecao_propria(q.seq_qualificador)
        if children and tem_proprio:
            children.insert(0, {
                "id": q.seq_qualificador,
                # marcador que distingue a linha do nó de mesmo id — o
                # drill-down usa isto para NÃO expandir os descendentes
                "proprio": True,
                "name": f"{q.dsc_qualificador} (próprio)",
                "number": q.num_qualificador,
                "level": q.nivel + 1,
                "values": list(proprios),
                "proj": [False] * len(proprios),
                "children": [],
            })
            proprios = [0] * len(proprios)

        vals = list(proprios)
        for child in children:
            vals = [v + cv for v, cv in zip(vals, child["values"])]
            proj_flags = [p or cp for p, cp in zip(proj_flags, child["proj"])]

        return {
            "id": q.seq_qualificador,
            "name": q.dsc_qualificador,
            "number": q.num_qualificador,
            "level": q.nivel,
            "values": vals,
            "proj": proj_flags,
            "children": children,
        }

    dfc_data = [build_node(r) for r in qualificadores_root]

    # Raízes por TIPO DE FLUXO (origem única), nunca por número mágico (R22):
    # renumerar a raiz (a F6.7 permite, com cascata) fazia os totais zerarem
    # em silêncio. Sem raiz resolvível → erro explícito, nunca relatório
    # zerado com cara de válido.
    raizes_por_tipo: dict = {}
    for _q_raiz, _node_raiz in zip(qualificadores_root, dfc_data):
        raizes_por_tipo.setdefault(_q_raiz.tipo_fluxo, _node_raiz)
    if 'receita' not in raizes_por_tipo or 'despesa' not in raizes_por_tipo:
        faltantes = [t for t in ('receita', 'despesa') if t not in raizes_por_tipo]
        raise RegraNegocioError(
            "A árvore de qualificadores não tem raiz ativa de "
            + " e ".join(faltantes)
            + " — verifique a numeração das raízes (1.x receita, 2.x despesa)")

    # Build headers
    if periodo == "mes":
        headers = ["Nome"] + [
            f"{d:02d}/{DAY_ABBR_PT[date(ano_selecionado, mes_selecionado, d).weekday()]}"
            for d in col_range
        ]
    else:
        headers = ["Nome"] + [MONTH_ABBR_PT[m] for m in col_range]

    # ---------------------------------------------------------------- R9–R13
    projecao_origem = None
    meses_projetados: list[int] = []
    meses_abertos: list[int] = []
    avisos: list[str] = []
    # Coluna TOTAIS em TODA consulta (CH-34b, como a referência): fluxos
    # somados por linha; no realizado os estoques ficam em branco.
    headers.append("TOTAIS")
    for raiz in dfc_data:
        _acrescentar_totais(raiz)
    if projetado:
        meses_abertos = _meses_abertos(periodo, ano_selecionado, mes_selecionado, hoje)
        # Ícone de cabeçalho por índice de coluna: só faz sentido na visão
        # anual (coluna = mês); na mensal o sinal fica nas flags de célula.
        meses_projetados = meses_abertos if periodo == "ano" else []

        if meses_abertos:
            from .dfc_projecao import resolver_projecao

            mapa, projecao_origem = resolver_projecao(
                cenario_selecionado_id, ano_selecionado
            )
            # previsao R37: versão publicada sem metadados ficou fora (aviso)
            avisos.extend(projecao_origem.get("avisos") or [])
            if ano_selecionado not in projecao_origem["anos"]:
                # relatorios R27: fora do horizonte o cenário não projeta nada
                avisos.append(f"O cenário projeta {projecao_origem['ano_base']}; "
                              f"o DFC consultado é de {ano_selecionado}.")
            n_colunas = len(col_range) + 1
            for raiz in dfc_data:
                _projetar_folhas(raiz, mapa, periodo, meses_abertos, len(col_range))
            _inserir_linhas_sinteticas(
                raizes_por_tipo, mapa, periodo, meses_abertos, n_colunas
            )
            for raiz in dfc_data:
                _recompor_pais(raiz)

    # Calculate totals based on root nodes 1 (Receita) and 2 (Despesa)
    n_cols_total = len(col_range) + 1
    totals = [0] * n_cols_total

    receita_node = raizes_por_tipo['receita']
    despesa_node = raizes_por_tipo['despesa']

    for i in range(n_cols_total):
        # Sum values: Receita (positive) + Despesa (negative)
        totals[i] = receita_node["values"][i] + despesa_node["values"][i]

    meses_nomes = MONTH_NAME_PT

    # Calculate accumulated bank balances for each column
    saldos_banco_anterior = []  # Saldo at start of each day/month
    saldos_banco_final = []      # Saldo at end of each day/month
    resultado_dia = []           # Net result (receitas - despesas)

    tipos, referencias, sem_posicao = [], [], []
    colunas = _carregar_saldos_iniciais(vesperas, hoje, contas_do_saldo)

    def _futura(i: int) -> bool:
        if periodo == "mes":
            return datas_colunas[i] > hoje
        return (ano_selecionado, datas_colunas[i].month) > (hoje.year, hoje.month)

    # relatorios R27: só há encadeamento quando a projeção é aplicada
    encadeia = bool(projetado and meses_abertos)
    ancora = None
    for i, total_col in enumerate(totals[: len(col_range)]):
        coluna = colunas[i]
        valor = coluna.valor
        tipo, referencia, lista = coluna.tipo, coluna.referencia, coluna.contas_sem_posicao
        if encadeia and _futura(i):
            if i == 0:
                valor, tipo, referencia, aviso, ancora = _ancora_da_primeira_coluna(
                    periodo, ano_selecionado, datas_colunas[0], hoje, contas_do_saldo)
                avisos.append(aviso)
            else:
                # a coluna futura parte do saldo final calculado da anterior;
                # anterior sem saldo ("—") encadeia a partir de zero
                anterior = saldos_banco_final[i - 1]
                valor = anterior if anterior is not None else Decimal("0.00")
                tipo, referencia = PROJETADO_ENCADEADO, None
            lista = []
        saldos_banco_anterior.append(valor)
        resultado_dia.append(total_col)
        # saldo final calculado = inicial + saldo do dia, sem encadear (R24)
        saldos_banco_final.append(valor + total_col if valor is not None else None)
        tipos.append(tipo)
        referencias.append(referencia.isoformat() if referencia else None)
        sem_posicao.append([{**item, "data_ultima_posicao": item["data_ultima_posicao"].isoformat()}
                            for item in lista])
    # Coluna TOTAIS (sempre, CH-34b): do saldo inicial da primeira coluna ao
    # final do período; sem coluna projetada (realizado ou período fechado) o
    # saldo, que é estoque, fica em branco
    inicial = saldos_banco_anterior[0] if encadeia else None
    saldos_banco_anterior.append(inicial)
    resultado_dia.append(totals[-1])
    if not encadeia:
        saldos_banco_final.append(None)
    elif periodo == "ano":
        # anual: o fim do exercício é o saldo final calculado de dezembro
        saldos_banco_final.append(saldos_banco_final[len(col_range) - 1])
    else:
        # mensal: do saldo inicial do dia 1 + o previsto do mês
        saldos_banco_final.append(inicial + totals[-1] if inicial is not None else None)
    tipos.append(None)
    referencias.append(None)
    sem_posicao.append([])

    extrato = _saldo_final_bancario(periodo, ano_selecionado, datas_colunas, hoje, contas_do_saldo)
    projecao_liquidez = None
    if periodo == "ano" and encadeia:
        # relatorios R28: bloco de liquidez do anual projetado
        projecao_liquidez, avisos_liquidez = _liquidez_do_ano(
            ano_selecionado, hoje, meses_abertos, saldos_banco_anterior, saldos_banco_final,
            tipos, vesperas, extrato, ancora)
        avisos += [a for a in avisos_liquidez if a not in avisos]

    return {
        "headers": headers,
        "dre_data": dfc_data,
        "totals": totals,
        "meses_projetados": meses_projetados,
        "meses_nomes": meses_nomes,
        "saldos_banco_anterior": saldos_banco_anterior,
        "saldos_banco_final": saldos_banco_final,
        "resultado_dia": resultado_dia,
        "saldo_inicial_tipos": tipos,
        "saldo_inicial_referencias": referencias,
        "saldo_inicial_contas_sem_posicao": sem_posicao,
        "saldo_inicial_vesperas": [v.isoformat() for v in vesperas] + [None],
        **extrato,
        "projecao_origem": projecao_origem,
        "avisos": avisos,
        "tem_coluna_projetada": encadeia,
        "projecao_liquidez": projecao_liquidez,
    }


def _liquidez_do_ano(ano, hoje, meses_abertos, iniciais, finais, tipos, vesperas, extrato, ancora):
    """Monta o bloco de liquidez (relatorios R28) a partir do saldo já
    encadeado: base, posição real e colchão vigente; o cálculo é do montador
    PURO `dfc_liquidez`."""
    from ..colchao_liquidez_service import colchao_liquidez_vigente
    from .dfc_liquidez import BASE_CORRENTE, Base, base_ancora, base_zero, montar_liquidez

    ontem = hoje - timedelta(days=1)
    if ancora is not None:
        # ano futuro: a base é a posição de ONTEM (âncora da primeira coluna)
        tem_posicao = ancora.tipo != SEM_POSICAO and ancora.valor is not None
        base = Base(base_ancora(ontem) if tem_posicao else base_zero(ontem),
                    incompleta_em=ontem if ancora.tipo == POSICAO_INCOMPLETA else None)
        posicao_valor, posicao_tipo = ancora.valor, ancora.tipo
    else:
        # ano corrente: a base é o saldo inicial do mês corrente (fim do mês anterior)
        corrente = hoje.month - 1
        vespera = vesperas[corrente]
        incompleta = vespera if tipos[corrente] == POSICAO_INCOMPLETA else None
        if iniciais[corrente] is None:
            base = Base(base_zero(vespera), incompleta_em=incompleta, sem_posicao=True)
        else:
            base = Base(BASE_CORRENTE, incompleta_em=incompleta)
        if hoje.day == 1:
            posicao_valor, posicao_tipo = iniciais[corrente], tipos[corrente]
        else:
            posicao_valor = extrato["saldo_final_bancario"][corrente]
            posicao_tipo = extrato["saldo_final_bancario_tipos"][corrente]
    colchao = colchao_liquidez_vigente(hoje)
    return montar_liquidez(
        ano=ano, finais=finais[:12], colunas_projetadas=[m - 1 for m in meses_abertos], base=base,
        posicao_real_valor=posicao_valor, posicao_real_data=ontem, posicao_real_tipo=posicao_tipo,
        colchao=colchao.val_parametro if colchao else None,
        colchao_data=colchao.dat_referencia if colchao else None)


def _ancora_da_primeira_coluna(periodo, ano, primeira, hoje, contas_do_saldo):
    """Primeira coluna já futura (relatorios R27): parte da posição bancária
    de ONTEM, pela mesma regra por conta; sem posição, parte de zero. Devolve
    `(valor, tipo, referência, aviso, SaldoColuna da âncora)` — o tipo REAL da
    âncora (ex.: posição incompleta) alimenta o bloco de liquidez (R28)."""
    ontem = hoje - timedelta(days=1)
    rotulo = f"de {MONTH_ABBR_PT[1]}/{ano}" if periodo == "ano" else f"do dia {primeira:%d/%m/%Y}"
    ancora = _carregar_saldos_por_data([ontem], ontem, contas_do_saldo)[0]
    if ancora.tipo != SEM_POSICAO and ancora.valor is not None:
        return (ancora.valor, PROJETADO_ENCADEADO, ontem,
                f"Saldo inicial {rotulo} usa a posição bancária de {ontem:%d/%m/%Y}: "
                "não há posição real para o início do período consultado.", ancora)
    return (Decimal("0.00"), SEM_POSICAO, None,
            f"Saldo inicial {rotulo} parte de zero: nenhuma conta do filtro de saldo "
            f"tem posição bancária até {ontem:%d/%m/%Y}.", ancora)


def _saldo_final_bancario(periodo, ano, datas_colunas, hoje, contas_do_saldo) -> dict:
    """Linha "Saldo final bancário (extrato)" (relatorios R25): o saldo do
    extrato na data de referência de cada coluna, com a MESMA regra por conta
    do saldo inicial e limite ONTEM (a posição de um dia só chega no
    seguinte). A projeção não a altera; a coluna TOTAIS fica em branco."""
    ontem = hoje - timedelta(days=1)
    referencias = _referencias_do_extrato(periodo, ano, datas_colunas, ontem)
    colunas = _carregar_saldos_por_data(referencias, ontem, contas_do_saldo)
    valores = [c.valor for c in colunas]
    tipos = [c.tipo for c in colunas]
    datas = [None if c.tipo == SEM_POSICAO else r.isoformat() for c, r in zip(colunas, referencias)]
    listas = [[{**x, "data_ultima_posicao": x["data_ultima_posicao"].isoformat()}
               for x in c.contas_sem_posicao] for c in colunas]
    # coluna TOTAIS (sempre, CH-34b): estoque não se soma
    valores.append(None)
    tipos.append(None)
    datas.append(None)
    listas.append([])
    return {"saldo_final_bancario": valores, "saldo_final_bancario_tipos": tipos,
            "saldo_final_bancario_datas": datas, "saldo_final_bancario_contas_sem_posicao": listas}


# --------------------------------------------------------------------------
# Aplicação da projeção (R11/R13) — pós-processo sobre a árvore realizada
# --------------------------------------------------------------------------

def _meses_abertos(periodo: str, ano: int, mes: int | None, hoje: date) -> list[int]:
    """Meses correntes/futuros do recorte consultado (fechado = realizado)."""
    if periodo == "mes":
        aberto = (ano, mes) >= (hoje.year, hoje.month)
        return [mes] if aberto else []
    if ano < hoje.year:
        return []
    if ano > hoje.year:
        return list(range(1, 13))
    return list(range(hoje.month, 13))


def _acrescentar_totais(node: dict) -> None:
    for filho in node["children"]:
        _acrescentar_totais(filho)
    node["values"] = list(node["values"]) + [sum(node["values"])]
    node["proj"] = list(node["proj"]) + [False]


def _total_projetado(mapa: dict, seq, mes: int) -> Decimal:
    return sum(
        (valor for (s, _tipo, m), valor in mapa.items() if s == seq and m == mes),
        Decimal("0.00"),
    )


def _projetar_folhas(node: dict, mapa: dict, periodo: str,
                     meses_abertos: list[int], n_cols: int) -> None:
    """Fixa o projetado nas folhas; pais são recompostos depois (pós-ordem)."""
    if node["children"]:
        for filho in node["children"]:
            _projetar_folhas(filho, mapa, periodo, meses_abertos, n_cols)
        return

    if periodo == "mes":
        # Previsão pura do mês aberto: dias zerados, TOTAIS = projetado
        mes = meses_abertos[0]
        node["values"] = [0] * n_cols + [_total_projetado(mapa, node["id"], mes)]
        node["proj"] = [True] * (n_cols + 1)
    else:
        for mes in meses_abertos:
            node["values"][mes - 1] = _total_projetado(mapa, node["id"], mes)
            node["proj"][mes - 1] = True
        node["values"][-1] = sum(node["values"][:-1])


def _inserir_linhas_sinteticas(raizes_por_tipo: dict, mapa: dict, periodo: str,
                               meses_abertos: list[int], n_colunas: int) -> None:
    """Projeção agregada (sem qualificador) vira linha sob a raiz do tipo (R13).

    A raiz vem RESOLVIDA por tipo_fluxo (R22) — mesma resolução dos totais."""
    for cod_tipo, tipo_fluxo in (('C', 'receita'), ('D', 'despesa')):
        valores_mes = {
            m: sum(
                (v for (s, t, mm), v in mapa.items()
                 if s is None and t == cod_tipo and mm == m),
                Decimal("0.00"),
            )
            for m in meses_abertos
        }
        if not any(valores_mes.values()):
            continue
        raiz = raizes_por_tipo.get(tipo_fluxo)
        if raiz is None:
            continue

        vals = [0] * (n_colunas - 1)
        flags = [False] * (n_colunas - 1)
        if periodo == "mes":
            flags = [True] * (n_colunas - 1)
            total = valores_mes[meses_abertos[0]]
        else:
            for mes in meses_abertos:
                vals[mes - 1] = valores_mes[mes]
                flags[mes - 1] = True
            total = sum(vals)
        raiz["children"].append({
            # id 0 = nó sintético (não é um qualificador; drill-down trata)
            "id": 0,
            "name": ROTULO_LINHA_SINTETICA,
            "number": "—",
            "level": raiz["level"] + 1,
            "values": vals + [total],
            "proj": flags + [periodo == "mes"],
            "children": [],
        })


def _recompor_pais(node: dict) -> None:
    """Pós-ordem: cada pai passa a ser a soma dos filhos em todas as colunas."""
    if not node["children"]:
        return
    for filho in node["children"]:
        _recompor_pais(filho)
    n = len(node["values"])
    node["values"] = [
        sum(filho["values"][i] for filho in node["children"]) for i in range(n)
    ]
    node["proj"] = [
        any(filho["proj"][i] for filho in node["children"]) for i in range(n)
    ]


TAMANHO_PADRAO_CELULA = 50
TAMANHO_MAXIMO_CELULA = 100
MAX_COLUNAS_EXTRAS = 5
MSG_DIA_XOR_MES = "Informe o dia ou o mês da célula, e só um dos dois."
MSG_PAGINA = "A página deve ser zero ou maior."
MSG_TAMANHO = "O tamanho da página deve ser de 1 a 100."
MSG_ALEM_DO_FIM = "A página informada está além do fim da lista."
MSG_FORA_DO_PLANO = "O qualificador informado não pertence ao plano do exercício consultado."


def _referencia_da_celula(dia: str | None, mes: str | None) -> tuple[date, date]:
    """`dia` (AAAA-MM-DD) XOR `mes` (AAAA-MM) → (início, fim) da célula."""
    if (dia is None) == (mes is None):
        raise RegraNegocioError(MSG_DIA_XOR_MES)
    if dia is not None:
        try:
            d = date.fromisoformat(dia)
        except ValueError:
            raise RegraNegocioError("Valor inválido para 'dia'.")
        return d, d
    import re

    if not re.fullmatch(r"\d{4}-\d{2}", mes or ""):
        raise RegraNegocioError("Valor inválido para 'mes'.")
    try:
        ano, m = (int(x) for x in mes.split("-"))
        inicio = date(ano, m, 1)
    except ValueError:
        raise RegraNegocioError("Valor inválido para 'mes'.")
    return inicio, date(ano, m, calendar.monthrange(ano, m)[1])


def get_dfc_eventos(seq: int, dia: str | None = None, mes: str | None = None,
                    estrategia: str = "realizado", cenario_id: int | None = None,
                    proprio: bool = False, pagina: int = 0,
                    tamanho: int = TAMANHO_PADRAO_CELULA) -> dict:
    """Lançamentos que formam o valor de uma célula do DFC (relatorios R30).

    Página (0-based) ordenada por data e sequência; `total` e `total_linhas`
    são da CÉLULA INTEIRA (SUM/COUNT no banco, com o sinal do fluxo), não da
    página. Célula projetada não lista lançamentos: devolve um item com a
    origem da projeção (R11).
    """
    inicio, fim = _referencia_da_celula(dia, mes)
    if pagina < 0:
        raise RegraNegocioError(MSG_PAGINA)
    if not 1 <= tamanho <= TAMANHO_MAXIMO_CELULA:
        raise RegraNegocioError(MSG_TAMANHO)
    if pagina * tamanho > 2_147_483_647:
        raise RegraNegocioError(MSG_ALEM_DO_FIM)

    hoje = relogio.hoje()
    celula_aberta = (inicio.year, inicio.month) >= (hoje.year, hoje.month)
    if _e_projetado(estrategia) and cenario_id and celula_aberta:
        resultado = _eventos_projetados(seq, inicio.year, inicio.month, cenario_id, proprio)
        return {**resultado, "total_linhas": len(resultado["eventos"]), "pagina": 0,
                "tamanho": tamanho, "colunas_extras": []}

    from ..qualificador_service import resolver_exercicio_do_plano

    qual = qualificador_repository.get_qualificador_by_id(seq)
    if qual is None or qual.num_ano_exercicio != resolver_exercicio_do_plano(inicio.year):
        raise RegraNegocioError(MSG_FORA_DO_PLANO)
    # ⚠️ `proprio=True` = a linha de movimento próprio do nó (R20): leva o seq
    # REAL do qualificador; sem este desvio o recorte devolveria a subárvore.
    ids = [seq] if proprio else [seq] + [f.seq_qualificador for f in qual.get_todos_filhos()]

    repo = LancamentoRepository()
    total_linhas, total = repo.totais_da_celula(ids, inicio, fim)
    registros = repo.pagina_da_celula(ids, inicio, fim, pagina * tamanho, tamanho)
    termos = _termos_exibiveis()[:MAX_COLUNAS_EXTRAS]
    stagings = _stagings_de(registros)
    return {
        "eventos": [_evento(r, stagings.get(r.seq_etl_staging), termos) for r in registros],
        "total": total,
        "total_linhas": total_linhas,
        "pagina": pagina,
        "tamanho": tamanho,
        "colunas_extras": [{"chave": f"t{t.seq_termo_regra}", "rotulo": t.nom_termo} for t in termos],
    }


def _termos_exibiveis():
    from ..termo_regra_service import termos_exibiveis

    return termos_exibiveis()


def _stagings_de(registros) -> dict:
    from ...models.etl_staging import EtlStaging

    seqs = {r.seq_etl_staging for r in registros if r.seq_etl_staging}
    if not seqs:
        return {}
    return {s.seq_etl_staging: s for s in EtlStaging.query.filter(EtlStaging.seq_etl_staging.in_(seqs))}


def _valor_do_termo(staging, termo):
    """Valor do atributo exibível na linha de staging, limpo de controle.
    ⚠️ Pode ser dado pessoal: nunca vai para log nem para mensagem de erro."""
    from ...utils.texto import limpar_controle

    if staging is None:
        return None
    if termo.cod_origem_campo == "COLUNA":
        bruto = getattr(staging, termo.nom_campo, None)
    else:
        atributos = staging.json_atributos if isinstance(staging.json_atributos, dict) else {}
        bruto = atributos.get(termo.nom_campo)
    if isinstance(bruto, date):
        bruto = bruto.strftime("%d/%m/%Y")
    return limpar_controle(bruto)


def _evento(r, staging, termos) -> dict:
    from ...utils.texto import limpar_controle

    conta, fonte = r.conta, r.fonte_recurso
    return {
        "seq_lancamento": r.seq_lancamento,
        "data": r.dat_lancamento.strftime("%d/%m/%Y"),
        "qualificador": f"{r.qualificador.num_qualificador} - {r.qualificador.dsc_qualificador}",
        "documento": limpar_controle(staging.cod_documento) if staging is not None else None,
        "conta": f"{conta.cod_banco}/{conta.num_agencia}/{conta.num_conta}" if conta else None,
        "fonte": f"{fonte.codigo_completo} - {fonte.dsc_fonte_recurso}" if fonte else None,
        "valor": r.valor_com_sinal,
        "origem": r.origem.dsc_origem_lancamento,
        "tem_detalhe": r.seq_etl_staging is not None,
        "extras": {f"t{t.seq_termo_regra}": _valor_do_termo(staging, t) for t in termos},
    }


MSG_SEM_DOCUMENTO = "Este lançamento não tem documento de origem."
MSG_LANCAMENTO_SUMIU = "Lançamento não encontrado. A carga pode ter sido refeita: atualize o relatório."
MSG_DETALHE_INDISPONIVEL = "O detalhe deste documento não está mais disponível."
MSG_NENHUM_EXIBIVEL = ("Nenhum atributo do documento está marcado como exibível no dicionário "
                       "de termos.")


class DetalheIndisponivel(RegraNegocioError):
    """404 do detalhe do documento: a mensagem é texto de usuário (constante)."""


def get_detalhe_lancamento(seq_lancamento: int) -> dict:
    """Atributos exibíveis da linha de staging do lançamento (R30)."""
    from ...models import Movimento
    from ...models.etl_staging import EtlStaging
    from ...utils.texto import limpar_controle

    lancamento = Movimento.query.get(seq_lancamento)
    if lancamento is None or lancamento.ind_status != 'A':  # a lista só mostra ativos
        raise DetalheIndisponivel(MSG_LANCAMENTO_SUMIU)
    if lancamento.seq_etl_staging is None:
        raise DetalheIndisponivel(MSG_SEM_DOCUMENTO)
    staging = EtlStaging.query.get(lancamento.seq_etl_staging)
    if staging is None:  # a carga substitui lançamento e linha juntos; defensivo
        raise DetalheIndisponivel(MSG_DETALHE_INDISPONIVEL)
    termos = _termos_exibiveis()
    return {
        "documento": limpar_controle(staging.cod_documento),
        "atributos": [{"rotulo": t.nom_termo, "valor": _valor_do_termo(staging, t)} for t in termos],
        "mensagem": None if termos else MSG_NENHUM_EXIBIVEL,
    }


def _eventos_projetados(seq: int, ano: int, mes: int, cenario_id: int,
                        proprio: bool = False) -> dict:
    """Item informativo com a origem da projeção no lugar dos lançamentos."""
    from .dfc_projecao import resolver_projecao

    mapa, origem = resolver_projecao(cenario_id, ano)

    if seq == 0:  # linha sintética (projeção agregada)
        chaves = {None}
    elif proprio:  # linha de movimento próprio (R20): só o nó, sem descendentes
        chaves = {seq}
    else:
        qual = qualificador_repository.get_qualificador_by_id(seq)
        chaves = {seq} | (
            {f.seq_qualificador for f in qual.get_todos_filhos()} if qual else set()
        )
    total = float(sum(
        (v for (s, _t, m), v in mapa.items() if s in chaves and m == mes),
        Decimal("0.00"),
    ))

    if origem["ao_vivo"]:
        descricao = (
            f"Projeção do cenário \"{origem['nom_cenario']}\" — cálculo ao vivo"
        )
        origem_rotulo = "Cálculo ao vivo"
    else:
        descricao = (
            f"Projeção do cenário \"{origem['nom_cenario']}\" — "
            f"versão publicada \"{origem['nom_versao']}\""
        )
        origem_rotulo = "Versão publicada"

    evento = {
        "data": "—",
        "descricao": descricao,
        "valor": total,
        "tipo": "Projetado",
        "origem": origem_rotulo,
    }
    return {"eventos": [evento], "total": total}
