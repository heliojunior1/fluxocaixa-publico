"""Telas do motor de regras de alerta (alertas R1–R9, CH-41a).

Regras (lista, criar, alterar, inativar, reativar, testar antes de salvar) e
indicadores (catálogo, valores informados, indicador do gestor); conferência
na hora, painel de ocorrências, detalhe e reconhecimento (R11–R19, CH-41b).
"""
from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse

from ..auth.permissoes import requer
from ..models.motor_alerta import CATEGORIAS, UNIDADES
from ..services.alertas import catalogo, indicador_service, regras
from . import handle_exceptions, router, templates
from .entrada import inteiro

CAMPOS = ('nom_regra', 'seq_indicador_alerta', 'seq_conta', 'seq_grupo_conta', 'seq_fundo',
          'cod_rubrica_raiz', 'seq_fonte_extracao', 'cod_operador', 'cod_forma_comparacao', 'val_referencia',
          'seq_simulador_cenario', 'cod_versao_cenario', 'cod_periodicidade', 'num_dia_periodicidade',
          'dat_inicio_vigencia', 'dat_fim_vigencia', 'num_severidade', 'cod_repeticao_aviso',
          'ind_avisa_normalizacao', 'emails')
ALVOS = ('seq_conta', 'seq_grupo_conta', 'seq_fundo', 'cod_rubrica_raiz', 'seq_fonte_extracao')


def _dados_do_form(form) -> dict:
    dados = {k: form.get(k) for k in CAMPOS}
    # só o alvo do tipo escolhido na tela segue; sem o tipo (cliente sem JS),
    # vale o único alvo preenchido
    tipo = form.get('tipo_alvo') or ''
    preenchidos = [c for c in ALVOS if (form.get(c) or '').strip()]
    if not tipo and len(preenchidos) == 1:
        tipo = preenchidos[0]
    for campo in ALVOS:
        if campo != tipo:
            dados[campo] = None
    if form.get('avisa_normalizacao_presente') and not form.get('ind_avisa_normalizacao'):
        dados['ind_avisa_normalizacao'] = 'N'   # checkbox desmarcado não é enviado
    datas = form.getlist('meta_data') if hasattr(form, 'getlist') else []
    valores = form.getlist('meta_valor') if hasattr(form, 'getlist') else []
    dados['metas'] = [{'dat_meta': d, 'val_meta': v} for d, v in zip(datas, valores)
                      if (d or '').strip() or (v or '').strip()]
    return dados


def _fontes_de_extracao() -> list:
    from ..models.extracao import FonteExtracao

    return FonteExtracao.query.filter_by(ind_status='A').order_by(FonteExtracao.nom_fonte).all()


def _rubricas_do_plano() -> list:
    """(raiz, código, descrição) das rubricas ativas do plano do exercício
    corrente, em ordem de código — o alvo é a RAIZ (R5)."""
    from ..models import Qualificador
    from ..models.qualificador import chave_codigo
    from ..services.qualificador_service import resolver_exercicio_do_plano
    from ..utils import relogio

    plano = resolver_exercicio_do_plano(relogio.hoje().year)
    if plano is None:
        return []
    ativos = Qualificador.query.filter_by(num_ano_exercicio=plano, ind_status='A').all()
    # por raiz, o MESMO nó do cálculo: o mais alto e, no empate, o de menor código
    por_raiz: dict = {}
    for q in ativos:
        raiz = q.cod_rubrica_raiz or q.seq_qualificador
        chave = (q.nivel, chave_codigo(q.num_qualificador))
        if raiz not in por_raiz or chave < por_raiz[raiz][0]:
            por_raiz[raiz] = (chave, q)
    nos = sorted(((raiz, q) for raiz, (_c, q) in por_raiz.items()), key=lambda par: chave_codigo(par[1].num_qualificador))
    return [(raiz, q.num_qualificador.strip(), q.dsc_qualificador) for raiz, q in nos
            if q.num_qualificador.strip()[:1] in ('1', '2')]


