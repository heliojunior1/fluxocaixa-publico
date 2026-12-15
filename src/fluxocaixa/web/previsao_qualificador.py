"""Telas da previsão por qualificador (docs/previsao-metodo-por-qualificador.md).

- Métodos por qualificador do cenário: árvore com o método resolvido (próprio
  × herdado × padrão da perna), marcação por nó, fórmulas próprias, cobertura,
  recomendações do backtest, setor do cenário e importação de planilha.
- Duplicar cenário.
- Setores da previsão (cadastro e recorte na árvore).
- Propostas setoriais (avaliação e uso).

Rotas finas: parse + chamada de serviço + render. Regra de negócio vive nos
serviços e levanta `RegraNegocioError` (flash + redirect pelo handler global).
"""
import csv
import io

from fastapi import Request
from fastapi.responses import RedirectResponse, Response

from ..auth.permissoes import requer
from ..services import metodo_qualificador_service as mq
from ..services import setor_previsao_service as setores
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates
from .entrada import inteiro

_SIM = ('S', 'on', 'true', '1')


def _simulador_ou_404(id: int):
    from ..models import SimuladorCenario

    simulador = SimuladorCenario.query.get(id)
    if simulador is None or simulador.ind_status != 'A':
        raise RegraNegocioError("Cenário inexistente ou inativo", destino='/simulador')
    return simulador


def _voltar(id: int, no: int | None = None, extra: str = '') -> RedirectResponse:
    url = f'/simulador/{id}/metodos'
    params = []
    if no:
        params.append(f'no={no}')
    if extra:
        params.append(extra)
    if params:
        url += '?' + '&'.join(params)
    return RedirectResponse(url, status_code=303)


# ---------------------------------------------------------------------------
# Métodos por qualificador
# ---------------------------------------------------------------------------

@router.get('/simulador/{id}/metodos', name='simulador_metodos',
            dependencies=[requer('previsao.consultar')])
@handle_exceptions
async def simulador_metodos(request: Request, id: int, no: int | None = None,
                            cobertura: int = 0, backtest: str | None = None,
                            aplicadas: str | None = None, gravado: str | None = None):
    """Árvore de métodos. A cobertura só é calculada a pedido (`?cobertura=1`):
    exige executar o cenário, e abrir a página não treina modelos (R14)."""
    from ..models import CenarioDefinicao
    from ..services.simulador_cenario_service import executar_simulacao

    simulador = _simulador_ou_404(id)
    cob = None
    status = {}
    if cobertura:
        resultado = executar_simulacao(id)
        cob = mq.cobertura(simulador, resultado)
        status = {item['seq_qualificador']: item for p in ('C', 'D') for item in cob[p]}

    linhas = mq.arvore(simulador, status)
    selecionado = None
    painel = None
    if no:
        selecionado = next((l for l in linhas if l['q'].seq_qualificador == no), None)
    if selecionado is not None:
        q = selecionado['q']
        perna = selecionado['perna']
        folhas = mq.folhas_sob(q)
        from ..services.catalogo_metodos_service import ativo, siglas_ativas

        ativas = siglas_ativas()  # R45: método inativo fica fora das opções
        modelos_ativos = [m for m in mq.MODELOS_DE_SERIE
                          if perna in mq.pernas_do_metodo(mq.MODELO, {'modelo': m})
                          and ativo(m, ativas)]
        painel = {
            'linha': selecionado,
            'metodos': [(cod, nome) for cod, nome in mq.METODOS.items()
                        if cod != mq.MODELO and perna in mq.pernas_do_metodo(cod, {})
                        and (ativo(cod, ativas) or _metodo_atual(selecionado) == cod)]
            + ([(mq.MODELO, mq.METODOS[mq.MODELO])]
               if modelos_ativos or _metodo_atual(selecionado) == mq.MODELO else []),
            'modelos': [(m, mq.ROTULO_MODELO[m]) for m in modelos_ativos]
            + _modelo_inativo_atual(selecionado, modelos_ativos),
            'propostas': setores.propostas_para(simulador, q),
            'formulas': [
                {'folha': f, **dict(zip(('expressao', 'origem'),
                                        mq.formula_da_folha(id, f.seq_qualificador)))}
                for f in folhas[:60]
            ],
            'qtd_folhas': len(folhas),
            'programacao': (_opcoes_da_programacao(simulador, selecionado)
                            if perna in mq.pernas_do_metodo(mq.PROGRAMACAO, {}) else None),
        }

    padroes = {c.cod_tipo_lancamento: c for c in CenarioDefinicao.query.filter_by(
        seq_simulador_cenario=id).all()}
    origem = None
    if simulador.seq_cenario_origem:
        from ..models import SimuladorCenario

        origem = SimuladorCenario.query.get(simulador.seq_cenario_origem)
    from ..services.projecao_versao_service import comparacao_com_origem

    return templates.TemplateResponse('simulador_metodos.html', {
        'request': request,
        'simulador': simulador,
        'origem': origem,
        'comparar_origem': comparacao_com_origem(simulador),
        'linhas': linhas,
        'painel': painel,
        'cobertura': cob,
        'padroes': padroes,
        'rotulo_padrao': mq.ROTULO_PADRAO,
        **_recomendacoes_da_tela(simulador, backtest, aplicadas),
        # R48: avisos da gravação (dupla contagem), recalculados para o nó gravado
        'avisos_gravacao': _avisos_da_gravacao(id, no) if gravado == '1' else [],
        'setores': setores.listar_setores(),
        'qtd_marcacoes': sum(1 for l in linhas if l['marcacao_propria']),
    })


