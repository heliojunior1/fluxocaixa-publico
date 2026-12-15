"""Tela de execuções de mapeamento (spec automacao-lancamentos R16).

Consultar e executar exigem permissões distintas: processar **gera lançamentos**
(e pode remover, no resync), então não é consulta.
"""
from fastapi import Request
from fastapi.responses import RedirectResponse

from ..auth.permissoes import requer
from ..models import ClassificacaoRodada
from ..models.execucao_mapeamento import DISPARO_MANUAL
from ..services.mapeamento_service import listar_mapeamentos
from ..services.processamento_service import processar_mapeamento
from . import handle_exceptions, router, templates

_DESTINO = '/mapeamentos/execucoes'
_LIMITE = 2000  # no máximo 2.000, mais recentes primeiro
_SITUACOES = ('SUCESSO', 'PARCIAL', 'ERRO', 'SEM_DADOS', 'AVISO')


def _filtros(request):
    """Filtros da tela (automacao R51), todos no servidor. Sem exercício
    vale todos (desvio: a referência exige exercício e tipo)."""
    from ..models.execucao_mapeamento import ROTULO_TIPO_EXECUCAO
    from ..services.validacao import RegraNegocioError
    from .entrada import inteiro

    params = request.query_params
    tipo = (params.get('tipo') or '').strip().upper() or None
    if tipo and tipo not in ROTULO_TIPO_EXECUCAO:
        raise RegraNegocioError(f"Tipo de execução inválido: {tipo}.",
                                destino='/mapeamentos/execucoes')
    situacao = (params.get('situacao') or '').strip().upper() or None
    if situacao and situacao not in _SITUACOES:
        situacao = None
    destino = '/mapeamentos/execucoes'
    try:
        exercicio = inteiro(params.get('exercicio'), 'exercício', default=None)
        sistema = inteiro(params.get('sistema'), 'sistema de origem', default=None)
    except RegraNegocioError as exc:
        raise RegraNegocioError(exc.mensagem, destino=destino) from exc
    if exercicio is not None and not 1 <= exercicio <= 9999:
        raise RegraNegocioError("Exercício inválido para o filtro.", destino=destino)
    if sistema is not None and not 1 <= sistema < 2 ** 31:
        raise RegraNegocioError("Sistema de origem inválido para o filtro.", destino=destino)
    return {'exercicio': exercicio, 'sistema': sistema, 'tipo': tipo, 'situacao': situacao}



@router.get('/mapeamentos/execucoes', name='execucoes_mapeamento',
            dependencies=[requer('execucao_mapeamento.consultar')])
@handle_exceptions
async def execucoes_mapeamento(request: Request):
    from ..models import Classificacao, SistemaExterno
    from ..models.execucao_mapeamento import ROTULO_TIPO_EXECUCAO

    filtros = _filtros(request)
    consulta = ClassificacaoRodada.query
    if filtros['exercicio']:
        consulta = consulta.filter(ClassificacaoRodada.num_ano_exercicio == filtros['exercicio'])
    if filtros['sistema']:
        from sqlalchemy import or_

        from ..models import FonteExtracao

        # conferência de fonte sem mapeamento: o sistema vem da fonte (R53)
        consulta = (consulta
                    .outerjoin(Classificacao, Classificacao.seq_mapeamento
                               == ClassificacaoRodada.seq_mapeamento)
                    .outerjoin(FonteExtracao, FonteExtracao.seq_fonte_extracao
                               == ClassificacaoRodada.seq_fonte_extracao)
                    .filter(or_(Classificacao.seq_sistema_origem == filtros['sistema'],
                                FonteExtracao.seq_sistema_origem == filtros['sistema'])))
    if filtros['tipo']:
        consulta = consulta.filter(ClassificacaoRodada.cod_tipo_execucao == filtros['tipo'])
    if filtros['situacao']:
        consulta = consulta.filter(ClassificacaoRodada.cod_status == filtros['situacao'])
    execucoes = (consulta.order_by(ClassificacaoRodada.seq_execucao_mapeamento.desc())
                 .limit(_LIMITE + 1).all())
    no_limite = len(execucoes) > _LIMITE
    execucoes = execucoes[:_LIMITE]
    linhas = []
    for e in execucoes:
        mapeamento = e.mapeamento
        linhas.append({
            'seq_execucao_mapeamento': e.seq_execucao_mapeamento,
            'mapeamento': (mapeamento.dsc_mapeamento if mapeamento
                           else (f"Fonte {e.fonte.nom_fonte}" if e.fonte else '—')),
            # a limpeza de órfãos deixa uma linha por qualificador
            'tipo': ROTULO_TIPO_EXECUCAO.get(e.cod_tipo_execucao, e.cod_tipo_execucao),
            'num_ano_exercicio': e.num_ano_exercicio,
            'qualificador': (f"{e.qualificador.num_qualificador} - {e.qualificador.dsc_qualificador}"
                             if e.qualificador else None),
            'cod_status': e.cod_status,
            'cod_disparo': e.cod_disparo,
            'dat_inicio_execucao': e.dat_inicio_execucao,
            'num_duracao_segundos': e.num_duracao_segundos,
            'qtd_lancamentos_gerados': e.qtd_lancamentos_gerados,
            'qtd_linhas_erro': e.qtd_linhas_erro,
            'qtd_lancamentos_removidos': e.qtd_lancamentos_removidos,
            'txt_detalhe_erros': e.txt_detalhe_erros,
        })
    from ..services.staging_service import pendencias

    return templates.TemplateResponse('execucoes_mapeamento.html', {
        'request': request,
        'execucoes': linhas,
        'divergencias': _divergencias(),
        'reconstruir': _previa_reconstrucao(request),
        'filtros': filtros,
        'no_limite': no_limite,
        'limite': _LIMITE,
        'tipos_execucao': ROTULO_TIPO_EXECUCAO,
        'situacoes': _SITUACOES,
        'sistemas_filtro': SistemaExterno.query.order_by(SistemaExterno.txt_sigla).all(),
        # o exercício filtrado aparece no combo mesmo sem execuções
        'exercicios_filtro': sorted({a for (a,) in ClassificacaoRodada.query.with_entities(
            ClassificacaoRodada.num_ano_exercicio).distinct().all()}
            | ({filtros['exercicio']} if filtros['exercicio'] else set()), reverse=True),
        # automacao R21: linhas paradas na staging há mais de 7 dias
        'pendencias_staging': pendencias(dias=7),
        'mapeamentos': listar_mapeamentos(apenas_ativos=True),
    })


