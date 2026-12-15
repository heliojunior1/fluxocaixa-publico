"""Web controller da tela de Saldos Bancários (modelo por fundo — F2.4).

Visão Agregado (default, soma por conta) ou Por fundo. CRUD no modelo novo:
criar/editar via gravação idempotente (chaves imutáveis), excluir = inativar.
Import CSV de transição grava no fundo GERAL (tipo IMPORTADO).
"""

from fastapi import File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..models import FundoInvestimento
from ..services import list_contas_bancarias
from ..services.saldo_conta_service import (
    criar_saldo_tela,
    editar_saldo_tela,
    inativar_saldo_tela,
)
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates

_DESTINO_FUNDO = '/saldos-bancarios?visao=fundo'

# saldo-por-fundo R27: chaves da consulta (o retorno depois de gravar só
# aceita estas — nunca URL arbitrária vinda do formulário)
_CHAVES_FILTRO = ('visao', 'seq_conta', 'seq_fundo', 'data_inicio', 'data_fim', 'origem',
                  'situacao', 'banco', 'tipo_conta', 'ordem', 'direcao', 'page')


def _layouts_saldo(request):
    from ..auth.permissoes import permissoes_do_request
    from ..services.importacao_saldo_layout import layouts_de_saldo

    if 'saldo_bancario.importar' not in permissoes_do_request(request):
        return []
    return layouts_de_saldo()


def _id(valor, campo, obrigatorio=False):
    """Inteiro na faixa do id (SQLite estoura com inteiro gigante)."""
    from ..services.saldo_listagem_service import MAIOR_ID
    from .entrada import inteiro

    numero = inteiro(valor, campo, obrigatorio=obrigatorio)
    if numero is not None and not 0 < numero <= MAIOR_ID:
        raise RegraNegocioError(f"Valor inválido para {campo}.")
    return numero


def _data_obrigatoria(valor):
    from .entrada import data_iso

    data = data_iso(valor, 'data')
    if data is None:
        raise RegraNegocioError("Informe a data do saldo.")
    return data


def _ler_filtros(params):
    from ..services.saldo_listagem_service import FiltroSaldos
    from .entrada import data_iso, inteiro

    situacao = params.get('situacao') or 'ativo'
    return FiltroSaldos(
        visao='fundo' if params.get('visao') == 'fundo' else 'agregado',
        seq_conta=_id(params.get('seq_conta'), 'conta'),
        seq_fundo=_id(params.get('seq_fundo'), 'fundo'),
        data_inicio=data_iso(params.get('data_inicio'), 'data inicial'),
        data_fim=data_iso(params.get('data_fim'), 'data final'),
        origem=params.get('origem') or None,
        situacao=situacao if situacao in ('ativo', 'inativo', 'todos') else 'ativo',
        # ausente = todos os bancos / tipos (todos marcados não vão na URL)
        bancos=params.getlist('banco') if hasattr(params, 'getlist') else [],
        tipos_conta=params.getlist('tipo_conta') if hasattr(params, 'getlist') else [],
        ordem=params.get('ordem') or 'data',
        direcao='asc' if params.get('direcao') == 'asc' else 'desc',
        pagina=inteiro(params.get('page'), 'página', default=1),
    )


def _query(pares) -> str:
    from urllib.parse import urlencode

    return urlencode([(k, v) for k, v in pares if v not in (None, '')])


def _pares_da_consulta(f, **troca):
    """Pares da query string que reproduzem a consulta (listas repetidas)."""
    valores = {
        'visao': f.visao, 'seq_conta': f.seq_conta, 'seq_fundo': f.seq_fundo,
        'data_inicio': f.data_inicio.isoformat() if f.data_inicio else None,
        'data_fim': f.data_fim.isoformat() if f.data_fim else None,
        'origem': f.origem, 'situacao': f.situacao, 'ordem': f.ordem, 'direcao': f.direcao,
        'page': f.pagina,
    }
    valores.update(troca)
    pares = [(k, v) for k, v in valores.items()]
    pares += [('banco', b) for b in (troca.get('banco', f.bancos))]
    pares += [('tipo_conta', t) for t in (troca.get('tipo_conta', f.tipos_conta))]
    return [(k, v) for k, v in pares if k not in ('banco', 'tipo_conta') or v]


