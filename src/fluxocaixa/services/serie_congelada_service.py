"""Série de entrada congelada na versão da previsão (previsao R39).

A versão guarda a série histórica que alimentou o cálculo: por perna, raiz,
ano e mês, na janela de janeiro de `ano_base − 4` a dezembro de
`ano_base − 1` (o ano-base do público é o primeiro ano projetado). O conteúdo
é a série regular do motor (`obter_dados_historicos_agregados`): cobre o
PERÍODO CARREGADO da perna (previsao R40 — do primeiro lançamento da perna ao
último mês encerrado), zero nos meses sem movimento da rubrica. Mês com
linha = carregado (zero incluso); sem linha = ausência. Valor em magnitude; `ind_estimado='S'` = rateio do De/Para.

Leitor: o perfil mensal do cenário ANUAL de versão publicada COM série vem da
série gravada do ano anterior ao ano-base; sem série (versão anterior à
gravação) ou ao vivo, do realizado atual.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

JANELA_ANOS = 4


def janela(ano_base: int) -> tuple[date, date]:
    return date(ano_base - JANELA_ANOS, 1, 1), date(ano_base - 1, 12, 31)


def montar_serie(simulador, versao_de_para: int | None) -> tuple[list[dict], dict | None]:
    """Linhas (sem `seq_projecao_versao`) e o marcador `json_resumo['serie']`.

    Folhas ativas das duas pernas do plano do exercício do cenário (no
    setorial, só o recorte). Folha com desdobramento pendente ou série toda
    zero não grava. Sem simulador ou ano-base, nada (stubs de teste).
    """
    ano_base = getattr(simulador, 'ano_base', None)
    if simulador is None or getattr(simulador, 'seq_simulador_cenario', None) is None or not ano_base:
        return [], None

    from .metodo_qualificador_service import exercicio_do_cenario, folhas_da_perna
    from .modelos_economicos_service import obter_dados_historicos_agregados
    from .serie_historica import raiz_de, versao_fixada

    inicio, fim = janela(ano_base)
    exercicio = exercicio_do_cenario(simulador)
    setor = getattr(simulador, 'seq_setor_previsao', None)
    memo: dict = {}
    if setor is not None:
        from .setor_previsao_service import no_no_recorte

    linhas: list[dict] = []
    with versao_fixada(versao_de_para):
        for perna in ('C', 'D'):
            vistas: set[int] = set()
            for folha in folhas_da_perna(perna, exercicio):
                if setor is not None and not no_no_recorte(folha, setor, memo):
                    continue
                raiz = raiz_de(folha.seq_qualificador)
                if raiz in vistas:
                    continue
                vistas.add(raiz)
                serie = obter_dados_historicos_agregados([folha.seq_qualificador], inicio, fim)
                if serie.attrs.get('pendencias') or not len(serie):
                    continue
                valores = [Decimal(str(abs(float(v)))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                           for v in serie['valor']]
                if not any(valores):
                    continue
                estimados = set(serie.attrs.get('meses_estimados') or [])
                for data, valor in zip(serie['data'], valores):
                    linhas.append({
                        'cod_tipo': perna, 'cod_rubrica_raiz': raiz,
                        'seq_qualificador': folha.seq_qualificador,
                        'ano': int(data.year), 'mes': int(data.month), 'val_serie': valor,
                        'ind_estimado': 'S' if f"{data.year}-{data.month:02d}" in estimados else 'N',
                    })
    marcador = {
        'pontos': len(linhas),
        'ano_inicial': inicio.year,
        'ano_final': fim.year,
        'corte': max((f"{l['ano']}-{l['mes']:02d}" for l in linhas), default=None),
    }
    return linhas, marcador


def gravar_serie(seq_projecao_versao: int, linhas: list[dict]) -> None:
    from ..models import ProjecaoSerie
    from ..models.base import db

    # sobra órfã de id reaproveitado (SQLite sem FK ativa) não pode colidir
    ProjecaoSerie.query.filter_by(seq_projecao_versao=seq_projecao_versao).delete(
        synchronize_session=False)
    if not linhas:
        return

    db.session.bulk_insert_mappings(
        ProjecaoSerie, [{**linha, 'seq_projecao_versao': seq_projecao_versao} for linha in linhas])


def tem_serie(versao) -> bool:
    """A versão foi salva com a gravação da série (chave no resumo)."""
    import json

    try:
        resumo = json.loads(versao.json_resumo or '{}')
    except (TypeError, ValueError):
        return False
    return isinstance(resumo, dict) and isinstance(resumo.get('serie'), dict)


def perfis_do_ano(seq_projecao_versao: int, ano: int) -> dict[tuple[str, int], dict[int, Decimal]]:
    """{(perna, raiz): {mês: valor}} da série gravada no ano pedido."""
    from ..models import ProjecaoSerie

    perfis: dict = {}
    for linha in ProjecaoSerie.query.filter_by(seq_projecao_versao=seq_projecao_versao, ano=ano):
        perfil = perfis.setdefault((linha.cod_tipo, linha.cod_rubrica_raiz), {m: Decimal(0) for m in range(1, 13)})
        perfil[linha.mes] += Decimal(linha.val_serie)
    return perfis


def opcoes_da_serie(seq_projecao_versao: int) -> list[dict]:
    """Rubricas com série gravada (uma por perna e raiz), pelo número da
    folha do cálculo — a lista da tela, sem carregar os pontos."""
    from ..models import ProjecaoSerie, Qualificador
    from ..models.base import db

    linhas = (db.session.query(ProjecaoSerie.cod_tipo, ProjecaoSerie.cod_rubrica_raiz,
                               ProjecaoSerie.seq_qualificador, Qualificador.num_qualificador,
                               Qualificador.dsc_qualificador)
              .outerjoin(Qualificador, Qualificador.seq_qualificador == ProjecaoSerie.seq_qualificador)
              .filter(ProjecaoSerie.seq_projecao_versao == seq_projecao_versao)
              .distinct().all())
    opcoes = {}
    for tipo, raiz, _seq, num, dsc in linhas:
        chave = f"{tipo}-{raiz}"
        rotulo = f"{num} - {dsc}" if num else f"Rubrica {raiz}"
        opcoes.setdefault(chave, {'chave': chave, 'tipo': tipo, 'raiz': raiz, 'rotulo': rotulo,
                                  'ordem': (tipo, [int(p) if p.isdigit() else p for p in (num or '').split('.')],
                                            raiz)})
    return sorted(opcoes.values(), key=lambda o: o['ordem'])


def serie_da_rubrica(seq_projecao_versao: int, opcao: dict) -> dict:
    """Pontos da rubrica escolhida: {(ano, mês): (valor, estimado)} e os anos."""
    from ..models import ProjecaoSerie

    pontos = {
        (linha.ano, linha.mes): (Decimal(linha.val_serie), linha.ind_estimado == 'S')
        for linha in ProjecaoSerie.query.filter_by(
            seq_projecao_versao=seq_projecao_versao, cod_tipo=opcao['tipo'], cod_rubrica_raiz=opcao['raiz'])
    }
    return {**opcao, 'pontos': pontos, 'anos': sorted({a for a, _m in pontos})}
