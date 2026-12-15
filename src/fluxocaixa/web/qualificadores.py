from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..services import (
    create_qualificador,
    delete_qualificador_service,
    list_active_qualificadores,
    list_root_qualificadores,
    update_qualificador,
)
from . import handle_exceptions, router, templates
from .entrada import inteiro
from ..utils import relogio


@router.get('/qualificadores', dependencies=[requer('qualificador.consultar')])
@handle_exceptions
async def qualificadores(request: Request):

    from ..services.qualificador_service import (
        candidatas_para_heranca,
        exercicios_com_plano,
        resolver_exercicio_do_plano,
    )
    from .entrada import inteiro

    # F10.4 (R28): a tela exibe UM exercício por vez. Default = ano corrente
    # RESOLVIDO pelo plano (nunca o relógio cru — pré-abertura resolve para o
    # plano base; pós-abertura o usuário troca no combo).
    exercicios = exercicios_com_plano()
    exercicio = inteiro(request.query_params.get('exercicio'), 'exercicio',
                        default=resolver_exercicio_do_plano(relogio.hoje().year))
    qualificadores_raiz = list_root_qualificadores(exercicio)
    todos_qualificadores = list_active_qualificadores(exercicio)
    # Fluxo de confirmação em duas etapas (spec cadastros-nucleo R4)
    confirmar_exclusao = None
    impacto_exclusao = None
    destinos_transferencia = []
    seq_confirmar = request.query_params.get('confirmar_exclusao')
    from . import _tem_permissao as tem_permissao

    # a faixa (com os valores do impacto) é de quem pode inativar
    if seq_confirmar and seq_confirmar.isdigit() and tem_permissao(request, 'qualificador.excluir'):
        from ..models import Qualificador
        from ..services.qualificador_service import impacto_da_inativacao
        from ..services.validacao import RegraNegocioError

        confirmar_exclusao = Qualificador.query.get(int(seq_confirmar))
        # R4: o impacto é recalculado do banco (o número é o de agora); link
        # para qualificador inexistente ou já inativo não mostra a faixa
        try:
            impacto_exclusao = impacto_da_inativacao(int(seq_confirmar))
            # R38: destinos válidos para transferir em vez de desligar
            from ..services.qualificador_service import destinos_para_transferencia

            destinos_transferencia = destinos_para_transferencia(int(seq_confirmar))
        except RegraNegocioError:
            confirmar_exclusao = None

    # R39: inativos do exercício (para reativar) e a prévia da reativação
    from ..models import Qualificador as _Q

    inativos = []
    confirmar_reativacao = None
    if tem_permissao(request, 'qualificador.reativar'):
        from ..models.qualificador import chave_codigo

        inativos = sorted(_Q.query.filter_by(num_ano_exercicio=exercicio, ind_status='I').all(),
                          key=lambda x: chave_codigo(x.num_qualificador))
        seq_reat = request.query_params.get('confirmar_reativacao')
        if seq_reat and seq_reat.isdigit():
            from ..services.qualificador_service import impacto_da_reativacao
            from ..services.validacao import RegraNegocioError

            try:
                confirmar_reativacao = {'qualificador': _Q.query.get(int(seq_reat)),
                                        'impacto': impacto_da_reativacao(int(seq_reat))}
            except RegraNegocioError:
                confirmar_reativacao = None

    # Banner de "folha vira pai" (R13) — mesmo padrão de duas etapas, com o
    # cadastro pendente carregado para reenvio.
    confirmar_pai = None
    seq_pai = request.query_params.get('confirmar_pai')
    if seq_pai and seq_pai.isdigit():
        from ..models import Qualificador
        pai = Qualificador.query.get(int(seq_pai))
        if pai is not None:
            confirmar_pai = {
                'pai': pai,
                'num': request.query_params.get('pend_num', ''),
                'dsc': request.query_params.get('pend_dsc', ''),
            }

    # F6.5: a tela precisa mostrar a categoria E DE ONDE ela veio. Herança sem
    # visibilidade é armadilha — "por que esta rubrica entrou no piso da
    # saúde?" não pode ser pergunta que só o código responde, que é justamente
    # a situação da heurística que estamos removendo.
    from ..services.categoria_fiscal_service import (
        categoria_resolvida,
        criar_memo,
        siglas_ativas,
    )

    memo = criar_memo()
    origem_categoria = {}
    for q in todos_qualificadores:
        resolvida = categoria_resolvida(q, memo)
        if resolvida is None:
            continue
        origem_categoria[q.seq_qualificador] = {
            'sigla': resolvida.txt_sigla,
            'propria': q.cod_categoria_fiscal is not None,
        }

    # R40: busca e situação — com qualquer uma delas, lista plana
    from ..services.qualificador_service import listar_qualificadores
    from ..services.validacao import RegraNegocioError

    busca = (request.query_params.get('busca') or '').strip()
    situacao = request.query_params.get('situacao') or 'ativo'
    lista_plana = None
    if busca or situacao != 'ativo':
        try:
            lista_plana = listar_qualificadores(exercicio, busca=busca, situacao=situacao)
        except RegraNegocioError as exc:
            exc.destino = f"/qualificadores?exercicio={exercicio}"
            raise

    return templates.TemplateResponse(
        'qualificadores.html',
        {
            'request': request,
            'qualificadores': qualificadores_raiz,
            'lista_plana': lista_plana,
            # R40: indicadores também nos nós da árvore (visão padrão)
            'vinculos_arvore': _vinculos_da_arvore(todos_qualificadores) if lista_plana is None else None,
            'filtro_busca': busca,
            'filtro_situacao': situacao,
            'todos_qualificadores': todos_qualificadores,
            'confirmar_exclusao': confirmar_exclusao,
            'inativos': inativos,
            'confirmar_reativacao': confirmar_reativacao,
            'impacto_exclusao': impacto_exclusao,
            'destinos_transferencia': destinos_transferencia,
            'confirmar_pai': confirmar_pai,
            'categorias_fiscais': siglas_ativas(),
            'origem_categoria': origem_categoria,
            'exercicios': exercicios,
            'exercicio_selecionado': exercicio,
            # F10.5 (R30): rubricas cuja identidade pode ser herdada por uma
            # criação neste exercício (C3/C4/C7).
            'candidatas_heranca': (
                candidatas_para_heranca(exercicio) if exercicio else []),
        },
    )