def _url_de_retorno(form) -> str:
    """Volta à consulta de onde o usuário veio (só as chaves conhecidas)."""
    from urllib.parse import parse_qsl

    pares = [(k, v) for k, v in parse_qsl(form.get('retorno') or '', keep_blank_values=True)
             if k in _CHAVES_FILTRO]
    return f"/saldos-bancarios?{_query(pares)}" if pares else _DESTINO_FUNDO


@router.get('/saldos-bancarios', dependencies=[requer('saldo_bancario.consultar')])
@handle_exceptions
async def saldos_bancarios(request: Request):
    from ..models import DomicilioBancario
    from ..services.classificacao_conta_service import listar_tipos
    from ..services.saldo_listagem_service import (
        ORDENAVEIS_AGREGADO,
        ORDENAVEIS_FUNDO,
        listar,
        opcoes_banco,
        opcoes_origem,
    )

    try:
        f = _ler_filtros(request.query_params)
        contas_filtro = DomicilioBancario.query.order_by(
            DomicilioBancario.cod_banco, DomicilioBancario.num_agencia, DomicilioBancario.num_conta).all()
        # conta fora dos bancos marcados é descartada (cascata, como a referência)
        from ..services.saldo_listagem_service import validar_bancos

        f.bancos = validar_bancos(f.bancos)  # normaliza ANTES de comparar
        if f.seq_conta and f.bancos and not any(
                c.seq_conta == f.seq_conta and c.cod_banco in f.bancos for c in contas_filtro):
            f.seq_conta = None
        pagina = listar(f)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or '/saldos-bancarios'
        raise
    f.pagina = pagina.pagina
    tipos = listar_tipos(somente_ativos=False)
    consulta = _query(_pares_da_consulta(f))
    return templates.TemplateResponse('saldos_bancarios.html', {
        'request': request,
        'visao': f.visao,
        'linhas': pagina.linhas,
        'pagina': pagina,
        'f': f,
        'consulta': consulta,
        'url_pagina': lambda n: '/saldos-bancarios?' + _query(_pares_da_consulta(f, page=n)),
        'url_ordem': lambda campo: '/saldos-bancarios?' + _query(_pares_da_consulta(
            f, ordem=campo, page=1,
            direcao='asc' if f.ordem == campo and f.direcao == 'desc' else 'desc')),
        'url_visao': lambda visao: '/saldos-bancarios?' + _query(_pares_da_consulta(
            f, visao=visao, page=1, seq_fundo=None,
            ordem=f.ordem if f.ordem in (ORDENAVEIS_FUNDO if visao == 'fundo' else ORDENAVEIS_AGREGADO)
            and f.ordem != 'fundo' else 'data')),
        'ordenaveis': ORDENAVEIS_FUNDO if f.visao == 'fundo' else ORDENAVEIS_AGREGADO,
        'contas': list_contas_bancarias(),
        'contas_filtro': contas_filtro,
        'fundos': FundoInvestimento.query.filter_by(ind_status='A').order_by(FundoInvestimento.cod_fundo).all(),
        'fundos_filtro': FundoInvestimento.query.order_by(FundoInvestimento.cod_fundo).all(),
        'opcoes_origem': opcoes_origem(),
        'opcoes_banco': opcoes_banco(),
        'tipos_conta': tipos,
        # importacao-arquivos R17: layouts cadastrados (só o nome da fonte)
        'layouts_saldo': _layouts_saldo(request),
    })


@router.post('/saldos-bancarios/adicionar', name='add_saldo_bancario',
             dependencies=[requer('saldo_bancario.incluir')])
