"""Motor de avaliação de fórmulas parametrizáveis.

Este módulo é o coração do sistema de fórmulas. Ele é responsável por:
- Extrair variáveis de expressões matemáticas
- Validar expressões sintaticamente
- Avaliar expressões com variáveis substituídas
- Calcular a 'base' histórica de uma rubrica por diferentes métodos
- Projetar valores usando fórmulas parametrizadas

Avalia com o avaliador PRÓPRIO e restrito (`avaliador_formula`, previsao R35,
porte da referência): Decimal sem arredondar na expressão; os centavos (meio
para cima) saem aqui, na saída.
"""

from datetime import date

import pandas as pd

from . import avaliador_formula
from .validacao import RegraNegocioError


def extrair_variaveis(expressao: str) -> list[str]:
    """Nomes das variáveis da expressão, em ordem; expressão inválida → []."""
    try:
        return sorted(avaliador_formula.variaveis(avaliador_formula.analisar(expressao)))  # noqa
    except avaliador_formula.ErroFormula:
        return []


def validar_formula(expressao: str) -> tuple[bool, str | None]:
    """`(válida, erro)` — SÓ a sintaxe (previsao R12/R35): avaliar com valores
    de teste recusaria fórmula com singularidade neles; a divisão por zero é
    tratada na avaliação, com erro próprio."""
    try:
        avaliador_formula.analisar(expressao)
        return True, None
    except avaliador_formula.ErroFormula as exc:
        return False, str(exc)


def avaliar_formula(expressao: str, variaveis: dict[str, float]) -> float:
    """Avalia em Decimal e devolve os CENTAVOS (meio para cima — a saída,
    previsao R35) como float, porque os pipelines de previsão (pandas) são em
    float. Erro de sintaxe, variável sem valor e divisão por zero levantam
    `ErroFormula` (que é `ValueError`: a previsão por qualificador vira lacuna)."""
    return float(avaliador_formula.avaliar_em_centavos(expressao, variaveis))


def listar_anos_disponiveis(seq_qualificador: int) -> list[int]:
    """Anos com movimento na série de PREVISÃO da rubrica (raiz +
    correspondência entre exercícios — origem única `serie_historica`), mais
    recente primeiro, ex.: [2024, 2023, 2022]."""
    from .serie_historica import anos_com_movimento

    return anos_com_movimento([seq_qualificador])


def listar_todos_anos_disponiveis() -> list[int]:
    """Retorna lista de todos os anos distintos com dados históricos (qualquer qualificador).

    Usado para popular a seção de configuração de base no cenário, onde o usuário
    seleciona quais anos usar para o cálculo da base.

    Returns:
        Lista de anos ordenados em ordem decrescente, ex: [2025, 2024, 2023, 2022]
    """
    from sqlalchemy import extract

    from ..models import Movimento
    from ..models.base import SessionLocal

    session = SessionLocal()
    # `extract`, nunca `strftime`: portável SQLite/PostgreSQL (R11)
    year_col = extract('year', Movimento.dat_lancamento)
    anos = (
        session.query(year_col.label('ano'))
        .filter(Movimento.ind_status == 'A')
        .distinct()
        .order_by(year_col.desc())
        .all()
    )
    return [int(a.ano) for a in anos if a.ano is not None]


class SemBaseError(RegraNegocioError):
    """Nenhum ano da base do cenário tem série carregada da perna (R40)."""


class SemRealizadoNaBaseError(RegraNegocioError):
    """A rubrica não tem realizado ≠ 0 nos anos da base (R40)."""


MSG_SEM_BASE = ("Nenhum ano da base ({anos}) tem série carregada de {perna}: "
                "sem base para projetar.")
MSG_BASE_SEM_ANOS = "O cenário não tem anos de base configurados: sem base para projetar."
MSG_SEM_REALIZADO_NA_BASE = "Sem realizado nos anos da base do cenário."
#: texto da referência para a fórmula sem série na base
MSG_FORMULA_SEM_SERIE = "sem série nos anos da base para a variável base"


def motivo_da_formula(exc: Exception) -> str:
    """Lacuna da fórmula no texto da referência: "Fórmula não pôde ser
    avaliada: {motivo}." — rubrica sem série na base usa o texto próprio
    da fórmula, não o do percentual."""
    texto = MSG_FORMULA_SEM_SERIE if isinstance(exc, SemRealizadoNaBaseError) else str(exc)
    return f"Fórmula não pôde ser avaliada: {texto.rstrip('.')}."


