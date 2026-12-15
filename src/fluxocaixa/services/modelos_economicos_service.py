"""Service for economic forecasting models."""

import logging
import warnings
from contextlib import contextmanager
from datetime import date

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

from .serie_historica import perna_das_rubricas, periodo_carregado, serie_mensal
from ..utils import relogio
from .validacao import RegraNegocioError

logger = logging.getLogger(__name__)


@contextmanager
def _sem_avisos_de_convergencia():
    """Confina a supressão de warnings aos `fit()` (previsao R12).

    O `filterwarnings('ignore')` global no import silenciava UserWarning e
    FutureWarning do PROCESSO INTEIRO (pandas, SQLAlchemy, pydantic) como
    efeito colateral de importar este módulo.
    """
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', UserWarning)
        warnings.simplefilter('ignore', FutureWarning)
        warnings.simplefilter('ignore', RuntimeWarning)
        yield

# Statistical models
HAS_STATSMODELS = False
HAS_SKLEARN = False

# ⚠️ `except Exception`, não `except ImportError`: a lib pode estar INSTALADA e
# ainda assim não carregar — o XGBoost levanta `XGBoostError` quando o
# `libxgboost.dylib` não acha o OpenMP (`libomp`), caso comum no macOS. Com
# `ImportError` o guard não pegava, o módulo inteiro morria no import e levava
# junto os modelos que não têm nada a ver com ML (MEDIA_HISTORICA, LOA) e a
# própria `executar_simulacao`. A degradação graciosa era a intenção original.
try:
    from statsmodels.tsa.arima.model import ARIMA
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    HAS_STATSMODELS = True
except Exception as e:  # noqa: BLE001 - ver nota acima
    logger.warning("statsmodels indisponível: %s", e)

try:
    HAS_SKLEARN = True
except Exception as e:  # noqa: BLE001 - ver nota acima
    logger.warning("sklearn indisponível: %s", e)

HAS_XGBOOST = False
HAS_LIGHTGBM = False

try:
    from xgboost import XGBRegressor
    HAS_XGBOOST = True
except Exception as e:  # noqa: BLE001 - ver nota acima
    logger.warning("xgboost indisponível: %s", e)

try:
    from lightgbm import LGBMRegressor
    HAS_LIGHTGBM = True
except Exception as e:  # noqa: BLE001 - ver nota acima
    logger.warning("lightgbm indisponível: %s", e)



# Mínimo de meses da série REGULAR por modelo — ORIGEM ÚNICA dos quatro pontos
# de despacho (rota avulsa, cenário por perna, método por qualificador,
# backtest). ML: 12 defasagens + 2 linhas de treino = 14 (previsao R19).
MINIMO_DE_MESES = {
    'HOLT_WINTERS': 12,
    'ARIMA': 12,
    'SARIMA': 12,
    'XGBOOST': 14,
    'LIGHTGBM': 14,
    'MEDIA_HISTORICA': 1,
}

# Janela de treino (anos antes do ano-base) por modelo — ORIGEM ÚNICA das três
# portas (rota avulsa, cenário por perna, método por qualificador). A perna
# usava 3 anos para todo modelo e o SARIMA divergia das outras portas (4).
JANELA_EM_ANOS = {
    'HOLT_WINTERS': 3,
    'ARIMA': 3,
    'SARIMA': 4,
    'XGBOOST': 3,
    'LIGHTGBM': 3,
    'MEDIA_HISTORICA': 3,
}


def janela_do_modelo(modelo: str) -> int:
    """Anos de treino do modelo (default 3 para quem não está na tabela)."""
    return JANELA_EM_ANOS.get(modelo, 3)


# ==================== Helper Functions ====================

def _datas_do_ano_base(ano_base: int, num_periodos: int) -> list[date]:
    """Datas mensais a partir de jan/ano_base, por aritmética de calendário.

    A forma antiga (mês = i+1 fixo no ano-base) estourava com 13+ períodos
    (`ValueError: month must be in 1..12`) — e quinzenal/semanal usam até 52.
    Com relativedelta os períodos atravessam para os anos seguintes.
    """
    inicio = date(ano_base, 1, 1)
    return [inicio + relativedelta(months=i) for i in range(num_periodos)]


def janela_do_ano_base(ano_base: int, janela_anos: int) -> tuple[date, date]:
    """Janela de `janela_anos` anos ANTES do ano-base: 1º de janeiro do ano
    −N a 31 de dezembro do ano −1 (previsao R18).

    A forma antiga (`fim - relativedelta(years=N)`) começava em 31/12 do ano
    −N−1 — um "mês" de um dia só no início da série.
    """
    return date(ano_base - janela_anos, 1, 1), date(ano_base - 1, 12, 31)


def _fim_da_serie(data_inicio: date, data_fim: date, ultimo_com_movimento,
                  hoje: date | None):
    """Mês final da série regular (previsao R18), como Timestamp de 1º dia.

    - janela encerrada → último mês da janela (zeros finais são dado real);
    - execução dentro da janela → mês ANTERIOR ao da execução: o mês em curso
      é parcial e os seguintes não aconteceram — zero neles seria inventado;
    - janela inteira depois da execução (só massa de teste) → último mês com
      movimento.
    """
    hoje = hoje or relogio.hoje()
    if hoje > data_fim:
        return pd.Timestamp(data_fim.year, data_fim.month, 1)
    if hoje >= data_inicio:
        return pd.Timestamp(hoje.year, hoje.month, 1) - pd.DateOffset(months=1)
    return ultimo_com_movimento


def _regularizar(mensal: pd.Series, data_inicio: date, data_fim: date,
                 hoje: date | None) -> pd.DataFrame:
    """Série mensal COM SINAL, mês a mês e sem buracos (previsao R18).

    Os modelos tratam os pontos como meses consecutivos: um mês sem movimento
    que sumisse da série deslocava a sazonalidade e o calendário da projeção.
    A série começa no primeiro mês com movimento — zeros à esquerda de uma
    rubrica criada no meio da janela pareceriam queda real.
    """
    vazio = pd.DataFrame(columns=['data', 'valor'])
    if mensal.empty:
        return vazio
    mensal = mensal.sort_index()
    fim = _fim_da_serie(data_inicio, data_fim, mensal.index.max(), hoje)
    mensal = mensal[mensal.index <= fim]
    if mensal.empty:
        return vazio
    meses = pd.date_range(mensal.index.min(), fim, freq='MS')
    regular = mensal.reindex(meses, fill_value=0.0)
    return pd.DataFrame({'data': regular.index, 'valor': regular.values})


