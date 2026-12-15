"""Base × projetado na tela do cenário (previsao R49, CH-40a).

Compara, por rubrica e período, o projetado com a BASE DO CENÁRIO
(`formula_engine.base_mensal`, porte da referência) e classifica pelo
efeito no caixa: receita acima da base é favorável; despesa acima, não.
Porte da tendência e da série base × projetado da referência, com a magnitude do público (o sinal é da perna).

Só consulta: não grava nem treina modelo (R14).
"""
import json
from collections import Counter
from datetime import date

from . import periodo_resolver

FAVORAVEL = 'FAVORAVEL'
DESFAVORAVEL = 'DESFAVORAVEL'
IGUAL = 'IGUAL'

MESES_CURTOS = ('Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez')
TITULO = "Base × Projetado de {perna} por período"
LEGENDA = ('Soma das rubricas da perna que têm base, em valores absolutos. "Base" é a base do '
           'cenário (média dos anos ou valor fixo), e não necessariamente o realizado do ano '
           'anterior.')
NOME_PERNA = {'C': 'Receita', 'D': 'Despesa'}
LEGENDA_VERSAO = (' Na versão publicada, a base é a da configuração ATUAL do cenário, não '
                  'necessariamente a do cálculo publicado.')


def tendencia(perna: str, projetado: float, base: float | None) -> str | None:
    """Efeito no caixa do projetado frente à base (ao centavo). Sem base, None."""
    if base is None:
        return None
    diferenca = round(projetado - base, 2)
    if diferenca == 0:
        return IGUAL
    acima = diferenca > 0
    return FAVORAVEL if acima == (perna == 'C') else DESFAVORAVEL


def base_mensal_da_folha(simulador, seq_qualificador: int, perna: str) -> dict[int, float] | None:
    """{mês: base} da folha pela base do cenário; None quando não há base
    (sem anos, sem realizado na janela). VALOR_FIXO é ANUAL no público:
    vai rateado por 12 (D1)."""
    from .formula_engine import SemBaseError, base_mensal
    from .validacao import RegraNegocioError

    metodo = simulador.cod_metodo_base or 'MEDIA_SIMPLES'
    try:
        config = json.loads(simulador.json_config_base or '{}') or {}
    except (TypeError, ValueError):
        config = {}
    if metodo == 'VALOR_FIXO':
        valor = abs(float(config.get('valor', 0) or 0))
        return {mes: valor / 12 for mes in range(1, 13)}
    try:
        return base_mensal([seq_qualificador], metodo, config, perna) or None
    except (SemBaseError, RegraNegocioError):
        return None


def rotulo(periodicidade: str, data: date, com_ano: bool = False) -> str:
    """Rótulo do período montado no servidor (o `new Date` do cliente troca
    o mês em fuso negativo). `com_ano` quando o horizonte cruza o ano
    (S1/2233), para não repetir rótulos."""
    if periodicidade == periodo_resolver.MENSAL:
        return f"{MESES_CURTOS[data.month - 1]}/{data.year}"
    periodo = periodo_resolver.resolver(data, periodicidade)
    texto = periodo_resolver.rotulo_periodo(periodicidade, periodo.ano, periodo.periodo) or str(data)
    if com_ano and periodicidade != periodo_resolver.ANUAL:
        texto = f"{texto}/{periodo.ano}"
    return texto


def _ordem_numerica(codigo: str) -> tuple:
    """"1.960.2" antes de "1.960.10"."""
    return tuple(int(p) if p.isdigit() else 0 for p in str(codigo).split('.'))


def _base_por_data(base_mes: dict[int, float], datas: list, periodicidade: str) -> dict:
    """Base mensal → períodos, pela regra do projetado (`_converter_para_periodicidade`):
    ANUAL soma os meses; quinzenal/semanal rateiam o mês pela quota de
    períodos que ele tem na série. Mês sem base → período sem base."""
    if periodicidade == periodo_resolver.ANUAL:
        total = sum(base_mes.values()) if base_mes else None
        return {d: total for d in datas}
    quota = Counter((d.year, d.month) for d in datas)
    saida = {}
    for d in datas:
        valor = base_mes.get(d.month)
        saida[d] = None if valor is None else valor / (quota[(d.year, d.month)] or 1)
    return saida


