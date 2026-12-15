"""Backtest agendado em segundo plano (previsao R44, CH-37a).

Porte da implementação de referência: o pedido grava a execução PENDENTE e uma FILA ÚNICA (um
trabalhador, até 20 pendentes/em execução) a calcula fora da requisição. A
execução guarda o resultado inteiro (a tela reabre ranking, intra-ano e
gráfico) e TODOS os candidatos por rubrica — o motivo de quem não foi
escolhido é calculado na leitura (`motivo`).

⚠️ Premissa: processo único — a fila e o "uma por vez" são por processo.
⚠️ Testes injetam `ExecutorSincrono` (`definir_executor`): a tarefa roda na
própria thread do teste, sem `SessionLocal.remove()`.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from ..models.backtest_execucao import (
    CONCLUIDA, EM_EXECUCAO, ERRO, PENDENTE, SITUACOES, BacktestCandidato, BacktestRodada,
)
from ..models.base import db
from ..utils import relogio
from .validacao import RegraNegocioError

logger = logging.getLogger(__name__)

CAPACIDADE_FILA = 20
MAX_ANOS_TESTE = 5
LIMITE_MENSAGEM = 4000
ULTIMAS = 50

MSG_PERNA = "Informe a perna do backtest: receita (C) ou despesa (D)."
MSG_SEM_ANO = "Informe ao menos um ano de teste."
MSG_MAX_ANOS = f"Informe no máximo {MAX_ANOS_TESTE} anos de teste."
MSG_ANO_ABERTO = ("O ano de teste {ano} ainda não tem mês encerrado (último mês encerrado: "
                  "{mes:02d}/{ano_ultimo}).")
MSG_METODO = ("O método {metodo} não entra no backtest: só os métodos que projetam o ano a "
              "partir da série (MEDIA_HISTORICA, HOLT_WINTERS, ARIMA, SARIMA, XGBOOST e LIGHTGBM).")
MSG_FILA_CHEIA = "Há backtests demais na fila; tente de novo quando algum terminar."
MSG_FILA_CHEIA_EXECUCAO = "Fila do backtest cheia: o pedido não foi agendado."
MSG_INTERROMPIDA = "Execução interrompida pelo reinício do servidor: peça o backtest de novo."
MSG_FALHA = "Falha inesperada no backtest; consulte o suporte (execução {seq})."
MSG_NAO_ENCONTRADA = "Execução de backtest não encontrada."
MSG_NAO_CONCLUIDA = "A execução de backtest {seq} não está concluída ({situacao})."
MSG_AGENDADO = "Backtest agendado: acompanhe a situação da execução {seq}."
MSG_PERNA_METODO = "O modelo de previsão {metodo} não se aplica à perna de {perna}."
MSG_SEM_RUBRICA = ("Backtest concluído sem rubrica medida: nenhuma folha da perna tem série e "
                   "realizado para os anos de teste.")
MSG_QUALIFICADORES = "Qualificadores inválidos."
MSG_TREINO = "Ano de treino ({treino}) deve ser anterior ao ano de teste ({teste})"
ANO_MINIMO = 1900
# previsao R52: cota de execuções ativas por pessoa e janela máxima do treino
MAX_ATIVAS_POR_PESSOA = 2
MAX_ANOS_HISTORICO = 20
MSG_COTA = f"Você já tem {MAX_ATIVAS_POR_PESSOA} backtests na fila; aguarde um terminar."
MSG_TREINO_FORA = "O histórico de treino deve começar entre {ano_min} e {ano_max}."
MSG_JANELA_TESTE = (f"Os anos de teste e o histórico de treino devem caber em "
                    f"{MAX_ANOS_HISTORICO} anos (a partir de {ANO_MINIMO}).")
MSG_TREINO_INTEIROS = "Informe os anos de treino como números inteiros."


def _anos_inteiros(brutos, mensagem: str) -> list[int]:
    """Lista de anos inteiros: recusa não lista, booleano, fração e número
    que não cabe (`1e400` chega pelo JSON)."""
    if brutos is None:
        return []
    if not isinstance(brutos, (list, tuple)):
        raise RegraNegocioError(mensagem)
    anos = set()
    for bruto in brutos:
        if isinstance(bruto, bool):
            raise RegraNegocioError(mensagem)
        try:
            if isinstance(bruto, float) and not bruto.is_integer():
                raise ValueError
            anos.add(int(bruto))
        except (TypeError, ValueError, OverflowError):
            raise RegraNegocioError(mensagem) from None
    return sorted(anos)
#: teto das métricas gravadas (Numeric(18,6)): WMAPE astronômico de realizado
#: em centavos satura em vez de derrubar a execução
LIMITE_METRICA = 999_999_999_999.0

_trava = threading.Lock()


class ExecutorSincrono:
    """Roda a tarefa na hora, na thread de quem pediu (testes)."""

    sincrono = True

    def submit(self, funcao, *args):
        funcao(*args)


class _ExecutorFila:
    """Um trabalhador (threads `backtest-N`): uma execução por vez."""

    sincrono = False

    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='backtest')

    def submit(self, funcao, *args):
        return self._pool.submit(funcao, *args)

    def desligar(self):
        # não drena a fila: as pendentes viram órfãs na próxima subida
        self._pool.shutdown(wait=False, cancel_futures=True)


_executor = None


def definir_executor(executor) -> None:
    """Injeta o executor (testes: `ExecutorSincrono()`; None volta ao padrão)."""
    global _executor
    _executor = executor


def _executor_atual():
    global _executor
    if _executor is None:
        _executor = _ExecutorFila()
    return _executor


def desligar() -> None:
    """Desligamento do servidor: a fila para sem calcular as pendentes."""
    global _executor
    if _executor is not None and hasattr(_executor, 'desligar'):
        _executor.desligar()
        _executor = None


# --------------------------------------------------------------- validação

def validar_pedido(dados: dict, hoje: date | None = None) -> dict:
    """Parâmetros normalizados do pedido (R44) — mensagens da referência.
    Anos de treino continuam como INÍCIO opcional do histórico (público)."""
    from .backtest_service import MES_REFERENCIA_PADRAO, METODOS_INTRA_ANO, MODELOS_DISPONIVEIS

    dados = dados or {}
    perna = str(dados.get('perna') or '').strip().upper()
    perna = {'RECEITA': 'C', 'DESPESA': 'D'}.get(perna, perna)
    if perna not in ('C', 'D'):
        raise RegraNegocioError(MSG_PERNA)
    brutos = dados.get('anos_teste')
    if brutos is not None and not isinstance(brutos, (list, tuple)):
        raise RegraNegocioError(MSG_SEM_ANO)
    anos = _anos_inteiros(brutos, MSG_SEM_ANO)
    if not anos or anos[0] < ANO_MINIMO:
        raise RegraNegocioError(MSG_SEM_ANO)
    if len(anos) > MAX_ANOS_TESTE:
        raise RegraNegocioError(MSG_MAX_ANOS)
    hoje = hoje or relogio.hoje()
    ultimo_ano, ultimo_mes = relogio.ultimo_mes_encerrado(hoje)
    for ano in anos:
        if ano > ultimo_ano:
            raise RegraNegocioError(MSG_ANO_ABERTO.format(ano=ano, mes=ultimo_mes,
                                                          ano_ultimo=ultimo_ano))
    from .metodo_qualificador_service import MODELO, pernas_do_metodo

    permitidos = list(MODELOS_DISPONIVEIS) + list(METODOS_INTRA_ANO)
    nome_perna = 'receita' if perna == 'C' else 'despesa'

    def _da_perna(metodo):
        return perna in pernas_do_metodo(MODELO, {'modelo': metodo})

    from .catalogo_metodos_service import MSG_INATIVO, ativo, siglas_ativas

    ativas = siglas_ativas()  # uma consulta por pedido
    informados = [str(m) for m in (dados.get('modelos') or [])]
    for metodo in informados:
        if metodo not in permitidos:
            raise RegraNegocioError(MSG_METODO.format(metodo=metodo))
        if not _da_perna(metodo):
            # a tela de métodos não aceitaria a recomendação (R2): recusa no pedido
            raise RegraNegocioError(MSG_PERNA_METODO.format(metodo=metodo, perna=nome_perna))
        if not ativo(metodo, ativas):  # R45, como a referência
            raise RegraNegocioError(MSG_INATIVO.format(sigla=metodo))
    metodos = informados or [m for m in MODELOS_DISPONIVEIS if _da_perna(m) and ativo(m, ativas)]
    if not metodos:
        raise RegraNegocioError("Nenhum modelo válido selecionado")
    treino = _anos_inteiros(dados.get('anos_treino'), MSG_TREINO_INTEIROS)
    if treino and treino[-1] >= anos[0]:
        raise RegraNegocioError(MSG_TREINO.format(treino=treino[-1], teste=anos[0]))
    # previsao R52: a origem móvel treina de `inicio` até T−1 para CADA ano de
    # teste — o teto vale sobre o ÚLTIMO, senão anos espalhados o contornam
    piso = max(ANO_MINIMO, anos[-1] - MAX_ANOS_HISTORICO)
    if anos[0] <= piso:
        raise RegraNegocioError(MSG_JANELA_TESTE)
    if treino and treino[0] < piso:
        raise RegraNegocioError(MSG_TREINO_FORA.format(ano_min=piso, ano_max=anos[0] - 1))
    inicio = treino[0] if treino else max(piso, anos[0] - 5)
    try:
        mes_referencia = int(dados.get('mes_referencia') or MES_REFERENCIA_PADRAO)
    except (TypeError, ValueError):
        raise RegraNegocioError("O mês de referência da reprojeção intra-ano deve estar entre 1 e 11")
    if not 1 <= mes_referencia <= 11:
        raise RegraNegocioError("O mês de referência da reprojeção intra-ano deve estar entre 1 e 11")
    brutos_q = dados.get('qualificadores_ids')
    if brutos_q is not None and not isinstance(brutos_q, (list, tuple)):
        raise RegraNegocioError(MSG_QUALIFICADORES)
    try:
        quals = [int(q) for q in brutos_q or []] or None
    except (TypeError, ValueError, OverflowError):
        raise RegraNegocioError(MSG_QUALIFICADORES)
    return {'perna': perna, 'anos_teste': anos, 'inicio_historico': inicio,
            'modelos': list(dict.fromkeys(metodos)), 'mes_referencia': mes_referencia,
            'qualificadores_ids': quals, 'data_corte': hoje.isoformat()}


# -------------------------------------------------------------- agendamento

def agendar(dados: dict, cod_pessoa: int | None = None) -> BacktestRodada:
    """Grava a execução PENDENTE e a entrega à fila. Fila cheia (20
    pendentes/em execução) recusa o pedido."""
    parametros = validar_pedido(dados)
    with _trava:
        ativos = BacktestRodada.query.filter(
            BacktestRodada.cod_situacao.in_((PENDENTE, EM_EXECUCAO))).count()
        if ativos >= CAPACIDADE_FILA:
            raise RegraNegocioError(MSG_FILA_CHEIA)
        if cod_pessoa is not None and BacktestRodada.query.filter(
                BacktestRodada.cod_situacao.in_((PENDENTE, EM_EXECUCAO)),
                BacktestRodada.cod_pessoa_inclusao == cod_pessoa).count() >= MAX_ATIVAS_POR_PESSOA:
            raise RegraNegocioError(MSG_COTA)
        execucao = BacktestRodada(
            cod_situacao=PENDENTE, cod_tipo_lancamento=parametros['perna'],
            txt_parametro=json.dumps(parametros), dat_inclusao=relogio.agora(),
            cod_pessoa_inclusao=cod_pessoa)
        db.session.add(execucao)
        db.session.commit()
    seq = execucao.seq_backtest_execucao
    try:
        _executor_atual().submit(executar, seq)
    except RuntimeError:  # executor desligado/saturado: o pedido não foi agendado
        _marcar_erro(seq, MSG_FILA_CHEIA_EXECUCAO)
        raise RegraNegocioError(MSG_FILA_CHEIA)
    db.session.refresh(execucao)
    return execucao


def _marcar_erro(seq: int, mensagem: str, so_em_execucao: bool = False) -> None:
    execucao = db.session.get(BacktestRodada, seq)
    if execucao is None or (so_em_execucao and execucao.cod_situacao != EM_EXECUCAO):
        return
    execucao.cod_situacao = ERRO
    execucao.dsc_mensagem = mensagem[:LIMITE_MENSAGEM]
    execucao.dat_fim = relogio.agora()
    db.session.commit()


def executar(seq: int) -> None:
    """Corpo da tarefa: marca EM EXECUÇÃO, calcula (só leitura) e grava
    candidatos + CONCLUÍDA num commit — SÓ se a execução ainda estiver em
    execução (a subida de outro processo pode tê-la marcado como órfã). Em
    falha: ERRO com a mensagem de NEGÓCIO ou a genérica. Na thread da fila,
    solta a sessão ao fim."""
    from .backtest_service import MSG_SEM_FOLHA, executar_backtest

    sincrono = getattr(_executor_atual(), 'sincrono', False)
    inicio = time.monotonic()
    try:
        execucao = db.session.get(BacktestRodada, seq)
        if execucao is None or execucao.cod_situacao != PENDENTE:
            return
        execucao.cod_situacao = EM_EXECUCAO
        execucao.dat_inicio = relogio.agora()
        db.session.commit()
        p = json.loads(execucao.txt_parametro)
        try:
            resultado = executar_backtest(
                anos_treino=[p['inicio_historico']], anos_teste=p['anos_teste'],
                modelos=p['modelos'], qualificadores_ids=p.get('qualificadores_ids'),
                mes_referencia=p['mes_referencia'],
                hoje=date.fromisoformat(p['data_corte']), perna=p['perna'])
        except RegraNegocioError as exc:
            db.session.rollback()
            if str(exc) == MSG_SEM_FOLHA:  # como a referência: conclui sem rubrica
                _concluir(seq, {'resultados_filho': [], 'resultados_pai': []}, p, inicio)
            else:
                _marcar_erro(seq, str(exc))
            return
        # encerra a transação de LEITURA do cálculo antes de gravar (PostgreSQL
        # não fica "idle in transaction" durante minutos)
        db.session.rollback()
        _concluir(seq, resultado, p, inicio)
    except Exception:
        logger.exception("Backtest %s: falha inesperada", seq)
        db.session.rollback()
        try:
            _marcar_erro(seq, MSG_FALHA.format(seq=seq), so_em_execucao=True)
        except Exception:  # nunca derruba a fila
            logger.exception("Backtest %s: não foi possível registrar o erro", seq)
    finally:
        if not sincrono:
            db.session.remove() if hasattr(db.session, 'remove') else None


def _concluir(seq: int, resultado: dict, parametros: dict, inicio: float) -> None:
    """Grava candidatos + CONCLUÍDA num commit, condicionado à execução
    ainda estar EM EXECUÇÃO; senão descarta o cálculo."""
    atualizadas = (BacktestRodada.query
                   .filter_by(seq_backtest_execucao=seq, cod_situacao=EM_EXECUCAO)
                   .update({'cod_situacao': CONCLUIDA, 'dat_fim': relogio.agora(),
                            'txt_resultado': json.dumps(resultado, default=str)},
                           synchronize_session=False))
    if not atualizadas:
        db.session.rollback()
        logger.warning("Backtest %s: não está mais em execução — resultado descartado", seq)
        return
    execucao = db.session.get(BacktestRodada, seq)
    quantidade = _gravar_candidatos(execucao, resultado, parametros)
    execucao.dsc_mensagem = _resumo(resultado, quantidade, time.monotonic() - inicio)
    db.session.commit()


def _anos_degradados(degradacoes) -> list[int]:
    anos = set()
    for texto in degradacoes or []:
        cabeca = str(texto).split(':', 1)[0].strip()
        if cabeca.isdigit():
            anos.add(int(cabeca))
    return sorted(anos)


def _gravar_candidatos(execucao, resultado: dict, parametros: dict) -> int:
    """Uma linha por rubrica (folha e nó) × modelo pedido — inclusive o não
    medido (métricas nulas): o motivo "sem medida" precisa da linha."""
    from ..models import Qualificador
    from .backtest_service import MODELOS_DISPONIVEIS

    modelos = [m for m in parametros['modelos'] if m in MODELOS_DISPONIVEIS]
    linhas = 0
    for grupo, folha in ((resultado.get('resultados_filho') or [], True),
                         (resultado.get('resultados_pai') or [], False)):
        for rubrica in grupo:
            seq = rubrica.get('seq_qualificador')
            qualificador = db.session.get(Qualificador, seq) if seq else None
            for modelo in modelos:
                dados = (rubrica.get('modelos') or {}).get(modelo) or {}
                detalhes = dados.get('detalhes_por_ano') or []
                anos = (sorted(d['ano_teste'] for d in detalhes) if detalhes
                        else sorted(dados.get('anos') or []))
                db.session.add(BacktestCandidato(
                    seq_backtest_execucao=execucao.seq_backtest_execucao,
                    seq_qualificador=seq,
                    cod_rubrica_raiz=(qualificador.cod_rubrica_raiz or seq) if qualificador else seq,
                    num_qualificador=rubrica.get('num_qualificador'),
                    ind_folha='S' if folha else 'N', cod_modelo=modelo,
                    val_wmape=_saturar(dados.get('wmape')), val_mape=_saturar(dados.get('mape')),
                    val_bias=_saturar(dados.get('bias')), val_mae=_saturar(dados.get('mae')),
                    txt_anos=json.dumps({'anos': anos, 'medidos': dados.get('anos_medidos', len(anos))
                                         if dados else 0,
                                         'degradados': _anos_degradados(dados.get('degradacoes'))}),
                    ind_recomendado='S' if rubrica.get('melhor_modelo') == modelo else 'N'))
                linhas += 1
    return linhas


def _saturar(valor):
    if valor is None:
        return None
    return max(-LIMITE_METRICA, min(LIMITE_METRICA, float(valor)))


def _resumo(resultado: dict, quantidade: int, segundos: float) -> str:
    folhas = resultado.get('resultados_filho') or []
    if not folhas:
        return MSG_SEM_RUBRICA
    nos = resultado.get('resultados_pai') or []
    recomendadas = sum(1 for f in folhas if f.get('melhor_modelo'))
    return (f"Backtest concluído: {len(folhas)} folha(s) e {len(nos)} nó(s) avaliados, "
            f"{recomendadas} folha(s) com recomendação, {quantidade} resultado(s) gravados "
            f"em {round(segundos)} s.")


def encerrar_orfas() -> int:
    """Na subida: pendentes e em execução viram ERRO (o processo que as
    calculava morreu). Nunca impede a subida."""
    try:
        orfas = BacktestRodada.query.filter(
            BacktestRodada.cod_situacao.in_((PENDENTE, EM_EXECUCAO))).all()
        for execucao in orfas:
            execucao.cod_situacao = ERRO
            execucao.dsc_mensagem = MSG_INTERROMPIDA
            execucao.dat_fim = relogio.agora()
        db.session.commit()
        return len(orfas)
    except Exception:
        logger.exception("Backtest: não foi possível encerrar as execuções órfãs")
        db.session.rollback()
        return 0


# ----------------------------------------------------------------- consulta

def motivo(candidato: dict, total_anos: int) -> str | None:
    """Por que o candidato não foi escolhido, nesta
    precedência: degradado → sem medida → cobertura parcial. None se
    recomendado ou sem motivo."""
    if candidato.get('recomendado'):
        return None
    anos = candidato.get('anos') or {}
    if anos.get('degradados'):
        return "degradado em " + ", ".join(str(a) for a in anos['degradados'])
    if candidato.get('wmape') is None and candidato.get('mae') is None:
        return "sem medida nos anos de teste"
    medidos = anos.get('medidos') or len(anos.get('anos') or [])
    if medidos < total_anos:
        return f"avaliado em {medidos} de {total_anos} anos"
    return None


def _cobertura_maxima(candidatos: list[dict]) -> int:
    """Maior cobertura entre os ELEGÍVEIS da rubrica (sem degradação e
    medidos) — a régua do "avaliado em N de M"."""
    coberturas = [(c['anos'] or {}).get('medidos') or len((c['anos'] or {}).get('anos') or [])
                  for c in candidatos
                  if not (c['anos'] or {}).get('degradados')
                  and (c['wmape'] is not None or c['mae'] is not None)]
    return max(coberturas, default=0)


def _num(valor):
    return None if valor is None else float(valor)


def _resumo_execucao(e: BacktestRodada) -> dict:
    parametros = json.loads(e.txt_parametro or '{}')
    return {
        'seq_backtest_execucao': e.seq_backtest_execucao,
        'situacao': e.cod_situacao, 'rotulo_situacao': SITUACOES.get(e.cod_situacao),
        'perna': e.cod_tipo_lancamento, 'parametros': parametros,
        'mensagem': e.dsc_mensagem,
        'dat_inclusao': e.dat_inclusao.isoformat() if e.dat_inclusao else None,
        'dat_inicio': e.dat_inicio.isoformat() if e.dat_inicio else None,
        'dat_fim': e.dat_fim.isoformat() if e.dat_fim else None,
    }


def listar(limite: int = ULTIMAS) -> list[dict]:
    """As últimas execuções, sem o resultado (coluna pesada fica de fora)."""
    from sqlalchemy.orm import defer

    execucoes = (BacktestRodada.query.options(defer(BacktestRodada.txt_resultado))
                 .order_by(BacktestRodada.seq_backtest_execucao.desc()).limit(limite).all())
    return [_resumo_execucao(e) for e in execucoes]


def resumo(seq: int) -> dict:
    """Situação da execução, sem resultado nem candidatos (acompanhamento)."""
    from sqlalchemy.orm import defer

    execucao = (BacktestRodada.query.options(defer(BacktestRodada.txt_resultado))
                .filter_by(seq_backtest_execucao=seq).first() if seq else None)
    if execucao is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADA)
    return _resumo_execucao(execucao)


def detalhar(seq: int) -> dict:
    execucao = db.session.get(BacktestRodada, seq) if seq else None
    if execucao is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADA)
    saida = _resumo_execucao(execucao)
    candidatos = []
    for c in (BacktestCandidato.query.filter_by(seq_backtest_execucao=seq)
              .order_by(BacktestCandidato.ind_folha.desc(), BacktestCandidato.num_qualificador,
                        BacktestCandidato.cod_modelo).all()):
        item = {'seq_qualificador': c.seq_qualificador, 'num_qualificador': c.num_qualificador,
                'folha': c.ind_folha == 'S', 'modelo': c.cod_modelo,
                'wmape': _num(c.val_wmape), 'mape': _num(c.val_mape), 'bias': _num(c.val_bias),
                'mae': _num(c.val_mae), 'anos': json.loads(c.txt_anos or '{}'),
                'recomendado': c.ind_recomendado == 'S'}
        candidatos.append(item)
    por_rubrica: dict = {}
    for item in candidatos:
        por_rubrica.setdefault((item['seq_qualificador'], item['folha']), []).append(item)
    for itens in por_rubrica.values():
        cobertura = _cobertura_maxima(itens)
        for item in itens:
            item['motivo'] = motivo(item, cobertura)
    saida['candidatos'] = candidatos
    saida['resultado'] = json.loads(execucao.txt_resultado) if execucao.txt_resultado else None
    return saida


def recomendacoes_da_execucao(seq: int) -> dict[int, dict]:
    """{seq_qualificador: {modelo, wmape, ...}} das FOLHAS recomendadas numa
    execução (nós ficam de fora: a marcação de modelo é por folha)."""
    saida: dict[int, dict] = {}
    for c in BacktestCandidato.query.filter_by(seq_backtest_execucao=seq, ind_folha='S',
                                               ind_recomendado='S').all():
        saida[c.seq_qualificador] = {
            'modelo': c.cod_modelo, 'wmape': _num(c.val_wmape), 'mape': _num(c.val_mape),
            'bias': _num(c.val_bias), 'seq_backtest_execucao': seq}
    return saida


def recomendacoes_da_fonte(seq: int | None = None) -> dict[int, dict]:
    """R46: a fonte das recomendações da tela de métodos. Sem execução
    escolhida, a avaliação concluída mais recente de cada folha (R44); com
    uma, só ela, que precisa existir e estar concluída."""
    if seq is None:
        return recomendacoes_da_ultima_execucao()
    execucao = db.session.get(BacktestRodada, seq)
    if execucao is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADA)
    if execucao.cod_situacao != CONCLUIDA:
        raise RegraNegocioError(MSG_NAO_CONCLUIDA.format(
            seq=seq, situacao=SITUACOES.get(execucao.cod_situacao, execucao.cod_situacao)))
    return recomendacoes_da_execucao(seq)


def execucoes_concluidas(limite: int = ULTIMAS) -> list[dict]:
    """As últimas execuções concluídas, para escolher a fonte (R46)."""
    from sqlalchemy.orm import defer

    execucoes = (BacktestRodada.query.options(defer(BacktestRodada.txt_resultado))
                 .filter_by(cod_situacao=CONCLUIDA)
                 .order_by(BacktestRodada.seq_backtest_execucao.desc()).limit(limite).all())
    return [_resumo_execucao(e) for e in execucoes]


def recomendacoes_da_ultima_execucao(perna: str | None = None) -> dict[int, dict]:
    """Por FOLHA, a recomendação da execução concluída MAIS RECENTE que a
    avaliou (das duas pernas, ou só da pedida). Uma execução exploratória de
    uma rubrica atualiza só ela; uma só de crescimento (sem candidatos) não
    apaga nada; se a avaliação mais recente da folha não recomendou, ela fica
    sem sugestão."""
    consulta = (db.session.query(BacktestCandidato, BacktestRodada.seq_backtest_execucao)
                .join(BacktestRodada, BacktestRodada.seq_backtest_execucao
                      == BacktestCandidato.seq_backtest_execucao)
                .filter(BacktestRodada.cod_situacao == CONCLUIDA,
                        BacktestCandidato.ind_folha == 'S'))
    if perna:
        consulta = consulta.filter(BacktestRodada.cod_tipo_lancamento == perna)
    saida: dict[int, dict] = {}
    vistas: dict[int, int] = {}
    for c, seq in consulta.order_by(BacktestRodada.seq_backtest_execucao.desc()).all():
        avaliada_em = vistas.setdefault(c.seq_qualificador, seq)
        if avaliada_em == seq and c.ind_recomendado == 'S':
            saida[c.seq_qualificador] = {
                'modelo': c.cod_modelo, 'wmape': _num(c.val_wmape), 'mape': _num(c.val_mape),
                'bias': _num(c.val_bias), 'seq_backtest_execucao': seq}
    return saida