def _serie_mensal_regular(lancamentos, data_inicio: date, data_fim: date,
                          hoje: date | None) -> pd.DataFrame:
    """Série regular a partir de lançamentos em memória (unitários puros)."""
    if not lancamentos:
        return pd.DataFrame(columns=['data', 'valor'])
    df = pd.DataFrame(
        [{'data': lanc.dat_lancamento, 'valor': float(lanc.valor_com_sinal)}
         for lanc in lancamentos])
    df['data'] = pd.to_datetime(df['data']).dt.to_period('M').dt.to_timestamp()
    return _regularizar(df.groupby('data')['valor'].sum(), data_inicio, data_fim, hoje)


def obter_dados_historicos(
    seq_qualificador: int,
    data_inicio: date,
    data_fim: date,
    agregacao: str = 'mensal',  # 'mensal' ou 'diario'
    hoje: date | None = None,
) -> pd.DataFrame:
    """Série histórica de um qualificador: colunas `data`, `valor` (com sinal).

    F10.2 (previsao R17): a série é da RUBRICA (raiz), não do seq — costura
    entre exercícios. Mensal é REGULAR (R18, ver `_serie_mensal_regular`);
    `hoje` é injetável para os testes do corte do mês em curso.
    """
    return obter_dados_historicos_agregados(
        [seq_qualificador], data_inicio, data_fim, agregacao, hoje)


def obter_dados_historicos_multiplos(
    seq_qualificadores: list[int],
    data_inicio: date,
    data_fim: date,
) -> dict[int, pd.DataFrame]:
    """Obtém dados históricos para múltiplos qualificadores."""
    resultado = {}
    for seq_q in seq_qualificadores:
        resultado[seq_q] = obter_dados_historicos(seq_q, data_inicio, data_fim)
    return resultado


# ==================== Revenue Forecast Models ====================

def _horizonte(dados_historicos: pd.DataFrame, ano_base: int | None,
               num_periodos: int) -> tuple[int, int, list[date]]:
    """(passos, descarte, datas) da projeção ancorada no calendário (R18).

    O modelo prevê a partir do mês SEGUINTE ao último observado. Com ano-base,
    os meses entre o último observado e janeiro do ano-base são previstos e
    DESCARTADOS — antes a posição 1 do forecast era rotulada jan/ano-base
    mesmo quando o histórico acabava em setembro, e o pico de dezembro saía
    em março. `datas` são as dos `num_periodos` devolvidos.
    """
    ultima = pd.Timestamp(pd.to_datetime(dados_historicos['data']).max())
    ultima = pd.Timestamp(ultima.year, ultima.month, 1)
    descarte = 0
    if ano_base:
        descarte = max(0, (ano_base - ultima.year) * 12 + (1 - ultima.month) - 1)
    datas = [(ultima + pd.DateOffset(months=descarte + i + 1)).date()
             for i in range(num_periodos)]
    return descarte + num_periodos, descarte, datas


def _serie_indexada(dados_historicos: pd.DataFrame) -> pd.Series:
    """Série com índice mensal (frequência declarada quando regular)."""
    df = dados_historicos.sort_values('data')
    indice = pd.DatetimeIndex(pd.to_datetime(df['data']))
    try:
        indice = pd.DatetimeIndex(indice, freq='MS')
    except ValueError:
        pass  # série irregular vinda de chamador avulso: sem frequência
    return pd.Series(df['valor'].astype(float).values, index=indice)


def _resultado(datas, valores, avisos: list[str], **attrs) -> pd.DataFrame:
    """`attrs['avisos']` é a LISTA (os textos da R42 têm `;` interno);
    `attrs['degradacao']` segue como texto único para os consumidores
    antigos. `metodo_efetivo`/`degradado` só quando houve recuo (R42)."""
    resultado = pd.DataFrame({
        'data': datas,
        'valor_projetado': np.maximum(np.asarray(valores, dtype=float), 0),
    })
    if avisos:
        resultado.attrs['degradacao'] = '; '.join(avisos)
        resultado.attrs['avisos'] = list(avisos)
    resultado.attrs.update(attrs)
    return resultado


class _FalhaAjuste(Exception):
    """Falha de ajuste de um degrau da cadeia (R42): `causa` em português
    fixo; a exceção crua da biblioteca só vai para o log."""

    def __init__(self, causa: str):
        super().__init__(causa)
        self.causa = causa


def _exigir_finito(valores, causa: str) -> np.ndarray:
    """Previsão com NaN/infinito é FALHA (R42) — o piso de zero não a esconde."""
    arr = np.asarray(valores, dtype=float)
    if not np.all(np.isfinite(arr)):
        raise _FalhaAjuste(causa)
    return arr


def _media_12(serie: pd.Series, passos: int) -> np.ndarray:
    """Último degrau da cadeia (R42): média dos últimos 12 meses da série
    ORIGINAL (não a deslocada do multiplicativo/Box-Cox), piso 0."""
    media = float(pd.Series(serie, dtype=float).tail(12).mean()) if len(serie) else 0.0
    return np.full(passos, max(media, 0.0) if np.isfinite(media) else 0.0)


MEDIA_12 = "usada a média dos últimos 12 meses."


def _causa_biblioteca(modelo: str, exc: Exception) -> str:
    return f"biblioteca do {modelo} indisponível ou com erro ({type(exc).__name__}: {exc})"


