"""Repasses a beneficiários obrigatórios (desembolso R92–R93, controle-acesso
R26; CH-49a): cadastro de beneficiários."""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..models.repasse import GRUPOS, REFERENCIAS
from ..services import beneficiario_repasse_service as servico
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates

_BENEFICIARIOS = '/programacao-financeira/repasses/beneficiarios'
CAMPOS = ('nom_beneficiario', 'cod_orgao', 'num_rubrica', 'cod_grupo', 'ind_referencia')


def _na_tela(funcao, *args):
    try:
        return funcao(*args)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _BENEFICIARIOS
        raise


def _seq(texto) -> int:
    texto = str(texto or '').strip()
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 9:
        raise RegraNegocioError(servico.MSG_NAO_ENCONTRADO, destino=_BENEFICIARIOS)
    return int(texto)


def _dados(form) -> dict:
    return {c: form.get(c) if isinstance(form.get(c), str) else '' for c in CAMPOS}


@router.get(_BENEFICIARIOS, name='beneficiarios_repasse', dependencies=[requer('repasse.consultar')])
@handle_exceptions
async def beneficiarios_repasse(request: Request):
    from ..models import Orgao

    situacao = request.query_params.get('situacao')
    situacao = situacao if situacao in ('ativo', 'inativo', 'todos') else 'ativo'
    editar = request.query_params.get('editar')
    edicao = _na_tela(servico.obter, _seq(editar)) if editar else None
    if edicao is not None and edicao.ind_status != 'A':
        raise RegraNegocioError(servico.MSG_INATIVO, destino=_BENEFICIARIOS)
    linhas = servico.listar(situacao)
    rubrica_edicao = ''
    if edicao is not None:   # revisão B3: só a rubrica da edição, no plano corrente
        from ..services.natureza_rubrica_service import rubrica_da_raiz
        from ..services.qualificador_service import exercicio_corrente

        plano = exercicio_corrente()
        rubrica = rubrica_da_raiz(edicao.cod_rubrica_raiz, plano) if plano else None
        rubrica_edicao = rubrica.num_qualificador if rubrica else ''
    return templates.TemplateResponse('beneficiarios_repasse.html', {
        'request': request, 'aba': 'repasses', 'linhas': linhas, 'situacao': situacao, 'edicao': edicao,
        'rubrica_edicao': rubrica_edicao, 'grupos': GRUPOS, 'referencias': REFERENCIAS,
        'grupo_padrao': servico.grupo_padrao(),
        'orgaos': Orgao.query.filter_by(ind_status='A').order_by(Orgao.cod_orgao).all()})


@router.post(_BENEFICIARIOS, dependencies=[requer('beneficiario_repasse.manter')])
@handle_exceptions
async def criar_beneficiario_repasse(request: Request):
    form = await request.form()
    _na_tela(servico.criar, _dados(form))
    request.session['flash_sucesso'] = "Beneficiário de repasse incluído."
    return RedirectResponse(_BENEFICIARIOS, status_code=303)


@router.post(_BENEFICIARIOS + '/{seq}/alterar', dependencies=[requer('beneficiario_repasse.manter')])
@handle_exceptions
async def alterar_beneficiario_repasse(request: Request, seq: str):
    numero = _seq(seq)
    form = await request.form()
    try:
        servico.alterar(numero, _dados(form))
    except RegraNegocioError as exc:
        exc.destino = exc.destino or f'{_BENEFICIARIOS}?editar={numero}'
        raise
    request.session['flash_sucesso'] = "Beneficiário de repasse alterado."
    return RedirectResponse(_BENEFICIARIOS, status_code=303)


@router.post(_BENEFICIARIOS + '/{seq}/inativar', dependencies=[requer('beneficiario_repasse.manter')])
@handle_exceptions
async def inativar_beneficiario_repasse(request: Request, seq: str):
    _na_tela(servico.inativar, _seq(seq))
    request.session['flash_sucesso'] = "Beneficiário de repasse inativado."
    return RedirectResponse(_BENEFICIARIOS, status_code=303)


# ------------------------------------------------------------------ repasses do exercício (CH-49b)

_REPASSES = '/programacao-financeira/repasses'


@router.get(_REPASSES, name='repasses', dependencies=[requer('repasse.consultar')])
@handle_exceptions
async def repasses(request: Request):
    """desembolso R96: grade do exercício (beneficiário × 12 meses) e importação."""
    from ..services import repasse_service
    from ..utils import relogio

    from ..services.lote_documento_service import _mes

    from ..services.beneficiario_repasse_service import listar

    texto_mes, texto_ano = request.query_params.get('mes'), request.query_params.get('ano')
    hoje = relogio.hoje()
    try:
        # desembolso R100 (revisão M2): ?mes=AAAA-MM prevalece e define o exercício da grade;
        # só ?ano=: exercício passado → dezembro, corrente → mês de hoje, futuro → janeiro
        if texto_mes:
            ano, mes = _mes(texto_mes)
            repasse_service.validar_ano(str(ano))
        elif texto_ano:
            ano = repasse_service.validar_ano(texto_ano)
            mes = 12 if ano < hoje.year else (hoje.month if ano == hoje.year else 1)
        else:
            ano, mes = hoje.year, hoje.month
    except RegraNegocioError as exc:
        exc.destino = _REPASSES
        raise
    beneficiarios = listar('ativo')
    return templates.TemplateResponse('repasses.html', {
        'request': request, 'aba': 'repasses', 'g': repasse_service.grade(ano, beneficiarios),
        'p': repasse_service.painel(ano, mes, beneficiarios), 'mes_txt': f"{ano:04d}-{mes:02d}"})


@router.post(_REPASSES + '/importar', name='importar_repasse', dependencies=[requer('repasse.importar')])
@handle_exceptions
async def importar_repasse(request: Request):
    """desembolso R95: planilha mes;orgao;valor (upload → prévia → confirmar)."""
    from ..services import repasse_service
    from ..services.preprocessamento import criar_preview
    from .importacao import render_preview

    form = await request.form()
    arquivo = form.get('arquivo')
    from ..services.preprocessamento import ler_upload_limitado, validar_extensao

    try:   # revisão M3: todo erro de upload volta à tela de repasses
        ano = repasse_service.validar_ano(form.get('ano_import'))
        if arquivo is None or isinstance(arquivo, str) or not getattr(arquivo, 'filename', ''):
            raise RegraNegocioError("Escolha o arquivo da planilha.")
        validar_extensao(arquivo.filename, ('.csv', '.txt'))   # revisão A1: só CSV
        token, preview = criar_preview('repasse', await ler_upload_limitado(arquivo), arquivo.filename,
                                       request.session, contexto={"ano": ano, "retorno": f"{_REPASSES}?ano={ano}"})
    except RegraNegocioError as exc:
        exc.destino = _REPASSES
        raise
    return render_preview(request, 'repasse', token, preview)
