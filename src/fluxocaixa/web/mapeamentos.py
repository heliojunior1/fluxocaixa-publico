"""Tela de mapeamentos com builder, validação e preview (spec R10/R11).

O texto é a verdade: o builder é açúcar de UI que gera `txt_regra`. Conferir a
regra (R29) não grava, mas exige incluir OU alterar mapeamento, como a
referência; montar a regra pelo builder exige só consulta.
"""
import json

from fastapi import Form, Request
from fastapi.responses import JSONResponse, RedirectResponse

from ..auth.permissoes import permissoes_do_request, requer, requer_alguma
from ..models import Classificacao, SistemaExterno
from ..services.mapeamento_service import (
    MAPEAMENTO_REATIVADO,
    alterar_mapeamento,
    criar_mapeamento,
    impacto_inativacao_mapeamento,
    inativar_mapeamento,
    listar_mapeamentos,
    reativar_mapeamento,
)
from ..services.qualificador_service import (
    list_despesa_qualificadores_folha,
    list_receita_qualificadores_folha,
    resolver_exercicio_do_plano,
)
from ..services.regra import validar_regra
from ..services.regra.conferencia import (
    MAPEAMENTO_OBRIGATORIO,
    ConferenciaIndisponivelError,
    conferir_regra,
)
from ..services.regra.sobreposicao import verificar_sobreposicao
from ..services.regra.builder import ROTULOS_OPERADOR, montar_regra, regra_para_builder
from ..services.termo_regra_service import listar_termos
from ..services.validacao import ConfirmacaoNecessariaError, RegraNegocioError
from . import handle_exceptions, router, templates
from .entrada import inteiro


def _exercicio_combo():
    """F10.4 (R28): combos de tela oferecem o plano do exercício corrente
    RESOLVIDO — nunca a união de todos os planos."""
    from ..services.qualificador_service import exercicio_corrente

    return exercicio_corrente()

_DESTINO = '/mapeamentos'



def _itens_do_form(itens_raw: str) -> list[dict]:
    """Hidden com JSON → list[dict] (padrão `json_layout_raw` da extração).

    Só desserializa; validação de conteúdo é do serviço.
    """
    try:
        itens = json.loads(itens_raw or '[]')
    except json.JSONDecodeError as exc:
        raise RegraNegocioError(f"Itens inválidos: {exc}")
    if not isinstance(itens, list):
        raise RegraNegocioError("Itens inválidos: esperava uma lista")
    return itens


def _sistemas_do_form(mapeamento):
    """Sistemas ativos; na edição, também o do mapeamento mesmo que inativado
    depois — senão o select bloqueado mostraria outro sistema e a prévia
    consultaria a staging errada."""
    sistemas = (SistemaExterno.query.filter_by(ind_status='A')
                .order_by(SistemaExterno.txt_sigla).all())
    if mapeamento is not None and mapeamento.sistema_origem is not None \
            and mapeamento.sistema_origem not in sistemas:
        sistemas.append(mapeamento.sistema_origem)
    return sistemas


def _combo_de_qualificadores(exercicio, mapeamento, ano, itens):
    """Folhas do plano, SEM as que têm lançamento manual ou importado ativo no
    exercício (o item geraria automáticos por cima do registro
    humano), mantendo as dos itens já existentes. Só o combo: o servidor não
    recusa (como a referência)."""
    from datetime import date

    from ..models import Movimento
    from ..services.dominio_lancamento import ORIGEM_AUTOMATICO, resolver_origem

    folhas = (list_receita_qualificadores_folha(exercicio)
              + list_despesa_qualificadores_folha(exercicio))
    # o filtro depende do exercício DO MAPEAMENTO: na inclusão ele ainda não
    # foi escolhido (o campo é digitado na tela), então o combo vem completo
    try:
        ano = int(ano or (mapeamento.num_ano_exercicio if mapeamento else 0) or 0)
    except (TypeError, ValueError):
        ano = 0
    if not 1 <= ano <= 9999:
        return folhas + _qualificadores_dos_itens_fora(folhas, itens)
    com_humano = {seq for (seq,) in (
        Movimento.query.with_entities(Movimento.seq_qualificador)
        .filter(Movimento.ind_status == 'A',
                Movimento.cod_origem_lancamento
                != resolver_origem(ORIGEM_AUTOMATICO).cod_origem_lancamento,
                Movimento.dat_lancamento.between(date(ano, 1, 1), date(ano, 12, 31)))
        .distinct().all())}
    dos_itens = {i.get('seq_qualificador') for i in itens}
    combo = [q for q in folhas
             if q.seq_qualificador not in com_humano or q.seq_qualificador in dos_itens]
    return combo + _qualificadores_dos_itens_fora(folhas, itens)