def projetar_holt_winters(
    dados_historicos: pd.DataFrame,
    num_periodos: int,
    config: dict,
    ano_base: int = None,
) -> pd.DataFrame:
    """Holt-Winters (suavização exponencial).

    config: seasonal_periods (12), trend ('add'), seasonal ('add'),
    damped_trend (False), use_boxcox (False). Devolve `data`,
    `valor_projetado`; degradações em `attrs` (R12/R42).

    ⚠️ Sazonalidade exige DOIS ciclos (R12): com menos de
    `2 × seasonal_periods` meses o modelo roda sem componente sazonal e avisa.

    Cadeia de queda (R42, como a referência): configuração pedida →
    Holt-Winters aditivo simples (se a pedida não era ela) → média dos
    últimos 12 meses. Exceção ou previsão não finita derrubam o degrau.
    """
    n = len(dados_historicos)
    if n < 12:
        raise ValueError("Holt-Winters requer pelo menos 12 meses de dados históricos")

    seasonal_periods = int(config.get('seasonal_periods', 12))
    trend = config.get('trend', 'add')
    seasonal = config.get('seasonal', 'add')
    damped_trend = config.get('damped_trend', False)
    use_boxcox = config.get('use_boxcox', False)
    nome = "Holt-Winters com tendência amortecida" if damped_trend else "Holt-Winters"

    avisos = []
    if seasonal and n < 2 * seasonal_periods:
        avisos.append(
            f"Holt-Winters sem sazonalidade: a sazonalidade exige "
            f"{2 * seasonal_periods} meses de histórico (encontrados {n}).")
        seasonal = None

    original = _serie_indexada(dados_historicos)
    passos, descarte, datas = _horizonte(dados_historicos, ano_base, num_periodos)

    def _media(texto):
        avisos.append(texto)
        logger.warning("%s", texto)
        return _resultado(datas, _media_12(original, passos)[descarte:], avisos,
                          metodo_efetivo='MEDIA_HISTORICA', degradado=True)

    if not HAS_STATSMODELS:
        return _media(f"{nome} não convergiu (biblioteca do Holt-Winters indisponível "
                      f"ou com erro (statsmodels ausente)); {MEDIA_12}")

    def _tentar(trend_, seasonal_, deslocar, **extra):
        series, deslocamento = original, 0.0
        # Positivos para multiplicativo/Box-Cox; o deslocamento é REVERTIDO
        # depois do forecast (R12)
        if deslocar and float(original.min()) <= 0:
            series = original - float(original.min()) + 1
            deslocamento = float(original.min()) - 1.0
        try:
            modelo = ExponentialSmoothing(
                series, seasonal_periods=seasonal_periods if seasonal_ else None,
                trend=trend_, seasonal=seasonal_, **extra)
            with _sem_avisos_de_convergencia():
                ajustado = modelo.fit(**({'optimized': True} if extra else {}))
            previsao = np.asarray(ajustado.forecast(steps=passos), dtype=float)
        except Exception as exc:  # causa fixa; a crua só no log
            logger.warning("Holt-Winters: %s", exc)
            raise _FalhaAjuste("o Holt-Winters não encontrou parâmetros válidos") from exc
        return _exigir_finito(previsao + deslocamento, "a previsão do Holt-Winters não é finita")

    simples = (trend == 'add' and seasonal in ('add', None) and not damped_trend
               and not use_boxcox)
    try:
        valores = _tentar(trend, seasonal, seasonal == 'mul' or use_boxcox,
                          damped_trend=damped_trend, use_boxcox=use_boxcox)
        return _resultado(datas, valores[descarte:], avisos)
    except _FalhaAjuste as falha:
        if simples:
            return _media(f"{nome} não convergiu ({falha.causa}); {MEDIA_12}")
        try:
            valores = _tentar('add', 'add' if seasonal else None, False)
        except _FalhaAjuste as falha2:
            return _media(f"{nome} não convergiu ({falha.causa}); Holt-Winters aditivo "
                          f"simples também não ({falha2.causa}); {MEDIA_12}")
        texto = f"{nome} não convergiu ({falha.causa}); usado Holt-Winters aditivo simples."
        logger.warning("%s", texto)
        avisos.append(texto)
        return _resultado(datas, valores[descarte:], avisos,
                          metodo_efetivo='HOLT_WINTERS', degradado=True)


def _arima_finito(series, ordem, passos, **fit_kwargs) -> np.ndarray:
    """Um degrau ARIMA: exceção → causa fixa; previsão não finita → falha."""
    try:
        with _sem_avisos_de_convergencia():
            ajustado = ARIMA(series, order=ordem).fit(**fit_kwargs)
        previsao = np.asarray(ajustado.forecast(steps=passos), dtype=float)
    except Exception as exc:
        logger.warning("ARIMA%s: %s", ordem, exc)
        raise _FalhaAjuste("o otimizador não encontrou parâmetros válidos") from exc
    return _exigir_finito(previsao, "a previsão não é finita")


def _queda_para_arima_111(nome: str, falha: _FalhaAjuste, series, original, passos,
                          descarte, datas, avisos, ja_era_111: bool) -> pd.DataFrame:
    """Degraus seguintes das cadeias ARIMA/SARIMA (R42): ARIMA(1,1,1) →
    média dos últimos 12 meses."""
    if not ja_era_111:
        try:
            valores = _arima_finito(series, (1, 1, 1), passos)
        except _FalhaAjuste as falha2:
            texto = (f"{nome} não convergiu ({falha.causa}); ARIMA(1,1,1) também não "
                     f"({falha2.causa}); {MEDIA_12}")
        else:
            texto = f"{nome} não convergiu ({falha.causa}); usado ARIMA(1,1,1)."
            logger.warning("%s", texto)
            avisos.append(texto)
            return _resultado(datas, valores[descarte:], avisos, ordem=(1, 1, 1),
                              metodo_efetivo='ARIMA', degradado=True)
    else:
        texto = f"{nome} não convergiu ({falha.causa}); {MEDIA_12}"
    logger.warning("%s", texto)
    avisos.append(texto)
    return _resultado(datas, _media_12(original, passos)[descarte:], avisos,
                      metodo_efetivo='MEDIA_HISTORICA', degradado=True)


