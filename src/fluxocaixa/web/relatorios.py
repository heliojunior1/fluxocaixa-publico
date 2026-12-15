import logging
from datetime import date
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import JSONResponse

from ..auth.permissoes import requer
from .entrada import data_iso, inteiro, lista_de_inteiros
from ..services import (
    get_analise_comparativa_data,
    get_available_years,
    get_controle_despesa_data,
    get_dfc_data,
    get_dfc_eventos,
    get_indicadores_data,
    get_ldo_orcamento_data,
    get_previsao_receita_data,
    get_resumo_data,
    get_saldos_diarios_data,
    list_active_qualificadores,
    list_active_simuladores,
)
from ..utils.constants import MONTH_NAME_PT
from ..services.validacao import RegraNegocioError
from . import handle_exceptions, router, templates
from ..utils import relogio


def _numeros_para_tela(valor):
    """Decimal → float só na fronteira da tela (`tojson` não serializa
    Decimal); o serviço do DFC trafega em Decimal (CH-31)."""
    from decimal import Decimal

    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, dict):
        return {k: _numeros_para_tela(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_numeros_para_tela(v) for v in valor]
    return valor


def _exercicio_combo():
    """F10.4 (R28): combos de tela oferecem o plano do exercício corrente
    RESOLVIDO — nunca a união de todos os planos."""
    from ..services.qualificador_service import exercicio_corrente

    return exercicio_corrente()

logger = logging.getLogger(__name__)


@router.get('/relatorios', dependencies=[requer('dashboard.exibir')])
@handle_exceptions
async def relatorios(request: Request):
    return templates.TemplateResponse("relatorios.html", {"request": request})


@router.get('/relatorios/previsao-receita', name="relatorio_previsao_receita", dependencies=[requer('relatorio_previsao_receita.emitir')])
@handle_exceptions
async def relatorio_previsao_receita(request: Request):
    """Página do relatório de Previsão de Receita."""
    anos_disponiveis = get_available_years()
    ano_default = anos_disponiveis[0] if anos_disponiveis else relogio.hoje().year
    cenarios = list_active_simuladores()
    
    # Buscar apenas qualificadores de receita (folha + tipo receita)
    todos_qualificadores = list_active_qualificadores(_exercicio_combo())
    qualificadores_receita = [
        q for q in todos_qualificadores 
        if q.is_folha() and q.tipo_fluxo == 'receita'
    ]
    
    return templates.TemplateResponse(
        "rel_previsao_receita.html",
        {
            "request": request,
            "anos_disponiveis": anos_disponiveis,
            "ano_default": ano_default,
            "cenarios": cenarios,
            "qualificadores": qualificadores_receita,
        }
    )


@router.get('/relatorios/previsao-receita/data', name="relatorio_previsao_receita_data", dependencies=[requer('relatorio_previsao_receita.emitir')])
@handle_exceptions
async def relatorio_previsao_receita_data(request: Request):
    """API JSON para dados do gráfico de Previsão de Receita."""
    params = request.query_params
    ano = inteiro(params.get("ano"), "ano", default=relogio.hoje().year)
    cenario_id = inteiro(params.get("cenario"), "cenario")
    qualificadores_ids = lista_de_inteiros(params.get("qualificadores"), "qualificadores")
    meses = lista_de_inteiros(params.get("meses"), "meses") or None
    
    data = get_previsao_receita_data(ano, cenario_id, qualificadores_ids, meses)
    return JSONResponse(data)


@router.get('/relatorios/controle-despesa', name="relatorio_controle_despesa", dependencies=[requer('relatorio_controle_despesa.emitir')])
@handle_exceptions
async def relatorio_controle_despesa(request: Request):
    """Página do relatório de Controle de Despesa."""
    anos_disponiveis = get_available_years()
    ano_default = anos_disponiveis[0] if anos_disponiveis else relogio.hoje().year
    cenarios = list_active_simuladores()
    
    # Buscar apenas qualificadores de despesa (folha + tipo despesa)
    todos_qualificadores = list_active_qualificadores(_exercicio_combo())
    qualificadores_despesa = [
        q for q in todos_qualificadores 
        if q.is_folha() and q.tipo_fluxo == 'despesa'
    ]
    
    return templates.TemplateResponse(
        "rel_controle_despesa.html",
        {
            "request": request,
            "anos_disponiveis": anos_disponiveis,
            "ano_default": ano_default,
            "cenarios": cenarios,
            "qualificadores": qualificadores_despesa,
        }
    )


@router.get('/relatorios/controle-despesa/data', name="relatorio_controle_despesa_data", dependencies=[requer('relatorio_controle_despesa.emitir')])
@handle_exceptions
async def relatorio_controle_despesa_data(request: Request):
    """API JSON para dados do gráfico de Controle de Despesa."""
    params = request.query_params
    ano = inteiro(params.get("ano"), "ano", default=relogio.hoje().year)
    cenario_id = inteiro(params.get("cenario"), "cenario")
    qualificadores_ids = lista_de_inteiros(params.get("qualificadores"), "qualificadores")
    meses = lista_de_inteiros(params.get("meses"), "meses") or None
    
    data = get_controle_despesa_data(ano, cenario_id, qualificadores_ids, meses)
    return JSONResponse(data)


@router.get('/relatorios/ldo-orcamento', name="relatorio_ldo_orcamento", dependencies=[requer('relatorio_ldo_orcamento.emitir')])
@handle_exceptions
async def relatorio_ldo_orcamento(request: Request):
    """Página do relatório de LDO & Orçamento."""
    anos_disponiveis = get_available_years()
    ano_default = anos_disponiveis[0] if anos_disponiveis else relogio.hoje().year
    
    # Buscar todos os qualificadores folha
    todos_qualificadores = list_active_qualificadores(_exercicio_combo())
    qualificadores_receita = [
        q for q in todos_qualificadores 
        if q.is_folha() and q.tipo_fluxo == 'receita'
    ]
    qualificadores_despesa = [
        q for q in todos_qualificadores 
        if q.is_folha() and q.tipo_fluxo == 'despesa'
    ]
    
    return templates.TemplateResponse(
        "rel_ldo_orcamento.html",
        {
            "request": request,
            "anos_disponiveis": anos_disponiveis,
            "ano_default": ano_default,
            "qualificadores_receita": qualificadores_receita,
            "qualificadores_despesa": qualificadores_despesa,
        }
    )


@router.get('/relatorios/ldo-orcamento/data', name="relatorio_ldo_orcamento_data", dependencies=[requer('relatorio_ldo_orcamento.emitir')])
@handle_exceptions
async def relatorio_ldo_orcamento_data(request: Request):
    """API JSON para dados do gráfico de LDO & Orçamento."""
    params = request.query_params
    ano = inteiro(params.get("ano"), "ano", default=relogio.hoje().year)
    tipo_fluxo = params.get("tipo", "ambos")  # receita, despesa, ambos
    
    data = get_ldo_orcamento_data(ano, tipo_fluxo)
    return JSONResponse(data)



@router.get('/relatorios/previsao-realizado', name="relatorio_previsao_realizado", dependencies=[requer('relatorio_previsao_realizado.emitir')])
@handle_exceptions
async def relatorio_previsao_realizado(request: Request):
    from . import _tem_permissao
    from ..models import SimuladorCenario

    corrente = relogio.hoje().year
    consulta_cenarios = _tem_permissao(request, 'previsao.consultar')
    # Cenários setoriais são proposta, não previsão oficial (design D6)
    cenarios = [] if not consulta_cenarios else [
        {"seq": c.seq_simulador_cenario, "nome": c.nom_cenario, "ano": c.ano_base,
         "ativo": c.ind_status == 'A'}
        for c in SimuladorCenario.query.filter(SimuladorCenario.seq_setor_previsao.is_(None))
        .order_by(SimuladorCenario.nom_cenario).all()
    ]
    return templates.TemplateResponse(
        "rel_previsao_realizado.html",
        {
            "request": request,
            "anos_referencia": list(range(corrente + 1, corrente - 4, -1)),
            "ano_default": corrente,
            "cenarios": cenarios,
            "consulta_cenarios": consulta_cenarios,
        },
    )


@router.get(
    "/relatorios/previsao-realizado/data",
    name="relatorio_previsao_realizado_data",
    dependencies=[requer('relatorio_previsao_realizado.emitir')],
)
@handle_exceptions
async def relatorio_previsao_realizado_data(request: Request):
    from . import _tem_permissao
    from ..services.previsao_service import gerar

    params = request.query_params
    ano = inteiro(params.get("ano"), "ano")
    cenarios = lista_de_inteiros(params.get("cenarios"), "cenarios")
    # Sem previsao.consultar o relatório mostra só o realizado (design D7)
    if not _tem_permissao(request, 'previsao.consultar'):
        cenarios = []
    return JSONResponse(gerar(ano, cenarios, params.get("perna")))


@router.get('/relatorios/resumo', dependencies=[requer('relatorio_resumo.emitir')])
@router.post('/relatorios/resumo', dependencies=[requer('relatorio_resumo.emitir')])
@handle_exceptions
async def relatorio_resumo(request: Request):
    anos_disponiveis = get_available_years()
    ano_default = anos_disponiveis[0] if anos_disponiveis else relogio.hoje().year
    form = await request.form() if request.method == "POST" else {}
    ano_selecionado = inteiro(form.get("ano"), "ano", default=ano_default)
    estrategia = form.get("estrategia", "realizado")
    cenario_id = form.get("cenario_id")
    cenarios_disponiveis = list_active_simuladores()
    cenario_selecionado_id = inteiro(cenario_id, "cenario_id")
    meses_selecionados_str = form.getlist("meses") if hasattr(form, "getlist") else []
    meses_selecionados = (
        list(range(1, 13))
        if not meses_selecionados_str
        else [int(m) for m in meses_selecionados_str]
    )
    
    data = get_resumo_data(ano_selecionado, meses_selecionados, estrategia, cenario_selecionado_id)

    return templates.TemplateResponse(
        "rel_resumo.html",
        {
            "request": request,
            "saldo_inicial_conta": data["saldo_inicial_conta"],
            "total_entradas_periodo": data["total_entradas_periodo"],
            "total_saidas_periodo": data["total_saidas_periodo"],
            "disponibilidade_periodo": data["disponibilidade_periodo"],
            "saldo_final_conta": data["saldo_final_conta"],
            "cash_flow_data": data["cash_flow_data"],
            "ano_selecionado": ano_selecionado,
            "anos_disponiveis": anos_disponiveis,
            "meses_selecionados": [str(m) for m in meses_selecionados],
            "meses_nomes": data["meses_nomes"],
            "estrategia_selecionada": estrategia,
            "cenario_selecionado_id": cenario_selecionado_id,
            "cenarios_disponiveis": cenarios_disponiveis,
        },
    )


@router.get('/relatorios/indicadores', dependencies=[requer('relatorio_indicadores.emitir')])
@router.post('/relatorios/indicadores', dependencies=[requer('relatorio_indicadores.emitir')])
@handle_exceptions
async def relatorio_indicadores(request: Request):
    anos_disponiveis = get_available_years()
    ano_default = anos_disponiveis[0] if anos_disponiveis else relogio.hoje().year
    form = await request.form() if request.method == "POST" else {}
    ano_selecionado = inteiro(form.get("ano"), "ano", default=ano_default)
    tipo_selecionado = form.get("tipo", "ambos")
    meses_selecionados_str = form.getlist("meses") if hasattr(form, "getlist") else []
    meses_selecionados = (
        list(range(1, 13))
        if not meses_selecionados_str
        else [int(m) for m in meses_selecionados_str]
    )
    
    data = get_indicadores_data(ano_selecionado, meses_selecionados, tipo_selecionado)

    return templates.TemplateResponse(
        "rel_indicadores.html",
        {
            "request": request,
            "area_chart_data": data["area_chart_data"],
            "pie_chart_data": data["pie_chart_data"],
            "projection_chart_data": data["projection_chart_data"],
            "ano_selecionado": ano_selecionado,
            "anos_disponiveis": anos_disponiveis,
            "tipo_selecionado": tipo_selecionado,
            "meses_selecionados": [str(m) for m in meses_selecionados],
            "meses_nomes": data["meses_nomes"],
        },
    )


@router.get('/relatorios/analise-comparativa', dependencies=[requer('relatorio_analise_comparativa.emitir')])
@router.post('/relatorios/analise-comparativa', dependencies=[requer('relatorio_analise_comparativa.emitir')])
@handle_exceptions
async def relatorio_analise_comparativa(request: Request):
    form = await request.form() if request.method == "POST" else {}
    tipo_analise = form.get("tipo_analise", "receitas")
    anos_disponiveis = get_available_years()
    ano1_default = (
        anos_disponiveis[1] if len(anos_disponiveis) > 1 else (relogio.hoje().year - 1)
    )
    ano2_default = anos_disponiveis[0] if anos_disponiveis else relogio.hoje().year
    ano1 = inteiro(form.get("ano1"), "ano1", default=ano1_default)
    ano2 = inteiro(form.get("ano2"), "ano2", default=ano2_default)
    meses_selecionados_str = form.getlist("meses") if hasattr(form, "getlist") else []
    meses_selecionados = (
        list(range(1, 13))
        if not meses_selecionados_str
        else [int(m) for m in meses_selecionados_str]
    )
    
    data = get_analise_comparativa_data(ano1, ano2, meses_selecionados, tipo_analise)

    return templates.TemplateResponse(
        "rel_analise_comparativa.html",
        {
            "request": request,
            "data": data["data"],
            "totals": data["totals"],
            "tipo_analise": tipo_analise,
            "ano1": ano1,
            "ano2": ano2,
            "anos_disponiveis": anos_disponiveis,
            "meses_selecionados": [str(m) for m in meses_selecionados],
            "meses_nomes": data["meses_nomes"],
        },
    )

@router.get('/relatorios/saldos-diarios', name="relatorio_saldos_diarios", dependencies=[requer('relatorio_saldos_diarios.emitir')])
async def relatorio_saldos_diarios(request: Request):
    """Saldos diários por período (relatorios R14–R16). Só GET: os filtros
    viajam na URL (múltipla escolha, alternância de visão, paginação)."""
    from ..models import DomicilioBancario, FundoInvestimento, TipoInstrumento
    from ..models.classificacao_conta import TipoDomicilioBancario
    from ..services.relatorio.saldos_service import FiltroSaldosDiarios, periodo_padrao
    from ..services.saldo_listagem_service import opcoes_banco, opcoes_origem
    from ..services.validacao import RegraNegocioError

    params = request.query_params
    visao = "fundo" if params.get("visao") == "fundo" else "agregado"
    sem_datas = not params.get("data_inicio") and not params.get("data_fim")
    filtro = FiltroSaldosDiarios(
        visao=visao, origem=(params.get("origem") or "").strip() or None,
        bancos=params.getlist("banco"), tipos_conta=params.getlist("tipo_conta"))
    erro, dados = None, None
    try:
        if sem_datas:
            filtro.data_inicio, filtro.data_fim = periodo_padrao(relogio.hoje())
        else:
            filtro.data_inicio = data_iso(params.get("data_inicio"), "data de início")
            filtro.data_fim = data_iso(params.get("data_fim"), "data de fim")
        filtro.seq_conta = inteiro(params.get("seq_conta"), "conta")
        filtro.seq_fundo = inteiro(params.get("seq_fundo"), "fundo")
        filtro.seq_tipo_instrumento = inteiro(params.get("tipo"), "tipo de instrumento")
        filtro.pagina = inteiro(params.get("pagina"), "página", default=1)
        dados = get_saldos_diarios_data(filtro)
    except RegraNegocioError as exc:
        erro = str(exc)

    # a página leva os filtros adiante (alternância de visão e paginação)
    consulta = [(k, v) for k, v in params.multi_items() if k not in ("visao", "pagina") and v]
    if sem_datas and filtro.data_inicio:
        consulta += [("data_inicio", filtro.data_inicio.isoformat()),
                     ("data_fim", filtro.data_fim.isoformat())]
    return templates.TemplateResponse(
        "rel_saldos_diarios.html",
        {
            "request": request,
            "filtro": filtro,
            "visao": visao,
            "erro": erro,
            "dados": dados,
            "consulta": consulta,
            # inativas também: a conta inativa tem histórico no período
            "contas_disponiveis": DomicilioBancario.query.order_by(
                DomicilioBancario.cod_banco, DomicilioBancario.num_agencia,
                DomicilioBancario.num_conta).all(),
            "fundos_disponiveis": FundoInvestimento.query.order_by(FundoInvestimento.cod_fundo).all(),
            "tipos_instrumento": TipoInstrumento.query.filter_by(ind_status='A')
            .order_by(TipoInstrumento.txt_sigla).all(),
            "tipos_conta": TipoDomicilioBancario.query.order_by(TipoDomicilioBancario.txt_sigla).all(),
            "opcoes_origem": opcoes_origem(),
            "opcoes_banco": opcoes_banco(),
        },
    )


@router.get('/relatorios/conciliacao-contas', name="relatorio_conciliacao_contas",
            dependencies=[requer('relatorio_conciliacao_conta.emitir')])
async def relatorio_conciliacao_contas(request: Request):
    """Conciliação contábil × bancária por conta (relatorios R23). Só GET."""
    from ..models.classificacao_conta import TipoDomicilioBancario
    from ..services.relatorio.conciliacao_conta_service import (
        AVISO_AMBIGUO,
        MSG_VAZIO,
        FiltroConciliacao,
        conciliar,
    )
    from ..services.relatorio.saldos_service import periodo_padrao
    from ..services.saldo_listagem_service import opcoes_banco
    from ..services.validacao import RegraNegocioError

    params = request.query_params
    sem_datas = not params.get("data_inicio") and not params.get("data_fim")
    filtro = FiltroConciliacao(
        bancos=params.getlist("banco"), tipos_conta=params.getlist("tipo_conta"),
        agencia=(params.get("agencia") or "").strip() or None,
        conta=(params.get("conta") or "").strip() or None,
        fonte=(params.get("fonte") or "").strip() or None,
        unidade_gestora=(params.get("unidade_gestora") or "").strip() or None,
        # checkbox: o formulário manda `comum` (marcado) e `filtrado` (sempre);
        # sem `filtrado` (link do hub) vale o padrão, ligado
        somente_comum=(params.get("comum") == "1") if params.get("filtrado") else True,
        situacao=params.get("situacao") or "todas")
    erro, dados = None, None
    try:
        if sem_datas:
            filtro.data_inicio, filtro.data_fim = periodo_padrao(relogio.hoje())
        else:
            filtro.data_inicio = data_iso(params.get("data_inicio"), "data de início")
            filtro.data_fim = data_iso(params.get("data_fim"), "data de fim")
        filtro.pagina = inteiro(params.get("pagina"), "página", default=1)
        dados = conciliar(filtro)
    except RegraNegocioError as exc:
        erro = str(exc)
    consulta = [(k, v) for k, v in params.multi_items() if k != "pagina" and v]
    if sem_datas and filtro.data_inicio:
        consulta += [("data_inicio", filtro.data_inicio.isoformat()),
                     ("data_fim", filtro.data_fim.isoformat())]
    return templates.TemplateResponse("rel_conciliacao_contas.html", {
        "request": request, "filtro": filtro, "dados": dados, "erro": erro,
        "consulta": consulta, "msg_vazio": MSG_VAZIO, "aviso_ambiguo": AVISO_AMBIGUO,
        "opcoes_banco": opcoes_banco(),
        "tipos_conta": TipoDomicilioBancario.query.order_by(TipoDomicilioBancario.txt_sigla).all(),
    })


def _lista(fonte, nome: str) -> list:
    return fonte.getlist(nome) if hasattr(fonte, "getlist") else []


def _parametros_dfc(fonte, hoje, anos_com_lancamento: list[int]) -> dict:
    """Período, estratégia e meses do DFC, lidos do formulário (tela, POST) ou
    da query (planilha, GET) — a MESMA leitura nas duas rotas (R29)."""
    from ..services.validacao import RegraNegocioError

    periodo = fonte.get("periodo") or "mes"
    data_sel = (fonte.get("mes_ano") or "").strip()
    try:
        if periodo == "mes":
            data_sel = data_sel or f"{hoje.year}-{hoje.month:02d}"
            ano, mes = [int(x) for x in data_sel.split("-")]
            if not 1 <= mes <= 12:
                raise ValueError
            data_sel = f"{ano:04d}-{mes:02d}"  # ecoa normalizado (a tela compara com o mês de hoje)
        else:
            data_sel = data_sel or str(anos_com_lancamento[0] if anos_com_lancamento else hoje.year)
            ano, mes = int(data_sel), None
        if not 2 <= ano <= 9998:  # o ano 1 estoura ao calcular a véspera
            raise ValueError
    except ValueError:
        raise RegraNegocioError("Valor inválido para 'mes_ano'.")
    try:
        meses = [int(m) for m in _lista(fonte, "meses")] or list(range(1, 13))
        if any(not 1 <= m <= 12 for m in meses):
            raise ValueError
    except ValueError:
        raise RegraNegocioError("Valor inválido para 'meses'.")
    cenario_id = inteiro(fonte.get("cenario_id"), "cenario_id")
    if cenario_id is not None and not 0 < cenario_id <= 2_147_483_647:
        raise RegraNegocioError("Valor inválido para 'cenario_id'.")
    return {
        "periodo": periodo, "mes_ano": data_sel, "ano": ano, "mes": mes, "meses": meses,
        "estrategia": fonte.get("estrategia", "realizado"),
        "cenario_id": cenario_id,
        "grupo_saldo": (fonte.get("grupo_saldo") or "").strip(),
    }


def _contas_do_formulario(fonte) -> list[int]:
    """Contas marcadas do filtro de saldo (R26): vazio é descartado (lista
    vazia = o grupo inteiro); fora da faixa de inteiro do banco é inválido."""
    from ..services.validacao import RegraNegocioError

    contas = [inteiro(c, "contas") for c in _lista(fonte, "contas_saldo") if str(c).strip()]
    if any(not 0 < c <= 2_147_483_647 for c in contas):
        raise RegraNegocioError("Valor inválido para 'contas'.")
    return contas


@router.get('/relatorios/dfc/xlsx', dependencies=[requer('relatorio_dfc.emitir')])
@handle_exceptions
async def exportar_dfc_xlsx(request: Request):
    """Planilha do DFC com os MESMOS parâmetros da última consulta (R29)."""
    from fastapi.responses import Response

    from ..services.relatorio.dfc_planilha import MIME, planilha_dfc
    from ..services.validacao import RegraNegocioError

    fonte = request.query_params
    try:
        p = _parametros_dfc(fonte, relogio.hoje(), sorted(get_available_years(), reverse=True))
        nome, conteudo = planilha_dfc(p["periodo"], p["ano"], p["mes"], p["meses"], p["estrategia"],
                                      p["cenario_id"], p["grupo_saldo"], _contas_do_formulario(fonte))
    except RegraNegocioError as exc:
        exc.destino = exc.destino or "/relatorios/dfc"
        raise
    return Response(conteudo, media_type=MIME,
                    headers={"Content-Disposition": f'attachment; filename="{nome}"',
                             "Cache-Control": "no-store"})


@router.get('/relatorios/dfc', dependencies=[requer('relatorio_dfc.emitir')])
@router.post('/relatorios/dfc', dependencies=[requer('relatorio_dfc.emitir')])
@handle_exceptions
async def relatorio_dfc(request: Request):
    """Tela de Análise de Fluxo (DFC) com dados reais ou projetados."""

    form = await request.form() if request.method == "POST" else {}
    anos_disponiveis = sorted(get_available_years(), reverse=True)
    hoje = relogio.hoje()
    try:
        p = _parametros_dfc(form, hoje, anos_disponiveis)
    except RegraNegocioError as exc:
        # parâmetro de período inválido: volta para o DFC (o flash mostra a mensagem)
        exc.destino = exc.destino or "/relatorios/dfc"
        raise
    periodo, data_sel = p["periodo"], p["mes_ano"]
    ano_selecionado, mes_selecionado = p["ano"], p["mes"]

    cenarios_disponiveis = list_active_simuladores()
    # relatorios R27: os anos dos cenários entram na lista (o padrão da anual
    # já foi escolhido acima, só pelos anos com lançamento)
    anos_disponiveis = sorted(set(anos_disponiveis) | {c.ano_base for c in cenarios_disponiveis}
                              | {ano_selecionado}, reverse=True)

    estrategia, cenario_selecionado_id = p["estrategia"], p["cenario_id"]
    meses_selecionados = p["meses"]

    # relatorios R26: "saldo inicial de" — grupo (ausente = padrão do DFC),
    # "todas as contas" ou contas marcadas; só o saldo é filtrado
    from ..services.classificacao_conta_service import (
        contas_do_filtro_de_saldo,
        opcoes_do_filtro_de_saldo,
    )

    grupo_saldo = p["grupo_saldo"]
    erro, data = None, None
    try:
        contas_saldo = _contas_do_formulario(form)
        grupo_saldo, contas_do_saldo = contas_do_filtro_de_saldo(grupo_saldo, contas_saldo)
        data = get_dfc_data(
            periodo,
            ano_selecionado,
            mes_selecionado,
            meses_selecionados,
            estrategia,
            cenario_selecionado_id,
            contas_do_saldo=contas_do_saldo,
        )
        data = _numeros_para_tela(data)
    except RegraNegocioError as exc:
        # mostra o erro NA tela, mantendo o período (o redirect o perderia)
        erro = str(exc)
        contas_saldo = []
        # o seletor volta ao grupo efetivo sem escolha (o padrão, ou todas),
        # nunca a um grupo que ninguém escolheu
        from ..services.classificacao_conta_service import TODAS_AS_CONTAS, grupo_padrao_dfc

        padrao = grupo_padrao_dfc()
        grupo_saldo = padrao.txt_sigla if padrao and padrao.ind_status == 'A' else TODAS_AS_CONTAS
    if data is None:
        data = {chave: [] for chave in (
            "headers", "dre_data", "totals", "saldos_banco_anterior", "saldos_banco_final",
            "resultado_dia", "saldo_inicial_tipos", "saldo_inicial_referencias",
            "saldo_inicial_contas_sem_posicao", "saldo_inicial_vesperas", "saldo_final_bancario",
            "saldo_final_bancario_tipos", "saldo_final_bancario_datas",
            "saldo_final_bancario_contas_sem_posicao", "meses_projetados")}
        data["meses_nomes"] = MONTH_NAME_PT
        data["avisos"], data["tem_coluna_projetada"] = [], False
        data["projecao_liquidez"] = None

    return templates.TemplateResponse(
        "rel_dfc.html",
        {
            "request": request,
            "erro": erro,
            "filtro_saldo": opcoes_do_filtro_de_saldo(),
            "grupo_saldo": grupo_saldo,
            "contas_saldo_marcadas": contas_saldo,
            "periodo": periodo,
            "mes_ano": data_sel,
            "headers": data["headers"],
            "dre_data": data["dre_data"],
            "totals": data["totals"],
            "saldos_banco_anterior": data["saldos_banco_anterior"],
            "saldos_banco_final": data["saldos_banco_final"],
            "resultado_dia": data["resultado_dia"],
            # relatorios R24: situação do saldo inicial por coluna
            "saldo_inicial_tipos": data["saldo_inicial_tipos"],
            "saldo_inicial_referencias": data["saldo_inicial_referencias"],
            "saldo_inicial_contas_sem_posicao": data["saldo_inicial_contas_sem_posicao"],
            "saldo_inicial_vesperas": data["saldo_inicial_vesperas"],
            # relatorios R25: saldo final bancário (extrato)
            "saldo_final_bancario": data["saldo_final_bancario"],
            "saldo_final_bancario_tipos": data["saldo_final_bancario_tipos"],
            "saldo_final_bancario_datas": data["saldo_final_bancario_datas"],
            "saldo_final_bancario_contas_sem_posicao": data["saldo_final_bancario_contas_sem_posicao"],
            "estrategia_selecionada": estrategia,
            "cenario_selecionado_id": cenario_selecionado_id,
            "cenarios_disponiveis": cenarios_disponiveis,
            "meses_selecionados": [str(m) for m in meses_selecionados],
            "meses_nomes": data["meses_nomes"],
            "anos_disponiveis": anos_disponiveis,
            "meses_projetados": data["meses_projetados"],
            "projecao_origem": data.get("projecao_origem"),
            # relatorios R27: avisos do encadeamento e do ano do cenário
            "avisos": data["avisos"],
            "tem_coluna_projetada": data["tem_coluna_projetada"],
            # relatorios R28: bloco de liquidez do anual projetado
            "projecao_liquidez": data["projecao_liquidez"],
            # CH-34b: "hoje" da grade vem do relógio da aplicação
            "hoje_iso": hoje.isoformat(),
            # relatorios R29: a planilha repete a ÚLTIMA consulta (parâmetros efetivos)
            "exportar_url": None if erro else "/relatorios/dfc/xlsx?" + urlencode({
                "periodo": periodo, "mes_ano": data_sel, "estrategia": estrategia,
                "cenario_id": cenario_selecionado_id or "", "meses": meses_selecionados,
                "grupo_saldo": grupo_saldo, "contas_saldo": contas_saldo}, doseq=True),
        },
        status_code=400 if erro else 200,
    )


@router.get('/relatorios/dfc/eventos', dependencies=[requer('relatorio_dfc.emitir')])
@handle_exceptions
async def dfc_eventos(request: Request):
    """Lançamentos de uma célula do DFC, paginados (relatorios R30)."""
    from ..services.relatorio.dfc_service import TAMANHO_PADRAO_CELULA

    qp = request.query_params
    seq = inteiro(qp.get("seq"), "seq", obrigatorio=True)
    if not 0 < seq <= 2_147_483_647:
        raise RegraNegocioError("O qualificador informado não pertence ao plano do exercício consultado.")
    # R20: a linha de movimento próprio leva o MESMO seq do qualificador; é este
    # marcador que distingue "só o nó" de "o nó e seus descendentes".
    proprio = qp.get("proprio") in ("1", "true", "True")
    data = get_dfc_eventos(
        seq, dia=qp.get("dia") or None, mes=qp.get("mes") or None,
        estrategia=qp.get("estrategia", "realizado"),
        cenario_id=inteiro(qp.get("cenario_id"), "cenario_id"), proprio=proprio,
        pagina=inteiro(qp.get("pagina"), "pagina", default=0),
        tamanho=inteiro(qp.get("tamanho"), "tamanho", default=TAMANHO_PADRAO_CELULA))
    return JSONResponse(_numeros_para_tela(data))


@router.get('/relatorios/dfc/lancamentos/{seq_lancamento}/detalhe', dependencies=[requer('relatorio_dfc.emitir')])
@handle_exceptions
async def dfc_detalhe_lancamento(request: Request, seq_lancamento: int):
    """Atributos exibíveis do documento de origem do lançamento (R30)."""
    from ..services.relatorio.dfc_service import (
        MSG_LANCAMENTO_SUMIU,
        DetalheIndisponivel,
        get_detalhe_lancamento,
    )

    try:
        if not 0 < seq_lancamento <= 2_147_483_647:
            raise DetalheIndisponivel(MSG_LANCAMENTO_SUMIU)
        return JSONResponse(get_detalhe_lancamento(seq_lancamento))
    except DetalheIndisponivel as exc:
        return JSONResponse({"detail": str(exc)}, status_code=404)


# ==================== BACKTEST ====================

@router.get('/relatorios/backtest', name="relatorio_backtest", dependencies=[requer('relatorio_backtest.emitir')])
@handle_exceptions
async def relatorio_backtest(request: Request):
    """Página do relatório de Backtest de Modelos."""
    from ..services.backtest_service import (
        MES_REFERENCIA_PADRAO,
        METODOS_INTRA_ANO,
        MODELOS_DISPONIVEIS,
    )

    anos_disponiveis = get_available_years()
    qualificadores = list_active_qualificadores(_exercicio_combo())

    # Agrupar qualificadores por pai
    grupos = {}
    filhos = []
    por_seq = {q.seq_qualificador: q for q in qualificadores}

    for q in qualificadores:
        if q.cod_qualificador_pai is not None:
            pai = por_seq.get(q.cod_qualificador_pai)
            # Folha pela ORIGEM ÚNICA (F6.4). A varredura anterior sobre a
            # lista local ignorava o `ind_status` do filho: um nó cujo único
            # filho estava INATIVO era tratado como não-folha e sumia do
            # agrupamento, embora o resto do sistema o oferecesse.
            if q.is_folha():
                pai_nome = pai.dsc_qualificador if pai else 'Outros'
                if pai_nome not in grupos:
                    grupos[pai_nome] = []
                grupos[pai_nome].append(q)
                filhos.append(q)

    from ..services.catalogo_metodos_service import ativo, siglas_ativas

    ativas = siglas_ativas()
    modelos = [
        {'codigo': k, 'nome': v['nome'], 'intra_ano': False}
        for k, v in MODELOS_DISPONIVEIS.items() if ativo(k, ativas)  # R45
    ] + [
        # reprojeção intra-ano: avaliada à parte, fora do melhor modelo (R16)
        {'codigo': k, 'nome': v['nome'], 'intra_ano': True}
        for k, v in METODOS_INTRA_ANO.items()
    ]

    return templates.TemplateResponse(
        "rel_backtest.html",
        {
            "request": request,
            "anos_disponiveis": sorted(anos_disponiveis),
            "modelos_disponiveis": modelos,
            "grupos_qualificadores": grupos,
            "filhos": filhos,
            "mes_referencia_padrao": MES_REFERENCIA_PADRAO,
        },
    )


@router.post('/relatorios/backtest/executar', name="relatorio_backtest_executar", dependencies=[requer('backtest.incluir')])
@handle_exceptions
async def relatorio_backtest_executar(request: Request):
    """Agenda o backtest (previsao R44): 202 com o número da execução — o
    cálculo roda na fila, fora da requisição."""
    from ..auth.contexto import cod_pessoa_atual
    from ..services import backtest_execucao_service as execucoes

    try:
        dados = await request.json()
    except ValueError:
        dados = {}
    try:
        execucao = execucoes.agendar(dados if isinstance(dados, dict) else {}, cod_pessoa_atual())
    except RegraNegocioError as e:
        return JSONResponse({'error': str(e)}, status_code=400)
    return JSONResponse({
        'seq_backtest_execucao': execucao.seq_backtest_execucao,
        'situacao': execucao.cod_situacao,
        'mensagem': execucoes.MSG_AGENDADO.format(seq=execucao.seq_backtest_execucao),
    }, status_code=202)


@router.get('/relatorios/backtest/execucoes', name="relatorio_backtest_execucoes", dependencies=[requer('relatorio_backtest.emitir')])
@handle_exceptions
async def relatorio_backtest_execucoes(request: Request):
    """As últimas execuções de backtest, sem o resultado."""
    from ..services import backtest_execucao_service as execucoes

    return JSONResponse({'execucoes': execucoes.listar()})


@router.get('/relatorios/backtest/execucoes/{seq}', name="relatorio_backtest_execucao", dependencies=[requer('relatorio_backtest.emitir')])
@handle_exceptions
async def relatorio_backtest_execucao(request: Request, seq: int):
    """Situação, candidatos (com o motivo) e resultado de uma execução."""
    from ..services import backtest_execucao_service as execucoes

    try:
        if request.query_params.get('resumo'):  # acompanhamento: sem resultado nem candidatos
            return JSONResponse(execucoes.resumo(seq))
        return JSONResponse(execucoes.detalhar(seq))
    except RegraNegocioError as e:
        return JSONResponse({'error': str(e)}, status_code=404)


# ---------------------------------------------------------------------------
# KPIs (spec relatorios R1–R8, feature F5.1)
# ---------------------------------------------------------------------------

def _param_data(params, nome: str):
    bruto = params.get(nome)
    if not bruto:
        return None
    try:
        return date.fromisoformat(bruto)
    except ValueError:
        from ..services.validacao import RegraNegocioError

        raise RegraNegocioError(f"Data inválida no filtro '{nome}'.")


@router.get('/relatorios/kpis', name="relatorio_kpis", dependencies=[requer('relatorio_kpis.emitir')])
@handle_exceptions
async def relatorio_kpis(request: Request):
    """Página do relatório de KPIs (seis blocos + filtros)."""
    from ..models import DomicilioBancario

    contas = (
        DomicilioBancario.query.filter_by(ind_status='A')
        .order_by(DomicilioBancario.cod_banco, DomicilioBancario.num_agencia, DomicilioBancario.num_conta)
        .all()
    )
    bancos = sorted({c.cod_banco for c in contas})
    return templates.TemplateResponse(
        "rel_kpis.html",
        {
            "request": request,
            "contas": contas,
            "bancos": bancos,
            "hoje": relogio.hoje().isoformat(),
        },
    )


@router.get('/relatorios/kpis/data', name="relatorio_kpis_data", dependencies=[requer('relatorio_kpis.emitir')])
@handle_exceptions
async def relatorio_kpis_data(request: Request):
    """Dados JSON dos seis blocos do relatório de KPIs."""
    from ..services import get_kpis_data

    params = request.query_params
    seq_conta = inteiro(params.get("seq_conta"), "seq_conta")
    cod_banco = params.get("cod_banco") or None
    data = get_kpis_data(
        data_referencia=_param_data(params, "data_referencia"),
        data_inicio=_param_data(params, "data_inicio"),
        data_fim=_param_data(params, "data_fim"),
        seq_conta=seq_conta,
        cod_banco=cod_banco,
    )
    return JSONResponse(data)


@router.get('/relatorios/analitico-desembolso', name="relatorio_analitico_desembolso",
            dependencies=[requer('relatorio_analitico_desembolso.emitir')])
@handle_exceptions
async def relatorio_analitico_desembolso(request: Request):
    """Painel analítico do desembolso (spec desembolso R26) — derivado."""

    from ..models import Orgao
    from ..services.relatorio.analitico_desembolso_service import dados_analitico

    ano_raw = request.query_params.get('ano') or ''
    ano = int(ano_raw) if ano_raw.isdigit() else relogio.hoje().year
    return templates.TemplateResponse('rel_analitico_desembolso.html', {
        'request': request,
        'dados': dados_analitico(ano),
        'nomes_orgaos': {o.cod_orgao: o.nom_orgao
                         for o in Orgao.query.filter_by(ind_status='A').all()},
    })