def _qualificadores_dos_itens_fora(folhas, itens):
    """Qualificadores dos itens existentes que não estão entre as folhas
    ativas (inativado, virou pai): entram no combo, senão o navegador
    selecionaria outra opção e o salvar regravaria o item em silêncio."""
    from ..models import Qualificador

    presentes = {q.seq_qualificador for q in folhas}
    faltam = {i.get('seq_qualificador') for i in itens} - presentes - {None}
    return [q for q in (Qualificador.query.get(s) for s in sorted(faltam)) if q is not None]


def _contexto_form(request, mapeamento=None, postado=None, aviso_sobreposicao=None,
                   aviso_itens=None):
    """`postado`: cabeçalho e itens do POST que voltou para confirmação da
    sobreposição (R36) — o formulário reaparece como o usuário deixou."""
    termos = listar_termos(apenas_ativos=True)
    # Na edição, as folhas do plano do exercício DO MAPEAMENTO
    # (automacao-lancamentos R22); na inclusão, o do exercício corrente.
    exercicio = (resolver_exercicio_do_plano(mapeamento.num_ano_exercicio)
                 if mapeamento is not None else _exercicio_combo())
    itens = []
    if postado is not None:
        for item in postado['itens']:
            itens.append({
                'seq_item_mapeamento': item.get('seq_item_mapeamento'),
                'seq_qualificador': item.get('seq_qualificador'),
                'txt_regra': item.get('txt_regra'),
                'ind_inversao_sinal': item.get('ind_inversao_sinal', '0'),
                'ind_status': item.get('ind_status', 'A'),
                **regra_para_builder(item.get('txt_regra') or ''),
            })
    elif mapeamento is not None:
        # inativos também: é no formulário que o item é reativado
        for item in sorted(mapeamento.itens, key=lambda i: (i.ind_status != 'A',
                                                             i.seq_item_mapeamento)):
            estado = regra_para_builder(item.txt_regra)
            itens.append({
                'seq_item_mapeamento': item.seq_item_mapeamento,
                'seq_qualificador': item.seq_qualificador,
                'txt_regra': item.txt_regra,
                'ind_inversao_sinal': item.ind_inversao_sinal,
                'ind_status': item.ind_status,
                **estado,
            })
    from ..services.exercicio_service import fechado

    cabecalho = {
        'num_ano_exercicio': mapeamento.num_ano_exercicio if mapeamento else '',
        'seq_sistema_origem': mapeamento.seq_sistema_origem if mapeamento else None,
        'dsc_mapeamento': mapeamento.dsc_mapeamento if mapeamento else '',
    }
    if postado is not None:
        cabecalho['dsc_mapeamento'] = postado['dsc_mapeamento']
        if mapeamento is None:
            cabecalho['num_ano_exercicio'] = postado['num_ano_exercicio'] or ''
            cabecalho['seq_sistema_origem'] = postado['seq_sistema_origem']
    return {
        'request': request,
        'mapeamento': mapeamento,
        'cabecalho': cabecalho,
        'aviso_sobreposicao': aviso_sobreposicao,
        'aviso_itens': aviso_itens,
        # as confirmações já dadas viajam no reenvio: sem isso as duas faixas
        # (sobreposição e itens) se alternavam e o salvar nunca acontecia
        'confirmado': bool(postado and postado.get('confirmado')),
        'confirmado_itens': bool(postado and postado.get('confirmado_itens')),
        # sem conferir regra de exercício fechado
        'exercicio_fechado': bool(mapeamento is not None
                                  and fechado(mapeamento.num_ano_exercicio)),
        'pode_validar': (not (mapeamento is not None and fechado(mapeamento.num_ano_exercicio))
                         and bool({'mapeamento.incluir', 'mapeamento.alterar'}
                                  & permissoes_do_request(request))),
        'itens': itens,
        'sistemas': _sistemas_do_form(mapeamento),
        'termos': [{'nom_termo': t.nom_termo, 'cod_tipo': t.cod_tipo} for t in termos],
        'operadores': ROTULOS_OPERADOR,
        # TODAS as folhas juntas: um mapeamento reúne itens de receita E de
        # despesa (change mapeamento-sem-dimensao-receita-despesa)
        'qualificadores_folha': _combo_de_qualificadores(
            exercicio, mapeamento, cabecalho['num_ano_exercicio'], itens),
    }


