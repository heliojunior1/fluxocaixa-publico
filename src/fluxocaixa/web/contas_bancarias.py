"""Web controller da gestão de contas bancárias (spec cadastros-nucleo R19–R22)."""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..services import classificacao_conta_service as classificacao
from ..services.conta_bancaria_service import (
    alterar_conta,
    conta_tem_vinculos,
    criar_conta,
    inativar_conta,
    listar_contas,
    reativar_conta,
)
from ..services.validacao import ConfirmacaoNecessariaError, RegraNegocioError
from ..utils import relogio
from . import handle_exceptions, router, templates
from .entrada import data_iso


def _pendente_de_confirmacao(request):
    """Faixa de confirmação da inativação. A query só diz QUAL conta e QUAL
    data; a conta e o impacto são lidos do banco — link forjado não mostra
    faixa para conta inexistente ou já inativa, e o número é o de agora."""
    from ..models import DomicilioBancario, PosicaoFundo
    from ..models.base import db

    seq = request.query_params.get('confirmar_inativacao') or ''
    dia = data_iso(request.query_params.get('data'), 'data')
    if not seq.isdigit() or dia is None:
        return None
    conta = db.session.get(DomicilioBancario, int(seq))
    if conta is None or conta.ind_status != 'A':
        return None
    saldos = PosicaoFundo.query.filter(
        PosicaoFundo.seq_conta == conta.seq_conta, PosicaoFundo.ind_status == 'A',
        PosicaoFundo.dat_saldo >= dia).count()
    return {'seq': conta.seq_conta, 'data': dia.isoformat(),
            'data_br': dia.strftime('%d/%m/%Y'), 'saldos': saldos,
            'conta': f"{conta.cod_banco}/{conta.num_agencia}/{conta.num_conta}"}


@router.get('/contas-bancarias', dependencies=[requer('conta.consultar')])
@handle_exceptions
async def contas_bancarias(request: Request):
    cod_banco = request.query_params.get('cod_banco') or None
    num_agencia = request.query_params.get('num_agencia') or None
    num_conta = request.query_params.get('num_conta') or None
    dsc = request.query_params.get('dsc') or None
    status = request.query_params.get('status') or 'ativo'
    num_conta_anterior = request.query_params.get('num_conta_anterior') or None
    tipo = request.query_params.get('tipo') or None
    grupo = request.query_params.get('grupo') or None

    try:
        lista = listar_contas(cod_banco=cod_banco, num_agencia=num_agencia,
                              num_conta=num_conta, dsc=dsc, status=status,
                              num_conta_anterior=num_conta_anterior, tipo=tipo,
                              seq_grupo_conta=grupo)
    except RegraNegocioError as exc:
        exc.destino = '/contas-bancarias'
        raise
    tipos = classificacao.listar_tipos()
    sigla_do_tipo = {t.seq_tipo_conta: t.txt_sigla for t in tipos}
    contas_view = [
        {
            'seq_conta': c.seq_conta,
            'cod_banco': c.cod_banco,
            'num_agencia': c.num_agencia,
            'num_conta': c.num_conta,
            'dsc_conta': c.dsc_conta or '',
            'num_conta_anterior': c.num_conta_anterior or '',
            'dat_inativacao': c.dat_inativacao,
            'seq_tipo_conta': c.seq_tipo_conta,
            'tipo_sigla': sigla_do_tipo.get(c.seq_tipo_conta),
            'ativo': c.ind_status == 'A',
            # Tripla desabilitada no modal quando há vínculos (conveniência de
            # UI — a proteção real é o serviço, R21)
            'tem_vinculos': conta_tem_vinculos(c.seq_conta),
        }
        for c in lista
    ]
    return templates.TemplateResponse(
        'contas_bancarias.html',
        {
            'request': request,
            'contas': contas_view,
            'filtros': {'cod_banco': cod_banco or '', 'num_agencia': num_agencia or '',
                        'num_conta': num_conta or '', 'dsc': dsc or '',
                        'status': status, 'num_conta_anterior': num_conta_anterior or '',
                        'tipo': tipo or '', 'grupo': grupo or ''},
            'tipos': tipos,
            'grupos': classificacao.listar_grupos(),
            'hoje_iso': relogio.hoje().isoformat(),
            'confirmar_inativacao': _pendente_de_confirmacao(request),
        },
    )


@router.post('/contas-bancarias/adicionar', name='add_conta_bancaria',
             dependencies=[requer('conta.incluir')])
@handle_exceptions
async def add_conta_bancaria(request: Request):
    form = await request.form()
    criar_conta(form.get('cod_banco', ''), form.get('num_agencia', ''),
                form.get('num_conta', ''), form.get('dsc_conta', ''),
                num_conta_anterior=form.get('num_conta_anterior', ''),
                seq_tipo_conta=form.get('seq_tipo_conta', ''))
    return RedirectResponse('/contas-bancarias', status_code=303)


@router.post('/contas-bancarias/{seq_conta}/editar', name='edit_conta_bancaria',
             dependencies=[requer('conta.alterar')])
@handle_exceptions
async def edit_conta_bancaria(request: Request, seq_conta: int):
    form = await request.form()
    alterar_conta(seq_conta, form.get('cod_banco', ''), form.get('num_agencia', ''),
                  form.get('num_conta', ''), form.get('dsc_conta', ''),
                  num_conta_anterior=form.get('num_conta_anterior', ''),
                  seq_tipo_conta=form.get('seq_tipo_conta', ...))
    return RedirectResponse('/contas-bancarias', status_code=303)


@router.post('/contas-bancarias/{seq_conta}/inativar', name='inativar_conta_bancaria',
             dependencies=[requer('conta.excluir')])
@handle_exceptions
async def inativar_conta_bancaria(request: Request, seq_conta: int):
    form = await request.form()
    data = data_iso(form.get('dat_inativacao'), 'data de inativação')
    try:
        inativar_conta(seq_conta, dat_inativacao=data,
                       confirmado=form.get('confirmado') == 'true')
    except ConfirmacaoNecessariaError as exc:
        # segunda etapa: a tela mostra a faixa que reenvia confirmando
        dia = (data or relogio.hoje()).isoformat()
        exc.destino = f"/contas-bancarias?confirmar_inativacao={seq_conta}&data={dia}"
        raise
    except RegraNegocioError as exc:
        exc.destino = exc.destino or '/contas-bancarias'
        raise
    return RedirectResponse('/contas-bancarias', status_code=303)


@router.post('/contas-bancarias/{seq_conta}/reativar', name='reativar_conta_bancaria',
             dependencies=[requer('conta.reativar')])
@handle_exceptions
async def reativar_conta_bancaria(request: Request, seq_conta: int):
    reativar_conta(seq_conta)
    # Mantém o filtro "todas" — é de onde a ação de reativar é acionada
    return RedirectResponse('/contas-bancarias?status=todas', status_code=303)
