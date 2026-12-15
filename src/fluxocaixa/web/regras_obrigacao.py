"""Tela das regras de classificação obrigatória × discricionária dos
documentos a pagar (desembolso R30, controle-acesso R18; CH-44b)."""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..services import classificacao_obrigacao_service as servico
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates
from .entrada import inteiro

_TELA = '/programacao-financeira/regras-obrigacao'
CAMPOS = ('dsc_regra', 'cod_classe_prioridade', 'txt_mascara_natureza', 'cod_tipo_obrigacao',
          'dsc_classe_obrigacao', 'num_prioridade', 'num_ordem_avaliacao', 'dat_inicio_vigencia',
          'dat_fim_vigencia')


def _na_tela(funcao, *args):
    try:
        return funcao(*args)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _TELA
        raise


@router.get(_TELA, name='regras_obrigacao', dependencies=[requer('regra_obrigacao.consultar')])
@handle_exceptions
async def regras_obrigacao(request: Request):
    situacao = request.query_params.get('situacao')
    situacao = situacao if situacao in ('ativo', 'inativo', 'todos') else 'ativo'
    seq = inteiro(request.query_params.get('editar'), 'regra')
    edicao = _na_tela(servico.obter, seq) if seq else None
    if edicao is not None and edicao.ind_status != 'A':
        raise RegraNegocioError(servico.MSG_INATIVA, destino=_TELA)   # recusa já ao abrir (revisão A5)
    return templates.TemplateResponse('regras_obrigacao.html', {
        'request': request, 'aba': 'regras', 'regras': servico.listar(situacao), 'situacao': situacao, 'edicao': edicao,
        'tipos': servico.TIPOS})


@router.post(_TELA, dependencies=[requer('regra_obrigacao.manter')])
@handle_exceptions
async def criar_regra_obrigacao(request: Request):
    form = await request.form()
    _na_tela(servico.criar, {c: form.get(c) for c in CAMPOS})
    request.session['flash_sucesso'] = "Regra de classificação incluída."
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/{seq}/alterar', dependencies=[requer('regra_obrigacao.manter')])
@handle_exceptions
async def alterar_regra_obrigacao(request: Request, seq: int):
    form = await request.form()
    _na_tela(servico.alterar, seq, {c: form.get(c) for c in CAMPOS})
    request.session['flash_sucesso'] = "Regra de classificação alterada."
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/{seq}/inativar', dependencies=[requer('regra_obrigacao.manter')])
@handle_exceptions
async def inativar_regra_obrigacao(request: Request, seq: int):
    _na_tela(servico.inativar, seq)
    request.session['flash_sucesso'] = "Regra de classificação inativada."
    return RedirectResponse(_TELA, status_code=303)