@router.get('/mapeamentos', name='mapeamentos',
            dependencies=[requer('mapeamento.consultar')])
@handle_exceptions
async def mapeamentos(request: Request):
    situacao = request.query_params.get('situacao', 'ativos')
    if situacao not in ('ativos', 'inativos', 'todos'):
        situacao = 'ativos'
    linhas = []
    for m in listar_mapeamentos(apenas_ativos=False):
        if (situacao == 'ativos' and m.ind_status != 'A') or \
                (situacao == 'inativos' and m.ind_status == 'A'):
            continue
        linhas.append({
            'seq_mapeamento': m.seq_mapeamento,
            'num_ano_exercicio': m.num_ano_exercicio,
            'origem': m.sistema_origem.txt_sigla if m.sistema_origem else '—',
            'dsc_mapeamento': m.dsc_mapeamento,
            'qtd_itens': len([i for i in m.itens if i.ind_status == 'A']),
            'ativo': m.ind_status == 'A',
        })
    # prévia da inativação: a lista abre a faixa com o impacto
    inativar = None
    seq_inativar = request.query_params.get('inativar')
    from ..services.exercicio_service import fechado

    if seq_inativar and seq_inativar.isdigit() and \
            'mapeamento.excluir' in permissoes_do_request(request):
        mapeamento = Classificacao.query.get(int(seq_inativar))
        if mapeamento is not None and mapeamento.ind_status == 'A' \
                and not fechado(mapeamento.num_ano_exercicio):
            inativar = {'seq': mapeamento.seq_mapeamento, 'dsc': mapeamento.dsc_mapeamento,
                        **impacto_inativacao_mapeamento(mapeamento.seq_mapeamento)}
    return templates.TemplateResponse('mapeamentos.html', {
        'request': request, 'mapeamentos': linhas, 'situacao': situacao,
        'inativar': inativar,
    })


@router.get('/mapeamentos/form', name='mapeamento_novo',
            dependencies=[requer('mapeamento.incluir')])
@handle_exceptions
async def mapeamento_novo(request: Request):
    return templates.TemplateResponse('mapeamento_form.html', _contexto_form(request))


@router.get('/mapeamentos/form/{seq_mapeamento}', name='mapeamento_editar',
            dependencies=[requer('mapeamento.alterar')])
@handle_exceptions
async def mapeamento_editar(request: Request, seq_mapeamento: int):
    mapeamento = Classificacao.query.get(seq_mapeamento)
    if mapeamento is None:  # inativo também é editável e continua inativo
        raise RegraNegocioError("Mapeamento inexistente ou inativo", destino=_DESTINO)
    return templates.TemplateResponse(
        'mapeamento_form.html', _contexto_form(request, mapeamento))