def projetar_arima(
    dados_historicos: pd.DataFrame,
    num_periodos: int,
    config: dict,
    ano_base: int = None,
) -> pd.DataFrame:
    """ARIMA(p, d, q).

    config: p (1), d (1), q (1), auto_order (False). A ordem usada viaja em
    `attrs['ordem']`.

    ⚠️ `auto_order` varia só p e q, com o `d` configurado (R12): o AIC de
    modelos com diferenciações diferentes é calculado sobre séries diferentes
    e não é comparável.

    Cadeia de queda (R42): ARIMA(p,d,q) → ARIMA(1,1,1) → média dos últimos
    12 meses.
    """
    if len(dados_historicos) < 12:
        raise ValueError("ARIMA requer pelo menos 12 meses de dados históricos")

    p = int(config.get('p', 1))
    d = int(config.get('d', 1))
    q = int(config.get('q', 1))
    auto_order = config.get('auto_order', False)

    series = _serie_indexada(dados_historicos)
    passos, descarte, datas = _horizonte(dados_historicos, ano_base, num_periodos)
    avisos = []
    if not HAS_STATSMODELS:
        falha = _FalhaAjuste("biblioteca do ARIMA indisponível ou com erro (statsmodels ausente)")
        return _queda_para_arima_111(f"ARIMA({p},{d},{q})", falha, series, series, passos,
                                     descarte, datas, avisos, True)
    try:
        if auto_order:
            melhor_aic, melhor = float('inf'), None
            for p_try in range(4):
                for q_try in range(4):
                    try:
                        with _sem_avisos_de_convergencia():
                            aic = ARIMA(series, order=(p_try, d, q_try)).fit().aic
                    except Exception:
                        # nunca `except:` nu — capturaria KeyboardInterrupt
                        continue
                    if np.isfinite(aic) and aic < melhor_aic:
                        melhor_aic, melhor = aic, (p_try, q_try)
            if melhor is None:
                raise _FalhaAjuste("nenhuma ordem de 0 a 3 convergiu")
            p, q = melhor
        valores = _arima_finito(series, (p, d, q), passos)
    except _FalhaAjuste as falha:
        # como a referência, o ARIMA(1,1,1) é tentado de novo mesmo quando já
        # era a ordem pedida (texto "…; ARIMA(1,1,1) também não (…)")
        return _queda_para_arima_111(f"ARIMA({p},{d},{q})", falha, series, series, passos,
                                     descarte, datas, avisos, False)
    return _resultado(datas, valores[descarte:], avisos, ordem=(p, d, q))


def projetar_sarima(
    dados_historicos: pd.DataFrame,
    num_periodos: int,
    config: dict,
    ano_base: int = None,
) -> pd.DataFrame:
    """SARIMA(p, d, q)(P, D, Q, s).

    config: p, d, q (1, 1, 1); P, D, Q (1, 1, 1); s (12);
    enforce_stationarity e enforce_invertibility (default **False**).

    ⚠️ Sazonalidade exige DOIS ciclos (R12): com menos de `2 × s` meses o
    SARIMA roda sem a parte sazonal e avisa.

    Cadeia de queda (R42): SARIMA → ARIMA(1,1,1) → média dos últimos 12 meses.
    """
    n = len(dados_historicos)
    if n < 12:
        raise ValueError("SARIMA requer pelo menos 12 meses de dados históricos")

    p = int(config.get('p', 1))
    d = int(config.get('d', 1))
    q = int(config.get('q', 1))
    P = int(config.get('P', 1))
    D = int(config.get('D', 1))
    Q = int(config.get('Q', 1))
    s = int(config.get('s', 12))
    enforce_stationarity = config.get('enforce_stationarity', False)
    enforce_invertibility = config.get('enforce_invertibility', False)

    avisos = []
    if (P or D or Q) and n < 2 * s:
        avisos.append(
            f"SARIMA sem componente sazonal: a sazonalidade exige {2 * s} "
            f"meses de histórico (encontrados {n}).")
        P = D = Q = 0
    ordem_sazonal = (P, D, Q, s) if (P or D or Q) else (0, 0, 0, 0)

    series = _serie_indexada(dados_historicos)
    passos, descarte, datas = _horizonte(dados_historicos, ano_base, num_periodos)
    if not HAS_STATSMODELS:
        falha = _FalhaAjuste("biblioteca do SARIMA indisponível ou com erro (statsmodels ausente)")
        return _queda_para_arima_111("SARIMA", falha, series, series, passos, descarte,
                                     datas, avisos, True)
    try:
        try:
            model = SARIMAX(
                series,
                order=(p, d, q),
                seasonal_order=ordem_sazonal,
                enforce_stationarity=enforce_stationarity,
                enforce_invertibility=enforce_invertibility,
            )
            with _sem_avisos_de_convergencia():
                fitted_model = model.fit(disp=False, maxiter=200)
            previsao = np.asarray(fitted_model.forecast(steps=passos), dtype=float)
        except Exception as exc:
            logger.warning("SARIMA: %s", exc)
            raise _FalhaAjuste("o otimizador não encontrou parâmetros válidos") from exc
        valores = _exigir_finito(previsao, "a previsão não é finita")
    except _FalhaAjuste as falha:
        return _queda_para_arima_111("SARIMA", falha, series, series, passos, descarte,
                                     datas, avisos, False)
    return _resultado(datas, valores[descarte:], avisos)


def projetar_regressao_multipla(
    num_periodos: int,
    config: dict,
    ano_base: int = None,
) -> pd.DataFrame:
    """
    Projeta valores usando Regressão Linear Múltipla com parâmetros fornecidos pelo usuário.
    
    Fórmula: Receita = α + β₁(Variável₁) + β₂(Variável₂) + ... + βₙ(Variávelₙ)
    
    Args:
        num_periodos: Número de meses a projetar
        config: Dicionário com:
            - alpha: intercepto (α)
            - parametros: List[Dict] com:
                - nome: nome da variável
                - coeficiente: valor do β
                - valores_projetados: List[float] com valores para cada mês
        ano_base: Ano base para projeção (opcional)
    
    Returns:
        DataFrame com colunas: data, valor_projetado
    """
    try:
        alpha = float(config.get('alpha', 0) or 0)
    except (ValueError, TypeError):
        alpha = 0
    
    parametros = config.get('parametros', [])
    
    # Se não há parâmetros mas há alpha, retornar alpha para todos os meses
    if not parametros and alpha == 0:
        raise ValueError("Regressão Linear requer intercepto ou pelo menos uma variável independente")
    
    # Calcular projeções mês a mês
    projecoes = []
    
    for mes in range(num_periodos):
        # Receita = α + Σ(βᵢ × Variávelᵢ)
        valor = alpha
        
        for param in parametros:
            try:
                coef = float(param.get('coeficiente', 0) or 0)
            except (ValueError, TypeError):
                coef = 0
            
            valores = param.get('valores_projetados', [])
            
            if mes < len(valores):
                try:
                    val = float(valores[mes] or 0)
                except (ValueError, TypeError):
                    val = 0
                valor += coef * val
            else:
                # Se não há valor projetado, usar o último disponível
                if valores:
                    try:
                        val = float(valores[-1] or 0)
                    except (ValueError, TypeError):
                        val = 0
                    valor += coef * val
        
        # Garantir valor não-negativo
        projecoes.append(max(valor, 0))
    
    # Criar DataFrame de resultado
    if ano_base:
        datas_futuras = _datas_do_ano_base(ano_base, num_periodos)
    else:
        data_base = relogio.hoje().replace(day=1)
        datas_futuras = [data_base + relativedelta(months=i) for i in range(num_periodos)]
    
    resultado = pd.DataFrame({
        'data': datas_futuras,
        'valor_projetado': projecoes
    })
    
    return resultado