def _opcoes_da_programacao(simulador, linha) -> dict:
    """R47: os códigos com cota no `ano_base` para os filtros; código já
    gravado na marcação e sem cota no ano continua selecionável."""
    from ..services.programacao_service import opcoes

    from ..services.previsao_programacao_service import MSG_OPCOES_ANO_ANTERIOR

    disponiveis = opcoes(simulador.ano_base)
    tem_cronograma = bool(disponiveis['orgaos'])
    aviso = None
    if not tem_cronograma:
        anteriores = opcoes(simulador.ano_base - 1)
        if anteriores['orgaos']:
            # R48 D3: sem cronograma no ano-base, as opções do ano anterior
            disponiveis = anteriores
            aviso = MSG_OPCOES_ANO_ANTERIOR.format(ano=simulador.ano_base,
                                                   anterior=simulador.ano_base - 1)
    marcacao = linha.get('marcacao_propria')
    gravada = mq.config_da_marcacao(marcacao) \
        if marcacao is not None and marcacao.cod_metodo == mq.PROGRAMACAO else {}
    saida = {}
    for chave, origem in (('qualificadores', 'qualificadores'), ('fontes', 'fontes'),
                          ('orgaos', 'orgaos'), ('orgaos_excluidos', 'orgaos')):
        saida[chave] = sorted(set(disponiveis[origem]) | set(gravada.get(chave) or ()))
    return {'opcoes': saida, 'tem_cronograma': tem_cronograma, 'aviso_opcoes': aviso}


def _avisos_da_gravacao(id: int, no: int | None) -> list[str]:
    """R48: avisos de dupla contagem do nó recém-gravado, com teto na tela."""
    from ..services.previsao_programacao_service import (
        MAXIMO_AVISOS_NA_TELA, MSG_MAIS_AVISOS, avisos_da_gravacao,
    )

    if not no:
        return []
    avisos = avisos_da_gravacao(id, no)
    if len(avisos) > MAXIMO_AVISOS_NA_TELA:
        resto = len(avisos) - MAXIMO_AVISOS_NA_TELA
        avisos = avisos[:MAXIMO_AVISOS_NA_TELA] + [MSG_MAIS_AVISOS.format(n=resto)]
    return avisos


def _recomendacoes_da_tela(simulador, backtest: int | None, aplicadas: int | None) -> dict:
    """R46: recomendações com o método atual, da fonte escolhida. A fonte
    recusada (execução inexistente ou não concluída) vira aviso no painel, sem
    derrubar a tela de métodos."""
    from ..services.backtest_execucao_service import execucoes_concluidas, resumo

    erro = None
    recomendacoes: list = []
    try:
        # vazio ("Avaliação mais recente") vira None; texto inválido, aviso no painel
        backtest = inteiro(backtest, 'execução de backtest')
        recomendacoes = mq.recomendacoes_aplicaveis(simulador, backtest)
    except RegraNegocioError as exc:
        backtest, erro = None, str(exc)
    execucoes = execucoes_concluidas(10)
    if backtest is not None and all(e['seq_backtest_execucao'] != backtest for e in execucoes):
        # a escolhida, mais antiga que as últimas, continua visível no seletor
        execucoes = execucoes + [resumo(backtest)]  # já conferida como concluída
    try:
        n = inteiro(aplicadas, 'aplicadas')
    except RegraNegocioError:
        n = None
    return {
        'recomendacoes': recomendacoes,
        'erro_recomendacoes': erro,
        'backtest_escolhido': backtest,
        'execucoes_concluidas': execucoes,
        'aviso_aplicadas': (mq.MSG_RECOMENDACOES_APLICADAS.format(n=n)
                            if n is not None and n > 0 else None),
    }


