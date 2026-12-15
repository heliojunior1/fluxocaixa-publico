"""Telas do lote de documentos a pagar (desembolso R38–R46, controle-acesso
R20–R21; CH-45a/45b): conferência, registro, lista, detalhe, recusa e edição
do pendente. A seleção vem da fila num campo único `selecao` (JSON)."""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer, requer_alguma
from ..services import lote_documento_service as lotes
from ..services import liberacao_origem_service, natureza_rubrica_service, remessa_service
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates

_LOTES = '/programacao-financeira/lotes'
_FILA = '/programacao-financeira/fila'


def _trava_ligada() -> bool:
    from ..services import trava_lote_service

    return trava_lote_service.trava_ligada()


def _seq(texto) -> int:
    texto = str(texto).strip()
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 9:
        raise RegraNegocioError(lotes.msg_nao_encontrado(texto), destino=_LOTES)
    return int(texto)


def _com_destino(destino, funcao, *args):
    try:
        return funcao(*args)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or destino
        raise


@router.post(_LOTES + '/conferir', name='lote_conferir', dependencies=[requer('lote_documento.incluir')])
@handle_exceptions
async def lote_conferir(request: Request):
    form = await request.form()
    conferencia = _com_destino(_FILA, lotes.conferir, form.get('selecao'))
    return templates.TemplateResponse('lote_conferencia.html', {
        'request': request, 'aba': 'fila', 'c': conferencia,
        'finalidade': form.get('finalidade') if isinstance(form.get('finalidade'), str) else '',
        'posicao_abas': conferencia.posicao})


@router.post(_LOTES, name='lote_registrar', dependencies=[requer('lote_documento.incluir')])
@handle_exceptions
async def lote_registrar(request: Request):
    form = await request.form()
    try:
        lote = lotes.registrar(form.get('selecao'), form.get('finalidade'))
    except RegraNegocioError as exc:
        # finalidade recusada: volta à conferência com a seleção (nada se perde);
        # documento recusado: volta à fila, onde a seleção continua guardada
        if exc.mensagem in (lotes.MSG_FINALIDADE, lotes.MSG_FINALIDADE_LONGA):
            conferencia = _com_destino(_FILA, lotes.conferir, form.get('selecao'))
            return templates.TemplateResponse('lote_conferencia.html', {
                'request': request, 'aba': 'fila', 'c': conferencia, 'erro': exc.mensagem,
                'finalidade': (form.get('finalidade') if isinstance(form.get('finalidade'), str)
                               else '')[:lotes.MAX_FINALIDADE + 100],
                'posicao_abas': conferencia.posicao}, status_code=400)
        exc.destino = exc.destino or _FILA
        raise
    request.session["flash_sucesso"] = f"Lote {lote.seq_lote_documento} registrado."
    return RedirectResponse(f'{_LOTES}/{lote.seq_lote_documento}?registrado={lote.dat_posicao.isoformat()}',
                            status_code=303)


@router.get(_LOTES, name='lotes_documento', dependencies=[requer('lote_documento.consultar')])
@handle_exceptions
async def lotes_documento(request: Request):
    params = request.query_params
    lista = _com_destino(_LOTES, lotes.listar, params.get('mes'), params.get('situacao'))
    totais = _com_destino(_LOTES, lotes.totais_do_mes, params.get('mes'))
    return templates.TemplateResponse('lotes_documento.html', {'request': request, 'aba': 'lotes', 'l': lista,
                                                               'totais': totais,
                                                               'segregacao': lotes.exige_segregacao(),
                                                               'segregacao_situacao': lotes.situacao_segregacao(),
                                                               'prazo_remessa': liberacao_origem_service.prazo_dias(),
                                                               'trava_ligada': _trava_ligada()})


@router.get(_LOTES + '/{seq}', name='lote_documento', dependencies=[requer('lote_documento.consultar')])
@handle_exceptions
async def lote_documento(request: Request, seq: str):
    detalhe = _com_destino(_LOTES, lotes.detalhe, _seq(seq))
    registrado = request.query_params.get('registrado') or ''
    modo = request.query_params.get('modo') or 'novo'
    return templates.TemplateResponse('lote_documento.html', {
        'request': request, 'aba': 'lotes', 'd': detalhe,
        # desembolso R48: naturezas sem rubrica no lote pendente
        'sem_rubrica': natureza_rubrica_service.pendencias_do_lote(detalhe.lote),
        # desembolso R70–R73: arquivo de remessa
        'remessa': remessa_service.do_lote(detalhe.lote),
        'orientacao_expirada': liberacao_origem_service.MSG_ORIENTACAO,
        # limpa a seleção guardada no navegador depois do registro (R39)
        'limpar_selecao': registrado if len(registrado) == 10 else '',
        'limpar_modo': 'novo' if modo == 'novo' else f'lote-{detalhe.lote.seq_lote_documento}',
        'usuario': request.session.get('seq_usuario') or 0})


