"""Web endpoints para Fórmulas Parametrizáveis e Parâmetros Globais."""

import json

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse

from ..auth.permissoes import requer
from ..repositories import formula_repository as formula_repo
from ..services import (
    list_despesa_qualificadores_folha,
    list_receita_qualificadores_folha,
)
from ..services.formula_engine import (
    avaliar_formula,
    extrair_variaveis,
    listar_anos_disponiveis,
)
from . import handle_exceptions, router, templates


def _exercicio_combo():
    """F10.4 (R28): combos de tela oferecem o plano do exercício corrente
    RESOLVIDO — nunca a união de todos os planos."""
    from ..services.qualificador_service import exercicio_corrente

    return exercicio_corrente()

# ==================== Fórmulas ====================

@router.get('/formulas', dependencies=[requer('formula.consultar')])
@handle_exceptions
async def formulas_list(request: Request):
    """Lista todas as fórmulas cadastradas."""
    from ..services.formula_cenario_service import cenarios_afetados_pela_biblioteca

    from ..models.formula import RubricaCalculo

    # R35 (como a referência): a fórmula inativa continua na biblioteca — é
    # reativada pela edição (uma por qualificador em qualquer situação)
    situacao = request.query_params.get('situacao') or 'ativo'
    consulta = RubricaCalculo.query
    if situacao == 'ativo':
        consulta = consulta.filter_by(ind_status='A')
    elif situacao == 'inativo':
        consulta = consulta.filter_by(ind_status='I')
    formulas = consulta.order_by(RubricaCalculo.nom_formula).all()

    formulas_data = []
    for f in formulas:
        variaveis = extrair_variaveis(f.dsc_formula_expressao)
        afetados = cenarios_afetados_pela_biblioteca(f.seq_qualificador)
        q = f.qualificador
        formulas_data.append({
            'formula': f,
            'variaveis': variaveis,
            # RN18: quem usa esta fórmula por referência muda junto com ela
            'cenarios_afetados': afetados,
            'formula_json': {
                'seq_rubrica_formula': f.seq_rubrica_formula,
                'seq_qualificador': f.seq_qualificador,
                'nom_formula': f.nom_formula,
                'dsc_formula_expressao': f.dsc_formula_expressao,
                'ind_status': f.ind_status,
                # o qualificador atual entra no combo da edição mesmo fora do
                # plano corrente (fórmula de outro exercício, folha que virou pai)
                'qualificador_rotulo': (f"{q.num_qualificador} - {q.dsc_qualificador} ({q.num_ano_exercicio})"
                                        if q else ''),
                # R35: a edição avisa quem muda junto
                'cenarios_afetados': [c.nom_cenario for c in afetados],
            },
        })

    qualificadores_receita = list_receita_qualificadores_folha(_exercicio_combo())
    qualificadores_despesa = list_despesa_qualificadores_folha(_exercicio_combo())

    return templates.TemplateResponse(
        'formulas.html',
        {
            'request': request,
            'formulas_data': formulas_data,
            'qualificadores_receita': qualificadores_receita,
            'qualificadores_despesa': qualificadores_despesa,
            'cenarios_previa': _cenarios_para_previa(request),
            'situacao': situacao,
        },
    )


def _formulas_na_tela(funcao, *args, **kwargs):
    """Erro de negócio do cadastro volta à tela como flash (previsao R35)."""
    from ..services.validacao import RegraNegocioError

    try:
        return funcao(*args, **kwargs)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or '/formulas'
        raise


@router.post('/formulas/criar', dependencies=[requer('formula.incluir')])
@handle_exceptions
async def formula_criar(request: Request):
    """Cria uma fórmula — regra em `formula_service` (previsao R35)."""
    from ..services import formula_service
    from .entrada import inteiro

    form = await request.form()
    seq_qualificador = _formulas_na_tela(inteiro, form.get('seq_qualificador'),
                                         'qualificador', obrigatorio=True)
    _formulas_na_tela(formula_service.criar, seq_qualificador, form.get('nom_formula', ''),
                      form.get('dsc_formula_expressao', ''), form.get('ind_status') or None)
    request.session['flash_sucesso'] = 'Fórmula criada'
    return RedirectResponse(url='/formulas', status_code=303)


@router.post('/formulas/{id}/atualizar', dependencies=[requer('formula.alterar')])
@handle_exceptions
async def formula_atualizar(request: Request, id: int):
    """Atualiza uma fórmula; cenários afetados pedem confirmação (R35)."""
    from ..services import formula_service

    from .entrada import inteiro

    form = await request.form()
    seq_qualificador = _formulas_na_tela(inteiro, form.get('seq_qualificador'), 'qualificador')
    _formulas_na_tela(formula_service.alterar, id, form.get('nom_formula', ''),
                      form.get('dsc_formula_expressao', ''), seq_qualificador,
                      form.get('ind_status') or None,
                      confirmado=form.get('confirmado') == 'true')
    request.session['flash_sucesso'] = 'Fórmula atualizada'
    return RedirectResponse(url='/formulas', status_code=303)


