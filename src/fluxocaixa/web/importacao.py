"""Rotas do fluxo de pré-processamento de importações (spec importacao-arquivos).

Uma tela de preview genérica serve os três tipos. As rotas de confirmar/
descartar exigem a permissão do TIPO do preview.
"""
from ..services.validacao import RegraNegocioError
from fastapi import Form, Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import permissoes_do_request
from ..services.preprocessamento import confirmar, descartar, obter_preview
from . import handle_exceptions, router, templates

# tipo de importação -> (permissão exigida, rota de retorno)
_TIPOS = {
    "saldos": ("saldo_bancario.importar", "/saldos-bancarios"),
    "lancamentos": ("lancamento.importar", "/saldos"),
    "loa": ("loa.importar", "/loa"),
    "fontes_recurso": ("fonte_recurso.importar", "/fontes-recurso"),
    "programacao": ("programacao.importar", "/desembolso/programacao"),
    "dotacao": ("dotacao.importar", "/orcamento/dotacoes"),
    "repasse": ("repasse.importar", "/programacao-financeira/repasses"),
    "feriados": ("feriado.importar", "/feriados"),
    "execucao": ("execucao_orcamentaria.importar", "/orcamento/execucao"),
    "disponibilidade_contabil": ("disponibilidade_contabil.importar", "/fontes-recurso/conciliacao"),
    "posicao_contabil": ("posicao_contabil.importar", "/posicao-contabil"),
    # Retorno real vem do contexto do preview (a tela do cenário importado)
    "previsao_setorial": ("previsao.alterar", "/simulador"),
}


def _retorno(preview) -> str:
    """Rota de retorno: a do contexto do preview (gravada pela rota que o
    criou, nunca pelo cliente) ou a fixa do tipo."""
    return (preview.contexto or {}).get("retorno") or _TIPOS.get(preview.tipo, (None, "/"))[1]


def _exigir(request: Request, tipo: str):
    from ..auth.permissoes import PermissaoNegadaError

    perm = _TIPOS.get(tipo, (None, "/"))[0]
    if perm and perm not in permissoes_do_request(request):
        raise PermissaoNegadaError(perm)


def render_preview(request: Request, tipo: str, token, preview):
    return templates.TemplateResponse('importacao_preview.html', {
        'request': request, 'tipo': tipo, 'token': token, 'preview': preview,
        'retorno': _retorno(preview),
    })


@router.post('/importacoes/{token}/confirmar', name='confirmar_importacao')
@handle_exceptions
async def confirmar_importacao(request: Request, token: str):
    preview = obter_preview(token, request.session)  # valida sessão/TTL
    _exigir(request, preview.tipo)
    form = await request.form()
    try:
        resultado = confirmar(token, request.session,
                              {"somente_validas": form.get("somente_validas") == "true"})
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _retorno(preview)
        raise
    inseridas = getattr(resultado, 'linhas_inseridas', None)
    if inseridas is None and isinstance(resultado, dict):
        inseridas = resultado.get('sucesso', 0)
    erros = (resultado.get('erros') if isinstance(resultado, dict) else None) or []
    if not erros and getattr(resultado, 'detalhe_erros', None):
        # resultado da carga de saldos (ResultadoImportacaoLote): erro da linha
        # na gravação (ex.: fundo inativo) não pode virar faixa verde
        erros = [e['mensagem'] if e.get('formatado') else f"linha {e['linha']}: {e['mensagem']}"
                 for e in resultado.detalhe_erros]
    resumo_erros = "; ".join(map(str, erros[:5])) + (" …" if len(erros) > 5 else "")
    por_arquivo = getattr(resultado, 'por_arquivo', None) or []
    trecho_arquivos = ""
    if len(por_arquivo) > 1 or any('recusado' in a for a in por_arquivo):
        # importacao-arquivos R16: resultado por arquivo (nome e motivo
        # truncados — a sessão é cookie, ~4 KB)
        partes = [f"{a['nome'][:40]}: recusado ({(a['recusado'] or '')[:80]})" if 'recusado' in a
                  else f"{a['nome'][:40]}: {a['gravadas']} gravado(s)" for a in por_arquivo[:10]]
        trecho_arquivos = " Por arquivo — " + "; ".join(partes) + "."
    if (erros or por_arquivo) and not inseridas:
        # nada gravado: é erro — a faixa verde mentiria (inclusive confirmação
        # forjada de prévia só com arquivos recusados)
        motivo = resumo_erros or "nenhuma linha a gravar"
        request.session['flash'] = f"Importação não concluída: {motivo}{trecho_arquivos}"[:1500]
        return RedirectResponse(_retorno(preview), status_code=303)
    mensagem = f"Importação concluída: {inseridas} registro(s) gravado(s)."
    if erros:
        mensagem += f" {len(erros)} linha(s) com erro: {resumo_erros}"
    mensagem += trecho_arquivos
    mantidas = getattr(resultado, 'saldos_com_movimentacao_mantida', 0)
    if mantidas:
        # saldo-por-fundo R26: aplicações/resgates não informados foram mantidos
        mensagem += f" {mantidas} saldo(s) com aplicações/resgates mantidos do saldo substituído."
    if isinstance(resultado, dict) and resultado.get('inativados'):
        chaves = resultado.get('chaves_inativadas') or []
        mensagem += (f" {resultado['inativados']} posição(ões) ausente(s) do arquivo inativada(s): "
                     + ", ".join(chaves[:5]) + (" …" if len(chaves) > 5 else "") + ".")
    if isinstance(resultado, dict) and resultado.get('substituidos'):
        mensagem += f" {resultado['substituidos']} lançamento(s) substituído(s)."
    if isinstance(resultado, dict) and resultado.get('rejeitadas'):
        mensagem += (" Corrija as linhas rejeitadas e envie o arquivo de novo. As linhas já "
                     "importadas não serão duplicadas.")
    request.session['flash_sucesso'] = mensagem[:1500]
    return RedirectResponse(_retorno(preview), status_code=303)


@router.post('/importacoes/{token}/descartar', name='descartar_importacao')
@handle_exceptions
async def descartar_importacao(request: Request, token: str, tipo: str = Form("saldos")):
    # Exige a permissão do TIPO do preview, como o confirmar (R6). A assimetria
    # anterior tinha impacto direto pequeno (o token é amarrado à sessão), mas
    # ensinava que preview não precisa de permissão — e a próxima rota de
    # preview nasceria sem.
    preview = obter_preview(token, request.session)
    _exigir(request, preview.tipo)
    descartar(token, request.session)
    return RedirectResponse(_retorno(preview), status_code=303)