class _SemArvore:
    """Rubrica sem árvore (legado, R40 D2): mantém a regra antiga — o mês
    está presente só quando a rubrica tem valor nele."""

    def __init__(self, valores):
        self._presentes = set(valores)
        self._anos = {ano for ano, _mes in valores}

    def contem(self, ano, mes):
        return (ano, mes) in self._presentes

    def ano_carregado(self, ano):
        return ano in self._anos


def lista_de_anos(anos) -> str:
    return ", ".join(str(ano) for ano in anos)


def usa_base(expressao: str) -> bool:
    """A expressão lê a variável `base` (só então a falta de base importa)."""
    return 'base' in extrair_variaveis(expressao)


def anos_da_base(perna: str, config: dict, hoje: date | None = None) -> tuple[list, list]:
    """`(usados, descartados)` dos anos da base do cenário: ano sem nenhum
    mês no período carregado da perna fica fora da média (R40)."""
    from .serie_historica import periodo_carregado

    anos = sorted({int(a) for a in config.get('anos') or []})
    if not anos:
        return [], []
    periodo = periodo_carregado(perna, anos[0], anos[-1], hoje)
    usados = [a for a in anos if periodo is not None and periodo.ano_carregado(a)]
    return usados, [a for a in anos if a not in usados]


def aviso_anos_descartados(perna: str, config: dict, hoje: date | None = None) -> str | None:
    """Aviso dos anos da base que ficaram fora da média por não terem série
    carregada — só quando sobrou algum ano usado (com nenhum, é lacuna)."""
    from .serie_historica import nome_da_perna

    usados, descartados = anos_da_base(perna, config, hoje)
    if not usados or not descartados:
        return None
    um = len(descartados) == 1
    return (f"Base do cenário na {nome_da_perna(perna)}: "
            f"{'o ano' if um else 'os anos'} {lista_de_anos(descartados)} "
            f"{'não tem' if um else 'não têm'} série carregada e "
            f"{'ficou' if um else 'ficaram'} fora da média "
            f"(anos usados: {lista_de_anos(usados)}).")


def base_mensal(seq_qualificadores, metodo: str, config: dict,
                perna: str | None = None, hoje: date | None = None) -> dict[int, float]:
    """Base do cenário por MÊS (1..12), em MAGNITUDE (R36), de uma rubrica
    ou de um conjunto delas (previsao R40, porte da referência).

    - MEDIA_SIMPLES / MEDIA_PONDERADA: média, mês a mês, dos anos da base em
      que o MÊS está no período carregado da perna — dentro dele o mês sem
      lançamento vale ZERO; fora, o ano não entra na média daquele mês. Mês
      sem nenhum ano presente fica FORA do dicionário (sem base, não zero).
    - nenhum ano carregado → `SemBaseError`; rubrica sem nenhum valor ≠ 0 na
      janela carregada → `SemRealizadoNaBaseError` (antes a base era 0 e a
      fórmula `base * 1,05 + 100` projetava 100 em silêncio).
    - VALOR_FIXO: o valor nos 12 meses (magnitude; o abs protege legado).
    """
    from .serie_historica import (
        nome_da_perna,
        perna_das_rubricas,
        periodo_carregado,
        serie_mensal,
    )

    if metodo == 'VALOR_FIXO':
        valor = abs(float(config.get('valor', 0)))
        return {mes: valor for mes in range(1, 13)}
    if metodo not in ('MEDIA_SIMPLES', 'MEDIA_PONDERADA'):
        raise RegraNegocioError(f"Método de base '{metodo}' não existe.")
    anos = sorted({int(a) for a in config.get('anos') or []})
    if not anos:
        raise SemBaseError(MSG_BASE_SEM_ANOS)
    seqs = [int(s) for s in seq_qualificadores]
    perna = perna or perna_das_rubricas(seqs)
    serie = serie_mensal(seqs, date(anos[0], 1, 1), date(anos[-1], 12, 31))
    periodo = (_SemArvore(serie.valores) if perna is None
               else periodo_carregado(perna, anos[0], anos[-1], hoje))
    usados = [a for a in anos if periodo is not None and periodo.ano_carregado(a)]
    if not usados:
        raise SemBaseError(MSG_SEM_BASE.format(anos=lista_de_anos(anos),
                                               perna=nome_da_perna(perna or 'C')))
    if not any(valor and periodo.contem(ano, mes)
               for (ano, mes), valor in serie.valores.items()):
        raise SemRealizadoNaBaseError(MSG_SEM_REALIZADO_NA_BASE)
    pesos = config.get('pesos', {}) if metodo == 'MEDIA_PONDERADA' else {}
    saida = {}
    for mes in range(1, 13):
        soma = soma_pesos = 0.0
        for ano in usados:
            if not periodo.contem(ano, mes):
                continue  # ausência: o ano não entra na média deste mês
            peso = float(pesos.get(str(ano), 1))
            soma += abs(serie.valores.get((ano, mes), 0.0)) * peso
            soma_pesos += peso
        if soma_pesos > 0:
            saida[mes] = soma / soma_pesos
    return saida