@router.post('/formulas/{id}/deletar', dependencies=[requer('formula.excluir')])
@handle_exceptions
async def formula_deletar(request: Request, id: int):
    """Inativa uma fórmula."""
    from ..services import formula_service

    form = await request.form()
    _formulas_na_tela(formula_service.inativar, id, confirmado=form.get('confirmado') == 'true')
    request.session['flash_sucesso'] = 'Fórmula inativada'
    return RedirectResponse(url='/formulas', status_code=303)


@router.post('/formulas/previa-qualificador', dependencies=[requer('formula.consultar')])
@handle_exceptions
async def formula_previa_qualificador(request: Request):
    """Prévia dos 12 meses para um qualificador, sem gravar (previsao R35).
    JSON: erro de negócio vira 400 com `detail` pelo handler global."""
    from ..services import formula_service
    from .entrada import inteiro

    from . import _tem_permissao
    from ..services.validacao import RegraNegocioError

    form = await request.form()
    # R35 (como a referência): sem cenário, base padrão do ano do qualificador − 1
    cenario = inteiro(form.get('seq_simulador_cenario'), 'cenário')
    # valores de parâmetro de um cenário são dado de previsão
    if cenario and not _tem_permissao(request, 'previsao.consultar'):
        raise RegraNegocioError("Sem permissão para consultar os parâmetros do cenário")
    resultado = formula_service.previa(
        form.get('dsc_formula_expressao', ''),
        inteiro(form.get('seq_qualificador'), 'qualificador', obrigatorio=True),
        cenario)
    return JSONResponse(resultado)


@router.post('/formulas/validar', dependencies=[requer('formula.consultar')])
@handle_exceptions
async def formula_validar_api(request: Request):
    """API para validar uma expressão e retornar suas variáveis."""
    from ..services.formula_service import validar_variaveis
    from ..services.validacao import RegraNegocioError

    data = await request.json()
    expressao = data.get('expressao', '')

    # a MESMA validação da gravação (previsao R35): sintaxe + variáveis
    try:
        validar_variaveis(expressao)
        valida, erro = True, None
    except RegraNegocioError as exc:
        valida, erro = False, str(exc)
    variaveis = extrair_variaveis(expressao)

    # Separar variáveis em globais e específicas
    parametros_globais = formula_repo.get_all_parametros_globais()
    nomes_globais = {p.nom_parametro for p in parametros_globais}

    vars_globais = [v for v in variaveis if v in nomes_globais]
    vars_especificas = [v for v in variaveis if v not in nomes_globais and v != 'base']

    return JSONResponse({
        'valida': valida,
        'erro': erro,
        'variaveis': variaveis,
        'variaveis_globais': vars_globais,
        'variaveis_especificas': vars_especificas,
        'tem_base': 'base' in variaveis,
    })


@router.post('/formulas/preview', dependencies=[requer('formula.consultar')])
@handle_exceptions
async def formula_preview_api(request: Request):
    """API para calcular preview de uma fórmula com valores informados."""
    data = await request.json()
    expressao = data.get('expressao', '')
    variaveis = data.get('variaveis', {})

    # Converter valores para float
    vars_float = {}
    for k, v in variaveis.items():
        try:
            vars_float[k] = float(v)
        except (ValueError, TypeError):
            return JSONResponse(
                {'error': f'Valor inválido para variável "{k}": {v}'},
                status_code=400,
            )

    try:
        resultado = avaliar_formula(expressao, vars_float)
        return JSONResponse({
            'resultado': resultado,
            'formatado': f'R$ {resultado:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.'),
        })
    except ValueError as e:
        return JSONResponse({'error': str(e)}, status_code=400)


@router.get('/formulas/anos-disponiveis/{seq_qualificador}', dependencies=[requer('formula.consultar')])
@handle_exceptions
async def formula_anos_disponiveis(seq_qualificador: int):
    """API para retornar os anos com dados históricos para um qualificador."""
    anos = listar_anos_disponiveis(seq_qualificador)
    return JSONResponse({'anos': anos, 'total': len(anos)})


# ==================== Parâmetros Globais ====================

def _parametros_na_tela(funcao, *args, **kwargs):
    """Erro de negócio do cadastro volta à tela como flash (previsao R34)."""
    from ..services.validacao import RegraNegocioError

    try:
        return funcao(*args, **kwargs)
    except RegraNegocioError as exc:
        exc.destino = exc.destino or '/parametros-globais'
        raise