def _opcoes_do_form() -> dict:
    from ..models import DomicilioBancario, FundoInvestimento, AgrupamentoConta, SimuladorCenario
    from ..models.motor_alerta import AlertaMetrica

    indicadores = AlertaMetrica.query.filter_by(ind_status='A').order_by(AlertaMetrica.nom_indicador).all()
    return {
        'indicadores': indicadores,
        'alvos': {i.seq_indicador_alerta: (catalogo.alvo_do_indicador(i.cod_indicador)
                                           if i.ind_sistema == 'S' else None) for i in indicadores},
        'sugestoes': {i.seq_indicador_alerta: catalogo.sugestao(i.cod_indicador) for i in indicadores},
        'contas': DomicilioBancario.query.filter_by(ind_status='A').order_by(DomicilioBancario.cod_banco,
                                                                        DomicilioBancario.num_conta).all(),
        'grupos': AgrupamentoConta.query.filter_by(ind_status='A').order_by(AgrupamentoConta.dsc_grupo_conta).all(),
        'fundos': FundoInvestimento.query.filter_by(ind_status='A').order_by(FundoInvestimento.cod_fundo).all(),
        'cenarios': SimuladorCenario.query.filter_by(ind_status='A').order_by(SimuladorCenario.nom_cenario).all(),
        'fontes': _fontes_de_extracao(),
        'rubricas': _rubricas_do_plano(),
        'naturezas': {i.seq_indicador_alerta: catalogo.NATUREZA_DO_ALVO.get(i.cod_indicador)
                      if i.ind_sistema == 'S' else None for i in indicadores},
        'exigem_cenario': {i.seq_indicador_alerta for i in indicadores if i.cod_indicador in regras.EXIGEM_CENARIO},
        'operadores': regras.OPERADORES, 'severidades': regras.SEVERIDADES, 'repeticoes': regras.REPETICOES,
        'dias_semana': regras.calendario.DIAS_DA_SEMANA,
    }


@router.get('/alertas', name='alertas', dependencies=[requer('alerta.consultar')])
@handle_exceptions
async def alertas(request: Request):
    situacao = request.query_params.get('situacao')
    situacao = situacao if situacao in ('ativo', 'inativo', 'todos') else 'ativo'
    return templates.TemplateResponse('alertas.html', {
        'request': request, 'situacao': situacao,
        'regras': [{'regra': r, 'texto': regras.texto(r)} for r in regras.listar(situacao)]})


@router.get('/alertas/novo', name='novo_alerta', dependencies=[requer('alerta.incluir')])
@handle_exceptions
async def novo_alerta(request: Request):
    return templates.TemplateResponse('alertas_regra_form.html', {
        'request': request, 'regra': None, **_opcoes_do_form()})


@router.post('/alertas/novo', dependencies=[requer('alerta.incluir')])
@handle_exceptions
async def criar_alerta(request: Request):
    regras.criar(_dados_do_form(await request.form()))
    request.session['flash_sucesso'] = "Regra de alerta criada."
    return RedirectResponse(request.url_for('alertas'), status_code=303)


@router.get('/alertas/edit/{seq_regra}', name='editar_alerta', dependencies=[requer('alerta.alterar')])
@handle_exceptions
async def edit_alerta(request: Request, seq_regra: int):
    regra = regras.obter(seq_regra)
    if regra.ind_status != 'A':   # recusa já ao abrir, não só no POST
        from ..services.validacao import RegraNegocioError

        raise RegraNegocioError(regras.MSG_INATIVA_NAO_ALTERA, destino='/alertas?situacao=inativo')
    return templates.TemplateResponse('alertas_regra_form.html', {
        'request': request, 'regra': regra, **_opcoes_do_form()})


@router.post('/alertas/edit/{seq_regra}', name='update_alerta', dependencies=[requer('alerta.alterar')])
@handle_exceptions
async def update_alerta_route(request: Request, seq_regra: int):
    regras.alterar(seq_regra, _dados_do_form(await request.form()))
    request.session['flash_sucesso'] = "Regra de alerta alterada."
    return RedirectResponse(request.url_for('alertas'), status_code=303)


@router.post('/alertas/testar', dependencies=[requer('alerta.consultar')])
@handle_exceptions
async def testar_alerta(request: Request):
    """R9: testar antes de salvar — mesma validação, nada gravado (JSON)."""
    form = await request.form()
    return JSONResponse(regras.testar(_dados_do_form(form),
                                      seq_regra=inteiro(form.get('seq_regra_alerta'), 'regra')))


@router.post('/alertas/{seq_regra}/inativar', dependencies=[requer('alerta.alterar')])
@handle_exceptions
async def inativar_alerta(request: Request, seq_regra: int):
    form = await request.form()
    regras.inativar(seq_regra, form.get('justificativa'))
    request.session['flash_sucesso'] = "Regra de alerta inativada."
    return RedirectResponse(request.url_for('alertas'), status_code=303)


@router.post('/alertas/{seq_regra}/reativar', dependencies=[requer('alerta.reativar')])
@handle_exceptions
async def reativar_alerta(request: Request, seq_regra: int):
    regras.reativar(seq_regra)
    request.session['flash_sucesso'] = "Regra de alerta reativada."
    return RedirectResponse(request.url_for('alertas'), status_code=303)