def calcular_base(
    seq_qualificador: int,
    mes: int,
    metodo: str,
    config: dict,
    perna: str | None = None,
) -> float | None:
    """Base de UM mês da rubrica (ver `base_mensal`): None quando o mês não
    tem ano presente na base (sem base, não zero).

    config: MEDIA_SIMPLES {"anos": [2023, 2024]}; MEDIA_PONDERADA {"anos":
    [...], "pesos": {"2023": 1, ...}}; VALOR_FIXO {"valor": 150000.00}.
    """
    return base_mensal([seq_qualificador], metodo, config, perna).get(mes)


def _buscar_valores_historicos_mes(
    seq_qualificador: int,
    mes: int,
    anos: list[int],
) -> dict[int, float]:
    """{ano: total com sinal do mês} nos anos pedidos que têm movimento —
    série de previsão (origem única `serie_historica`). Erro de banco SOBE
    (R11): `except → {}` projetava zero com aparência de dado apurado."""
    from .serie_historica import serie_mensal

    if not anos:
        return {}
    serie = serie_mensal([seq_qualificador], date(min(anos), 1, 1), date(max(anos), 12, 31))
    return {ano: valor for (ano, m), valor in serie.valores.items()
            if m == mes and ano in anos}



def projetar_com_formula(
    seq_qualificador: int,
    ano_base: int,
    meses: int,
    expressao: str,
    metodo_base: str,
    config_base: dict,
    parametros: dict[str, float],
    perna: str | None = None,
) -> pd.DataFrame:
    """Projeta valores usando uma fórmula parametrizada (modo mensal).

    Sem base no mês (nenhum ano da base presente nele, R40) o mês não é
    projetado — nunca base zero em silêncio. Erros de base sobem."""
    from dateutil.relativedelta import relativedelta

    records = []
    data_inicio = date(ano_base, 1, 1)
    com_base = usa_base(expressao)
    bases = (base_mensal([seq_qualificador], metodo_base, config_base, perna)
             if com_base else {})

    for i in range(meses):
        data_mes = data_inicio + relativedelta(months=i)
        mes = data_mes.month
        if com_base and mes not in bases:
            continue
        variaveis = dict(parametros)
        variaveis['base'] = bases.get(mes, 0.0)
        try:
            valor_projetado = avaliar_formula(expressao, variaveis)
        except ValueError as exc:
            # NUNCA projetar a base em silêncio (previsao R12): parâmetro
            # faltante virava projeção indistinguível de fórmula = `base`.
            raise RegraNegocioError(
                f"Fórmula da rubrica {seq_qualificador} não pôde ser "
                f"avaliada: {exc}")

        records.append({
            'data': data_mes,
            'seq_qualificador': seq_qualificador,
            'valor_projetado': valor_projetado,
        })

    if not records:
        return pd.DataFrame(columns=['data', 'seq_qualificador', 'valor_projetado'])
    return pd.DataFrame(records)


def base_anual(bases: dict[int, float], metodo: str) -> float:
    """Base ANUAL a partir das bases mensais (regra única da perna e da
    marcação): soma das bases mensais presentes; VALOR_FIXO é o próprio
    valor (o valor fixo da base já é anual no público — divergência
    deliberada da referência, que soma 12×)."""
    if metodo == 'VALOR_FIXO':
        return next(iter(bases.values()), 0.0)
    return sum(bases.values())


def calcular_base_anual(
    seq_qualificador: int,
    metodo: str,
    config: dict,
    perna: str | None = None,
) -> float:
    """Calcula o valor base anual (soma dos 12 meses) dos anos selecionados.

    Args:
        seq_qualificador: ID do qualificador
        metodo: 'MEDIA_SIMPLES', 'MEDIA_PONDERADA', ou 'VALOR_FIXO'
        config: Configuração do método

    Returns:
        Valor calculado da base anual
    """
    if metodo == 'VALOR_FIXO':
        # magnitude (R36): o cadastro recusa negativo; o abs protege dado legado
        return abs(float(config.get('valor', 0)))

    # Referência: SOMA das bases mensais em
    # magnitude — o mês em que o estorno supera o lançamento entra pelo
    # tamanho (o absoluto do total do ano o descontaria). Só os meses COM
    # base (R40): mês sem ano presente não soma zero, simplesmente não entra.
    return sum(base_mensal([seq_qualificador], metodo, config, perna).values())