@router.post(_LOTES + '/{seq}/recusar', name='lote_recusar', dependencies=[requer('lote_documento.aprovar')])
@handle_exceptions
async def lote_recusar(request: Request, seq: str):
    numero = _seq(seq)
    form = await request.form()
    _com_destino(f'{_LOTES}/{numero}', lotes.recusar, numero, form.get('justificativa'))
    request.session["flash_sucesso"] = f"Lote {numero} recusado."
    return RedirectResponse(f'{_LOTES}/{numero}', status_code=303)


@router.post(_LOTES + '/{seq}/retirar', name='lote_retirar', dependencies=[requer('lote_documento.alterar')])
@handle_exceptions
async def lote_retirar(request: Request, seq: str):
    numero = _seq(seq)
    form = await request.form()
    orgao = str(form.get('orgao') or '').strip()
    if not (orgao.isascii() and orgao.isdigit()) or len(orgao) > 9:
        raise RegraNegocioError(lotes.MSG_CHAVE, destino=f'{_LOTES}/{numero}')
    documento = str(form.get('documento') or '').strip()
    _com_destino(f'{_LOTES}/{numero}', lotes.retirar, numero, int(orgao), documento)
    request.session["flash_sucesso"] = f"Documento {orgao}/{lotes.eco(documento)} retirado do lote {numero}."
    return RedirectResponse(f'{_LOTES}/{numero}', status_code=303)


@router.post(_LOTES + '/{seq}/incluir', name='lote_incluir', dependencies=[requer('lote_documento.alterar')])
@handle_exceptions
async def lote_incluir(request: Request, seq: str):
    numero = _seq(seq)
    form = await request.form()
    lote = _com_destino(f'{_FILA}?lote={numero}', lotes.incluir, numero,
                                   form.get('selecao'))
    request.session["flash_sucesso"] = f"Documentos incluídos no lote {numero}."
    del lote
    return RedirectResponse(f'{_LOTES}/{numero}?registrado={lotes.posicao_vigente().isoformat()}&modo=lote',
                            status_code=303)


@router.post(_LOTES + '/prazo-remessa', name='lote_prazo_remessa',
             dependencies=[requer('param_desembolso.manter')])
@handle_exceptions
async def lote_prazo_remessa(request: Request):
    """desembolso R75: prazo para a origem confirmar a remessa."""
    form = await request.form()
    dias = _com_destino(_LOTES, liberacao_origem_service.definir_prazo, form.get('dias'))
    request.session["flash_sucesso"] = (f"Prazo da remessa: {dias} dia(s)." if dias
                                        else "Prazo da remessa: não expira.")
    return RedirectResponse(_LOTES, status_code=303)


@router.post(_LOTES + '/segregacao', name='lote_segregacao', dependencies=[requer('segregacao_lote.manter')])
@handle_exceptions
async def lote_segregacao(request: Request):
    """desembolso R50: liga ou desliga "exigir segregação" entre registrar e aprovar."""
    form = await request.form()
    valor = form.get('exigir')
    if valor not in ('S', 'N'):
        raise RegraNegocioError("Informe S para ligar ou N para desligar a segregação.", destino=_LOTES)
    ligado = valor == 'S'
    lotes.definir_segregacao(ligado)
    request.session["flash_sucesso"] = ("Segregação ligada: quem registrou ou alterou o lote não o aprova." if ligado
                                        else "Segregação desligada.")
    return RedirectResponse(_LOTES, status_code=303)


@router.post(_LOTES + '/{seq}/aprovar', name='lote_aprovar', dependencies=[requer('lote_documento.aprovar')])
@handle_exceptions
async def lote_aprovar(request: Request, seq: str):
    numero = _seq(seq)
    _com_destino(f'{_LOTES}/{numero}', lotes.aprovar, numero)
    from ..services.remessa_service import tem_remessa

    # desembolso R70: mensagem da aprovação com remessa
    request.session["flash_sucesso"] = (f"Lote {numero} aprovado — remessa gerada, arquivo disponível para download."
                                        if tem_remessa(numero) else f"Lote {numero} aprovado: liberações geradas.")
    return RedirectResponse(f'{_LOTES}/{numero}', status_code=303)


@router.post(_LOTES + '/{seq}/anular', name='lote_anular', dependencies=[requer('lote_documento.anular')])
@handle_exceptions
async def lote_anular(request: Request, seq: str):
    numero = _seq(seq)
    form = await request.form()
    _com_destino(f'{_LOTES}/{numero}', lotes.anular, numero, form.get('justificativa'))
    request.session["flash_sucesso"] = f"Lote {numero} anulado."
    return RedirectResponse(f'{_LOTES}/{numero}', status_code=303)


@router.post(_LOTES + '/{seq}/anular-documento', name='lote_anular_documento',
             dependencies=[requer('lote_documento.anular')])