def _categoria_do_form(form):
    """Categoria fiscal do form — vazio significa "sem marcação própria"."""
    return inteiro(form.get('cod_categoria_fiscal'), 'categoria fiscal')


def _confirmado(form) -> bool:
    return str(form.get('confirmado', '')).lower() == 'true'


def _reerguer_com_confirmacao(exc, seq_pai, num, desc):
    """Pedido de confirmação vira banner de duas etapas, no padrão do R4.

    ⚠️ O payload viaja na query porque o banner precisa REENVIAR o mesmo POST
    depois do "sim" — só o `seq` (como na exclusão) não bastaria: aqui o que
    está pendente é um cadastro inteiro (código, descrição, pai), e perdê-lo
    obrigaria o usuário a redigitar tudo depois de confirmar.
    """
    from urllib.parse import urlencode

    params = {'confirmar_pai': seq_pai, 'pend_num': num or '',
              'pend_dsc': desc or ''}
    # relança o PRÓPRIO erro, só com o destino do banner: recriar um erro
    # genérico perderia operação e impacto da resposta da API (R20)
    exc.destino = f"/qualificadores?{urlencode(params)}"
    raise exc


@router.post('/qualificadores/add', name='add_qualificador', dependencies=[requer('qualificador.incluir')])
@handle_exceptions
async def add_qualificador_route(request: Request):
    from ..services.validacao import ConfirmacaoNecessariaError, RegraNegocioError

    form = await request.form()
    num_qualif = form.get('num_qualificador')
    desc = form.get('dsc_qualificador')
    pai_id = form.get('cod_qualificador_pai')

    cod_qualificador_pai = int(pai_id) if pai_id and pai_id != '' else None
    cod_categoria_fiscal = _categoria_do_form(form)
    # F10.4 (R28): a criação herda o exercício selecionado na tela.
    from .entrada import inteiro
    num_ano_exercicio = inteiro(
        form.get('num_ano_exercicio'), 'num_ano_exercicio')
    # F10.5 (R30): herança opcional da identidade estável (C3/C4/C7).
    cod_rubrica_raiz = inteiro(form.get('herdar_raiz'), 'herdar_raiz')

    try:
        create_qualificador(num_qualif, desc, cod_qualificador_pai,
                            confirmado=_confirmado(form),
                            cod_categoria_fiscal=cod_categoria_fiscal,
                            num_ano_exercicio=num_ano_exercicio,
                            cod_rubrica_raiz=cod_rubrica_raiz)
    except RegraNegocioError as exc:
        if isinstance(exc, ConfirmacaoNecessariaError):
            _reerguer_com_confirmacao(exc, cod_qualificador_pai, num_qualif, desc)
        raise

    return RedirectResponse(request.url_for('qualificadores'), status_code=303)