def _metodo_atual(linha) -> str | None:
    marcacao = linha.get('marcacao_propria') if linha else None
    return marcacao.cod_metodo if marcacao is not None else None


def _modelo_inativo_atual(linha, modelos_ativos) -> list:
    """R45: o modelo INATIVO já gravado no nó continua no seletor, marcado —
    sem ele a tela mostraria outro método que o gravado."""
    marcacao = linha.get('marcacao_propria') if linha else None
    if marcacao is None or marcacao.cod_metodo != mq.MODELO:
        return []
    modelo = mq.config_da_marcacao(marcacao).get('modelo')
    if not modelo or modelo in modelos_ativos:
        return []
    return [(modelo, f"{mq.ROTULO_MODELO.get(modelo, modelo)} (inativo)")]


def _config_do_form(form, cod_metodo: str) -> dict:
    if cod_metodo == mq.VALOR_FIXO:
        mensais = {str(m): form.get(f'valor_mes_{m}') for m in range(1, 13)
                   if str(form.get(f'valor_mes_{m}') or '').strip()}
        if mensais:
            return {'valores_mensais': mensais}
        return {'valor_anual': form.get('valor_anual')}
    if cod_metodo == mq.PERCENTUAL:
        return {'percentual': form.get('percentual'), 'anos_base': form.get('anos_base')}
    if cod_metodo == mq.MODELO:
        config = {'modelo': form.get('modelo'), 'por_folha': form.get('por_folha', '')}
        if form.get('modelo') in ('CRESCIMENTO_ANO', 'MEDIA_CRESCIMENTO'):
            # R41: mês (vazio = último encerrado) e anos de referência da tela
            config['mes_referencia'] = form.get('mes_referencia') or None
            anos = form.getlist('anos_referencia') if hasattr(form, 'getlist') else []
            config['anos_referencia'] = [a for a in anos if str(a).strip()]
        return config
    if cod_metodo == mq.SEM_PROJECAO:
        return {'motivo': form.get('motivo')}
    if cod_metodo == mq.PROPOSTA_SETORIAL:
        return {'seq_projecao_versao': form.get('seq_projecao_versao')}
    if cod_metodo == mq.PROGRAMACAO:
        def lista(chave):
            return form.getlist(f'prog_{chave}') if hasattr(form, 'getlist') else []
        return {'qualificadores': lista('qualificadores'), 'fontes': lista('fontes'),
                'orgaos': lista('orgaos'), 'orgaos_excluidos': lista('orgaos_excluidos'),
                'fator_execucao': form.get('prog_fator_execucao')}
    return {}


@router.post('/simulador/{id}/metodos', name='simulador_metodo_salvar',
             dependencies=[requer('previsao.alterar')])
@handle_exceptions
async def simulador_metodo_salvar(request: Request, id: int):
    form = await request.form()
    seq_qualificador = inteiro(form.get('seq_qualificador'), 'qualificador', obrigatorio=True)
    cod_metodo = (form.get('cod_metodo') or '').strip()
    _simulador_ou_404(id)
    if not cod_metodo:
        mq.remover_marcacao(id, seq_qualificador)
        return _voltar(id, seq_qualificador)
    mq.definir_marcacao(id, seq_qualificador, cod_metodo, _config_do_form(form, cod_metodo))
    # R48: a tela recalcula os avisos de dupla contagem do nó (sinal curto na
    # URL: texto nenhum viaja nela — nem trunca, nem é forjável)
    return _voltar(id, seq_qualificador, 'gravado=1')


@router.get('/simulador/{id}/metodos/programacao/previa', name='simulador_programacao_previa',
            dependencies=[requer('previsao.consultar')])
@handle_exceptions
async def simulador_programacao_previa(request: Request, id: int):
    """R48: prévia da marcação PROGRAMACAO do nó, sem gravar (JSON)."""
    from fastapi.responses import JSONResponse

    from ..models import Qualificador
    from ..models.base import db
    from ..services.previsao_programacao_service import previa

    simulador = _simulador_ou_404(id)
    params = request.query_params
    seq = inteiro(params.get('no'), 'qualificador', obrigatorio=True)
    qualificador = db.session.get(Qualificador, seq) if 0 < seq <= 2 ** 31 - 1 else None
    if qualificador is None:
        raise RegraNegocioError("Qualificador inexistente.")
    config = {'qualificadores': params.getlist('qualificadores'), 'fontes': params.getlist('fontes'),
              'orgaos': params.getlist('orgaos'),
              'orgaos_excluidos': params.getlist('orgaos_excluidos'),
              'fator_execucao': params.get('fator_execucao')}
    return JSONResponse(previa(simulador, qualificador, config))


