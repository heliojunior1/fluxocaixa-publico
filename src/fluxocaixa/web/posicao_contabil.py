"""Posição contábil por conta (change `registrar-posicao-contabil-por-conta`).

Consulta por data (somente leitura) e importação da planilha de um dia
(upload → prévia com o que será incluído/atualizado/reativado/inativado →
confirmar).
"""
from fastapi import File, Form, Request, UploadFile

from ..auth.permissoes import requer
from ..utils import relogio
from . import router, templates
from .entrada import data_iso, inteiro


@router.get('/posicao-contabil', name='posicao_contabil',
            dependencies=[requer('posicao_contabil.consultar')])
async def posicao_contabil(request: Request):
    from ..services.posicao_contabil_service import listar
    from ..services.validacao import RegraNegocioError

    params = request.query_params
    situacao = params.get('situacao') if params.get('situacao') in ('ativo', 'inativo', 'todos') else 'ativo'
    banco = (params.get('banco') or '').strip()
    conta = (params.get('conta') or '').strip()
    erro, pagina, data = None, None, relogio.hoje()
    try:
        data = data_iso(params.get('data'), 'data', default=relogio.hoje())
        pagina = listar(data, banco=banco, conta=conta, situacao=situacao,
                        pagina=inteiro(params.get('pagina'), 'página', default=1))
    except RegraNegocioError as exc:
        erro = str(exc)
    consulta = [(k, v) for k, v in (('data', data.isoformat()), ('banco', banco),
                                     ('conta', conta), ('situacao', situacao)) if v]
    return templates.TemplateResponse('posicao_contabil.html', {
        'request': request, 'data': data, 'banco': banco, 'conta': conta,
        'situacao': situacao, 'pagina': pagina, 'erro': erro, 'consulta': consulta,
    })


@router.post('/posicao-contabil/importar', name='importar_posicao_contabil',
             dependencies=[requer('posicao_contabil.importar')])
async def importar_posicao_contabil(request: Request, arquivo: UploadFile = File(...),
                                    data_import: str = Form('')):
    """Planilha de UM dia: a data vem do formulário e viaja no token."""
    from ..services.posicao_contabil_service import MSG_DATA_FUTURA, MSG_DATA_OBRIGATORIA
    from ..services.preprocessamento import (
        criar_preview,
        ler_upload_limitado,
        validar_extensao,
    )
    from ..services.validacao import RegraNegocioError
    from .importacao import render_preview

    destino = '/posicao-contabil'
    try:
        data = data_iso(data_import, 'data da posição')
        if data is None:
            raise RegraNegocioError(MSG_DATA_OBRIGATORIA)
        if data > relogio.hoje():
            raise RegraNegocioError(MSG_DATA_FUTURA)
        validar_extensao(arquivo.filename, (".csv",))
        conteudo = await ler_upload_limitado(arquivo)
        token, preview = criar_preview(
            'posicao_contabil', conteudo, arquivo.filename, request.session,
            contexto={"data": data.isoformat(), "retorno": f"{destino}?data={data.isoformat()}"})
    except RegraNegocioError as exc:
        exc.destino = exc.destino or destino
        raise
    return render_preview(request, 'posicao_contabil', token, preview)
