import logging
from datetime import date
from io import BytesIO

from fastapi import File, Request, UploadFile
from fastapi.responses import RedirectResponse, StreamingResponse

from ..auth.permissoes import requer
from ..domain import LancamentoCreate
from .entrada import data_iso, inteiro
from ..services.validacao import ConfirmacaoNecessariaError
from . import handle_exceptions, router, templates
from ..services import (
    create_lancamento,
    delete_lancamento,
    list_active_qualificadores,
    list_lancamentos,
    list_origens_lancamento,
    list_tipos_lancamento,
    update_lancamento,
)
from ..services.seed import seed_data
from ..utils import relogio


def _exercicio_combo():
    """F10.4 (R28): combos de tela oferecem o plano do exercício corrente
    RESOLVIDO — nunca a união de todos os planos."""
    from ..services.qualificador_service import exercicio_corrente

    return exercicio_corrente()

logger = logging.getLogger(__name__)


@router.get('/', dependencies=[requer('dashboard.exibir')])
@handle_exceptions
async def index(request: Request):
    """Página principal do sistema - menu de navigação e ocorrências de alerta
    em aberto (alertas R19, CH-41b)."""
    from ..services.alertas import ocorrencias
    from . import _tem_permissao as tem_permissao

    # painel e detalhe exigem alerta.consultar (controle-acesso R16): sem ela,
    # a home não mostra ocorrência nenhuma
    pode = tem_permissao(request, 'alerta.consultar')
    return templates.TemplateResponse('index.html', {
        'request': request,
        'alertas': ocorrencias.consultar()[:10] if pode else [],
        'resumo_alertas': ocorrencias.resumo() if pode else None,
        'severidades': {1: 'Informativo', 2: 'Atenção', 3: 'Crítico'},
        'now': relogio.agora
    })


async def _exigir_seed_destrutivo_autorizado(request: Request, rota: str):
    """Guarda das rotas que acionam `seed_data()` (controle-acesso R6, infra R8).

    As duas rotas removem FISICAMENTE lançamento, qualificador, pagamento e
    órgão. Antes, só `recreate-db` exigia `APP_ENV=dev` — assimetria que vinha
    da spec e deixava desprotegida a rota que ninguém achava perigosa.

    Vive num helper, e não repetido em cada endpoint, porque duplicar guarda de
    segurança é como a primeira ficou para trás.
    """
    import os

    from fastapi import HTTPException

    if os.getenv('APP_ENV') != 'dev':
        raise HTTPException(
            status_code=403,
            detail=f"{rota} é destrutivo e só está disponível com APP_ENV=dev",
        )
    form = await request.form()
    if form.get('confirmado') != 'true':
        raise ConfirmacaoNecessariaError(
            f"{rota} apaga lançamentos, qualificadores, pagamentos e órgãos. "
            "Reenvie com confirmado=true para prosseguir.",
            operacao="recriar_banco" if "recreate" in rota else "inicializar_banco")


@router.post('/init-db', dependencies=[requer('banco.administrar')])
@handle_exceptions
async def init_db(request: Request):
    """Migra e repopula o banco com os dados de demonstração (só em dev).

    POST, e não GET: `SameSite=lax` envia o cookie de sessão em navegação
    top-level GET, então uma rota destrutiva em GET é acionável por link de
    terceiro. A confirmação protege do acionamento acidental; contra terceiro,
    quem protege é o token CSRF (change protecao-csrf-global).
    """
    await _exigir_seed_destrutivo_autorizado(request, 'init-db')
    try:
        from ..bootstrap_db import preparar_banco
        from ..services.seed_dominio import seed_dominio
        preparar_banco()
        seed_dominio()
        seed_data()
        return "Database initialized successfully!"
    except Exception:
        # nunca devolver str(e): com SQLAlchemy vaza SQL, tabela, coluna e às
        # vezes a string de conexão (o SafeAPIRouter já faz o certo em toda
        # outra rota — estas duas o contornavam)
        logger.exception("Falha ao inicializar o banco")
        return "Erro ao inicializar o banco. Consulte o log do servidor."


@router.post('/recreate-db', dependencies=[requer('banco.administrar')])
@handle_exceptions
async def recreate_db(request: Request):
    """Recria o banco do zero (somente APP_ENV=dev)."""
    await _exigir_seed_destrutivo_autorizado(request, 'recreate-db')
    try:
        from ..bootstrap_db import resetar_banco
        from ..services.seed_dominio import seed_dominio
        resetar_banco()
        seed_dominio()
        seed_data()
        return "Database recreated successfully!"
    except Exception:
        logger.exception("Falha ao recriar o banco")
        return "Erro ao recriar o banco. Consulte o log do servidor."


