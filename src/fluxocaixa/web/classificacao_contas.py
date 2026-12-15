"""Tela de tipos e grupos de conta bancária (spec cadastros-nucleo R35).

Change: classificar-contas-por-tipo-e-grupo. Tipo e grupo se incluem,
inativam e reativam (nunca se apagam); a associação grupo ↔ conta se inclui e
se desfaz; um grupo ativo pode ser marcado como padrão do DFC.
"""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..services import classificacao_conta_service as classificacao
from ..services.conta_bancaria_service import listar_contas
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates
from .entrada import inteiro

_TELA = '/contas-bancarias/classificacao'
_MANT = [requer('classificacao_conta.manter')]


def _na_tela(funcao, *args, destino=_TELA, **kwargs):
    try:
        return funcao(*args, **kwargs)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or destino
        raise


def _tela_do_grupo(seq_grupo_conta: int) -> str:
    return f"{_TELA}?grupo={seq_grupo_conta}"


@router.get(_TELA, name='classificacao_contas',
            dependencies=[requer('classificacao_conta.consultar')])
@handle_exceptions
async def classificacao_contas(request: Request):
    seq_grupo = _na_tela(inteiro, request.query_params.get('grupo'), 'grupo', default=None)
    grupo = None
    contas_do_grupo, contas_livres = [], []
    if seq_grupo is not None:
        grupo = next((g for g in classificacao.listar_grupos()
                      if g.seq_grupo_conta == seq_grupo), None)
        if grupo is None:
            raise RegraNegocioError("Grupo de contas não encontrado.", destino=_TELA)
        contas_do_grupo = classificacao.contas_do_grupo(seq_grupo)
        no_grupo = {c.seq_conta for c in contas_do_grupo}
        contas_livres = [c for c in listar_contas(status='ativo') if c.seq_conta not in no_grupo]
    return templates.TemplateResponse('classificacao_contas.html', {
        'request': request,
        'tipos': classificacao.listar_tipos(),
        'grupos': classificacao.listar_grupos(),
        'grupo': grupo,
        'contas_do_grupo': contas_do_grupo,
        'contas_livres': contas_livres,
    })


# --- tipos ------------------------------------------------------------------

@router.post(_TELA + '/tipos/adicionar', name='add_tipo_conta', dependencies=_MANT)
@handle_exceptions
async def add_tipo_conta(request: Request):
    form = await request.form()
    tipo = _na_tela(classificacao.criar_tipo, form.get('txt_sigla', ''),
                    form.get('dsc_tipo_conta', ''))
    request.session['flash'] = f"Tipo de conta '{tipo.txt_sigla}' incluído"
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/tipos/{seq_tipo_conta}/alterar', name='alterar_tipo_conta',
             dependencies=_MANT)
@handle_exceptions
async def alterar_tipo_conta(request: Request, seq_tipo_conta: int):
    form = await request.form()
    _na_tela(classificacao.alterar_tipo, seq_tipo_conta, form.get('dsc_tipo_conta', ''))
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/tipos/{seq_tipo_conta}/inativar', name='inativar_tipo_conta',
             dependencies=_MANT)
@handle_exceptions
async def inativar_tipo_conta(request: Request, seq_tipo_conta: int):
    _na_tela(classificacao.inativar_tipo, seq_tipo_conta)
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/tipos/{seq_tipo_conta}/reativar', name='reativar_tipo_conta',
             dependencies=_MANT)
@handle_exceptions
async def reativar_tipo_conta(request: Request, seq_tipo_conta: int):
    _na_tela(classificacao.reativar_tipo, seq_tipo_conta)
    return RedirectResponse(_TELA, status_code=303)


# --- grupos -----------------------------------------------------------------

@router.post(_TELA + '/grupos/adicionar', name='add_grupo_conta', dependencies=_MANT)
@handle_exceptions
async def add_grupo_conta(request: Request):
    form = await request.form()
    grupo = _na_tela(classificacao.criar_grupo, form.get('txt_sigla', ''),
                     form.get('dsc_grupo_conta', ''))
    request.session['flash'] = f"Grupo de contas '{grupo.txt_sigla}' incluído"
    return RedirectResponse(_tela_do_grupo(grupo.seq_grupo_conta), status_code=303)


@router.post(_TELA + '/grupos/{seq_grupo_conta}/alterar', name='alterar_grupo_conta',
             dependencies=_MANT)
@handle_exceptions
async def alterar_grupo_conta(request: Request, seq_grupo_conta: int):
    form = await request.form()
    _na_tela(classificacao.alterar_grupo, seq_grupo_conta, form.get('dsc_grupo_conta', ''))
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/grupos/{seq_grupo_conta}/inativar', name='inativar_grupo_conta',
             dependencies=_MANT)
@handle_exceptions
async def inativar_grupo_conta(request: Request, seq_grupo_conta: int):
    _na_tela(classificacao.inativar_grupo, seq_grupo_conta)
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/grupos/{seq_grupo_conta}/reativar', name='reativar_grupo_conta',
             dependencies=_MANT)
@handle_exceptions
async def reativar_grupo_conta(request: Request, seq_grupo_conta: int):
    _na_tela(classificacao.reativar_grupo, seq_grupo_conta)
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/grupos/{seq_grupo_conta}/padrao-dfc', name='padrao_dfc_grupo_conta',
             dependencies=_MANT)
@handle_exceptions
async def padrao_dfc_grupo_conta(request: Request, seq_grupo_conta: int):
    form = await request.form()
    # 'retirar' deixa a instalação sem padrão (DFC com todas as contas) — só
    # se ESTE grupo ainda for o padrão
    if form.get('acao') == 'retirar':
        _na_tela(classificacao.retirar_padrao_dfc, seq_grupo_conta)
    else:
        _na_tela(classificacao.definir_padrao_dfc, seq_grupo_conta)
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/grupos/{seq_grupo_conta}/associar', name='associar_conta_grupo',
             dependencies=_MANT)
@handle_exceptions
async def associar_conta_grupo(request: Request, seq_grupo_conta: int):
    form = await request.form()
    destino = _tela_do_grupo(seq_grupo_conta)
    seq_conta = inteiro(form.get('seq_conta'), 'conta', default=None)
    if seq_conta is None:
        raise RegraNegocioError("Escolha a conta a incluir no grupo.", destino=destino)
    _na_tela(classificacao.associar_conta, seq_grupo_conta, seq_conta, destino=destino)
    return RedirectResponse(destino, status_code=303)


@router.post(_TELA + '/grupos/{seq_grupo_conta}/desassociar/{seq_conta}',
             name='desassociar_conta_grupo', dependencies=_MANT)
@handle_exceptions
async def desassociar_conta_grupo(request: Request, seq_grupo_conta: int, seq_conta: int):
    destino = _tela_do_grupo(seq_grupo_conta)
    _na_tela(classificacao.desassociar_conta, seq_grupo_conta, seq_conta, destino=destino)
    return RedirectResponse(destino, status_code=303)