def projetar_com_formula_anual(
    seq_qualificador: int,
    ano_base: int,
    periodos: int,
    expressao: str,
    metodo_base: str,
    config_base: dict,
    parametros: dict[str, float],
    perna: str | None = None,
) -> pd.DataFrame:
    """Projeta valores usando uma fórmula parametrizada (modo anual)."""
    records = []
    base = (calcular_base_anual(seq_qualificador, metodo_base, config_base, perna)
            if usa_base(expressao) else 0.0)

    for i in range(periodos):
        ano_projetado = ano_base + i
        data_ref = date(ano_projetado, 1, 1)
        variaveis = dict(parametros)
        variaveis['base'] = base
        try:
            valor_projetado = avaliar_formula(expressao, variaveis)
        except ValueError as exc:
            raise RegraNegocioError(
                f"Fórmula da rubrica {seq_qualificador} não pôde ser "
                f"avaliada: {exc}")
        records.append({
            'data': data_ref,
            'seq_qualificador': seq_qualificador,
            'valor_projetado': valor_projetado,
        })

    if not records:
        return pd.DataFrame(columns=['data', 'seq_qualificador', 'valor_projetado'])
    return pd.DataFrame(records)


def listar_formulas_aplicaveis(tipo_fluxo: str | None = None):
    """Mesmo conjunto no formulário e no cálculo: fórmula e folha ativas."""
    from ..repositories import formula_repository as f_repo

    return [f for f in f_repo.get_all_formulas()
            if f.qualificador is not None
            and f.qualificador.ind_status == 'A'
            and f.qualificador.tipo_fluxo in ('receita', 'despesa')
            and (tipo_fluxo is None or f.qualificador.tipo_fluxo == tipo_fluxo)
            and f.qualificador.is_folha()]


def expressoes_do_cenario(seq_simulador_cenario: int | None,
                          tipo_fluxo: str | None = None) -> list:
    """[(folha, expressão)] que o cenário projeta por fórmula (RN18).

    A biblioteca (`fluxo_rubrica_calculo`) vale por referência; a fórmula
    PRÓPRIA do cenário (`fluxo_cenario_expressao`) vence a da biblioteca e também
    cobre folha que a biblioteca não tem. Mesmos critérios de folha ativa de
    `listar_formulas_aplicaveis`.
    """
    from ..models import CenarioExpressao

    por_folha = {f.qualificador.seq_qualificador: (f.qualificador, f.dsc_formula_expressao)
                 for f in listar_formulas_aplicaveis(tipo_fluxo)}
    if seq_simulador_cenario:
        for propria in CenarioExpressao.query.filter_by(
                seq_simulador_cenario=seq_simulador_cenario).all():
            folha = propria.qualificador
            if (folha is None or folha.ind_status != 'A' or not folha.is_folha()
                    or folha.tipo_fluxo not in ('receita', 'despesa')
                    or (tipo_fluxo is not None and folha.tipo_fluxo != tipo_fluxo)):
                continue
            por_folha[folha.seq_qualificador] = (folha, propria.dsc_formula_expressao)
    return [por_folha[seq] for seq in sorted(por_folha)]


