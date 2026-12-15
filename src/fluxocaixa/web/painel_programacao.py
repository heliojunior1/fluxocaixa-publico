"""Painel da programação financeira (desembolso R78–R88; CH-48a/48b/48c)."""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..services import painel_programacao_service as painel
from ..services.fila_documentos_service import MSG_SEM_POSICAO
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates

_TELA = '/programacao-financeira/analise'


@router.get(_TELA, name='painel_programacao', dependencies=[requer('documento_pagar.consultar')])
@handle_exceptions
async def painel_programacao(request: Request):
    try:
        dados = painel.painel(request.query_params.get('mes'))
    except RegraNegocioError as exc:   # mês inválido volta ao mês de hoje
        exc.destino = exc.destino or _TELA
        raise
    return templates.TemplateResponse('painel_programacao.html', {
        'request': request, 'aba': 'analise', 'p': dados, 'msg_sem_posicao': MSG_SEM_POSICAO,
        'posicao_abas': dados.posicao})


@router.post(_TELA + '/dias-pagamento', name='painel_dias_pagamento',
             dependencies=[requer('param_desembolso.manter')])
@handle_exceptions
async def painel_dias_pagamento(request: Request):
    """desembolso R80: dias de pagamento das faixas."""
    form = await request.form()
    mes = form.get('mes') if isinstance(form.get('mes'), str) else ''
    destino = _TELA + (f'?mes={mes}' if _mes_valido(mes) else '')   # revisão B7: volta ao mês consultado
    try:
        dias = painel.definir_dias(form.get('dias'))
    except RegraNegocioError as exc:
        exc.destino = exc.destino or destino
        raise
    request.session["flash_sucesso"] = ("Dias de pagamento: " + ", ".join(str(d) for d in dias) + "."
                                        if dias else "Sem dias de pagamento.")
    return RedirectResponse(destino, status_code=303)


def _mes_valido(texto: str) -> bool:
    from ..services.lote_documento_service import _mes

    try:
        _mes(texto)
    except RegraNegocioError:
        return False
    return bool(texto)


@router.post(_TELA + '/tolerancia', name='painel_tolerancia', dependencies=[requer('param_desembolso.manter')])
@handle_exceptions
async def painel_tolerancia(request: Request):
    """desembolso R88: tolerância de valor da conciliação."""
    form = await request.form()
    mes = form.get('mes') if isinstance(form.get('mes'), str) else ''
    destino = _TELA + (f'?mes={mes}' if _mes_valido(mes) else '')
    try:
        valor = painel.definir_tolerancia(form.get('tolerancia'))
    except RegraNegocioError as exc:
        exc.destino = exc.destino or destino
        raise
    from ..utils.formatters import reais

    request.session["flash_sucesso"] = f"Tolerância da conciliação: {reais(valor)}."
    return RedirectResponse(destino, status_code=303)


# ------------------------------------------------------------------ registros de liberação (CH-48d)

_REGISTROS = _TELA + '/registros'


def _ano(texto) -> int:
    from ..utils import relogio

    texto = (texto or '').strip() if isinstance(texto, str) else ''
    if not texto:
        return relogio.hoje().year
    if not (texto.isascii() and texto.isdigit() and len(texto) == 4 and 1900 <= int(texto) <= 9998):
        raise RegraNegocioError(f"Ano inválido: {texto[:10]}. Use AAAA.", destino=_REGISTROS)
    return int(texto)


def _seq_registro(texto) -> int:
    from ..services.liberacao_origem_service import MSG_NAO_ENCONTRADO

    texto = str(texto).strip()
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 9:
        raise RegraNegocioError(MSG_NAO_ENCONTRADO, destino=_REGISTROS)
    return int(texto)


@router.get(_REGISTROS, name='registros_liberacao', dependencies=[requer('documento_pagar.consultar')])
@handle_exceptions
async def registros_liberacao(request: Request):
    """desembolso R89: duplicidades, registros sem remessa e desconsiderados."""
    from ..services import liberacao_origem_service

    dados = liberacao_origem_service.registros(_ano(request.query_params.get('ano')))
    return templates.TemplateResponse('registros_liberacao.html', {'request': request, 'aba': 'analise', 'r': dados})


@router.post(_REGISTROS + '/{seq}/desconsiderar', name='registro_desconsiderar',
             dependencies=[requer('liberacao_origem.desconsiderar')])
@handle_exceptions
async def registro_desconsiderar(request: Request, seq: str):
    """desembolso R90: liberação estornada na origem deixa de barrar a aprovação."""
    from ..services import liberacao_origem_service

    numero = _seq_registro(seq)
    form = await request.form()
    ano = form.get('ano') if isinstance(form.get('ano'), str) else ''
    destino = _REGISTROS + (f'?ano={ano}' if ano.isascii() and ano.isdigit() and len(ano) == 4 else '')
    try:
        registro = liberacao_origem_service.desconsiderar(numero, form.get('justificativa'))
    except RegraNegocioError as exc:
        exc.destino = exc.destino or destino
        raise
    request.session["flash_sucesso"] = liberacao_origem_service.msg_desconsiderado(
        registro.cod_registro, registro.cod_orgao, registro.cod_documento)
    return RedirectResponse(destino, status_code=303)


@router.post(_REGISTROS + '/{seq}/considerar', name='registro_considerar',
             dependencies=[requer('liberacao_origem.desconsiderar')])
@handle_exceptions
async def registro_considerar(request: Request, seq: str):
    """desembolso R90: desfaz a marca."""
    from ..services import liberacao_origem_service

    numero = _seq_registro(seq)
    form = await request.form()
    ano = form.get('ano') if isinstance(form.get('ano'), str) else ''
    destino = _REGISTROS + (f'?ano={ano}' if ano.isascii() and ano.isdigit() and len(ano) == 4 else '')
    try:
        registro = liberacao_origem_service.considerar(numero)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or destino
        raise
    request.session["flash_sucesso"] = f"Registro {registro.cod_registro} voltou a ser considerado."
    return RedirectResponse(destino, status_code=303)
