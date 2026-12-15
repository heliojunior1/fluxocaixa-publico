"""Fonte da projeção do DFC (spec relatorios R10/R12, design D1/D2/D4).

Resolve os números do cenário para a estratégia Projetado num contrato único:
`{(seq_qualificador | None, cod_tipo 'C'|'D', mes): Decimal}` do ano
consultado, mais a origem (`ao_vivo`, nome do cenário/versão).

Caminhos, na ordem: (1) última versão PUBLICADA do cenário em
`fluxo_projecao_valor`; (2) sem publicada, `executar_simulacao` ao vivo,
normalizada pelo MESMO `_montar_linhas_valor` que grava versões — os dois
caminhos produzem o mesmo shape por construção.

Sinal aplicado pela perna: 'C' preserva, 'D' nega. Desde a F6.2 (R6) **todo
motor devolve magnitude**, então o `abs()` de normalização aqui é redundante —
ficou como cinto de segurança para versões gravadas antes da convergência, que
podem ter valor assinado.

Cenário de periodicidade ANUAL: o total anual por qualificador é
redistribuído pelo perfil mensal do realizado do ano-base, EXCLUINDO
lançamentos de qualificador inativo (mesmo critério da árvore realizada —
correção portada da referência); sem histórico, 1/12.
"""
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import extract, func

from ...models import Movimento, ProjecaoValor, Qualificador, SimuladorCenario
from ...models.base import db
from .. import periodo_resolver
from ..dominio_lancamento import TIPO_ENTRADA, TIPO_SAIDA, resolver_tipo
from ..validacao import RegraNegocioError

_TIPO_LANCAMENTO_POR_COD = {'C': TIPO_ENTRADA, 'D': TIPO_SAIDA}


def _dec(valor) -> Decimal:
    return Decimal(str(valor if valor is not None else 0))


def resolver_projecao(cenario_id: int, ano: int) -> tuple[dict, dict]:
    """Retorna (mapa {(seq|None, tipo, mes): Decimal já com sinal}, origem)."""
    cenario = SimuladorCenario.query.get(cenario_id)
    if cenario is None or cenario.ind_status != 'A':
        raise RegraNegocioError("Cenário de previsão não encontrado ou inativo.")

    from ..projecao_versao_service import (
        aviso_ressalva,
        aviso_sem_metadados,
        ultima_publicada_interpretavel,
    )

    # previsao R37: a versão publicada é lida com o ano-base e a periodicidade
    # DO CÁLCULO dela; publicada sem metadados fica fora, com aviso
    versao, omitidas = ultima_publicada_interpretavel(cenario_id)
    avisos = [aviso_sem_metadados(v) for v in omitidas]
    if versao is not None:
        # F6.3: a projeção é gravada no período da SUA periodicidade; o DFC é
        # mensal. O mês vem do resolver (`mes_do_periodo`), não de uma coluna.
        periodicidade = periodo_resolver.normalizar(versao.cod_periodicidade)
        ano_base = versao.num_ano_base
        bruto = _mapa_da_versao(versao, ano, periodicidade)
        ressalva = aviso_ressalva(versao)  # previsao R38
        if ressalva:
            avisos.append(ressalva)
        origem = {
            "ao_vivo": False,
            "nom_cenario": cenario.nom_cenario,
            "nom_versao": versao.nom_versao,
        }
        # relatorios R27: os anos do horizonte são os que a versão gravou
        anos = sorted({a for (a,) in db.session.query(ProjecaoValor.ano).filter(
            ProjecaoValor.seq_projecao_versao == versao.seq_projecao_versao).distinct()})
    else:
        periodicidade = periodo_resolver.normalizar(
            cenario.cod_periodicidade or periodo_resolver.MENSAL)
        ano_base = cenario.ano_base
        bruto = _mapa_ao_vivo(cenario_id, ano, periodicidade)
        origem = {
            "ao_vivo": True,
            "nom_cenario": cenario.nom_cenario,
            "nom_versao": None,
        }
        # pelo ano do PERÍODO (semanal = ano ISO), como a projeção é gravada
        anos = sorted({periodo_resolver.resolver(d, periodicidade).ano
                       for d in periodo_resolver.serie_de_datas(
                           periodicidade, cenario.ano_base, cenario.num_periodos or 1)})
    origem["ano_base"] = ano_base
    origem["anos"] = anos or [ano_base]
    origem["avisos"] = avisos

    if periodicidade == periodo_resolver.ANUAL:
        # R12: o perfil vem do realizado do ano ANTERIOR ao primeiro projetado
        # previsao R39: versão publicada COM série → perfil da série gravada
        serie = None
        if versao is not None and ano_base:
            from ..serie_congelada_service import perfis_do_ano, tem_serie

            if tem_serie(versao):
                serie = perfis_do_ano(versao.seq_projecao_versao, ano_base - 1)
        bruto = _redistribuir_por_perfil(bruto, ano_base - 1 if ano_base else None, serie)
    bruto, fora_do_plano = _traduzir_para_o_plano(bruto, ano)
    if fora_do_plano:
        from ...utils.formatters import reais

        quantidade, total = fora_do_plano
        avisos.append(f"{quantidade} rubrica(s) da previsão ({reais(total)}) sem correspondente no "
                      f"plano de {ano}: fora do DFC.")

    mapa = {
        (seq, tipo, mes): (valor if tipo == 'C' else -valor).quantize(Decimal("0.01"))
        for (seq, tipo, mes), valor in bruto.items()
    }
    return mapa, origem