@router.post('/simulador/{id}/metodos/{seq_qualificador}/remover',
             name='simulador_metodo_remover', dependencies=[requer('previsao.alterar')])
@handle_exceptions
async def simulador_metodo_remover(request: Request, id: int, seq_qualificador: int):
    mq.remover_marcacao(id, seq_qualificador)
    return _voltar(id, seq_qualificador)


@router.post('/simulador/{id}/formulas/{seq_qualificador}',
             name='simulador_formula_propria', dependencies=[requer('previsao.alterar')])
@handle_exceptions
async def simulador_formula_propria(request: Request, id: int, seq_qualificador: int):
    from ..services.formula_cenario_service import (
        definir_formula_propria,
        remover_formula_propria,
    )

    form = await request.form()
    expressao = (form.get('expressao') or '').strip()
    if not expressao:
        remover_formula_propria(id, seq_qualificador)
    else:
        definir_formula_propria(id, seq_qualificador, expressao)
    return _voltar(id, inteiro(form.get('no'), 'nó'))


@router.post('/simulador/{id}/recomendacoes', name='simulador_aplicar_recomendacoes',
             dependencies=[requer('previsao.alterar')])
@handle_exceptions
async def simulador_aplicar_recomendacoes(request: Request, id: int):
    form = await request.form()
    escolhidas = [int(v) for v in form.getlist('seq_qualificador') if str(v).isdigit()]
    backtest = inteiro(form.get('backtest'), 'execução de backtest')
    modelos = {seq: str(form.get(f'modelo_{seq}')) for seq in escolhidas
               if form.get(f'modelo_{seq}')}
    n = mq.aplicar_recomendacoes(id, escolhidas, seq_backtest=backtest,  # vazio: R46 recusa
                                 modelos=modelos)
    extra = f'aplicadas={n}' + (f'&backtest={backtest}' if backtest else '')
    return _voltar(id, extra=extra)


@router.post('/simulador/{id}/setor', name='simulador_definir_setor',
             dependencies=[requer('previsao.alterar')])
@handle_exceptions
async def simulador_definir_setor(request: Request, id: int):
    form = await request.form()
    setores.definir_setor_do_cenario(id, inteiro(form.get('seq_setor_previsao'), 'setor'))
    return _voltar(id)


@router.get('/simulador/{id}/metodos/modelo-csv', name='simulador_modelo_csv',
            dependencies=[requer('previsao.consultar')])
@handle_exceptions
async def simulador_modelo_csv(request: Request, id: int):
    """Planilha-modelo da proposta: as folhas do cenário (do recorte do setor,
    em cenário setorial) × 12 meses, com a coluna de valor em branco."""
    simulador = _simulador_ou_404(id)
    exercicio = mq.exercicio_do_cenario(simulador)
    memo: dict = {}
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=';')
    escritor.writerow(['codigo', 'descricao', 'mes', 'valor'])
    for perna in ('C', 'D'):
        for folha in mq.folhas_da_perna(perna, exercicio):
            if (simulador.seq_setor_previsao is not None
                    and not setores.no_no_recorte(folha, simulador.seq_setor_previsao, memo)):
                continue
            for mes in range(1, 13):
                escritor.writerow([folha.num_qualificador, folha.dsc_qualificador, mes, ''])
    return Response(
        content=saida.getvalue().encode('utf-8-sig'),
        media_type='text/csv',
        headers={'Content-Disposition':
                 f'attachment; filename="proposta_cenario_{id}.csv"'})


@router.post('/simulador/{id}/metodos/importar', name='simulador_importar_proposta',
             dependencies=[requer('previsao.alterar')])
@handle_exceptions
async def simulador_importar_proposta(request: Request, id: int):
    from ..services.preprocessamento import criar_preview, ler_upload_limitado, validar_extensao
    from .importacao import render_preview

    _simulador_ou_404(id)
    form = await request.form()
    arquivo = form.get('arquivo')
    if arquivo is None or not getattr(arquivo, 'filename', ''):
        raise RegraNegocioError("Selecione o arquivo da proposta")
    validar_extensao(arquivo.filename)
    content = await ler_upload_limitado(arquivo)
    token, preview = criar_preview(
        'previsao_setorial', content, arquivo.filename, request.session,
        contexto={'seq_cenario': id, 'retorno': f'/simulador/{id}/metodos'})
    return render_preview(request, 'previsao_setorial', token, preview)


