"""Telas da fila de documentos a pagar (desembolso R32–R37, controle-acesso
R19; CH-44c): fila com filtros, detalhe do documento e lista de outra conta."""
from fastapi import Request
from fastapi.responses import JSONResponse

from ..auth.permissoes import requer
from ..services import fila_documentos_service as fila
from ..services.validacao import RegraNegocioError
from ..utils import relogio
from . import handle_exceptions, router, templates
from .entrada import data_iso, inteiro

_TELA = '/programacao-financeira/fila'
_FILTROS = ('emissao_ate', 'programacao_de', 'programacao_ate', 'competencia', 'orgao', 'fonte', 'classe', 'tipo',
            'situacao', 'natureza', 'credor', 'documento')


def _na_tela(funcao, *args, **kwargs):
    try:
        return funcao(*args, **kwargs)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _TELA
        raise


def _orgaos(valores) -> list:
    saida = []
    for valor in valores:
        texto = str(valor).strip()
        if not texto:
            continue
        if not (texto.isascii() and texto.isdigit()) or len(texto) > 9:
            raise RegraNegocioError(f"Órgão inválido: {fila.eco(texto)}.", destino=_TELA)
        saida.append(int(texto))
    return saida


def _filtro(request: Request) -> tuple:
    """(filtro, posição). Sem nenhum parâmetro, os valores iniciais da tela."""
    params = request.query_params
    posicao = data_iso(params.get('posicao'), 'posição')
    if not any(k in params for k in _FILTROS):
        return fila.Filtro.padrao(relogio.hoje()), posicao
    return fila.Filtro(
        emissao_ate=data_iso(params.get('emissao_ate'), 'emissão até'),
        programacao_de=data_iso(params.get('programacao_de'), 'programação de'),
        programacao_ate=data_iso(params.get('programacao_ate'), 'programação até'),
        competencias=params.getlist('competencia'), orgaos=_orgaos(params.getlist('orgao')),
        fontes=params.getlist('fonte'), classes=params.getlist('classe'),
        tipo=params.get('tipo') if params.get('tipo') in ('O', 'D') else None,
        situacao=params.get('situacao') if params.get('situacao') in ('D', 'E') else None,
        natureza=params.get('natureza') or '', credor=params.get('credor') or '',
        documento=params.get('documento') or ''), posicao


def _lote_em_edicao(request: Request):
    """Modo "incluindo no lote N" (desembolso R46): só lote pendente."""
    from ..services import lote_documento_service as lotes

    texto = (request.query_params.get('lote') or '').strip()
    if not texto:
        return None
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 9:
        raise RegraNegocioError(lotes.msg_nao_encontrado(texto), destino=_TELA)
    detalhe = _na_tela(lotes.detalhe, int(texto))
    if detalhe.lote.cod_situacao != 'P':
        raise RegraNegocioError(lotes.MSG_SO_PENDENTE_EDITAR, destino=f'/programacao-financeira/lotes/{texto}')
    return detalhe.lote


def _selecao(request: Request, resultado, lote) -> dict:
    """Caixas de seleção (R39/R44): só na posição vigente e para quem
    registra (ou edita, no modo inclusão); documento em lote vivo mostra o lote."""
    from ..auth.permissoes import permissoes_do_request
    from ..services import lote_documento_service as lotes
    from ..services.documento_pagar_service import ultima_posicao

    permissoes = permissoes_do_request(request)
    pode = ('lote_documento.alterar' if lote is not None else 'lote_documento.incluir') in permissoes
    vigente = resultado.posicao is not None and resultado.posicao == ultima_posicao(relogio.hoje())
    chaves = [(d.cod_orgao, d.cod_documento) for d in resultado.documentos]
    from ..services.liberacao_origem_service import expirados

    return {'selecionavel': pode and vigente, 'vivos': lotes.lotes_vivos(chaves) if chaves else {},
            'expirados': expirados(chaves) if chaves else {},   # desembolso R77
            'usuario': request.session.get('seq_usuario') or 0}


@router.get(_TELA, name='fila_documentos', dependencies=[requer('documento_pagar.consultar')])
@handle_exceptions
async def fila_documentos(request: Request):
    filtro, posicao = _na_tela(_filtro, request)
    lote = _lote_em_edicao(request)
    pagina = _na_tela(inteiro, request.query_params.get('pagina'), 'página', default=1)
    resultado = _na_tela(fila.consultar, filtro, posicao, pagina if 0 < pagina < 10 ** 6 else 1)
    consulta = [(k, v) for k, v in request.query_params.multi_items() if k != 'pagina']
    return templates.TemplateResponse('fila_documentos.html', {
        'lote_edicao': lote, **_selecao(request, resultado, lote), 'selecionavel_doc': fila.selecionavel,
        'request': request, 'aba': 'fila', 'resultado': resultado, 'filtro': filtro,
        'opcoes': fila.opcoes(resultado.posicao) if resultado.posicao else fila.opcoes(None),
        'sem_posicao': resultado.posicao is None, 'mensagem_sem_posicao': fila.MSG_SEM_POSICAO,
        'consulta': consulta, 'natureza_com_pontos': fila.natureza_com_pontos, 'posicao_abas': resultado.posicao})


@router.get(_TELA + '/chaves', name='fila_chaves', dependencies=[requer('documento_pagar.consultar')])
@handle_exceptions
async def fila_chaves(request: Request):
    """Documentos selecionáveis de todas as páginas do filtro (R39): JSON."""
    from ..services import lote_documento_service as lotes

    filtro, posicao = _filtro(request)
    todas = fila.chaves(filtro, posicao)
    vivos = lotes.lotes_vivos([(o, d) for o, d, _v, _e, _t in todas]) if todas else {}
    return JSONResponse({'documentos': [{'orgao': o, 'documento': d, 'valor': str(v), 'tipo': tipo}
                                        for o, d, v, erro, tipo in todas
                                        if not erro and v > 0 and (o, d) not in vivos],
                         'truncado': len(todas) >= fila.MAX_CHAVES})


@router.get(_TELA + '/outra-conta', name='fila_outra_conta', dependencies=[requer('documento_pagar.consultar')])
@handle_exceptions
async def fila_outra_conta(request: Request):
    posicao = _na_tela(data_iso, request.query_params.get('posicao'), 'posição')
    dia, linhas = _na_tela(fila.outra_conta, posicao)
    return templates.TemplateResponse('fila_outra_conta.html', {
        'request': request, 'aba': 'outra', 'posicao': dia, 'linhas': linhas, 'posicao_abas': dia,
        'mensagem_sem_posicao': fila.MSG_SEM_POSICAO})


@router.get(_TELA + '/documento', name='fila_documento', dependencies=[requer('documento_pagar.consultar')])
@handle_exceptions
async def fila_documento(request: Request):
    """Órgão e documento pela query string: o código do documento pode ter
    "/" (revisão M2); o órgão passa pela mesma guarda do filtro (M3)."""
    params = request.query_params
    orgaos = _orgaos([params.get('orgao') or ''])
    documento = (params.get('documento') or '').strip()
    if len(orgaos) != 1 or not documento:
        raise RegraNegocioError("Informe o órgão e o documento.", destino=_TELA)
    posicao = _na_tela(data_iso, params.get('posicao'), 'posição')
    d = _na_tela(fila.detalhe, orgaos[0], documento, posicao)
    from ..services import lote_documento_service as lotes

    return templates.TemplateResponse('fila_documento.html', {
        'request': request, 'aba': 'fila', 'd': d, 'posicao_abas': d['posicao'],
        'passagens': lotes.passagens(orgaos[0], documento)})