def projetar_cenario_formula(
    seq_simulador_cenario: int,
    ano_base: int,
    periodos: int,
    tipo_fluxo: str,
    periodicidade: str = 'ANUAL',
    metodo_base: str = 'MEDIA_SIMPLES',
    config_base: dict | None = None,
) -> pd.DataFrame:
    """Projeta receitas ou despesas usando fórmulas para todas as rubricas configuradas.

    A configuração de base (método, anos, pesos) vem do cenário, não da fórmula individual.

    Args:
        seq_simulador_cenario: ID do cenário simulador
        ano_base: Ano base para projeção
        periodos: Número de períodos a projetar (anos para ANUAL)
        tipo_fluxo: 'receita' ou 'despesa'
        periodicidade: 'ANUAL', 'MENSAL', etc.
        metodo_base: Método de cálculo da base (do cenário)
        config_base: Configuração da base (do cenário)

    Returns:
        DataFrame com colunas ['data', 'seq_qualificador', 'valor_projetado']
    """
    from ..repositories import formula_repository as f_repo

    if config_base is None:
        config_base = {}

    # Buscar valores dos parâmetros definidos para este cenário
    valores_cenario = f_repo.get_valores_cenario(seq_simulador_cenario)
    parametros = {v.nom_parametro: float(v.val_parametro) for v in valores_cenario}

    perna = 'D' if tipo_fluxo == 'despesa' else 'C'
    all_records = []
    avisos = []
    expressoes = expressoes_do_cenario(seq_simulador_cenario, tipo_fluxo)
    if metodo_base != 'VALOR_FIXO' and any(usa_base(e) for _f, e in expressoes):
        aviso = aviso_anos_descartados(perna, config_base)
        if aviso:
            avisos.append(aviso)
    for folha, expressao in expressoes:
        try:
            df = _projetar_folha_formula(folha, expressao, ano_base, periodos,
                                         periodicidade, metodo_base, config_base,
                                         parametros, perna)
        except SemRealizadoNaBaseError as exc:
            # a rubrica fica sem projeção, com aviso; SemBaseError (nenhum ano
            # carregado) SOBE — R12: a perna inteira não tem base
            avisos.append(f"{folha.num_qualificador}: {motivo_da_formula(exc)}")
            continue
        if len(df) > 0:
            all_records.append(df)

    if not all_records:
        vazio = pd.DataFrame(columns=['data', 'seq_qualificador', 'valor_projetado'])
        if avisos:
            vazio.attrs['degradacao'] = "; ".join(avisos)
        return vazio

    resultado = pd.concat(all_records, ignore_index=True)
    if avisos:
        resultado.attrs['degradacao'] = "; ".join(avisos)
    return resultado


def _projetar_folha_formula(folha, expressao, ano_base, periodos, periodicidade,
                            metodo_base, config_base, parametros, perna):
    comum = dict(seq_qualificador=folha.seq_qualificador, ano_base=ano_base,
                 expressao=expressao, metodo_base=metodo_base,
                 config_base=config_base, parametros=parametros, perna=perna)
    if periodicidade == 'ANUAL':
        return projetar_com_formula_anual(periodos=periodos, **comum)
    return projetar_com_formula(meses=periodos, **comum)


# ==================== Projeções por Crescimento ====================


def _faixa_de_meses(ano: int, mes_ini: int, mes_fim: int) -> tuple[date, date]:
    """Faixa de datas sargável (CLAUDE.md: filtro de período é FAIXA)."""
    import calendar

    return (date(ano, mes_ini, 1),
            date(ano, mes_fim, calendar.monthrange(ano, mes_fim)[1]))


def _soma_acumulada(seq_qualificadores: list[int], ano: int, mes_ini: int, mes_fim: int) -> float:
    """Magnitude do acumulado [mes_ini, mes_fim] do ano (previsao R17/R31).

    Série de previsão pela origem única `serie_historica.serie_mensal` — raiz
    e correspondência entre exercícios (antes do `seq` cru, o crescimento
    projetava zero depois de abrir um exercício). É o absoluto da SOMA com
    sinal, não a soma dos absolutos: um estorno reduz o acumulado.
    """
    from .serie_historica import serie_mensal

    inicio, fim = _faixa_de_meses(ano, mes_ini, mes_fim)
    total = sum(serie_mensal(seq_qualificadores, inicio, fim).valores.values())
    return abs(float(total)) if total else 0.0


def _perfil_sazonal(seq_qualificadores: list[int], ano: int) -> dict[int, float]:
    """Perfil sazonal de um ano: {mes: proporção}, soma = 1.0.

    Magnitude de cada mês = absoluto da soma com sinal do mês, na série de
    previsão (origem única `serie_historica`). Ano sem movimento → 1/12.
    """
    from .serie_historica import serie_mensal

    inicio, fim = _faixa_de_meses(ano, 1, 12)
    serie = serie_mensal(seq_qualificadores, inicio, fim)
    valores = {mes: abs(float(v)) for (a, mes), v in serie.valores.items() if a == ano}
    total_ano = sum(valores.values())

    if total_ano > 0:
        return {m: valores.get(m, 0) / total_ano for m in range(1, 13)}
    # Uniforme SÓ aqui: caso de negócio explícito (ano sem movimento) —
    # nunca como máscara de erro de banco (R11).
    return {m: 1.0 / 12 for m in range(1, 13)}