@router.get('/parametros-globais', dependencies=[requer('formula.consultar')])
@handle_exceptions
async def parametros_globais_list(request: Request):
    """Lista os parâmetros globais, com filtro de situação (previsao R34)."""
    from ..services import parametro_global_service as servico

    situacao = request.query_params.get('situacao') or 'ativo'
    parametros = _parametros_na_tela(servico.listar, situacao)
    parametros_data = [
        {
            'obj': p,
            'json': {
                'seq_parametro_global': p.seq_parametro_global,
                'nom_parametro': p.nom_parametro,
                'dsc_parametro': p.dsc_parametro,
                'cod_tipo': p.cod_tipo,
                'ind_status': p.ind_status,
            }
        }
        for p in parametros
    ]
    return templates.TemplateResponse(
        'parametros_globais.html',
        {
            'request': request,
            'parametros': parametros,
            'parametros_data': parametros_data,
            'situacao': situacao,
            # estado vazio e sugestões só quando não há parâmetro ALGUM — com
            # filtro sem resultado, a tela diz isso (e não oferece recriar)
            'existe_algum': bool(servico.listar('todos')),
        },
    )


@router.post('/parametros-globais/criar', dependencies=[requer('formula.incluir')])
@handle_exceptions
async def parametro_global_criar(request: Request):
    """Cria um parâmetro global — validação no serviço (previsao R34)."""
    from ..services import parametro_global_service as servico

    form = await request.form()
    parametro = _parametros_na_tela(
        servico.criar, form.get('nom_parametro', ''), form.get('dsc_parametro', ''),
        form.get('cod_tipo') or None)
    request.session['flash_sucesso'] = f'Parâmetro "{parametro.nom_parametro}" criado'
    return RedirectResponse(url='/parametros-globais', status_code=303)


@router.post('/parametros-globais/{id}/atualizar', dependencies=[requer('formula.alterar')])
@handle_exceptions
async def parametro_global_atualizar(request: Request, id: int):
    """Altera descrição, tipo e situação; o nome é imutável (previsao R34)."""
    from ..services import parametro_global_service as servico

    form = await request.form()
    _parametros_na_tela(servico.alterar, id, form.get('dsc_parametro', ''),
                        form.get('cod_tipo') or None, nom_parametro=form.get('nom_parametro'),
                        ind_status=form.get('ind_status') or None)
    request.session['flash_sucesso'] = 'Parâmetro atualizado'
    return RedirectResponse(url='/parametros-globais', status_code=303)


@router.post('/parametros-globais/{id}/deletar', dependencies=[requer('formula.excluir')])
@handle_exceptions
async def parametro_global_deletar(request: Request, id: int):
    """Inativa um parâmetro global."""
    from ..services import parametro_global_service as servico

    _parametros_na_tela(servico.inativar, id)
    return RedirectResponse(url='/parametros-globais', status_code=303)


@router.post('/parametros-globais/{id}/reativar', dependencies=[requer('formula.alterar')])
@handle_exceptions
async def parametro_global_reativar(request: Request, id: int):
    """Reativa um parâmetro global — atalho idempotente da edição (previsao R34)."""
    from ..services import parametro_global_service as servico

    _parametros_na_tela(servico.reativar, id)
    return RedirectResponse(url='/parametros-globais?situacao=todos', status_code=303)


@router.get('/api/parametros-globais', dependencies=[requer('formula.consultar')])
@handle_exceptions
async def parametros_globais_api():
    """API JSON com todos os parâmetros globais (para autocomplete no frontend)."""
    parametros = formula_repo.get_all_parametros_globais()
    return JSONResponse({
        'parametros': [
            {
                'seq_parametro_global': p.seq_parametro_global,
                'nom_parametro': p.nom_parametro,
                'dsc_parametro': p.dsc_parametro,
                'cod_tipo': p.cod_tipo,
            }
            for p in parametros
        ]
    })


@router.get('/api/formulas', dependencies=[requer('formula.consultar')])
@handle_exceptions
async def formulas_api():
    """API JSON com todas as fórmulas ativas (para uso no simulador)."""
    formulas = formula_repo.get_all_formulas()
    result = []
    for f in formulas:
        variaveis = extrair_variaveis(f.dsc_formula_expressao)
        config_base = {}
        if f.json_config_base:
            try:
                config_base = json.loads(f.json_config_base)
            except (json.JSONDecodeError, TypeError):
                pass

        result.append({
            'seq_rubrica_formula': f.seq_rubrica_formula,
            'seq_qualificador': f.seq_qualificador,
            'nom_formula': f.nom_formula,
            'dsc_formula_expressao': f.dsc_formula_expressao,
            'cod_metodo_base': f.cod_metodo_base,
            'config_base': config_base,
            'variaveis': variaveis,
            'qualificador_nome': f.qualificador.dsc_qualificador if f.qualificador else '',
        })

    return JSONResponse({'formulas': result})


# ==================== Helpers ====================

def _cenarios_para_previa(request):
    """Cenários ativos para a prévia — só para quem consulta previsão."""
    from . import _tem_permissao
    from ..models import SimuladorCenario

    if not _tem_permissao(request, 'previsao.consultar'):
        return []
    return SimuladorCenario.query.filter_by(ind_status='A').order_by(
        SimuladorCenario.nom_cenario).all()