_CHAVES_FILTRO = ('start_date', 'end_date', 'tipo', 'qualificador_folha', 'seq_conta',
                  'cod_origem', 'seq_fonte_recurso', 'situacao', 'page', 'sort_by', 'sort_order')


def _mes_anterior():
    from calendar import monthrange

    hoje = relogio.hoje()
    ano, mes = (hoje.year, hoje.month - 1) if hoje.month > 1 else (hoje.year - 1, 12)
    return date(ano, mes, 1), date(ano, mes, monthrange(ano, mes)[1])


def _ler_filtros(fonte) -> dict:
    """Filtros da consulta (cadastros-nucleo R41), do formulário (POST) ou da
    query (GET — voltar depois de gravar e o Limpar). Sem `start_date`/`end_date`
    na requisição vale o padrão: competência do MÊS ANTERIOR."""
    if 'start_date' not in fonte and 'end_date' not in fonte:
        inicio, fim = _mes_anterior()
    else:
        # cada limite vale sozinho (como a referência)
        inicio = data_iso(fonte.get('start_date'), 'data inicial')
        fim = data_iso(fonte.get('end_date'), 'data final')
    situacao = fonte.get('situacao', 'ativo')
    return {
        'start_date': inicio, 'end_date': fim,
        'tipo': fonte.get('tipo') or None,
        'qualificador_folha': inteiro(fonte.get('qualificador_folha'), 'qualificador'),
        'seq_conta': inteiro(fonte.get('seq_conta'), 'conta'),
        'cod_origem': inteiro(fonte.get('cod_origem'), 'origem'),
        'seq_fonte_recurso': inteiro(fonte.get('seq_fonte_recurso'), 'fonte de recursos'),
        # vazia ou desconhecida não filtra (como a referência)
        'situacao': situacao if situacao in ('ativo', 'inativo', 'todos') else 'todos',
        'page': inteiro(fonte.get('page'), 'página', default=1),
        'sort_by': fonte.get('sort_by') or 'dat_lancamento',
        'sort_order': 'asc' if fonte.get('sort_order') == 'asc' else 'desc',
    }


def _query_dos_filtros(f: dict) -> str:
    """Query string que reproduz a consulta (para voltar a ela depois de gravar)."""
    from urllib.parse import urlencode

    valores = {k: ('' if f.get(k) is None else (f[k].isoformat() if isinstance(f[k], date) else f[k]))
               for k in _CHAVES_FILTRO}
    return urlencode(valores)


def _url_de_retorno(request: Request, form) -> str:
    """Volta à consulta de onde o usuário veio: só as chaves conhecidas, nunca
    URL arbitrária (o valor vem do formulário)."""
    from urllib.parse import parse_qsl, urlencode

    pares = [(k, v) for k, v in parse_qsl(form.get('retorno') or '', keep_blank_values=True)
             if k in _CHAVES_FILTRO]
    base = str(request.app.url_path_for('saldos'))  # relativo: o destino seguro recusa absoluto
    return f"{base}?{urlencode(pares)}" if pares else base


