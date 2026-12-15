"""Tela da correspondência natureza da despesa → rubrica (desembolso R47,
controle-acesso R22; CH-45c)."""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..services import natureza_rubrica_service as servico
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates

_TELA = '/programacao-financeira/rubricas-natureza'
CAMPOS = ('txt_mascara_natureza', 'num_rubrica', 'num_ordem_avaliacao')


def _na_tela(funcao, *args):
    try:
        return funcao(*args)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _TELA
        raise


def _seq(texto) -> int:
    texto = str(texto or '').strip()
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 9:
        raise RegraNegocioError(servico.MSG_NAO_ENCONTRADA, destino=_TELA)
    return int(texto)


def _dados(form) -> dict:
    return {c: form.get(c) if isinstance(form.get(c), str) else '' for c in CAMPOS}


@router.get(_TELA, name='naturezas_rubrica', dependencies=[requer('natureza_rubrica.consultar')])
@handle_exceptions
async def naturezas_rubrica(request: Request):
    from ..services.qualificador_service import exercicio_corrente

    situacao = request.query_params.get('situacao')
    situacao = situacao if situacao in ('ativo', 'inativo', 'todos') else 'ativo'
    editar = request.query_params.get('editar')
    edicao = _na_tela(servico.obter, _seq(editar)) if editar else None
    if edicao is not None and edicao.ind_status != 'A':
        raise RegraNegocioError(servico.MSG_INATIVA, destino=_TELA)
    plano = exercicio_corrente()
    rubrica_edicao = servico.rubrica_da_raiz(edicao.cod_rubrica_raiz, plano) if edicao and plano else None
    return templates.TemplateResponse('naturezas_rubrica.html', {
        'request': request, 'aba': 'rubricas', 'linhas': servico.listar(situacao), 'situacao': situacao,
        'edicao': edicao, 'rubrica_edicao': rubrica_edicao, 'plano': plano})


@router.post(_TELA, dependencies=[requer('natureza_rubrica.manter')])
@handle_exceptions
async def criar_natureza_rubrica(request: Request):
    form = await request.form()
    _na_tela(servico.criar, _dados(form))
    request.session['flash_sucesso'] = "Correspondência incluída."
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/{seq}/alterar', dependencies=[requer('natureza_rubrica.manter')])
@handle_exceptions
async def alterar_natureza_rubrica(request: Request, seq: str):
    numero = _seq(seq)
    form = await request.form()
    try:
        servico.alterar(numero, _dados(form))
    except RegraNegocioError as exc:
        exc.destino = exc.destino or f'{_TELA}?editar={numero}'
        raise
    request.session['flash_sucesso'] = "Correspondência alterada."
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/{seq}/inativar', dependencies=[requer('natureza_rubrica.manter')])
@handle_exceptions
async def inativar_natureza_rubrica(request: Request, seq: str):
    _na_tela(servico.inativar, _seq(seq))
    request.session['flash_sucesso'] = "Correspondência inativada."
    return RedirectResponse(_TELA, status_code=303)