def _dados_do_form(form) -> dict:
    return dict(
        num_ano_exercicio=inteiro(form.get('num_ano_exercicio'), 'exercício', default=0),
        seq_sistema_origem=inteiro(form.get('seq_sistema_origem'), 'sistema de origem', default=0),
        dsc_mapeamento=form.get('dsc_mapeamento', ''),
        itens=_itens_do_form(form.get('itens_raw', '[]')),
    )


def _aviso_de_sobreposicao(form, dados, seq_mapeamento):
    """Aviso para a faixa de confirmação (R34–R37), ou `None` para gravar.
    Com `confirmado=true` grava sem consultar. Só avisa — nunca bloqueia: a
    verificação indisponível também pergunta "salvar mesmo assim?"."""
    from ..services.exercicio_service import fechado

    if form.get('confirmado') == 'true' or not dados['itens']:
        return None
    ano, sistema = dados['num_ano_exercicio'], dados['seq_sistema_origem']
    if seq_mapeamento is not None:
        # na alteração, a chave é a do GRAVADO (a troca é recusada pelo serviço)
        gravado = Classificacao.query.get(seq_mapeamento)
        ano, sistema = gravado.num_ano_exercicio, gravado.seq_sistema_origem
    if not ano or fechado(ano):
        return None  # o salvar recusa (exercício fechado) — avisar antes seria inútil
    try:
        resultado = verificar_sobreposicao(dados['itens'], seq_mapeamento, sistema, ano)
    except ConferenciaIndisponivelError as exc:
        return {'indisponivel': True, 'mensagem': exc.mensagem}
    if not resultado['pares']:
        return None
    def _br(iso):
        return '/'.join(reversed(iso.split('-')))

    return {'indisponivel': False, 'inicio_br': _br(resultado['inicio_amostra']),
            'fim_br': _br(resultado['fim_amostra']), **resultado}


# Inclusão e alteração em rotas próprias, cada uma com a SUA permissão
# (automacao-lancamentos R11). Antes uma rota só decidia pelo campo do
# formulário e exigia *.incluir para os dois: quem só alterava não gravava, e quem
# só incluía alterava mandando o identificador.
@router.post('/mapeamentos/salvar', name='mapeamento_salvar',
             dependencies=[requer('mapeamento.incluir')])
@handle_exceptions
async def mapeamento_salvar(request: Request):
    form = await request.form()
    if form.get('seq_mapeamento'):
        # recusar, e não ignorar: ignorar viraria uma duplicata recusada depois
        # pela unicidade, com mensagem que não explica nada
        raise RegraNegocioError(
            "Alteração de mapeamento vai pela rota de alteração, que exige a "
            "permissão de alterar.", destino=_DESTINO)
    dados = _dados_do_form(form)
    aviso = _aviso_de_sobreposicao(form, dados, None)
    if aviso is not None:
        return templates.TemplateResponse('mapeamento_form.html', _contexto_form(
            request, postado=dados, aviso_sobreposicao=aviso))
    criar_mapeamento(**dados)
    return RedirectResponse(_DESTINO, status_code=303)


@router.post('/mapeamentos/salvar/{seq_mapeamento}', name='mapeamento_alterar',
             dependencies=[requer('mapeamento.alterar')])
@handle_exceptions
async def mapeamento_alterar(request: Request, seq_mapeamento: int):
    form = await request.form()
    mapeamento = Classificacao.query.get(seq_mapeamento)
    if mapeamento is None:
        raise RegraNegocioError("Mapeamento inexistente ou inativo", destino=_DESTINO)
    dados = _dados_do_form(form)
    confirmacoes = {'confirmado': form.get('confirmado') == 'true',
                    'confirmado_itens': form.get('confirmado_itens') == 'true'}
    aviso = (_aviso_de_sobreposicao(form, dados, seq_mapeamento)
             if mapeamento.ind_status == 'A' else None)
    if aviso is not None:
        return templates.TemplateResponse('mapeamento_form.html', _contexto_form(
            request, mapeamento, postado={**dados, **confirmacoes}, aviso_sobreposicao=aviso))
    try:
        alterar_mapeamento(seq_mapeamento, **dados,
                           confirmado_itens=form.get('confirmado_itens') == 'true')
    except ConfirmacaoNecessariaError as exc:
        if exc.operacao != 'inativar_itens_mapeamento':
            raise
        # o formulário volta como estava, com o impacto e o "Continuar"
        return templates.TemplateResponse('mapeamento_form.html', _contexto_form(
            request, mapeamento, postado={**dados, **confirmacoes}, aviso_itens=exc.mensagem))
    return RedirectResponse(_DESTINO, status_code=303)


