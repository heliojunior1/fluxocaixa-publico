"""Web controller da programação de desembolso (spec desembolso R21–R22)."""
from decimal import Decimal, InvalidOperation

from fastapi import File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..services.orgao_service import listar_orgaos
from ..services.validacao import RegraNegocioError
from ..services.programacao_service import avisos_de_coexistencia, registrar_cota, visao_anual
from . import handle_exceptions, router, templates
from .entrada import inteiro
from ..utils import relogio


@router.get('/desembolso/programacao', name='programacao_desembolso',
            dependencies=[requer('programacao.consultar')])
@handle_exceptions
async def programacao_desembolso(request: Request):
    ano_raw = request.query_params.get('ano') or ''
    ano = int(ano_raw) if ano_raw.isdigit() else relogio.hoje().year
    orgaos = listar_orgaos(status='ativo')
    return templates.TemplateResponse('programacao_desembolso.html', {
        'request': request,
        'ano': ano,
        'linhas': visao_anual(ano),
        'orgaos': orgaos,
        'nomes_orgaos': {o.cod_orgao: o.nom_orgao for o in orgaos},
        'qualificadores_despesa': _qualificadores_de_despesa(ano),
        'fontes': _fontes_do_ano(ano),
        'avisos': avisos_de_coexistencia(ano),
    })


def _valor(raw) -> Decimal:
    """Valor da cota: número finito (NaN, Infinity e texto são recusados)."""
    try:
        valor = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        raise RegraNegocioError("Informe um valor de cota válido.")
    if not valor.is_finite():
        raise RegraNegocioError("Informe um valor de cota válido.")
    return valor


def _qualificadores_de_despesa(ano: int) -> list:
    """Qualificadores ativos de despesa do plano do ano (R21: a cota só
    aceita esses)."""
    from ..models import Qualificador
    from ..services.qualificador_service import resolver_exercicio_do_plano

    plano = resolver_exercicio_do_plano(ano)
    # despesa = raiz começando por "2" (`tipo_fluxo`); o LIKE poupa a subida
    # pela cadeia de pais de cada receita
    return [q for q in Qualificador.query.filter_by(num_ano_exercicio=plano, ind_status='A')
            .filter(Qualificador.num_qualificador.like('2%'))
            .order_by(Qualificador.num_qualificador).all() if q.tipo_fluxo == 'despesa']


def _fontes_do_ano(ano: int) -> list:
    """Fontes ativas vigentes no ano; sem catálogo do ano, todas as ativas."""
    from ..services.fonte_recurso_service import listar_fontes

    from ..services.programacao_service import fonte_do_ano

    do_ano = listar_fontes(exercicio=ano, status='ativo')
    if do_ano:
        return do_ano
    # sem catálogo do ano: UMA opção por código, a vigente mais próxima
    codigos = sorted({f.codigo_completo for f in listar_fontes(status='ativo')})
    return [fonte_do_ano(codigo, ano) for codigo in codigos]


@router.post('/desembolso/programacao/cota', name='registrar_cota_route',
             dependencies=[requer('programacao.manter')])
@handle_exceptions
async def registrar_cota_route(request: Request):
    form = await request.form()
    num_ano = inteiro(form.get('num_ano'), 'ano', obrigatorio=True)
    if not 1900 <= num_ano <= 9998:
        raise RegraNegocioError("Informe o ano da cota entre 1900 e 9998.")
    registrar_cota(
        num_ano=num_ano, num_mes=inteiro(form.get('num_mes'), 'mês', obrigatorio=True),
        cod_orgao=inteiro(form.get('cod_orgao'), 'órgão', obrigatorio=True),
        val_cota=_valor(form.get('val_cota')),
        dsc_referencia_ato=form.get('dsc_referencia_ato', ''),
        seq_qualificador=inteiro(form.get('seq_qualificador'), 'qualificador'),
        seq_fonte_recurso=inteiro(form.get('seq_fonte_recurso'), 'fonte'))
    return RedirectResponse(f"/desembolso/programacao?ano={num_ano}", status_code=303)


@router.post('/desembolso/programacao/importar', name='importar_programacao',
             dependencies=[requer('programacao.importar')])
@handle_exceptions
async def importar_programacao(request: Request, arquivo: UploadFile = File(...),
                               ano_import: int = Form(...)):
    """Importa o decreto de programação (upload → preview → confirmar)."""
    from ..services.preprocessamento import criar_preview
    from .importacao import render_preview

    token, preview = criar_preview(
        'programacao', await _ler(arquivo), arquivo.filename, request.session,
        contexto={"ano": ano_import})
    return render_preview(request, 'programacao', token, preview)


async def _ler(arquivo):
    """Upload com teto de bytes e extensão validada (importacao-arquivos R6)."""
    from ..services.preprocessamento import ler_upload_limitado, validar_extensao

    validar_extensao(arquivo.filename)
    return await ler_upload_limitado(arquivo)