@router.post('/qualificadores/abrir-exercicio', name='abrir_exercicio',
             dependencies=[requer('exercicio.abrir')])
@handle_exceptions
async def abrir_exercicio_route(request: Request):
    """F10.3 (R29): abertura de exercício por cópia explícita e confirmada."""
    from ..services.qualificador_service import abrir_exercicio
    from .entrada import inteiro

    form = await request.form()
    ano_origem = inteiro(form.get('exercicio_origem'), 'exercício de origem',
                         obrigatorio=True)
    ano_novo = inteiro(form.get('exercicio_novo'), 'exercício novo',
                       obrigatorio=True)
    abrir_exercicio(ano_origem, ano_novo, confirmado=_confirmado(form))
    return RedirectResponse(
        f"/qualificadores?exercicio={ano_novo}", status_code=303)


@router.post('/qualificadores/edit/{seq_qualificador}', dependencies=[requer('qualificador.alterar')])
@handle_exceptions
async def edit_qualificador_route(request: Request, seq_qualificador: int):
    """Edição só da descrição e da categoria (cadastros-nucleo R18, como a
    referência): código e pai vão travados no formulário e o serviço recusa
    valor diferente do gravado."""
    form = await request.form()
    pai_id = form.get('cod_qualificador_pai')
    update_qualificador(seq_qualificador, form.get('num_qualificador'),
                        form.get('dsc_qualificador'),
                        inteiro(pai_id, 'qualificador pai'),
                        cod_categoria_fiscal=_categoria_do_form(form))
    return RedirectResponse(request.url_for('qualificadores'), status_code=303)


@router.post('/qualificadores/delete/{seq_qualificador}', name='delete_qualificador', dependencies=[requer('qualificador.excluir')])
@handle_exceptions
async def delete_qualificador_route(request: Request, seq_qualificador: int):
    from ..services.validacao import ConfirmacaoNecessariaError

    form = await request.form()
    confirmado = str(form.get('confirmado', '')).lower() == 'true'
    # o número que a pessoa viu na faixa: se mudou, o serviço pergunta de novo
    from .entrada import inteiro

    previsto = None
    if form.get('lancamentos_previstos') is not None:
        previsto = {'lancamentos': inteiro(form.get('lancamentos_previstos'), 'lançamentos'),
                    'itens_mapeamento': inteiro(form.get('itens_previstos'), 'itens')}
    try:
        delete_qualificador_service(seq_qualificador, confirmado=confirmado, previsto=previsto)
    except ConfirmacaoNecessariaError as exc:
        # Leva o usuário ao banner de confirmação (duas etapas — R4). Pelo
        # TIPO do erro, não por trecho da mensagem (infraestrutura-banco R20).
        exc.destino = f"/qualificadores?confirmar_exclusao={seq_qualificador}"
        raise
    return RedirectResponse(request.url_for('qualificadores'), status_code=303)


@router.post('/qualificadores/{seq_qualificador}/transferir', name='transferir_qualificador',
             dependencies=[requer('qualificador.excluir')])
