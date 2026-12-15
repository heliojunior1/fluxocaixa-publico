import os

from fastapi.templating import Jinja2Templates

from ..config import BASE_DIR, modo_demo
from ..utils import format_currency
from ..utils.formatters import reais
from .safe_router import SafeAPIRouter, handle_exceptions

# Shared router and templates object used by the route modules
router = SafeAPIRouter()
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, 'templates'))
templates.env.filters['format_currency'] = format_currency
# R$ exato, sem abreviar (colchão de liquidez, avisos)
templates.env.filters['reais'] = reais

# Global, e não contexto por rota: o aviso de demo aparece no login (rota
# pública) e no layout base (todas as demais) — passar pela mão em cada
# TemplateResponse seria esquecido na primeira rota nova.
templates.env.globals['modo_demo'] = modo_demo


def _tem_permissao(request, cod_permissao: str) -> bool:
    """Helper Jinja: esconde ações sem permissão (conveniência de UI —
    a proteção efetiva é a dependency `requer` na rota)."""
    from ..auth.permissoes import permissoes_do_request

    try:
        return cod_permissao in permissoes_do_request(request)
    except Exception:
        return False


templates.env.globals['tem_permissao'] = _tem_permissao


def _fundos_pendentes(request) -> int:
    """Contador de fundos pendentes de revisão — só para quem aprova.

    Memoizado em request.state; 0 sem fundo.aprovar (não vaza contagem)."""
    cache = getattr(request.state, 'fundos_pendentes', None)
    if cache is not None:
        return cache
    total = 0
    if _tem_permissao(request, 'fundo.aprovar'):
        from ..services.fundo_service import contar_pendentes
        total = contar_pendentes()
    request.state.fundos_pendentes = total
    return total


templates.env.globals['fundos_pendentes'] = _fundos_pendentes


def _reconstrucoes_em_andamento(request) -> list:
    """automacao R55: exercícios em reconstrução, para o aviso global (só
    com usuário logado; memoizado no request)."""
    cache = getattr(request.state, 'reconstrucoes', None)
    if cache is not None:
        return cache
    resultado = []
    if 'session' in request.scope and request.session.get('seq_usuario'):
        from ..services.processamento_service import reconstrucoes_em_andamento
        try:
            resultado = reconstrucoes_em_andamento()
        except Exception:  # aviso informativo nunca derruba a tela
            import logging

            from ..models.base import db
            db.session.rollback()
            logging.getLogger(__name__).exception("Falha ao consultar reconstruções em andamento")
    request.state.reconstrucoes = resultado
    return resultado


templates.env.globals['reconstrucoes_em_andamento'] = _reconstrucoes_em_andamento


def _faixa_versao_dfc(seq_simulador_cenario, request=None) -> dict | None:
    """previsao R50: estado da faixa "versão lida pelo DFC" do cenário,
    memoizado no request (a rota do histórico reaproveita a versão lida)."""
    if not seq_simulador_cenario:
        return None
    cache = getattr(request.state, 'faixas_dfc', None) if request is not None else None
    if cache is not None and seq_simulador_cenario in cache:
        return cache[seq_simulador_cenario]
    from ..services.projecao_versao_service import faixa_versao_dfc

    faixa = faixa_versao_dfc(int(seq_simulador_cenario))
    if request is not None:
        if cache is None:
            cache = request.state.faixas_dfc = {}
        cache[seq_simulador_cenario] = faixa
    return faixa


templates.env.globals['faixa_versao_dfc'] = _faixa_versao_dfc

# Import routes so they register themselves with the router
from . import (  # noqa: E402, F401 - import de efeito colateral, DEPOIS do router
    alertas,
    base,
    classificacao_contas,
    contas_bancarias,
    extracao,
    feriados,
    fila_documentos,
    lotes_documento,
    naturezas_rubrica,
    regras_obrigacao,
    fontes_recurso,
    formulas,
    fundos,
    importacao,
    importacao_lote,
    liberacoes,
    loa,
    mapeamentos,
    orcamento,
    orgaos,
    painel_programacao,
    pagamentos,
    posicao_contabil,
    correspondencias,
    exercicios,
    previsao_qualificador,
    processamento,
    programacao,
    qualificadores,
    relatorios,
    reparticao_fonte,
    remessa,
    repasses,
    reservas,
    saldos_bancarios,
    simulacao_desembolso,
    simulador_cenarios,
    termos_regra,
    filtros_regra,
    transferencias,
)

__all__ = ['handle_exceptions', 'router', 'templates']