# ---------------------------------------------------------------------------
# Duplicar cenário
# ---------------------------------------------------------------------------

@router.post('/simulador/{id}/duplicar', name='simulador_duplicar',
             dependencies=[requer('previsao.incluir')])
@handle_exceptions
async def simulador_duplicar(request: Request, id: int):
    from ..services.simulador_cenario_service import duplicar_cenario

    form = await request.form()
    copia = duplicar_cenario(id, form.get('nom_cenario'),
                             congelar_formulas=form.get('congelar_formulas') in _SIM)
    return RedirectResponse(f'/simulador/{copia.seq_simulador_cenario}/metodos',
                            status_code=303)


# ---------------------------------------------------------------------------
# Setores da previsão
# ---------------------------------------------------------------------------

@router.get('/previsao/setores', name='setores_previsao',
            dependencies=[requer('previsao.consultar')])
@handle_exceptions
async def setores_previsao(request: Request):
    from ..services.qualificador_service import exercicio_corrente, list_active_qualificadores

    lista = setores.listar_setores()
    return templates.TemplateResponse('setores_previsao.html', {
        'request': request,
        'setores': [{'setor': s, 'recorte': setores.recorte_proprio(s.seq_setor_previsao)}
                    for s in lista],
        'qualificadores': list_active_qualificadores(exercicio_corrente()),
    })


@router.post('/previsao/setores', name='setor_previsao_criar',
             dependencies=[requer('setor_previsao.manter')])
@handle_exceptions
async def setor_previsao_criar(request: Request):
    form = await request.form()
    setores.criar_setor(form.get('nom_setor'), form.get('sgl_setor'), form.get('dsc_setor'))
    return RedirectResponse('/previsao/setores', status_code=303)


@router.post('/previsao/setores/{seq}/alterar', name='setor_previsao_alterar',
             dependencies=[requer('setor_previsao.manter')])
@handle_exceptions
async def setor_previsao_alterar(request: Request, seq: int):
    form = await request.form()
    setores.alterar_setor(seq, form.get('nom_setor'), form.get('sgl_setor'),
                          form.get('dsc_setor'))
    return RedirectResponse('/previsao/setores', status_code=303)


@router.post('/previsao/setores/{seq}/inativar', name='setor_previsao_inativar',
             dependencies=[requer('setor_previsao.manter')])
@handle_exceptions
async def setor_previsao_inativar(request: Request, seq: int):
    setores.inativar_setor(seq)
    return RedirectResponse('/previsao/setores', status_code=303)


@router.post('/previsao/setores/recorte', name='setor_previsao_recorte',
             dependencies=[requer('setor_previsao.manter')])
@handle_exceptions
async def setor_previsao_recorte(request: Request):
    form = await request.form()
    setores.marcar_recorte(
        inteiro(form.get('seq_qualificador'), 'qualificador', obrigatorio=True),
        inteiro(form.get('seq_setor_previsao'), 'setor'))
    return RedirectResponse('/previsao/setores', status_code=303)


# ---------------------------------------------------------------------------
# Propostas setoriais
# ---------------------------------------------------------------------------

@router.get('/previsao/propostas', name='propostas_setoriais',
            dependencies=[requer('previsao.consultar')])
@handle_exceptions
async def propostas_setoriais(request: Request, setor: int | None = None):
    return templates.TemplateResponse('propostas_setoriais.html', {
        'request': request,
        'propostas': setores.listar_propostas(setor),
        'setores': setores.listar_setores(),
        'setor_filtro': setor,
    })


@router.post('/previsao/propostas/{seq_versao}/aceitar', name='proposta_aceitar',
             dependencies=[requer('proposta.avaliar')])
@handle_exceptions
async def proposta_aceitar(request: Request, seq_versao: int):
    setores.avaliar_proposta(seq_versao, aceitar=True)
    return RedirectResponse('/previsao/propostas', status_code=303)


@router.post('/previsao/propostas/{seq_versao}/devolver', name='proposta_devolver',
             dependencies=[requer('proposta.avaliar')])
@handle_exceptions
async def proposta_devolver(request: Request, seq_versao: int):
    form = await request.form()
    setores.avaliar_proposta(seq_versao, aceitar=False, motivo=form.get('motivo'))
    return RedirectResponse('/previsao/propostas', status_code=303)