@router.post('/mapeamentos/inativar/{seq_mapeamento}', name='mapeamento_inativar',
             dependencies=[requer('mapeamento.excluir')])
@handle_exceptions
async def mapeamento_inativar(request: Request, seq_mapeamento: int):
    form = await request.form()
    # a tela confirma sempre (faixa com a prévia); o serviço só exige quando a
    # próxima carga remove automáticos
    inativar_mapeamento(seq_mapeamento, confirmado=form.get('confirmado') == 'true')
    request.session['flash_sucesso'] = "Mapeamento inativado com sucesso."
    return RedirectResponse(_DESTINO, status_code=303)


@router.post('/mapeamentos/reativar/{seq_mapeamento}', name='mapeamento_reativar',
             dependencies=[requer('mapeamento.reativar')])
@handle_exceptions
async def mapeamento_reativar(request: Request, seq_mapeamento: int):
    reativar_mapeamento(seq_mapeamento)
    request.session['flash_sucesso'] = MAPEAMENTO_REATIVADO
    return RedirectResponse(_DESTINO + "?situacao=todos", status_code=303)


# --------------------------------------------------------------------------
# Endpoints JSON — não gravam
# --------------------------------------------------------------------------

@router.post('/mapeamentos/conferir-regra', name='mapeamento_conferir_regra',
             dependencies=[requer_alguma('mapeamento.incluir', 'mapeamento.alterar')])
@handle_exceptions
async def mapeamento_conferir_regra(request: Request):
    """Conferência da regra de UM item num mês (R29–R32), com os itens como
    estão na tela. Só para quem inclui ou altera mapeamento (como a
    referência); regra inválida responde 200 com `situacao=INVALIDA`."""
    form = await request.form()
    try:
        itens = json.loads(form.get('itens_raw') or 'null')
    except ValueError as exc:
        raise RegraNegocioError(MAPEAMENTO_OBRIGATORIO) from exc
    try:
        resultado = conferir_regra(
            itens if isinstance(itens, list) else None,
            inteiro(form.get('posicao'), 'posição', default=-1),
            inteiro(form.get('seq_sistema_origem'), 'sistema de origem', default=0),
            inteiro(form.get('num_ano_exercicio'), 'exercício', default=0),
            form.get('mes') or None)
    except ConferenciaIndisponivelError as exc:
        return JSONResponse({'detail': exc.mensagem}, status_code=503)
    return JSONResponse(resultado)


@router.post('/mapeamentos/validar-regra-builder', name='mapeamento_validar_builder',
             dependencies=[requer('mapeamento.consultar')])
@handle_exceptions
async def mapeamento_validar_builder(nom_termo: str = Form(...),
                                     operador: str = Form(...),
                                     valor: str = Form(''),
                                     negar: str = Form('')):
    """Monta a regra de UMA linha do builder e valida — é aqui que o apóstrofo
    é recusado, antes de virar texto inparseável."""
    try:
        txt = montar_regra([{'nom_termo': nom_termo, 'operador': operador,
                             'valor': valor, 'negar': negar in ('true', 'on', '1')}], 'e')
    except RegraNegocioError as exc:
        return JSONResponse({'ok': False, 'erro': exc.mensagem})
    ok, erro = validar_regra(txt)
    return JSONResponse({'ok': ok, 'erro': erro, 'txt_regra': txt})