def _perfil_sazonal_medio(seq_qualificadores: list[int], anos: list[int]) -> dict[int, float]:
    """Média dos perfis sazonais de vários anos.

    Args:
        seq_qualificadores: Lista de IDs dos qualificadores
        anos: Lista de anos para calcular a média

    Returns:
        Dicionário {mês: proporção média}
    """
    if not anos:
        return {m: 1.0 / 12 for m in range(1, 13)}

    perfis = [_perfil_sazonal(seq_qualificadores, ano) for ano in anos]

    resultado = {}
    for mes in range(1, 13):
        valores_mes = [p.get(mes, 0) for p in perfis]
        resultado[mes] = sum(valores_mes) / len(valores_mes)

    return resultado


ROTULO_CRESCIMENTO = {
    'CRESCIMENTO_ANO': 'Crescimento do ano',
    'MEDIA_CRESCIMENTO': 'Média de crescimento',
}
MSG_MES_REFERENCIA = "O mês de referência deve estar entre 1 e 12."
MSG_ANOS_REFERENCIA = "Os anos de referência do crescimento devem estar entre {primeiro} e {ultimo}."
MSG_MEDIA_SEM_ANOS = "Escolha pelo menos um ano de referência para a média de crescimento."
JANELA_ANOS_REFERENCIA = 10


class SemMesEncerradoError(RegraNegocioError):
    """O ano projetado ainda não tem mês encerrado (R41): lacuna explícita."""


def meses_encerrados(ano: int, hoje: date | None = None) -> int:
    """Meses encerrados do ano: 0 se é futuro, 12 se é passado, senão o mês
    do último encerrado (relógio do ente)."""
    from ..utils import relogio

    ultimo_ano, ultimo_mes = relogio.ultimo_mes_encerrado(hoje or relogio.hoje())
    if ultimo_ano < ano:
        return 0
    return 12 if ultimo_ano > ano else ultimo_mes


def resolver_mes_referencia(rotulo: str, ano: int, informado: int | None,
                            hoje: date | None = None) -> tuple[int, str | None]:
    """`(mês, aviso)` do crescimento (R41, porte da referência): sem mês informado vale o último encerrado
    do ano projetado; informado acima dele usa o disponível com aviso; ano
    sem mês encerrado → `SemMesEncerradoError` (lacuna)."""
    from ..utils import relogio

    disponivel = meses_encerrados(ano, hoje)
    if disponivel == 0:
        ultimo_ano, ultimo_mes = relogio.ultimo_mes_encerrado(hoje or relogio.hoje())
        raise SemMesEncerradoError(
            f"{rotulo}: o ano projetado {ano} ainda não tem mês encerrado com realizado "
            f"(último mês encerrado: {ultimo_ano}-{ultimo_mes:02d}).")
    if informado is None:
        return disponivel, None
    if informado > disponivel:
        return disponivel, (f"{rotulo}: o mês de referência {informado} ainda não está "
                            f"encerrado em {ano}; usado o mês {disponivel}.")
    return informado, None


def _inteiro_exato(valor):
    """Inteiro sem truncar: 6.7, True e '2029.9' não são inteiros (R41) —
    `True` cai no `int('True')`."""
    if isinstance(valor, float):
        if not valor.is_integer():
            raise ValueError(valor)
        return int(valor)
    return int(str(valor).strip())


def normalizar_crescimento(modelo: str, config: dict, ano: int) -> dict:
    """Valida e normaliza a configuração do crescimento (R41): mês 1..12
    (ausente = último encerrado), anos de ano−10 a ano−1 ordenados e sem
    repetição; a média exige ao menos um ano. Devolve só as chaves usadas."""
    saida = {}
    mes = config.get('mes_referencia')
    if mes not in (None, ''):
        try:
            mes = _inteiro_exato(mes)
        except (TypeError, ValueError, OverflowError):
            raise RegraNegocioError(MSG_MES_REFERENCIA)
        if not 1 <= mes <= 12:
            raise RegraNegocioError(MSG_MES_REFERENCIA)
        saida['mes_referencia'] = mes
    primeiro, ultimo = ano - JANELA_ANOS_REFERENCIA, ano - 1
    try:
        anos = sorted({_inteiro_exato(a) for a in config.get('anos_referencia') or []})
    except (TypeError, ValueError, OverflowError):
        raise RegraNegocioError(MSG_ANOS_REFERENCIA.format(primeiro=primeiro, ultimo=ultimo))
    if any(not primeiro <= a <= ultimo for a in anos):
        raise RegraNegocioError(MSG_ANOS_REFERENCIA.format(primeiro=primeiro, ultimo=ultimo))
    if modelo == 'MEDIA_CRESCIMENTO' and not anos:
        raise RegraNegocioError(MSG_MEDIA_SEM_ANOS)
    saida['anos_referencia'] = anos
    return saida