def _como_data(valor) -> date:
    return valor.date() if hasattr(valor, 'date') and callable(valor.date) else valor


def comparar(simulador, resultado: dict) -> dict:
    """Grade e gráfico por perna: `{'C': {...} | None, 'D': {...} | None}`.

    Na versão publicada, o detalhe vem de `detalhe_por_rubrica` (baldes por
    ano no ANUAL e por mês nas demais, `periodicidade_detalhe`); ao vivo, das
    projeções detalhadas. As bases correm dentro do contexto de memória da
    execução (`versao_fixada`): limites da perna e correspondências uma vez."""
    from .serie_historica import versao_fixada

    with versao_fixada():
        return _comparar(simulador, resultado)


def _comparar(simulador, resultado: dict) -> dict:
    from ..models import Qualificador
    from ..models.base import db

    publicada = resultado.get('detalhe_por_rubrica') is not None
    periodicidade = (resultado.get('periodicidade_detalhe') or periodo_resolver.MENSAL if publicada else
                     periodo_resolver.normalizar(simulador.cod_periodicidade or periodo_resolver.MENSAL))
    saida = {}
    for chave, perna in (('receita', 'C'), ('despesa', 'D')):
        detalhe = ((resultado.get('detalhe_por_rubrica') or {}).get(perna) if publicada
                   else resultado.get(f'projecao_{chave}_detalhada'))
        if detalhe is None or not len(detalhe) or 'seq_qualificador' not in detalhe.columns:
            saida[perna] = None
            continue
        detalhe = detalhe[detalhe['seq_qualificador'].notna()]
        if not len(detalhe):
            saida[perna] = None
            continue
        datas = sorted({_como_data(d) for d in detalhe['data']})
        com_ano = len({periodo_resolver.resolver(d, periodicidade).ano for d in datas}) > 1
        rotulos = [rotulo(periodicidade, d, com_ano) for d in datas]
        projetado: dict = {}
        for _, linha in detalhe.iterrows():
            chave_celula = (int(linha['seq_qualificador']), _como_data(linha['data']))
            projetado[chave_celula] = projetado.get(chave_celula, 0.0) + float(linha['valor_projetado'] or 0)
        seqs = sorted({seq for seq, _ in projetado})
        rubricas = {q.seq_qualificador: q for q in
                    db.session.query(Qualificador).filter(Qualificador.seq_qualificador.in_(seqs))}
        linhas = []
        serie_base = {d: 0.0 for d in datas}
        serie_projetado = {d: 0.0 for d in datas}
        com_base = False
        for seq in sorted(seqs, key=lambda s: _ordem_numerica(rubricas[s].num_qualificador)
                          if s in rubricas else (float('inf'),)):
            base_mes = base_mensal_da_folha(simulador, seq, perna)
            base = _base_por_data(base_mes, datas, periodicidade) if base_mes else {}
            celulas = []
            for d in datas:
                valor = round(projetado.get((seq, d), 0.0), 2)
                b = base.get(d)
                b = round(b, 2) if b is not None else None
                celulas.append({'projetado': valor, 'base': b, 'tendencia': tendencia(perna, valor, b)})
                if b is not None:
                    com_base = True
                    serie_base[d] += b
                    serie_projetado[d] += valor
            q = rubricas.get(seq)
            linhas.append({'seq_qualificador': seq,
                           'num_qualificador': q.num_qualificador if q else str(seq),
                           'dsc_qualificador': q.dsc_qualificador if q else '',
                           'celulas': celulas})
        grafico = None
        if periodicidade != periodo_resolver.ANUAL and len(datas) > 1 and com_base:
            grafico = {'titulo': TITULO.format(perna=NOME_PERNA[perna]),
                       'legenda': LEGENDA + (LEGENDA_VERSAO if publicada else ''),
                       'rotulos': rotulos,
                       'base': [round(serie_base[d], 2) for d in datas],
                       'projetado': [round(serie_projetado[d], 2) for d in datas]}
        saida[perna] = {'rotulos': rotulos,
                        'linhas': linhas, 'grafico': grafico}
    return saida