def projecao_por_qualificador(cenario_id: int, ano: int,
                              cod_tipo: str) -> tuple[dict, dict]:
    """PORTA ÚNICA dos relatórios por rubrica (previsao RN15): o mesmo
    `resolver_projecao` do DFC (última publicada → ao vivo com aviso),
    recortado por perna. Devolve `({(seq_qualificador, mês): Decimal em
    magnitude}, origem)` — `seq_qualificador` `None` é projeção agregada
    que não pôde ser distribuída.

    Antes, previsão de receita, controle de despesa e resumo chamavam
    `executar_simulacao` direto: ignoravam a versão publicada (o número
    mudava sem publicar) e liam a `_detalhada`, que era `None` para os
    modelos agregados — previsão ZERO na tela.
    """
    mapa, origem = resolver_projecao(cenario_id, ano)
    saida: dict = {}
    for (seq, tipo, mes), valor in mapa.items():
        if tipo != cod_tipo or mes is None:
            continue
        saida[(seq, mes)] = saida.get((seq, mes), Decimal(0)) + abs(valor)
    return saida, origem


def _traduzir_para_o_plano(bruto: dict, ano: int) -> dict:
    """Re-chaveia pelo plano do ano consultado (previsao R21, design D5).

    Versão publicada ANTES de abrir o exercício aponta para o plano antigo, e
    o relatório do ano monta a árvore do plano novo — os valores sumiam. A
    versão é registro histórico e não se reescreve: a tradução é na LEITURA,
    pela `cod_rubrica_raiz` (única entre ativos do exercício); dois `seq`
    antigos no mesmo novo somam. Sem correspondente no plano consultado, o
    valor SAI e volta contado (previsao R38): antes ficava no `seq` antigo,
    que a árvore do ano não mostra — sumia calado.

    Devolve `(mapa, None | (quantidade de rubricas, total em magnitude))`.
    """
    from ..qualificador_service import resolver_exercicio_do_plano

    seqs = {seq for (seq, _tipo, _mes) in bruto if seq is not None}
    plano = resolver_exercicio_do_plano(ano)
    if not seqs or plano is None:
        return bruto, None
    raiz_de_fora = {
        q.seq_qualificador: q.cod_rubrica_raiz
        for q in Qualificador.query.filter(
            Qualificador.seq_qualificador.in_(seqs)).all()
        if q.num_ano_exercicio != plano
    }
    if not raiz_de_fora:
        return bruto, None
    no_plano = {
        q.cod_rubrica_raiz: q.seq_qualificador
        for q in Qualificador.query.filter(
            Qualificador.num_ano_exercicio == plano,
            Qualificador.ind_status == 'A',
            Qualificador.cod_rubrica_raiz.in_(set(raiz_de_fora.values()))).all()
    }
    traduzido: dict = {}
    sem_correspondente: set = set()
    total_fora = Decimal(0)
    for (seq, tipo, mes), valor in bruto.items():
        if seq in raiz_de_fora:
            novo = no_plano.get(raiz_de_fora[seq])
            if novo is None:
                sem_correspondente.add(seq)
                total_fora += abs(valor)
                continue
            seq = novo
        chave = (seq, tipo, mes)
        traduzido[chave] = traduzido.get(chave, Decimal(0)) + valor
    return traduzido, ((len(sem_correspondente), total_fora) if sem_correspondente else None)


def _mapa_da_versao(versao, ano: int, periodicidade: str) -> dict:
    from ...models import ProjecaoValor

    linhas = ProjecaoValor.query.filter_by(
        seq_projecao_versao=versao.seq_projecao_versao, ano=ano
    ).all()
    bruto: dict = {}
    for linha in linhas:
        # ANUAL devolve mês `None` — a redistribuição por perfil logo adiante
        # é justamente quem transforma o total do ano em doze meses.
        mes = periodo_resolver.mes_do_periodo(periodicidade, linha.ano,
                                              linha.num_periodo)
        chave = (linha.seq_qualificador, linha.cod_tipo, mes)
        bruto[chave] = bruto.get(chave, Decimal(0)) + abs(_dec(linha.val_projetado))
    return bruto