@router.get('/saldos', dependencies=[requer('lancamento.consultar')])
@router.post('/saldos', dependencies=[requer('lancamento.consultar')])
@handle_exceptions
async def saldos(request: Request):
    from ..services.lancamento_service import POR_PAGINA, contas_para_lancamento

    fonte = await request.form() if request.method == 'POST' else request.query_params
    f = _ler_filtros(fonte)
    start_date, end_date = f['start_date'], f['end_date']
    per_page = POR_PAGINA
    opcoes_qualificador = _qualificadores_do_periodo(start_date, end_date)
    # o filtro só vale para qualificador oferecido no período (como a referência,
    # que limpa a seleção quando o período muda de plano)
    if f['qualificador_folha'] and f['qualificador_folha'] not in {o['seq'] for o in opcoes_qualificador}:
        f['qualificador_folha'] = None

    lancamentos, total_count = list_lancamentos(
        start_date=start_date,
        end_date=end_date,
        tipo=f['tipo'],
        qualificador_folha=f['qualificador_folha'],
        seq_conta=f['seq_conta'],
        cod_origem=f['cod_origem'],
        seq_fonte_recurso=f['seq_fonte_recurso'],
        page=f['page'],
        per_page=per_page,
        sort_by=f['sort_by'],
        sort_order=f['sort_order'],
        situacao=f['situacao'],
    )

    total_pages = (total_count + per_page - 1) // per_page if total_count > 0 else 1
    if f['page'] > total_pages:
        # inativar o único item da última página não pode deixar a tela vazia
        # (a referência volta uma página): mostra a última que existe
        f['page'] = total_pages
        lancamentos, total_count = list_lancamentos(
            start_date=start_date, end_date=end_date, tipo=f['tipo'],
            qualificador_folha=f['qualificador_folha'], seq_conta=f['seq_conta'],
            cod_origem=f['cod_origem'], seq_fonte_recurso=f['seq_fonte_recurso'],
            page=f['page'], per_page=per_page, sort_by=f['sort_by'],
            sort_order=f['sort_order'], situacao=f['situacao'])

    tipos = list_tipos_lancamento()
    origens = list_origens_lancamento()
    contas = contas_para_lancamento()

    # Fontes de recurso ativas — campo opcional SEM default (F9.2)
    from ..services.fonte_recurso_service import listar_fontes
    fontes_recurso = [
        {'seq': fr.seq_fonte_recurso,
         'rotulo': f"{fr.codigo_completo} · {fr.dsc_fonte_recurso}"}
        for fr in listar_fontes(status='ativo')
    ]

    return templates.TemplateResponse(
        'saldos.html',
        {
            'request': request,
            'lancamentos': lancamentos,
            'tipos': tipos,
            'origens': origens,
            # combo do formulário: folhas ativas do plano do ano da DATA,
            # carregado ao escolher a data; o inicial é o do ano corrente
            'qualificadores_folha': _folhas_do_ano(relogio.hoje().year),
            'ano_combo': str(relogio.hoje().year),
            'contas': contas,
            'page': f['page'],
            'per_page': per_page,
            'total_count': total_count,
            'total_pages': total_pages,
            'sort_by': f['sort_by'],
            'sort_order': f['sort_order'],
            'fontes_recurso': fontes_recurso,
            'opcoes_qualificador': opcoes_qualificador,
            # R41: editar/inativar só Manual, ativo, exercício aberto
            'editaveis': _editaveis(lancamentos),
            'situacao': f['situacao'],
            'retorno': _query_dos_filtros(f),
            'filtros': {
                'start_date': start_date.isoformat() if start_date else '',
                'end_date': end_date.isoformat() if end_date else '',
                'tipo': f['tipo'] or '',
                'qualificador_folha': f['qualificador_folha'] or '',
                'seq_conta': f['seq_conta'] or '',
                'cod_origem': f['cod_origem'] or '',
                'seq_fonte_recurso': f['seq_fonte_recurso'] or '',
            },
        },
    )


def _obrigatorio(form, campo: str, rotulo: str) -> str:
    from ..services.validacao import RegraNegocioError

    valor = (form.get(campo) or '').strip()
    if not valor:
        raise RegraNegocioError(f"O campo {rotulo} é obrigatório.")
    return valor


def _dados_do_formulario(form) -> LancamentoCreate:
    """Campos do lançamento manual (mensagens da referência). A ORIGEM não é
    lida: é da operação (R2) — o serviço define."""
    return LancamentoCreate(
        dat_lancamento=data_iso(_obrigatorio(form, 'dat_lancamento', 'data'), 'data'),
        seq_qualificador=inteiro(_obrigatorio(form, 'seq_qualificador', 'qualificador'), 'qualificador'),
        val_lancamento=_obrigatorio(form, 'val_lancamento', 'valor'),
        cod_tipo_lancamento=_obrigatorio(form, 'cod_tipo_lancamento', 'tipo'),
        cod_origem_lancamento=0,
        seq_conta=inteiro(form.get('seq_conta'), 'conta'),
        seq_fonte_recurso=inteiro(form.get('seq_fonte_recurso'), 'fonte de recursos'),
    )


def _gravar_e_voltar(request: Request, form, operacao, mensagem: str):
    """Executa e volta à consulta de onde veio, com o aviso de sucesso; a
    recusa também volta para lá (não para o painel)."""
    from ..services.validacao import RegraNegocioError

    destino = _url_de_retorno(request, form)
    try:
        operacao()
    except RegraNegocioError as exc:
        exc.destino = destino
        raise
    request.session['flash_sucesso'] = mensagem
    return RedirectResponse(destino, status_code=303)