def _juntar_avisos(resultado: pd.DataFrame, *avisos) -> pd.DataFrame:
    texto = "; ".join(a for a in avisos if a)
    if texto:
        resultado.attrs['degradacao'] = texto
    return resultado


def projetar_crescimento_ultimo_ano(
    seq_qualificadores: list[int],
    ano_projecao: int,
    ano_referencia: int,
    mes_referencia: int | None,
    num_periodos: int = 12,
    limitar: bool = True,
    hoje: date | None = None,
) -> pd.DataFrame:
    """Projeção por Crescimento do Último Ano.

    R41: com `limitar` (produção), o mês de referência é ancorado no relógio
    (`resolver_mes_referencia`); o backtest passa `limitar=False` porque já
    mede só meses encerrados na data de corte.

    Calcula a taxa de crescimento do acumulado parcial do ano de projeção
    vs. o mesmo período do ano de referência, e extrapola para o ano completo.

    Fórmula:
        taxa = Acum(ano_projecao, 1..M) / Acum(ano_referencia, 1..M)
        projecao_total = taxa × Total(ano_referencia)

    Os meses já realizados (1..M) usam o valor real.
    Os meses restantes (M+1..12) são distribuídos pelo perfil sazonal do ano de referência.

    Args:
        seq_qualificadores: Lista de IDs dos qualificadores a projetar
        ano_projecao: Ano que está sendo projetado (ex: 2026)
        ano_referencia: Ano de referência para a taxa de crescimento (ex: 2025)
        mes_referencia: Até que mês existem dados reais no ano de projeção
        num_periodos: Número de meses a projetar (padrão 12)

    Returns:
        DataFrame com colunas: data, valor_projetado
    """
    rotulo = ROTULO_CRESCIMENTO['CRESCIMENTO_ANO']
    aviso_mes = None
    if not limitar and mes_referencia is None:
        raise RegraNegocioError(MSG_MES_REFERENCIA)  # sem relógio, o mês é obrigatório
    if limitar:
        mes_referencia, aviso_mes = resolver_mes_referencia(
            rotulo, ano_projecao, mes_referencia, hoje)
    # 1. Calcular acumulados parciais
    acum_atual = _soma_acumulada(seq_qualificadores, ano_projecao, 1, mes_referencia)
    acum_referencia = _soma_acumulada(seq_qualificadores, ano_referencia, 1, mes_referencia)
    total_referencia = _soma_acumulada(seq_qualificadores, ano_referencia, 1, 12)

    # 2. Calcular taxa de crescimento
    if acum_referencia > 0:
        taxa_crescimento = acum_atual / acum_referencia
    else:
        taxa_crescimento = 1.0

    # 3. Projeção total do ano
    projecao_total = taxa_crescimento * total_referencia

    # 4. Distribuir: meses reais + saldo pelo perfil (conserva o total — R23)
    perfil = _perfil_sazonal(seq_qualificadores, ano_referencia)
    resultado = _projecao_que_conserva_o_total(
        seq_qualificadores, ano_projecao, mes_referencia, projecao_total, perfil, rotulo)
    return _juntar_avisos(resultado, aviso_mes, resultado.attrs.get('degradacao'))