@handle_exceptions
async def add_saldo_bancario(request: Request):
    form = await request.form()
    try:
        criar_saldo_tela(
            seq_conta=_id(form.get('seq_conta'), 'conta', obrigatorio=True),
            seq_fundo=_id(form.get('seq_fundo'), 'fundo', obrigatorio=True),
            dat_saldo=_data_obrigatoria(form.get('dat_saldo')),
            val_saldo=form['val_saldo'],
            val_aplicacoes=form.get('val_aplicacoes') or '0',
            val_resgates=form.get('val_resgates') or '0',
        )
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _url_de_retorno(form)  # duplicidade, fundo/conta inativos
        raise
    return RedirectResponse(_url_de_retorno(form), status_code=303)


@router.post('/saldos-bancarios/editar', name='edit_saldo_bancario',
             dependencies=[requer('saldo_bancario.alterar')])
@handle_exceptions
async def edit_saldo_bancario(request: Request):
    form = await request.form()
    try:
        editar_saldo_tela(
            seq_conta=_id(form.get('seq_conta'), 'conta', obrigatorio=True),
            seq_fundo=_id(form.get('seq_fundo'), 'fundo', obrigatorio=True),
            dat_saldo=_data_obrigatoria(form.get('dat_saldo')),
            val_saldo=form['val_saldo'],
            val_aplicacoes=form.get('val_aplicacoes') or '0',
            val_resgates=form.get('val_resgates') or '0',
        )
    except RegraNegocioError as exc:
        # a recusa volta para a tela de saldos, não para o painel (o Referer
        # absoluto é descartado pela guarda de destino)
        exc.destino = exc.destino or _url_de_retorno(form)
        raise
    return RedirectResponse(_url_de_retorno(form), status_code=303)


@router.post('/saldos-bancarios/inativar', name='delete_saldo_bancario',
             dependencies=[requer('saldo_bancario.excluir')])
@handle_exceptions
async def inativar_saldo_bancario(request: Request):
    form = await request.form()
    try:
        inativar_saldo_tela(_id(form.get('seq_conta'), 'conta', obrigatorio=True),
                            _id(form.get('seq_fundo'), 'fundo', obrigatorio=True),
                            _data_obrigatoria(form.get('dat_saldo')))
    except RegraNegocioError as exc:
        exc.destino = exc.destino or _url_de_retorno(form)  # automatizado não é excluído
        raise
    return RedirectResponse(_url_de_retorno(form), status_code=303)


@router.post('/saldos-bancarios/importar', name='import_saldos_bancarios',
             dependencies=[requer('saldo_bancario.importar')])
@handle_exceptions
async def import_saldos_bancarios(request: Request, file: list[UploadFile] = File(...),
                                  layout: str = Form('auto')):
    # Fluxo com pré-processamento (F2.5): upload → preview → confirmar.
    # importacao-arquivos R16: VÁRIOS arquivos; o recusado não derruba os outros
    from ..services.preprocessamento import criar_preview_varios, ler_varios
    from .importacao import render_preview

    try:
        # a tela de saldos lê texto delimitado (.csv ou .txt — fontes de layout
        # cadastrado podem usar .txt); o .xlsx falhava na leitura
        arquivos = await ler_varios(file, extensoes=('.csv', '.txt'))
        # importacao-arquivos R17: auto | modelo | fonte:<seq> (layout cadastrado)
        import re

        escolha = layout if layout in ('auto', 'modelo') or re.fullmatch(
            r'fonte:[0-9]{1,9}', layout or '') else 'auto'
        token, preview = criar_preview_varios('saldos', arquivos, request.session,
                                              {'layout': escolha})
    except RegraNegocioError as exc:
        exc.destino = exc.destino or '/saldos-bancarios'
        raise
    return render_preview(request, 'saldos', token, preview)


@router.get('/saldos-bancarios/modelo-csv', name='modelo_csv_saldos',
            dependencies=[requer('saldo_bancario.importar')])
@handle_exceptions
async def modelo_csv_saldos():
    from fastapi.responses import Response

    conteudo = (
        # importacao-arquivos R16: data dd/mm/aaaa e número brasileiro estrito
        "Data;Banco;Agencia;Conta;CodFundo;Aplicacoes;Resgates;Saldo\n"
        "11/07/2026;104;0001;12345-6;GERAL;0,00;0,00;1.000.000,00\n"
    )
    return Response(conteudo, media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=modelo_saldos.csv"})