@handle_exceptions
async def lote_anular_documento(request: Request, seq: str):
    numero = _seq(seq)
    form = await request.form()
    orgao = str(form.get('orgao') or '').strip()
    if not (orgao.isascii() and orgao.isdigit()) or len(orgao) > 9:
        raise RegraNegocioError(lotes.MSG_NAO_PERTENCE, destino=f'{_LOTES}/{numero}')
    documento = form.get('documento') if isinstance(form.get('documento'), str) else ''
    _com_destino(f'{_LOTES}/{numero}', lotes.anular_documento, numero, int(orgao), documento.strip(),
                 form.get('justificativa'))
    request.session["flash_sucesso"] = f"Documento {orgao}/{lotes.eco(documento.strip())} anulado no lote {numero}."
    return RedirectResponse(f'{_LOTES}/{numero}', status_code=303)


@router.get('/programacao-financeira/trava-lote', name='lote_trava',
            dependencies=[requer_alguma('lote_documento.incluir', 'lote_documento.alterar')])
@handle_exceptions
async def lote_trava(request: Request):
    """desembolso R57: componentes da trava para a barra da seleção (JSON).
    Com `lote`, o modo inclusão: sem o próprio lote, com o valor e o tipo dele."""
    from fastapi.responses import JSONResponse

    from ..services import trava_lote_service as trava

    texto = (request.query_params.get('lote') or '').strip()
    lote, valor_lote, tem_d = None, '0.00', False
    if texto:
        detalhe = lotes.detalhe(_seq(texto))
        lote = detalhe.lote.seq_lote_documento
        valor_lote, tem_d = str(detalhe.total), detalhe.tipo in ('D', 'M')
    c = trava.componentes(excluir_lote=lote)
    return JSONResponse({
        'data_referencia': c.data_referencia.isoformat(), 'caixa': str(c.caixa),
        'teto': None if c.teto is None else str(c.teto), 'liberado_aberto': str(c.liberado_aberto),
        'lotes_pendentes': str(c.lotes_pendentes), 'obrigatorias_fora': str(c.obrigatorias_fora),
        'valor_lote': valor_lote, 'lote_tem_discricionaria': tem_d, 'avisos': c.avisos,
        'trava_ligada': trava.trava_ligada()})


@router.post(_LOTES + '/trava-parametro', name='lote_trava_parametro',
             dependencies=[requer('param_desembolso.manter')])
@handle_exceptions
async def lote_trava_parametro(request: Request):
    from ..services import trava_lote_service as trava

    form = await request.form()
    valor = form.get('ligada')
    if valor not in ('S', 'N'):   # nada de "qualquer outro valor desliga" (revisão M5)
        raise RegraNegocioError("Informe S para ligar ou N para desligar a trava.", destino=_LOTES)
    ligada = valor == 'S'
    trava.definir_trava(ligada)
    request.session["flash_sucesso"] = ("Trava pelo caixa ligada: lote acima do limite é recusado." if ligada
                                        else "Trava pelo caixa desligada: o limite só é mostrado.")
    return RedirectResponse(_LOTES, status_code=303)


@router.get('/programacao-financeira/devolucoes', name='devolucoes_mes',
            dependencies=[requer('lote_documento.consultar')])
@handle_exceptions
async def devolucoes_mes(request: Request):
    """desembolso R64: devoluções do mês com filtros, 50 por página."""
    from ..services import devolucao_service
    from .entrada import inteiro

    params = request.query_params
    destino = '/programacao-financeira/devolucoes'
    pagina = _com_destino(destino, inteiro, params.get('pagina'), 'página', 1)
    dados = _com_destino(destino, devolucao_service.listar_do_mes, params.get('mes'), params.get('orgao'),
                         params.get('documento'), params.get('tipo'), pagina if 0 < pagina < 10 ** 6 else 1)
    consulta = [(k, v) for k, v in params.multi_items() if k != 'pagina']
    return templates.TemplateResponse('devolucoes_mes.html', {
        'request': request, 'aba': 'devolucoes', 'd': dados, 'filtro': params, 'consulta': consulta,
        'mensagem_vazio': devolucao_service.MSG_VAZIO})


@router.get('/programacao-financeira/relatorio-liberacoes', name='relatorio_liberacoes',
            dependencies=[requer('lote_documento.consultar')])
@handle_exceptions
async def relatorio_liberacoes(request: Request):
    """desembolso R67: resumo das liberações dos lotes selecionados em XLSX
    (fora de /lotes/{seq}, que engoliria a rota)."""
    from fastapi.responses import Response

    from ..services.relatorio.liberacoes_planilha import MIME, planilha_liberacoes

    nome, conteudo = _com_destino(_LOTES, planilha_liberacoes, request.query_params.getlist('lotes'))
    return Response(conteudo, media_type=MIME,
                    headers={"Content-Disposition": f'attachment; filename="{nome}"', "Cache-Control": "no-store"})