@handle_exceptions
async def transferir_qualificador_route(request: Request, seq_qualificador: int):
    """Inativa transferindo os vínculos do exercício (cadastros-nucleo R38).
    A faixa já mostrou o impacto: o POST leva a confirmação e o número visto;
    se o banco mudou, o serviço pergunta de novo e a faixa volta."""
    from ..services.qualificador_service import transferir_e_inativar
    from ..services.validacao import RegraNegocioError
    from .entrada import inteiro

    form = await request.form()
    destino = inteiro(form.get('seq_destino'), 'destino')
    # só compara o número visto quando ele veio (a faixa sempre manda)
    previsto = None
    if form.get('lancamentos_previstos') is not None:
        previsto = {'lancamentos': inteiro(form.get('lancamentos_previstos'), 'lançamentos'),
                    'itens_mapeamento': inteiro(form.get('itens_previstos'), 'itens')}
    try:
        novo = transferir_e_inativar(seq_qualificador, destino,
                                     confirmado=form.get('confirmado') == 'true',
                                     previsto=previsto)
    except RegraNegocioError as exc:
        exc.destino = f"/qualificadores?confirmar_exclusao={seq_qualificador}"
        raise
    request.session['flash'] = f"Vínculos transferidos para {novo.num_qualificador}"
    return RedirectResponse(request.url_for('qualificadores'), status_code=303)


@router.post('/qualificadores/{seq_qualificador}/reativar', name='reativar_qualificador',
             dependencies=[requer('qualificador.reativar')])
@handle_exceptions
async def reativar_qualificador_route(request: Request, seq_qualificador: int):
    """Reativação (cadastros-nucleo R39). Sem confirmação o serviço devolve a
    prévia, que a tela mostra na faixa; a faixa confirma."""
    from ..services.qualificador_service import reativar_qualificador
    from ..services.validacao import ConfirmacaoNecessariaError, RegraNegocioError

    form = await request.form()
    confirmado = form.get('confirmado') == 'true'
    # checkbox: ausente no POST da faixa = desmarcado; o botão da lista não o envia
    religar = form.get('religar_itens') == 'S' if confirmado else True
    try:
        resultado = reativar_qualificador(seq_qualificador, religar_itens=religar,
                                          confirmado=confirmado)
    except ConfirmacaoNecessariaError as exc:
        exc.destino = (f"/qualificadores?exercicio={_ano_de(seq_qualificador)}"
                       f"&confirmar_reativacao={seq_qualificador}")
        raise
    except RegraNegocioError as exc:
        exc.destino = exc.destino or f"/qualificadores?exercicio={_ano_de(seq_qualificador)}"
        raise
    from ..services.qualificador_service import MOTIVO_ITEM_DO_PAI

    # mensagens da referência
    partes = ["Qualificador reativado com sucesso."]
    if resultado.get('pai'):
        partes.append("Os itens de mapeamento e lançamentos ativos do pai foram "
                      "transferidos para o filho.")
    if any(f.get('motivo') == MOTIVO_ITEM_DO_PAI for f in resultado['fora']):
        partes.append("O item de mapeamento próprio não foi religado, porque o "
                      "qualificador recebeu o item do pai.")
    else:
        partes.append(f"{len(resultado['religados'])} item(ns) religado(s); "
                      f"{len(resultado['fora'])} ficaram de fora.")
    request.session['flash_sucesso'] = " ".join(partes)
    return RedirectResponse(f"/qualificadores?exercicio={_ano_de(seq_qualificador)}",
                            status_code=303)


def _ano_de(seq_qualificador: int):
    """Exercício do qualificador — o redirect volta à tela DELE."""
    from ..models import Qualificador

    q = Qualificador.query.get(seq_qualificador)
    return q.num_ano_exercicio if q else ''



def _vinculos_da_arvore(qualificadores):
    from ..services.qualificador_service import indicadores_de_vinculo

    lanc, item = indicadores_de_vinculo([q.seq_qualificador for q in qualificadores])
    return {"lancamento": lanc, "item": item}