@router.post('/saldos/add', name='add_lancamento', dependencies=[requer('lancamento.incluir')])
@handle_exceptions
async def add_lancamento(request: Request):
    from ..services.lancamento_service import LANCAMENTO_CADASTRADO

    form = await request.form()
    return _gravar_e_voltar(request, form, lambda: create_lancamento(_dados_do_formulario(form)),
                            LANCAMENTO_CADASTRADO)


@router.post('/saldos/import', dependencies=[requer('lancamento.importar')])
@handle_exceptions
async def import_lancamentos(request: Request, file: UploadFile = File(...)):
    """Importa lançamentos (importacao-arquivos R9–R15): competência
    obrigatória → prévia (a mesma análise da confirmação)."""
    from ..services.importacao_lancamento_service import exigir_competencia
    from ..services.preprocessamento import criar_preview
    from ..services.validacao import RegraNegocioError
    from .importacao import render_preview

    form = await request.form()
    try:
        inicio = data_iso(form.get('competencia_inicio'), 'início da competência', obrigatorio=True)
        fim = data_iso(form.get('competencia_fim'), 'fim da competência', obrigatorio=True)
        exigir_competencia(inicio, fim)
        token, preview = criar_preview(
            'lancamentos', await _ler(file), file.filename or '', request.session,
            contexto={'competencia_inicio': inicio.isoformat(),
                      'competencia_fim': fim.isoformat()})
    except RegraNegocioError as exc:
        exc.destino = exc.destino or str(request.app.url_path_for('saldos'))
        raise
    return render_preview(request, 'lancamentos', token, preview)


