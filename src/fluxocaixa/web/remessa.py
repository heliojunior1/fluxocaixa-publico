"""Arquivo de remessa do lote liberado e layout (desembolso R69–R73,
controle-acesso R24; CH-47b)."""
import json

from fastapi import Request
from fastapi.responses import RedirectResponse, Response

from ..auth.permissoes import requer
from ..services import remessa_layout, remessa_service
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates

_LAYOUT = '/programacao-financeira/layout-remessa'
_LOTES = '/programacao-financeira/lotes'


def _seq(texto) -> int:
    from ..services.lote_documento_service import msg_nao_encontrado

    texto = str(texto).strip()
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 9:
        raise RegraNegocioError(msg_nao_encontrado(texto[:20]), destino=_LOTES)
    return int(texto)


def _tela_layout(request: Request, formulario=None, erro=None, status=200):
    ativo = remessa_service.layout_ativo()
    retrato = remessa_service.retrato(ativo) if ativo else None
    if formulario is None:
        formulario = {
            'nom_layout': ativo.nom_layout if ativo else '', 'nom_aba': retrato['nom_aba'] if retrato else 'Remessa',
            'ind_cabecalho': retrato['ind_cabecalho'] if retrato else 'S',
            'cod_modo_padrao': retrato['cod_modo_padrao'] if retrato else 'I',
            'agrupamento': ', '.join(retrato['agrupamento'] if retrato else remessa_layout.CRITERIO_PADRAO),
            'colunas': json.dumps(retrato['colunas'] if retrato else [], ensure_ascii=False, indent=2)}
    return templates.TemplateResponse('layout_remessa.html', {
        'request': request, 'aba': 'layout-remessa', 'ativo': ativo, 'retrato': retrato, 'f': formulario,
        'erro': erro, 'catalogo': remessa_layout.CATALOGO, 'criterios': remessa_layout.CRITERIOS},
        status_code=status)


@router.get(_LAYOUT, name='layout_remessa', dependencies=[requer('layout_remessa.consultar')])
@handle_exceptions
async def layout_remessa(request: Request):
    """desembolso R69: o layout ativo e o formulário de um novo."""
    return _tela_layout(request)


@router.post(_LAYOUT, name='layout_remessa_gravar', dependencies=[requer('layout_remessa.manter')])
@handle_exceptions
async def layout_remessa_gravar(request: Request):
    form = await request.form()
    dados = {k: (form.get(k) if isinstance(form.get(k), str) else '') for k in
             ('nom_layout', 'nom_aba', 'cod_modo_padrao', 'agrupamento', 'colunas')}
    dados['ind_cabecalho'] = 'S' if form.get('ind_cabecalho') == 'S' else 'N'
    try:
        remessa_service.gravar_layout(dados)
    except RegraNegocioError as exc:
        # volta ao formulário com o que foi digitado (nada se perde)
        return _tela_layout(request, formulario=dados, erro=exc.mensagem, status=400)
    request.session["flash_sucesso"] = "Layout de remessa gravado."
    return RedirectResponse(_LAYOUT, status_code=303)


@router.post(_LAYOUT + '/inativar', name='layout_remessa_inativar',
             dependencies=[requer('layout_remessa.manter')])
@handle_exceptions
async def layout_remessa_inativar(request: Request):
    try:
        remessa_service.inativar_layout()
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _LAYOUT
        raise
    request.session["flash_sucesso"] = "Layout de remessa inativado: os próximos lotes aprovados não terão remessa."
    return RedirectResponse(_LAYOUT, status_code=303)


@router.post(_LOTES + '/{seq}/remessa', name='lote_remessa', dependencies=[requer('remessa_lote.exportar')])
@handle_exceptions
async def lote_remessa(request: Request, seq: str):
    """desembolso R71/R72: arquivo remontado do que foi gravado na aprovação."""
    numero = _seq(seq)
    form = await request.form()
    modo = form.get('modo') if isinstance(form.get('modo'), str) else ''
    try:
        arquivo = remessa_service.baixar(numero, modo)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or f'{_LOTES}/{numero}'
        raise
    return Response(arquivo.conteudo, media_type=remessa_service.MIME,
                    headers={"Content-Disposition": f'attachment; filename="{arquivo.nome}"',
                             "Cache-Control": "no-store"})
