"""Tela de filtros reutilizáveis de regra (automacao-lancamentos R28).

Lista (situação e trecho da descrição; ordem da referência), formulário de
inclusão/alteração (a regra é texto pt-BR com termos e marcações `<F>id</F>`),
faixa de confirmação do impacto (itens e exercícios refeitos) e aviso de
exercício fechado que usa o filtro.
"""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..services import filtro_regra_service as servico
from ..services.validacao import ConfirmacaoNecessariaError, RegraNegocioError
from . import handle_exceptions, router, templates

_DESTINO = '/filtros-regra'


def _na_tela(funcao, *args, destino=_DESTINO, **kwargs):
    try:
        return funcao(*args, **kwargs)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or destino
        raise


@router.get('/filtros-regra', name='filtros_regra', dependencies=[requer('filtro.consultar')])
@handle_exceptions
async def filtros_regra(request: Request):
    from ..models import FiltroRegra
    from ..services.regra.filtros import carregar_filtros

    situacao = request.query_params.get('situacao') or 'ativo'
    busca = request.query_params.get('busca') or ''
    filtros = servico.listar(situacao, busca)
    descricoes = {f.seq_filtro_regra: f.dsc_filtro for f in FiltroRegra.query.all()}
    editar = None
    seq_editar = request.query_params.get('editar')
    if seq_editar and seq_editar.isdigit():
        editar = FiltroRegra.query.get(int(seq_editar))
    if not request.query_params.get('confirmar'):
        for chave in ('filtro_pendente_dsc', 'filtro_pendente_txt', 'filtro_pendente_versao',
                      'filtro_pendente_seq'):
            request.session.pop(chave, None)  # "Voltar" e qualquer outra abertura
    confirmar = None
    seq_conf = request.query_params.get('confirmar')
    # a faixa só aparece para o filtro DO pendente; qualquer outra abertura o descarta
    if seq_conf and seq_conf.isdigit() and \
            request.session.get('filtro_pendente_seq') == int(seq_conf):
        confirmar = {'seq': int(seq_conf), 'impacto': servico.impacto(int(seq_conf)),
                     'dsc': request.session.get('filtro_pendente_dsc', ''),
                     'txt': request.session.get('filtro_pendente_txt', ''),
                     'versao': request.session.get('filtro_pendente_versao', '')}
    return templates.TemplateResponse('filtros_regra.html', {
        'request': request, 'filtros': filtros, 'situacao': situacao, 'busca': busca,
        'rotulo': lambda txt: servico.rotulo_da_regra(txt, descricoes),
        'ativos': sorted(carregar_filtros().items()),
        'descricoes': descricoes, 'editar': editar, 'confirmar': confirmar,
        'aviso_anos_fechados': (servico.mensagem_anos_fechados(
            servico.anos_fechados(editar.seq_filtro_regra)) if editar else None),
    })


@router.post('/filtros-regra/add', name='add_filtro_regra', dependencies=[requer('filtro.incluir')])
@handle_exceptions
async def filtro_regra_add(request: Request):
    form = await request.form()
    _na_tela(servico.criar, form.get('dsc_filtro'), form.get('txt_filtro'))
    request.session['flash_sucesso'] = 'Filtro cadastrado.'
    return RedirectResponse(_DESTINO, status_code=303)


@router.post('/filtros-regra/{seq}/edit', name='edit_filtro_regra', dependencies=[requer('filtro.alterar')])
@handle_exceptions
async def filtro_regra_edit(request: Request, seq: int):
    from .entrada import inteiro

    form = await request.form()
    versao = _na_tela(inteiro, form.get('num_versao_regra'), 'versão')
    try:
        servico.alterar(seq, form.get('dsc_filtro'), form.get('txt_filtro'), versao,
                        confirmado=form.get('confirmado') == 'true')
    except ConfirmacaoNecessariaError as exc:
        # faixa de confirmação: o pendente viaja na sessão (o texto pode ser longo)
        request.session['filtro_pendente_dsc'] = form.get('dsc_filtro') or ''
        request.session['filtro_pendente_txt'] = form.get('txt_filtro') or ''
        request.session['filtro_pendente_versao'] = form.get('num_versao_regra') or ''
        request.session['filtro_pendente_seq'] = seq
        exc.destino = f"{_DESTINO}?confirmar={seq}"
        raise
    except RegraNegocioError as exc:
        exc.destino = exc.destino or f"{_DESTINO}?editar={seq}"
        raise
    for chave in ('filtro_pendente_dsc', 'filtro_pendente_txt', 'filtro_pendente_versao',
                  'filtro_pendente_seq'):
        request.session.pop(chave, None)
    request.session['flash_sucesso'] = 'Filtro alterado.'
    return RedirectResponse(_DESTINO, status_code=303)


@router.post('/filtros-regra/{seq}/inativar', name='inativar_filtro_regra',
             dependencies=[requer('filtro.excluir')])
@handle_exceptions
async def filtro_regra_inativar(request: Request, seq: int):
    _na_tela(servico.inativar, seq)
    request.session['flash_sucesso'] = servico.INATIVADO
    return RedirectResponse(_DESTINO, status_code=303)


@router.post('/filtros-regra/{seq}/reativar', name='reativar_filtro_regra',
             dependencies=[requer('filtro.reativar')])
@handle_exceptions
async def filtro_regra_reativar(request: Request, seq: int):
    _na_tela(servico.reativar, seq, destino=f"{_DESTINO}?situacao=inativo")
    request.session['flash_sucesso'] = servico.REATIVADO
    return RedirectResponse(_DESTINO, status_code=303)