@router.get('/saldos/template-xlsx', dependencies=[requer('lancamento.importar')])
@handle_exceptions
async def download_lancamento_template():
    """O modelo de importação (importacao-arquivos R10, como a referência):
    CSV só com o cabeçalho. A URL antiga foi mantida para os links."""
    from ..services.importacao_lancamento_service import NOME_DO_MODELO, modelo_csv

    return StreamingResponse(
        BytesIO(modelo_csv()), media_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename={NOME_DO_MODELO}'})


@router.post('/saldos/edit/{seq_lancamento}', name='update_lancamento', dependencies=[requer('lancamento.alterar')])
@handle_exceptions
async def edit_lancamento_route(request: Request, seq_lancamento: int):
    from ..services.lancamento_service import LANCAMENTO_ATUALIZADO

    form = await request.form()
    return _gravar_e_voltar(
        request, form, lambda: update_lancamento(seq_lancamento, _dados_do_formulario(form)),
        LANCAMENTO_ATUALIZADO)


@router.post('/saldos/delete/{seq_lancamento}', name='delete_lancamento', dependencies=[requer('lancamento.excluir')])
@handle_exceptions
async def delete_lancamento_route(request: Request, seq_lancamento: int):
    from ..services.lancamento_service import LANCAMENTO_INATIVADO

    form = await request.form()
    return _gravar_e_voltar(request, form, lambda: delete_lancamento(seq_lancamento),
                            LANCAMENTO_INATIVADO)


@router.get('/saldos/qualificadores-da-data', name='qualificadores_da_data',
            dependencies=[requer('lancamento.consultar')])
@handle_exceptions
async def qualificadores_da_data(request: Request):
    """Folhas ativas do plano do exercício da data — o combo do
    formulário recarrega quando a data muda de ano."""
    from fastapi.responses import JSONResponse

    dia = data_iso(request.query_params.get('data'), 'data', obrigatorio=True)
    return JSONResponse([{'seq': q.seq_qualificador, 'rotulo': f'{q.num_qualificador} - {q.dsc_qualificador}'}
                         for q in _folhas_do_ano(dia.year)])


@router.get('/conferencia', name='conferencia', dependencies=[requer('conferencia.consultar')])
@handle_exceptions
async def conferencia(request: Request):
    """Conferência do desembolso — três visões DERIVADAS (F7.1c)."""
    from datetime import timedelta

    from ..services.conferencia_desembolso_service import (
        visao_conciliacao,
        visao_controle,
        visao_financeira,
    )

    fim = data_iso(request.query_params.get('fim'), 'fim', default=relogio.hoje())
    inicio = data_iso(request.query_params.get('inicio'), 'início',
                      default=fim - timedelta(days=13))

    return templates.TemplateResponse('conferencia.html', {
        'request': request,
        'inicio': inicio, 'fim': fim,
        'controle': visao_controle(inicio, fim),
        'financeira': visao_financeira(inicio, fim),
        'conciliacao': visao_conciliacao(inicio, fim),
    })


@router.post('/conferencia/apurado', name='informar_apurado_route',
             dependencies=[requer('conferencia.manter')])
@handle_exceptions
async def informar_apurado_route(request: Request):
    """Registra o apurado externo do dia (F7.1c R16)."""
    from decimal import Decimal

    from ..services.conferencia_desembolso_service import informar_apurado

    form = await request.form()
    dia = date.fromisoformat(form['dia'])
    informar_apurado(
        dia,
        val_liberacoes=(Decimal(form['val_apurado_liberacoes'])
                        if form.get('val_apurado_liberacoes') else None),
        val_pagamentos=(Decimal(form['val_apurado_pagamentos'])
                        if form.get('val_apurado_pagamentos') else None),
    )
    return RedirectResponse(f"/conferencia?fim={form.get('fim') or dia.isoformat()}", status_code=303)




async def _ler(arquivo):
    """Upload com teto de bytes e extensão validada (importacao-arquivos R6)."""
    from ..services.preprocessamento import ler_upload_limitado, validar_extensao

    validar_extensao(arquivo.filename)
    return await ler_upload_limitado(arquivo)


MAX_EXERCICIOS_COMBO = 5


def _folhas_do_ano(ano: int) -> list:
    from ..models.qualificador import chave_codigo
    from ..services.qualificador_service import resolver_exercicio_do_plano

    plano = resolver_exercicio_do_plano(ano)
    folhas = [q for q in list_active_qualificadores(plano) if q.is_folha()]
    return sorted(folhas, key=lambda q: chave_codigo(q.num_qualificador))


def _qualificadores_do_periodo(start_date, end_date) -> list[dict]:
    """Opções do filtro de qualificador (cadastros-nucleo R41): o plano que
    VALE para cada exercício do período (sem período, o ano corrente), sem
    repetição, no máximo os `MAX_EXERCICIOS_COMBO` mais recentes; todos os
    nós, ativos e inativos; rótulo `código - descrição`, com ` (ano)` quando
    há mais de um plano e ` (inativo)`."""
    from ..models import Qualificador
    from ..models.qualificador import chave_codigo
    from ..services.qualificador_service import _resolver_entre, exercicios_com_plano

    if start_date and end_date and start_date <= end_date:
        periodo = range(start_date.year, end_date.year + 1)
    else:
        periodo = [relogio.hoje().year]
    # o plano QUE VALE para cada ano (próprio → anterior
    # mais recente → posterior mais antigo), resolvido em memória a partir de
    # UMA consulta — o "só anos com plano" do gateway é guarda de requisições
    com_plano = exercicios_com_plano()
    if not com_plano:
        return []
    anos = sorted({_resolver_entre(com_plano, ano) for ano in periodo})[-MAX_EXERCICIOS_COMBO:]
    nos = Qualificador.query.filter(Qualificador.num_ano_exercicio.in_(anos)).all()
    varios = len(anos) > 1
    opcoes = []
    for q in sorted(nos, key=lambda n: (n.num_ano_exercicio, chave_codigo(n.num_qualificador))):
        rotulo = f'{q.num_qualificador} - {q.dsc_qualificador}'
        if varios:
            rotulo += f' ({q.num_ano_exercicio})'
        if q.ind_status != 'A':
            rotulo += ' (inativo)'
        opcoes.append({'seq': q.seq_qualificador, 'rotulo': rotulo})
    return opcoes


def _editaveis(lancamentos) -> set[int]:
    from ..services.exercicio_service import anos_fechados
    from ..services.lancamento_service import pode_editar

    fechados = anos_fechados()
    return {lanc.seq_lancamento for lanc in lancamentos if pode_editar(lanc, fechados)}


@router.get('/saldos/{seq_lancamento}/visualizar', name='visualizar_lancamento',
            dependencies=[requer('lancamento.visualizar')])
@handle_exceptions
async def visualizar_lancamento(request: Request, seq_lancamento: int):
    """Detalhe em MODO LEITURA (cadastros-nucleo R41) — para o lançamento que
    a tela não deixa editar (importado, automático, inativo, ano fechado)."""
    from ..models import Movimento
    from ..services.validacao import RegraNegocioError

    lanc = Movimento.query.get(seq_lancamento)
    if lanc is None:
        raise RegraNegocioError("Lançamento não encontrado.", destino='/saldos')
    # "voltar" leva à consulta de onde veio (mesmas chaves seguras do retorno)
    voltar = _url_de_retorno(request, {'retorno': request.query_params.get('retorno', '')})
    return templates.TemplateResponse('lancamento_detalhe.html',
                                      {'request': request, 'l': lanc, 'voltar': voltar})