# ---------------------------------------------- conferência e ocorrências (41b)

ROTULO_RESULTADO = {'VIOLADA': 'violada', 'DENTRO_DO_LIMITE': 'dentro do limite', 'SEM_DADO': 'sem dado',
                    'ERRO': 'erro', 'ANTES_DA_META': 'antes da data da meta', 'FORA_DA_VIGENCIA': 'fora da vigência'}


@router.post('/alertas/{seq_regra}/executar', dependencies=[requer('alerta.executar')])
@handle_exceptions
async def executar_alerta(request: Request, seq_regra: int):
    """R16: execução na hora — não mexe na próxima conferência."""
    from ..auth.contexto import cod_pessoa_atual
    from ..services.alertas import conferencia

    item = conferencia.executar(seq_regra, cod_pessoa_atual())
    texto = f"Regra \"{item['nome']}\" conferida: {ROTULO_RESULTADO.get(item['resultado'], item['resultado'])}"
    if item.get('motivo') and item['resultado'] not in ('FORA_DA_VIGENCIA', 'ANTES_DA_META'):
        texto += f" ({item['motivo']})"
    request.session['flash_sucesso'] = texto + '.'
    destino = (request.url_for('detalhe_ocorrencia', seq=item['seq_ocorrencia']) if item.get('seq_ocorrencia')
               else request.url_for('alertas'))
    return RedirectResponse(destino, status_code=303)


@router.post('/alertas/conferir', dependencies=[requer('alerta.executar')])
@handle_exceptions
async def conferir_agora(request: Request):
    """R11: "Conferir agora" — a rotina do dia, pedida pelo usuário."""
    from ..auth.contexto import cod_pessoa_atual
    from ..services.alertas import conferencia

    r = conferencia.conferir(cod_pessoa=cod_pessoa_atual())
    request.session['flash_sucesso'] = (
        f"Conferência de {r.data.strftime('%d/%m/%Y')}: {r.conferidas} conferida(s), {r.novas} nova(s), "
        f"{r.continuam} continua(m), {r.normalizadas} normalizada(s), {r.sem_dado} sem dado, {r.erro} com erro.")
    return RedirectResponse(request.url_for('painel_alertas'), status_code=303)


async def _fora_do_loop(funcao, *args):
    """SMTP é bloqueante (até 10 s por operação): roda no threadpool, com a
    sessão própria da thread, para não parar o event loop da aplicação."""
    from starlette.concurrency import run_in_threadpool

    from ..models.base import SessionLocal

    def isolado():
        try:
            return funcao(*args)
        finally:
            SessionLocal.remove()

    return await run_in_threadpool(isolado)


@router.post('/alertas/notificacoes/enviar', dependencies=[requer('alerta.executar')])
@handle_exceptions
async def enviar_notificacoes(request: Request):
    """R22: "Enviar pendentes agora" — o mesmo passo do fim da rotina."""
    from ..services.alertas import notificacoes

    r = await _fora_do_loop(notificacoes.enviar_pendentes)
    request.session['flash_sucesso'] = (f"Envio de notificações: {r.enviadas} enviada(s), {r.falhas} falha(s) "
                                        f"({r.desistidas} desistida(s)), {r.nao_enviadas} não enviada(s).")
    return RedirectResponse(request.url_for('painel_alertas'), status_code=303)


@router.post('/alertas/email-teste', dependencies=[requer('alerta.executar')])
@handle_exceptions
async def email_de_teste(request: Request):
    """R24: e-mail de teste aos destinatários do formulário (JSON)."""
    from ..services.alertas import notificacoes

    form = await request.form()
    n = await _fora_do_loop(notificacoes.enviar_teste, form.get('nom_regra'), form.get('emails'))
    return JSONResponse({'mensagem': f"E-mail de teste enviado a {n} destinatário(s)."})


@router.get('/alertas/painel', name='painel_alertas', dependencies=[requer('alerta.consultar')])
@handle_exceptions
async def painel(request: Request):
    """R19: ocorrências (abertas e reconhecidas por padrão) e contadores."""
    from ..services.alertas import ocorrencias

    situacao = request.query_params.get('situacao') or ''
    severidade = request.query_params.get('severidade') or ''
    categoria = request.query_params.get('categoria') or ''
    categoria = categoria if categoria in CATEGORIAS else ''
    return templates.TemplateResponse('alertas_painel.html', {
        'request': request, 'resumo': ocorrencias.resumo(),
        'ocorrencias': ocorrencias.consultar(situacao, severidade, categoria),
        'situacao': situacao.upper() if situacao.upper() in ocorrencias.FILTROS_SITUACAO else '',
        'severidade': severidade, 'categoria': categoria, 'categorias': CATEGORIAS,
        'severidades': regras.SEVERIDADES, 'situacoes': ocorrencias.SITUACOES})