def _mapa_ao_vivo(cenario_id: int, ano: int, periodicidade: str) -> dict:
    """Fallback sem versão publicada: simula agora e normaliza no mesmo shape."""
    from ..projecao_versao_service import _montar_linhas_valor
    from ..simulador_cenario_service import executar_simulacao

    try:
        resultado = executar_simulacao(cenario_id)
    except RegraNegocioError:
        raise
    except Exception as exc:  # simulador pode depender de libs de ML opcionais
        raise RegraNegocioError(
            "Não foi possível calcular a projeção ao vivo do cenário "
            f"selecionado ({type(exc).__name__}). Publique uma versão da "
            "projeção no simulador para usá-la no relatório."
        )
    if resultado is None:
        raise RegraNegocioError(
            "Não foi possível calcular a projeção do cenário selecionado."
        )
    bruto: dict = {}
    for linha in _montar_linhas_valor(0, resultado, periodicidade):
        if linha["ano"] != ano:
            continue
        mes = periodo_resolver.mes_do_periodo(periodicidade, linha["ano"],
                                              linha["num_periodo"])
        chave = (linha["seq_qualificador"], linha["cod_tipo"], mes)
        bruto[chave] = bruto.get(chave, Decimal(0)) + abs(_dec(linha["val_projetado"]))
    return bruto


# --------------------------------------------------------------------------
# Perfil mensal histórico (R12)
# --------------------------------------------------------------------------

def perfil_mensal_ativo(
    seq_qualificadores: list[int] | None,
    cod_tipo: str,
    ano_base: int | None,
) -> dict[int, Decimal]:
    """{mês: soma em módulo} do realizado do ano do perfil, só de
    qualificadores ativos (somas BRUTAS: a fração é feita no rateio, pelo
    acumulado, para os doze meses fecharem no total).

    `seq_qualificadores=None` calcula o perfil do tipo inteiro (caso da
    projeção agregada). Sem realizado ⇒ tudo zero (o rateio usa k/12).
    """
    if not ano_base:
        return {m: Decimal(0) for m in range(1, 13)}

    mes_col = extract("month", Movimento.dat_lancamento)
    query = (
        db.session.query(mes_col.label("mes"),
                         func.sum(func.abs(Movimento.valor_com_sinal)))
        .join(Qualificador,
              Qualificador.seq_qualificador == Movimento.seq_qualificador)
        .filter(
            Movimento.ind_status == 'A',
            Qualificador.ind_status == 'A',
            extract("year", Movimento.dat_lancamento) == ano_base,
        )
    )
    if seq_qualificadores is not None:
        query = query.filter(Movimento.seq_qualificador.in_(seq_qualificadores))
    else:
        tipo = resolver_tipo(_TIPO_LANCAMENTO_POR_COD[cod_tipo])
        query = query.filter(
            Movimento.cod_tipo_lancamento == tipo.cod_tipo_lancamento
        )

    valores = {int(mes): _dec(total) for mes, total in query.group_by("mes").all()}
    return {m: valores.get(m, Decimal(0)) for m in range(1, 13)}


def _perfil_da_serie(serie: dict, seq: int | None, tipo: str) -> dict[int, Decimal]:
    """Perfil pela série gravada (R39): a raiz do `seq`; sem qualificador
    (agregado ou grupo pendente), a soma das séries da perna. Raiz sem série
    → zeros (o rateio usa k/12)."""
    from ..serie_historica import raiz_de

    if seq is not None:
        return serie.get((tipo, raiz_de(seq))) or {m: Decimal(0) for m in range(1, 13)}
    soma = {m: Decimal(0) for m in range(1, 13)}
    for (perna, _raiz), perfil in serie.items():
        if perna == tipo:
            for mes, valor in perfil.items():
                soma[mes] += valor
    return soma


def _redistribuir_por_perfil(bruto: dict, ano_base: int | None, serie: dict | None = None) -> dict:
    """Total anual de cada (qualificador, tipo) rateado pelo perfil mensal:
    da série gravada na versão (R39) quando há, senão do realizado atual."""
    from ..serie_historica import seqs_da_rubrica

    totais: dict = {}
    for (seq, tipo, _mes), valor in bruto.items():
        totais[(seq, tipo)] = totais.get((seq, tipo), Decimal(0)) + valor

    redistribuido: dict = {}
    for (seq, tipo), total in totais.items():
        if serie is not None:
            perfil = _perfil_da_serie(serie, seq, tipo)
        else:
            # pela raiz: o realizado do ano anterior está no plano anterior
            perfil = perfil_mensal_ativo(seqs_da_rubrica(seq) if seq is not None else None,
                                         tipo, ano_base)
        soma = sum(perfil.values(), Decimal(0))
        acumulado, anterior = Decimal(0), Decimal("0.00")
        for mes in range(1, 13):
            # mês = arredondado do acumulado até o mês − o do anterior: os
            # doze meses fecham EXATAMENTE no total; sem histórico, k/12
            # multiplica ANTES de dividir: o empate em x,xx5 fica exato e o
            # HALF_UP vale (dividir antes trunca em 28 dígitos e perde o empate)
            acumulado += perfil[mes]
            bruto = total * acumulado / soma if soma > 0 else total * mes / Decimal(12)
            ate_aqui = bruto.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            redistribuido[(seq, tipo, mes)] = ate_aqui - anterior
            anterior = ate_aqui
    return redistribuido