def projetar_media_crescimento_anos(
    seq_qualificadores: list[int],
    ano_projecao: int,
    anos_referencia: list[int],
    mes_referencia: int | None,
    num_periodos: int = 12,
    limitar: bool = True,
    hoje: date | None = None,
) -> pd.DataFrame:
    """Projeção por Média de Crescimento de Anos Selecionados (mês de
    referência ancorado no relógio com `limitar`, R41).

    Calcula a taxa de projeção (Total/Acumulado parcial) para cada ano
    de referência, faz a média das taxas, e aplica ao acumulado parcial
    do ano de projeção. Suaviza distorções de anos atípicos.

    Fórmula:
        taxa_i = Total(ano_i) / Acum(ano_i, 1..M)
        taxa_media = mean(taxa_i)
        projecao_total = Acum(ano_projecao, 1..M) × taxa_media

    Args:
        seq_qualificadores: Lista de IDs dos qualificadores a projetar
        ano_projecao: Ano que está sendo projetado (ex: 2026)
        anos_referencia: Lista de anos para média (ex: [2023, 2024, 2025])
        mes_referencia: Até que mês existem dados reais no ano de projeção
        num_periodos: Número de meses a projetar (padrão 12)

    Returns:
        DataFrame com colunas: data, valor_projetado
    """
    if not anos_referencia:
        # R41: nunca projeção vazia em silêncio
        raise RegraNegocioError(MSG_MEDIA_SEM_ANOS)
    rotulo = ROTULO_CRESCIMENTO['MEDIA_CRESCIMENTO']
    aviso_mes = None
    if not limitar and mes_referencia is None:
        raise RegraNegocioError(MSG_MES_REFERENCIA)  # sem relógio, o mês é obrigatório
    if limitar:
        mes_referencia, aviso_mes = resolver_mes_referencia(
            rotulo, ano_projecao, mes_referencia, hoje)

    # 1. Calcular taxa para cada ano de referência
    taxas = []
    for ano in anos_referencia:
        acum_parcial = _soma_acumulada(seq_qualificadores, ano, 1, mes_referencia)
        total_ano = _soma_acumulada(seq_qualificadores, ano, 1, 12)

        if acum_parcial > 0:
            taxas.append(total_ano / acum_parcial)

    # 2. Média das taxas
    if taxas:
        taxa_media = sum(taxas) / len(taxas)
    else:
        taxa_media = 1.0

    # 3. Aplicar ao acumulado atual
    acum_atual = _soma_acumulada(seq_qualificadores, ano_projecao, 1, mes_referencia)
    projecao_total = acum_atual * taxa_media

    # 4. Distribuir: meses reais + saldo pelo perfil sazonal médio (R23)
    perfil = _perfil_sazonal_medio(seq_qualificadores, anos_referencia)
    resultado = _projecao_que_conserva_o_total(
        seq_qualificadores, ano_projecao, mes_referencia, projecao_total, perfil, rotulo)
    return _juntar_avisos(resultado, aviso_mes, resultado.attrs.get('degradacao'))


def _projecao_que_conserva_o_total(seq_qualificadores: list[int], ano_projecao: int,
                                   mes_referencia: int, projecao_total: float,
                                   perfil: dict[int, float],
                                   rotulo: str = 'Crescimento do ano') -> pd.DataFrame:
    """Doze meses cuja SOMA é o total projetado pela taxa (R23).

    Meses até a referência recebem o realizado; o SALDO (total − realizado)
    vai para os meses seguintes pelo perfil RENORMALIZADO nesses meses. Antes
    cada mês futuro era `total × perfil(mês)`: só fecha a conta quando o peso
    dos meses realizados no perfil é exatamente o inverso da taxa — verdade no
    crescimento do último ano (perfil do mesmo ano de referência), falso na
    MÉDIA de crescimento (taxa média × perfil médio): medido R$ 1.399,98 para
    um total de R$ 1.600,00. Centavos exatos, resíduo no mês de maior peso.
    Saldo negativo (o realizado já passou do total) → futuros zerados e a
    degradação declarada em `attrs`.
    """
    realizados = {mes: round(_soma_acumulada(seq_qualificadores, ano_projecao, mes, mes), 2)
                  for mes in range(1, mes_referencia + 1)}
    futuros = list(range(mes_referencia + 1, 13))
    saldo = round(round(projecao_total, 2) - sum(realizados.values()), 2)
    aviso = None
    if saldo < 0:
        aviso = (f"{rotulo}: o realizado até o mês {mes_referencia} "
                 f"({round(sum(realizados.values()), 2):.2f}) já supera o total projetado "
                 f"({round(projecao_total, 2):.2f}): meses seguintes projetados em zero.")
        saldo = 0.0
    pesos = {mes: perfil.get(mes, 0.0) for mes in futuros}
    if futuros and sum(pesos.values()) <= 0:
        pesos = {mes: 1.0 for mes in futuros}  # perfil sem peso nos futuros
    total_pesos = sum(pesos.values()) or 1.0
    partes = {mes: round(saldo * peso / total_pesos, 2) for mes, peso in pesos.items()}
    if partes:
        maior = max(pesos, key=pesos.get)
        partes[maior] = round(partes[maior] + saldo - sum(partes.values()), 2)
    registros = [{'data': date(ano_projecao, mes, 1),
                  'valor_projetado': realizados.get(mes, partes.get(mes, 0.0))}
                 for mes in range(1, 13)]
    resultado = pd.DataFrame(registros)
    if aviso:
        resultado.attrs['degradacao'] = aviso
    return resultado

