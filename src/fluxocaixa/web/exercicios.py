"""Tela de exercícios: situação, pendências, abrir/fechar/reabrir e histórico
(cadastros-nucleo R31–R32). Rotas finas — regra em `exercicio_service` e
`qualificador_service.abrir_exercicio` (a abertura é a mesma da F10.3)."""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..services import exercicio_service as exercicios
from . import handle_exceptions, router, templates
from .entrada import inteiro

_TELA = '/exercicios'
_SIM = ('S', 'on', 'true', '1')


def _na_tela(funcao, *args, **kwargs):
    """Erro de negócio volta para a tela de exercícios (o handler global usa
    `destino`; sem ele cairia no Referer, que nem sempre vem)."""
    from ..services.validacao import RegraNegocioError

    try:
        return funcao(*args, **kwargs)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _TELA
        raise


def _previa(params) -> dict | None:
    """Prévia pedida pela query (R37) — nada é gravado. Erro de negócio
    (as mesmas recusas do gesto) volta para a tela com a mensagem."""
    from ..services.qualificador_service import planejar_abertura

    tipo = params.get('previa')
    if tipo == 'abertura':
        origem = inteiro(params.get('exercicio_origem'), 'exercício de origem', obrigatorio=True)
        novo = inteiro(params.get('exercicio_novo'), 'exercício novo', obrigatorio=True)
        return {'tipo': tipo, **planejar_abertura(origem, novo)}
    if tipo in ('fechamento', 'reabertura'):
        ano = inteiro(params.get('ano'), 'exercício', obrigatorio=True)
        funcao = (exercicios.previa_fechamento if tipo == 'fechamento'
                  else exercicios.previa_reabertura)
        return {'tipo': tipo, **funcao(ano)}
    return None


@router.get(_TELA, name='exercicios', dependencies=[requer('exercicio.consultar')])
@handle_exceptions
async def exercicios_tela(request: Request):
    from ..services import recuperacao_exercicio_service as recuperacoes

    previa = _na_tela(_previa, request.query_params)
    return templates.TemplateResponse('exercicios.html', {
        'request': request,
        'exercicios': exercicios.listar_para_tela(),
        'previa': previa,
        'recuperacoes': recuperacoes.listar()[:30],
    })


@router.post(_TELA + '/recuperacoes/{seq}/executar', name='exercicio_recuperacao_executar',
             dependencies=[requer('recuperacao_exercicio.executar')])
@handle_exceptions
async def exercicio_recuperacao_executar(request: Request, seq: int):
    from ..services import recuperacao_exercicio_service as recuperacoes

    recuperacao = _na_tela(recuperacoes.executar_recuperacao, seq)
    request.session['flash'] = (
        f"Recuperação de {recuperacao.num_ano_exercicio}: {recuperacao.rotulo.lower()}")
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/abrir', name='exercicio_abrir',
             dependencies=[requer('exercicio.abrir')])
@handle_exceptions
async def exercicio_abrir(request: Request):
    from ..services.qualificador_service import abrir_exercicio

    form = await request.form()
    origem = inteiro(form.get('exercicio_origem'), 'exercício de origem', obrigatorio=True)
    novo = inteiro(form.get('exercicio_novo'), 'exercício novo', obrigatorio=True)
    _na_tela(abrir_exercicio, origem, novo, confirmado=form.get('confirmado') in _SIM)
    request.session['flash'] = f"Exercício {novo} aberto a partir de {origem}"
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/{ano}/fechar', name='exercicio_fechar',
             dependencies=[requer('exercicio.fechar')])
@handle_exceptions
async def exercicio_fechar(request: Request, ano: int):
    form = await request.form()
    _na_tela(exercicios.fechar_exercicio, ano, form.get('motivo'),
             confirmado=form.get('confirmado') in _SIM)
    request.session['flash'] = f"Exercício {ano} fechado"
    return RedirectResponse(_TELA, status_code=303)


@router.post(_TELA + '/{ano}/reabrir', name='exercicio_reabrir',
             dependencies=[requer('exercicio.reabrir')])
@handle_exceptions
async def exercicio_reabrir(request: Request, ano: int):
    form = await request.form()
    _na_tela(exercicios.reabrir_exercicio, ano, form.get('motivo'))
    request.session['flash'] = f"Exercício {ano} reaberto"
    return RedirectResponse(_TELA, status_code=303)