@router.get('/alertas/ocorrencias/{seq}', name='detalhe_ocorrencia', dependencies=[requer('alerta.consultar')])
@handle_exceptions
async def detalhe_ocorrencia(request: Request, seq: int):
    from ..services.alertas import ocorrencias

    o = ocorrencias.obter(seq)
    return templates.TemplateResponse('alertas_ocorrencia.html', {
        'request': request, 'o': o, 'texto_regra': regras.texto(o.regra),
        'calculo': o.txt_calculo.split('; ') if o.txt_calculo else [],
        'historico': ocorrencias.historico(o), 'gerencial': o.regra.indicador.cod_categoria == 'LIMITES',
        'aviso_gerencial': catalogo.AVISO_GERENCIAL, 'situacoes': ocorrencias.SITUACOES,
        'severidades': regras.SEVERIDADES,
        'destinatarios': [d.txt_email for d in o.regra.destinos]})


@router.post('/alertas/ocorrencias/{seq}/reconhecer', dependencies=[requer('ocorr_alerta.reconhecer')])
@handle_exceptions
async def reconhecer_ocorrencia(request: Request, seq: int):
    """R18: reconhecer com providência — não encerra a ocorrência."""
    from ..auth.contexto import cod_pessoa_atual
    from ..services.alertas import ocorrencias

    form = await request.form()
    ocorrencias.reconhecer(seq, form.get('providencia'), cod_pessoa_atual())
    request.session['flash_sucesso'] = "Ocorrência reconhecida."
    return RedirectResponse(request.url_for('detalhe_ocorrencia', seq=seq), status_code=303)


# ------------------------------------------------------------- indicadores

def _indicador_para_tela(indicador) -> dict:
    """Valores formatados pela unidade (B10 da revisão)."""
    from decimal import Decimal

    from ..services.alertas.formatador import formatar

    sugestao = catalogo.sugestao(indicador.cod_indicador)
    if sugestao:
        sugestao = {**sugestao, 'limite': formatar(Decimal(sugestao['limite']), indicador.cod_unidade),
                    'operador': regras.OPERADORES[sugestao['operador']]}
    historico = (indicador_service.historico(indicador.seq_indicador_alerta)[:6]
                 if indicador.cod_origem_valor == 'I' else [])
    return {'indicador': indicador, 'sugestao': sugestao,
            'historico': [{'data': v.dat_referencia.strftime('%d/%m/%Y'),
                           'valor': formatar(v.val_informado, indicador.cod_unidade)} for v in historico]}


@router.get('/alertas/indicadores', name='indicadores_alerta', dependencies=[requer('alerta.consultar')])
@handle_exceptions
async def indicadores(request: Request):
    return templates.TemplateResponse('alertas_indicadores.html', {
        'request': request, 'esfera': catalogo.esfera_do_ente(),
        'indicadores': [_indicador_para_tela(i) for i in indicador_service.listar()],
        'categorias': CATEGORIAS, 'unidades': UNIDADES,
    })


@router.post('/alertas/indicadores', dependencies=[requer('valor_indic.informar')])
@handle_exceptions
async def criar_indicador(request: Request):
    form = await request.form()
    indicador_service.criar_indicador(form.get('nom_indicador'), form.get('cod_categoria'),
                                      form.get('cod_unidade'))
    request.session['flash_sucesso'] = "Indicador criado."
    return RedirectResponse(request.url_for('indicadores_alerta'), status_code=303)


@router.post('/alertas/indicadores/{seq_indicador}/valor', dependencies=[requer('valor_indic.informar')])
@handle_exceptions
async def informar_valor(request: Request, seq_indicador: int):
    form = await request.form()
    indicador_service.informar_valor(seq_indicador, form.get('dat_referencia'), form.get('val_informado'))
    request.session['flash_sucesso'] = "Valor do indicador registrado."
    return RedirectResponse(request.url_for('indicadores_alerta'), status_code=303)


@router.post('/alertas/indicadores/{seq_indicador}/inativar', dependencies=[requer('valor_indic.informar')])
@handle_exceptions
async def inativar_indicador(request: Request, seq_indicador: int):
    indicador_service.inativar_indicador(seq_indicador)
    request.session['flash_sucesso'] = "Indicador inativado."
    return RedirectResponse(request.url_for('indicadores_alerta'), status_code=303)