@router.post('/mapeamentos/processar/{seq_mapeamento}', name='processar_mapeamento_web',
             dependencies=[requer('mapeamento.executar')])
@handle_exceptions
async def processar_mapeamento_web(request: Request, seq_mapeamento: int):
    processar_mapeamento(seq_mapeamento, disparo=DISPARO_MANUAL)
    return RedirectResponse(_DESTINO, status_code=303)


def _previa_reconstrucao(request):
    """Faixa de confirmação da reconstrução (`?reconstruir=<ano>`), só para
    quem pode reconstruir e com o exercício aberto (automacao R52)."""
    from ..auth.permissoes import permissoes_do_request
    from ..services.exercicio_service import fechado
    from ..services.processamento_service import impacto_reconstrucao

    ano = request.query_params.get('reconstruir')
    if not (ano and ano.isdigit() and 1 <= int(ano) <= 9999):
        return None
    if 'reconstrucao_mapeamento.executar' not in permissoes_do_request(request):
        return None
    if fechado(int(ano)):
        return {'ano': int(ano), 'fechado': True}
    return impacto_reconstrucao(int(ano))


@router.post('/mapeamentos/reconstruir', name='reconstruir_exercicio_web',
             dependencies=[requer('reconstrucao_mapeamento.executar')])
@handle_exceptions
async def reconstruir_exercicio_web(request: Request):
    """Reconstrução do exercício a partir da staging (R52). A tela confirma
    sempre (faixa com o impacto); o serviço exige quando há o que apagar."""
    from ..services.processamento_service import reconstruir_exercicio
    from .entrada import inteiro

    from ..services.validacao import RegraNegocioError

    destino = '/mapeamentos/execucoes'
    form = await request.form()
    try:
        ano = inteiro(form.get('ano'), 'exercício', obrigatorio=True)
        if not 1 <= ano <= 9999:
            raise RegraNegocioError("Exercício inválido para a reconstrução.")
        previstos = inteiro(form.get('lancamentos_previstos'), 'lançamentos previstos',
                            default=None)
        resultado = reconstruir_exercicio(ano, confirmado=form.get('confirmado') == 'true',
                                          lancamentos_previstos=previstos)
    except RegraNegocioError as exc:
        raise RegraNegocioError(exc.mensagem, destino=destino) from exc
    com_erro = [e for e in resultado if e.cod_status == 'ERRO']
    if com_erro or resultado.pulados:
        detalhes = [f"{e.mapeamento.dsc_mapeamento}: {e.txt_detalhe_erros or 'erro'}"
                    for e in com_erro] + resultado.pulados
        request.session['flash'] = (
            f"Reconstrução de {ano} com falhas: {len(resultado) - len(com_erro)} mapeamento(s) "
            f"refeito(s), {len(com_erro) + len(resultado.pulados)} com erro — "
            + "; ".join(detalhes)[:900])
    else:
        request.session['flash_sucesso'] = (
            f"Reconstrução de {ano} concluída: {len(resultado)} mapeamento(s) refeito(s).")
    return RedirectResponse(f'{destino}?exercicio={ano}', status_code=303)


def _divergencias():
    """Conferência mais recente de cada (fonte, exercício, mês), só as que
    divergem (automacao R53)."""
    from ..services.conferencia_carga_service import divergencias_recentes

    return [{'fonte': e.fonte.nom_fonte if e.fonte else '—', 'ano': e.num_ano_exercicio,
             'mes': e.num_mes, 'origem': e.val_total_origem, 'staging': e.val_total_staging,
             'mensagem': e.txt_detalhe_erros} for e in divergencias_recentes()]
