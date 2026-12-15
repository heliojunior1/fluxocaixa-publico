"""Tela do calendário bancário (spec cadastros-nucleo R33).

Change: criar-calendario-bancario. Feriado se inclui, inativa e reativa (nunca
se apaga); a importação passa pela prévia do pré-processamento.
"""
from fastapi import File, Request, UploadFile
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..models.feriado import ABRANGENCIAS
from ..services import calendario_bancario_service as calendario
from ..services.validacao import RegraNegocioError
from ..utils import relogio
from . import handle_exceptions, router, templates
from .entrada import data_iso, inteiro

_TELA = '/feriados'


def _na_tela(funcao, *args, **kwargs):
    try:
        return funcao(*args, **kwargs)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _TELA
        raise


@router.get(_TELA, name='feriados', dependencies=[requer('feriado.consultar')])
@handle_exceptions
async def feriados(request: Request):
    params = request.query_params
    ano = inteiro(params.get('ano'), 'ano', default=relogio.hoje().year)
    if not 1 <= ano <= 9999:
        raise RegraNegocioError("Ano inválido — use um ano entre 1 e 9999", destino=_TELA)
    status = params.get('status') or 'ativo'
    return templates.TemplateResponse('feriados.html', {
        'request': request,
        'feriados': calendario.listar_feriados(ano=ano, status=status),
        'abrangencias': ABRANGENCIAS,
        'filtros': {'ano': ano, 'status': status},
    })


@router.post(_TELA + '/adicionar', name='add_feriado', dependencies=[requer('feriado.manter')])
@handle_exceptions
async def add_feriado(request: Request):
    form = await request.form()
    dia = data_iso(form.get('dat_feriado'), 'data', obrigatorio=True)
    _na_tela(calendario.criar_feriado, dia, form.get('dsc_feriado', ''),
             form.get('cod_abrangencia', ''), form.get('ind_bancario') == 'S')
    request.session['flash'] = f"Feriado de {dia.strftime('%d/%m/%Y')} incluído"
    return RedirectResponse(f"{_TELA}?ano={dia.year}", status_code=303)


@router.post(_TELA + '/{seq_feriado}/inativar', name='inativar_feriado',
             dependencies=[requer('feriado.manter')])
@handle_exceptions
async def inativar_feriado(request: Request, seq_feriado: int):
    feriado = _na_tela(calendario.inativar_feriado, seq_feriado)
    return RedirectResponse(f"{_TELA}?ano={feriado.dat_feriado.year}", status_code=303)


@router.post(_TELA + '/{seq_feriado}/reativar', name='reativar_feriado',
             dependencies=[requer('feriado.manter')])
@handle_exceptions
async def reativar_feriado(request: Request, seq_feriado: int):
    feriado = _na_tela(calendario.reativar_feriado, seq_feriado)
    return RedirectResponse(f"{_TELA}?ano={feriado.dat_feriado.year}&status=ativo",
                            status_code=303)


@router.post(_TELA + '/importar', name='importar_feriados',
             dependencies=[requer('feriado.importar')])
@handle_exceptions
async def importar_feriados(request: Request, arquivo: UploadFile = File(...)):
    """Upload → prévia → confirmar (mecanismo de pré-processamento)."""
    from ..services.preprocessamento import (
        criar_preview,
        ler_upload_limitado,
        validar_extensao,
    )
    from .importacao import render_preview

    validar_extensao(arquivo.filename)
    token, preview = criar_preview('feriados', await ler_upload_limitado(arquivo),
                                   arquivo.filename, request.session)
    return render_preview(request, 'feriados', token, preview)