def _projetar_ml(chave: str, nome: str, fabricar, dados_historicos: pd.DataFrame,
                 num_periodos: int, ano_base: int | None,
                 diagnosticar=None) -> pd.DataFrame:
    """Treino + previsão recursiva comuns a XGBoost e LightGBM (R19).

    Atributos pela origem única `feature_engineering.atributos_do_mes`: o
    treino nunca vê o próprio alvo e a defasagem k do mês previsto é o valor
    (observado ou previsto) de k meses antes dele. `fabricar(n_treino)` recebe
    o número de linhas de treino (complexidade proporcional à amostra — R25);
    `diagnosticar(modelo)` devolve um aviso de degradação ou `None`.
    """
    from .feature_engineering import atributos_do_mes, get_feature_columns, montar_treino
    from .validacao import RegraNegocioError

    n = len(dados_historicos)
    minimo = MINIMO_DE_MESES[chave]
    if n < minimo:
        raise RegraNegocioError(
            f"{nome} requer pelo menos {minimo} meses de dados históricos "
            f"(12 defasagens + 2 meses de treino); encontrados {n}")

    serie = dados_historicos.sort_values('data')
    passos, descarte, datas = _horizonte(dados_historicos, ano_base, num_periodos)
    avisos = []
    # Cadeia de queda (R42): biblioteca ausente, erro ou previsão não finita
    # → média dos últimos 12 meses, declarada
    # o `try` cobre SÓ a biblioteca (fabricar, treinar, prever): erro de
    # programação na montagem dos atributos não vira "biblioteca indisponível"
    X_train, y_train = montar_treino(dados_historicos)
    ultima = pd.Timestamp(pd.to_datetime(serie['data']).max())
    ultima = pd.Timestamp(ultima.year, ultima.month, 1)
    colunas = get_feature_columns()
    valores = [float(v) for v in serie['valor']]
    previstos: list[float] = []
    try:
        if fabricar is None:
            raise ImportError(f"{nome} não instalado")
        try:
            model = fabricar(len(y_train))
            model.fit(X_train, y_train)
            aviso = diagnosticar(model) if diagnosticar else None
        except Exception as exc:
            raise _FalhaAjuste(_causa_biblioteca(nome, exc)) from exc
        for k in range(passos):
            data_k = ultima + pd.DateOffset(months=k + 1)
            linha = atributos_do_mes(valores + previstos, data_k)
            X_pred = pd.DataFrame([linha])[colunas].replace([np.inf, -np.inf], 0).fillna(0)
            try:
                previsto = float(model.predict(X_pred)[0])
            except Exception as exc:
                raise _FalhaAjuste(_causa_biblioteca(nome, exc)) from exc
            if not np.isfinite(previsto):  # antes do piso: NaN não vira 0
                raise _FalhaAjuste(f"a previsão do {nome} não é finita")
            previstos.append(max(previsto, 0.0))
    except _FalhaAjuste as falha:
        logger.warning("%s: %s", nome, falha.causa)
        causa = falha.causa
    except ImportError as exc:
        causa = _causa_biblioteca(nome, exc)
    else:
        if aviso:
            logger.warning("%s", aviso)
            avisos.append(aviso)
        return _resultado(datas, previstos[descarte:], avisos)
    texto = f"{nome} não pôde ser calculado ({causa}); {MEDIA_12}"
    logger.warning("%s", texto)
    avisos.append(texto)
    return _resultado(datas, _media_12(serie['valor'], passos)[descarte:], avisos,
                      metodo_efetivo='MEDIA_HISTORICA', degradado=True)


def projetar_xgboost(
    dados_historicos: pd.DataFrame,
    num_periodos: int,
    config: dict,
    ano_base: int = None,
) -> pd.DataFrame:
    """XGBoost com previsão recursiva mês a mês.

    config: n_estimators (100), max_depth (6), learning_rate (0.1).
    """
    def _fabricar(_n_treino):
        return XGBRegressor(
            n_estimators=int(config.get('n_estimators', 100)),
            max_depth=int(config.get('max_depth', 6)),
            learning_rate=float(config.get('learning_rate', 0.1)),
            random_state=42,
            verbosity=0,
        )

    return _projetar_ml('XGBOOST', 'XGBoost', _fabricar if HAS_XGBOOST else None,
                        dados_historicos, num_periodos, ano_base)


def projetar_lightgbm(
    dados_historicos: pd.DataFrame,
    num_periodos: int,
    config: dict,
    ano_base: int = None,
) -> pd.DataFrame:
    """LightGBM com previsão recursiva mês a mês.

    config: n_estimators (100), max_depth (-1), learning_rate (0.1),
    num_leaves (31), min_child_samples (default proporcional à amostra).

    ⚠️ Mínimo por folha proporcional às linhas de treino (R25): com o default
    da biblioteca (20) e a janela de 3 anos (24 linhas), nenhuma divisão era
    possível — o modelo era uma árvore de UMA folha e previa a média do treino
    em todos os meses (medido: 217,50 constante numa série com tendência e
    sazonalidade). `max(3, n // 5)` levou o WMAPE da sonda de ~28% para ~12%;
    modelo que ainda assim não divide declara a degradação.
    """
    def _fabricar(n_treino):
        return LGBMRegressor(
            n_estimators=int(config.get('n_estimators', 100)),
            max_depth=int(config.get('max_depth', -1)),
            learning_rate=float(config.get('learning_rate', 0.1)),
            num_leaves=int(config.get('num_leaves', 31)),
            min_child_samples=int(config.get('min_child_samples',
                                             max(3, n_treino // 5))),
            random_state=42,
            verbosity=-1,
        )

    def _sem_divisoes(modelo):
        arvores = modelo.booster_.dump_model().get('tree_info', [])
        if all(arvore.get('num_leaves', 1) <= 1 for arvore in arvores):
            return ("LightGBM sem divisões (amostra pequena demais para o mínimo "
                    "por folha): a previsão é a média do treino")
        return None

    return _projetar_ml('LIGHTGBM', 'LightGBM', _fabricar if HAS_LIGHTGBM else None,
                        dados_historicos, num_periodos, ano_base, diagnosticar=_sem_divisoes)


# ==================== Expense Forecast Models ====================

def projetar_loa(
    num_periodos: int,
    config: dict,
    ano_base: int | None = None,
) -> pd.DataFrame:
    """
    Projeta despesas usando valores da LOA (Lei Orçamentária Anual).
    
    Args:
        num_periodos: Número de meses a projetar
        config: Dicionário com:
            - valores_mensais: List[float] com valores para cada mês
            - distribuicao: 'uniforme' ou 'especifica'
            - valor_anual: float (se distribuição uniforme)
    
    Returns:
        DataFrame com colunas: data, valor_projetado
    """
    distribuicao = config.get('distribuicao', 'uniforme')
    
    if distribuicao == 'uniforme':
        # Distribuir valor anual uniformemente
        valor_anual = config.get('valor_anual', 0)
        valor_mensal = valor_anual / 12
        projecoes = [valor_mensal] * num_periodos
    else:
        # Usar valores específicos fornecidos
        valores_mensais = config.get('valores_mensais', [])
        projecoes = []
        
        for mes in range(num_periodos):
            if mes < len(valores_mensais):
                projecoes.append(valores_mensais[mes])
            else:
                # Repetir padrão se necessário
                projecoes.append(valores_mensais[mes % len(valores_mensais)] if valores_mensais else 0)
    
    # Datas do ANO-BASE do cenário. O fallback no relógio é só para chamada
    # avulsa sem cenário: dentro do simulador, `date.today()` deslocava a
    # projeção um mês a cada mês corrido.
    if ano_base:
        datas_futuras = _datas_do_ano_base(ano_base, num_periodos)
    else:
        data_base = relogio.hoje().replace(day=1)
        datas_futuras = [data_base + relativedelta(months=i) for i in range(num_periodos)]
    
    resultado = pd.DataFrame({
        'data': datas_futuras,
        'valor_projetado': projecoes
    })
    
    return resultado


def projetar_media_historica(
    dados_historicos: pd.DataFrame,
    num_periodos: int,
    config: dict,
    ano_base: int = None,
) -> pd.DataFrame:
    """Média histórica, com ou sem perfil por mês do ano.

    config: periodo_meses (sem valor = a janela de treino inteira),
    fator_ajuste (1.0), considerar_sazonalidade (True). Datas pelo horizonte
    ancorado (R18).
    """
    # Período-base INFORMADO recorta nível e sazonalidade (R24 — a tela sempre
    # envia, default 12). Sem ele (backtest, marcação sem parâmetro) vale a
    # janela de treino inteira: a média de vários anos que esses chamadores
    # sempre usaram — o default 12 só afetava o nível sem sazonalidade.
    try:
        periodo_meses = int(config.get('periodo_meses') or len(dados_historicos) or 12)
    except (ValueError, TypeError):
        periodo_meses = len(dados_historicos) or 12

    # fator 0 é valor (R41: a validação o aceita) — o `or 1.0` antigo o trocava por 1
    fator = config.get('fator_ajuste')
    try:
        fator_ajuste = 1.0 if fator in (None, '') else float(fator)
    except (ValueError, TypeError):
        fator_ajuste = 1.0

    considerar_sazonalidade = config.get('considerar_sazonalidade', True)

    if len(dados_historicos) == 0:
        raise ValueError("Não há dados históricos disponíveis")

    df = dados_historicos.sort_values('data').copy()
    df_recente = df.tail(periodo_meses).copy()
    _, _, datas = _horizonte(df, ano_base, num_periodos)

    # ⚠️ O período-base vale para a sazonalidade também (R24): a média por mês
    # do ano era calculada sobre a série INTEIRA e `periodo_meses` só afetava o
    # nível sem sazonalidade — 24 meses de 100 + 12 de 300 com período-base 12
    # projetavam 166,67. Janela menor que 12 meses não tem sazonalidade.
    if considerar_sazonalidade and len(df_recente) >= 12:
        # Média por mês do ano (sazonalidade) — série regular: mês sem
        # movimento entra como zero na média (R18)
        df_recente['mes'] = pd.to_datetime(df_recente['data']).dt.month
        media_por_mes = df_recente.groupby('mes')['valor'].mean().to_dict()
        media_recente = df_recente['valor'].mean()
        projecoes = [media_por_mes.get(d.month, media_recente) * fator_ajuste
                     for d in datas]
    else:
        projecoes = [df_recente['valor'].mean() * fator_ajuste] * num_periodos

    return _resultado(datas, projecoes, [])


# ==================== Aggregated Historical Data ====================

def obter_dados_historicos_agregados(
    seq_qualificadores: list[int],
    data_inicio: date,
    data_fim: date,
    agregacao: str = 'mensal',
    hoje: date | None = None,
    perna: str | None = None,
) -> pd.DataFrame:
    """Série histórica SOMADA de vários qualificadores (com sinal), mês a mês
    e regular (R18), pela ORIGEM ÚNICA `serie_historica.serie_mensal` — raiz
    (R17) e correspondência entre exercícios (R31).

    R40: a série cobre o PERÍODO CARREGADO da perna na janela (do primeiro
    lançamento da perna ao último mês encerrado) — mês sem lançamento da
    rubrica dentro dele é ZERO, fora dele não existe. Rubrica sem nenhum
    valor ≠ 0 no período devolve série vazia (nunca treino só de zeros).

    `attrs` declara o que a série contém: `meses_estimados` (rateio de
    desdobramento), `pendencias` (desdobramento sem divisão cujos destinos não
    estão todos no conjunto) e `versao_de_para`. Só existe agregação mensal.
    """
    if agregacao != 'mensal':
        raise ValueError("A série de previsão é mensal")
    if not seq_qualificadores:
        return pd.DataFrame(columns=['data', 'valor'])
    serie = serie_mensal(list(seq_qualificadores), data_inicio, data_fim)
    perna = perna or perna_das_rubricas(seq_qualificadores)
    if perna is None:  # sem árvore (dado legado): regra antiga da rubrica
        mensal = pd.Series(
            {pd.Timestamp(ano, mes, 1): valor for (ano, mes), valor in serie.valores.items()},
            dtype=float)
        resultado = _regularizar(mensal, data_inicio, data_fim, hoje)
    else:
        resultado = _serie_no_periodo_carregado(serie.valores, perna, data_inicio,
                                                data_fim, hoje)
    resultado.attrs['meses_estimados'] = sorted(
        f"{ano}-{mes:02d}" for ano, mes in serie.estimados)
    resultado.attrs['pendencias'] = serie.pendencias
    resultado.attrs['versao_de_para'] = serie.versao
    return resultado


def _serie_no_periodo_carregado(valores: dict, perna: str, data_inicio: date,
                                data_fim: date, hoje: date | None) -> pd.DataFrame:
    """Série regular sobre o período carregado da perna (R40), recortada à
    janela [data_inicio, data_fim] pelo mês."""
    vazio = pd.DataFrame(columns=['data', 'valor'])
    periodo = periodo_carregado(perna, data_inicio.year, data_fim.year, hoje)
    if periodo is None:
        return vazio
    inicio = max(periodo.inicio, (data_inicio.year, data_inicio.month))
    fim = min(periodo.fim, (data_fim.year, data_fim.month))
    meses = [m for m in periodo.meses() if inicio <= m <= fim]
    pontos = [float(valores.get(m, 0.0)) for m in meses]
    if not any(pontos):
        return vazio
    return pd.DataFrame({'data': [pd.Timestamp(a, m, 1) for a, m in meses],
                         'valor': pontos})


def serie_de_treino(serie: pd.DataFrame, minimo: int) -> pd.DataFrame:
    """Zeros à esquerda (rubrica nova no meio da janela, R40 — porte da referência): o treino começa no primeiro mês
    com valor, SALVO se assim ficar abaixo do mínimo do modelo — aí usa a
    série inteira, zeros incluídos. Antes cortava sempre e a rubrica com 8
    meses de movimento numa perna com 3 anos de carga virava lacuna."""
    if not len(serie):
        return serie
    com_valor = serie['valor'].to_numpy() != 0
    primeiro = int(com_valor.argmax())
    if primeiro == 0 or len(serie) - primeiro < minimo:
        return serie
    recortada = serie.iloc[primeiro:].reset_index(drop=True)
    recortada.attrs = dict(serie.attrs)
    return recortada


def obter_serie_do_ano_base(seq_qualificadores: list[int], ano_base: int,
                            janela_anos: int, hoje: date | None = None,
                            minimo: int | None = None,
                            perna: str | None = None) -> pd.DataFrame:
    """ORIGEM ÚNICA da série de treino das três portas (rota avulsa, cenário
    por perna, método por qualificador): janela de 1º de janeiro (R18),
    série regular costurada pela raiz e em MAGNITUDE (R20).

    ⚠️ A magnitude é daqui, não das portas: os motores assumem série positiva
    (piso de não-negatividade em `_resultado`) e cada porta aplicava o próprio
    `abs()` — a rota avulsa não aplicava e projetava despesa ZERO. O valor do
    mês é o absoluto da SOMA com sinal (estorno reduz o mês).
    """
    inicio, fim = janela_do_ano_base(ano_base, janela_anos)
    serie = obter_dados_historicos_agregados(
        list(seq_qualificadores), inicio, fim, 'mensal', hoje, perna)
    if len(serie):
        attrs = dict(serie.attrs)
        serie = serie.copy()
        serie['valor'] = serie['valor'].abs()
        serie.attrs = attrs
    if minimo is not None:
        serie = serie_de_treino(serie, minimo)
    return serie


def obter_dados_historicos_por_qualificador(
    seq_qualificadores: list[int],
    data_inicio: date,
    data_fim: date,
) -> dict[int, pd.DataFrame]:
    """
    Obtém dados históricos separados por qualificador.
    
    Args:
        seq_qualificadores: Lista de IDs de qualificadores
        data_inicio: Data inicial do período
        data_fim: Data final do período
    
    Returns:
        Dicionário com seq_qualificador como chave e DataFrame como valor
    """
    resultado = {}
    for seq_q in seq_qualificadores:
        resultado[seq_q] = obter_dados_historicos(seq_q, data_inicio, data_fim)
    return resultado


# ==================== Memória da execução (previsao R42) ====================

def projetar_com_memoria(modelo: str, motor, dados: pd.DataFrame, num_periodos: int,
                         config: dict | None, ano_base: int | None) -> pd.DataFrame:
    """Projeção calculada UMA vez por execução (R42): mesma chave = mesmo
    modelo, configuração, horizonte, ano e série (datas e valores). Fora de
    `versao_fixada` não há memória. Devolve cópia com `attrs` copiados — os
    chamadores anexam `serie_info`/`degradacao`."""
    import copy
    import json as _json

    from .serie_historica import memoria_da_execucao

    memoria = memoria_da_execucao('projecoes')
    if memoria is None:
        return motor(dados, num_periodos, config or {}, ano_base)
    chave = (modelo, _json.dumps(config or {}, sort_keys=True, default=str), num_periodos,
             ano_base, tuple(pd.to_datetime(dados['data']).astype(str)) if len(dados) else (),
             tuple(float(v) for v in dados['valor']) if len(dados) else ())
    if chave not in memoria:
        memoria[chave] = motor(dados, num_periodos, config or {}, ano_base)
    guardada = memoria[chave]
    copia = guardada.copy()
    copia.attrs = copy.deepcopy(guardada.attrs)
    return copia


# ============ Validação da configuração dos modelos (previsao R41) ============

#: (campo, rótulo, mínimo, máximo) — rótulos e faixas da referência
_ORDEM_ARIMA = (
    ('p', 'p (ordem autorregressiva)', 0, 3),
    ('d', 'd (diferenciações)', 1, 2),
    ('q', 'q (ordem de médias móveis)', 0, 3),
)
_ORDEM_SAZONAL = (
    ('P', 'P (autorregressiva sazonal)', 0, 1),
    ('D', 'D (diferenciação sazonal)', 0, 1),
    ('Q', 'Q (médias móveis sazonal)', 0, 1),
)


def _numero_finito(valor) -> float | None:
    """float finito ou None (texto, NaN, infinito, booleano)."""
    import math

    if isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError, OverflowError):
        return None
    return numero if math.isfinite(numero) else None


def _inteiro_entre(config: dict, campo: str, rotulo: str, minimo: int, maximo: int) -> None:
    valor = config.get(campo)
    if valor in (None, ''):
        return
    numero = _numero_finito(valor)
    if numero is None or not numero.is_integer() or not minimo <= int(numero) <= maximo:
        raise RegraNegocioError(f"O campo {rotulo} deve estar entre {minimo} e {maximo}.")


def validar_parametros_do_modelo(modelo: str, config: dict | None) -> None:
    """Recusa configuração fora da faixa (R41, porte da referência). Valida no SERVIÇO: o parse da tela engole
    valor inválido em silêncio."""
    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise RegraNegocioError("A configuração do modelo deve ser um objeto com os parâmetros.")
    if modelo in ('ARIMA', 'SARIMA'):
        for campo, rotulo, minimo, maximo in _ORDEM_ARIMA:
            _inteiro_entre(config, campo, rotulo, minimo, maximo)
    if modelo == 'SARIMA':
        for campo, rotulo, minimo, maximo in _ORDEM_SAZONAL:
            _inteiro_entre(config, campo, rotulo, minimo, maximo)
    if modelo == 'MEDIA_HISTORICA':
        fator = config.get('fator_ajuste')
        if fator not in (None, ''):
            numero = _numero_finito(fator)
            if numero is None or numero < 0:
                raise RegraNegocioError(
                    "O fator de ajuste da média histórica não pode ser negativo.")
        periodo = config.get('periodo_meses')
        if periodo not in (None, ''):
            numero = _numero_finito(periodo)
            if numero is None or not numero.is_integer() or numero < 1:
                raise RegraNegocioError(
                    "O período-base da média histórica deve ter pelo menos 1 mês.")


# ==================== Despacho por modelo (previsao R14) ====================

def calcular_projecao(tipo_modelo: str, seq_qualificadores: list[int],
                      num_periodos: int, ano_base: int, config: dict,
                      anos_selecionados: list[int] | None = None):
    """Despacho ÚNICO modelo → (janela, mínimo, motor) — antes eram 160
    linhas na rota, com o bloco "busca histórico + valida mínimo" repetido
    seis vezes (achado A2). Dados insuficientes e modelo desconhecido são
    erro de NEGÓCIO, nunca 500.
    """
    config = config or {}
    validar_parametros_do_modelo(tipo_modelo, config)

    # modelo -> motor; janela em JANELA_EM_ANOS, mínimo em MINIMO_DE_MESES
    tabela = {
        'HOLT_WINTERS': projetar_holt_winters,
        'ARIMA': projetar_arima,
        'SARIMA': projetar_sarima,
        'MEDIA_HISTORICA': projetar_media_historica,
        'XGBOOST': projetar_xgboost,
        'LIGHTGBM': projetar_lightgbm,
    }

    if tipo_modelo in tabela:
        janela, motor = JANELA_EM_ANOS[tipo_modelo], tabela[tipo_modelo]
        minimo = MINIMO_DE_MESES[tipo_modelo]
        dados_hist = obter_serie_do_ano_base(
            seq_qualificadores, ano_base, janela,
            minimo=None if tipo_modelo == 'MEDIA_HISTORICA' else minimo)
        if len(dados_hist) < minimo:
            raise RegraNegocioError(
                f"Dados históricos insuficientes para {tipo_modelo}: "
                f"encontrados {len(dados_hist)} meses, mínimo {minimo}")
        resultado = motor(dados_hist, num_periodos, config, ano_base)
        # F10.2 (previsao R17): a projeção DECLARA com quanto treinou — série
        # curta indevida (raiz mal propagada) fica visível em vez de sumir no
        # resultado. Viaja em attrs, como 'degradacao' (R12).
        try:
            resultado.attrs['serie_info'] = {
                'pontos': int(len(dados_hist)),
                'meses_com_valor': int((dados_hist['valor'] != 0).sum()),
                'anos': sorted({d.year for d in dados_hist['data']}),
            }
        except Exception:  # attrs é cosmético — nunca derruba a projeção
            pass
        return resultado

    if tipo_modelo == 'REGRESSAO':
        return projetar_regressao_multipla(num_periodos, config, ano_base)

    if tipo_modelo in ('CRESCIMENTO_ANO', 'MEDIA_CRESCIMENTO'):
        from .formula_engine import (
            projetar_crescimento_ultimo_ano,
            projetar_media_crescimento_anos,
        )

        from .formula_engine import normalizar_crescimento

        cfg = normalizar_crescimento(
            tipo_modelo, {'mes_referencia': config.get('mes_referencia'),
                          'anos_referencia': anos_selecionados or []}, ano_base)
        mes_referencia = cfg.get('mes_referencia')
        anos = cfg['anos_referencia']
        # ano sem mês encerrado → SemMesEncerradoError (RegraNegocioError, R41)
        if tipo_modelo == 'CRESCIMENTO_ANO':
            return projetar_crescimento_ultimo_ano(
                seq_qualificadores=seq_qualificadores,
                ano_projecao=ano_base,
                ano_referencia=max(anos) if anos else ano_base - 1,
                mes_referencia=mes_referencia,
                num_periodos=num_periodos)
        return projetar_media_crescimento_anos(
            seq_qualificadores=seq_qualificadores,
            ano_projecao=ano_base,
            anos_referencia=anos,
            mes_referencia=mes_referencia,
            num_periodos=num_periodos)

    raise RegraNegocioError(
        f"Modelo '{tipo_modelo}' não suportado para cálculo automático")
