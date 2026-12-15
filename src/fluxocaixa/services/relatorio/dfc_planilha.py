"""Exportação do DFC em planilha XLSX (relatorios R29).

Change `exportar-dfc-em-planilha`. Duas partes:

- `gerar(dados, cabecalho) -> bytes`: PURO (sem banco e sem relógio). Recebe
  o dicionário de `get_dfc_data` e as linhas de cabeçalho já resolvidas; não
  soma nada (pais e TOTAIS vêm do serviço) e escreve só o que não é `None`
  (ausência fica em branco, zero é zero).
- `planilha_dfc(...) -> (nome, bytes)`: resolve o filtro de saldo, consulta o
  DFC com os MESMOS argumentos da tela, monta o cabeçalho e o nome do arquivo.

Texto de cadastro nunca vira fórmula: toda célula de texto é forçada a texto
e, se começa com `= + - @`, ganha `quotePrefix` (o openpyxl transforma em
fórmula qualquer texto que comece com `=`).
"""
from dataclasses import dataclass
from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ...utils.constants import MONTH_ABBR_PT, MONTH_NAME_PT
from ...utils.formatters import reais
from ...utils.planilha import celula_texto as _texto
from .dfc_saldo_inicial import (
    CALCULADO_DIA_NAO_UTIL,
    POSICAO_INCOMPLETA,
    PROJETADO_ENCADEADO,
    SEM_POSICAO,
)

TITULO = "Demonstrativo do Fluxo de Caixa (DFC)"
NOTA_FILTRO = ("O filtro de saldo restringe só o saldo inicial; receitas e despesas incluem "
               "todos os lançamentos.")
ROTULO_SALDO_INICIAL = "Saldo inicial bancário (D-1)"
ROTULO_SALDO_DIA = "Saldo do dia (Receita -Despesa)"
ROTULO_SALDO_MES = "Saldo do mês (Receita -Despesa)"
ROTULO_SALDO_FINAL = "Saldo final calculado"
ROTULO_EXTRATO = "Saldo final bancário (extrato)"
TITULO_CONTAS = "Contas sem posição própria na véspera"
CABECALHO_CONTAS = ["Coluna", "Banco", "Agência", "Conta", "Descrição", "Última posição", "Situação"]
SITUACAO = {
    "SEM_ARQUIVO": "Fora da soma (sem arquivo)",
    "DIA_NAO_UTIL": "Na soma com o saldo final calculado da véspera (dia não útil)",
}
FORMATO = "#,##0.00;[Red]-#,##0.00"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_NEGRITO = Font(bold=True)
_CABECALHO = PatternFill(fill_type="solid", fgColor="D9D9D9")


@dataclass(frozen=True)
class Cabecalho:
    """Linhas já resolvidas abaixo do título, na ordem, e o período ("mes"/"ano")."""
    linhas: tuple
    periodo: str


def _br(iso: str | None) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else ""


def _numero(ws, linha: int, coluna: int, valor, negrito: bool = False) -> None:
    if valor is None:
        return
    cell = ws.cell(linha, coluna, valor)
    cell.number_format = FORMATO
    if negrito:
        cell.font = _NEGRITO


def _linhas_da_arvore(nos, profundidade=0):
    for no in nos:
        yield no, profundidade
        yield from _linhas_da_arvore(no.get("children") or [], profundidade + 1)


def _notas(dados: dict, colunas: list[str], periodo: str) -> list[str]:
    notas: list[str] = []
    tipos = dados.get("saldo_inicial_tipos") or []
    refs = dados.get("saldo_inicial_referencias") or []
    sem_posicao, encadeadas = [], []
    for i, rotulo in enumerate(colunas):
        tipo = tipos[i] if i < len(tipos) else None
        ref = refs[i] if i < len(refs) else None
        if tipo == CALCULADO_DIA_NAO_UTIL:
            origem = f"da posição de {_br(ref)}" if ref else "da última posição"
            notas.append(f"{rotulo}: saldo inicial calculado a partir {origem} (dia não útil).")
        elif tipo == POSICAO_INCOMPLETA:
            nota = f"{rotulo}: posição incompleta — há contas sem arquivo do banco fora da soma."
            notas.append(nota + (f" Posição mais antiga usada: {_br(ref)}." if ref else ""))
        elif tipo == PROJETADO_ENCADEADO and ref:
            notas.append(f"{rotulo}: saldo inicial da posição bancária de {_br(ref)} "
                         "(não há posição real para o início do período).")
        elif tipo == SEM_POSICAO:
            sem_posicao.append(rotulo)
        elif tipo == PROJETADO_ENCADEADO:
            encadeadas.append(rotulo)
    if sem_posicao:
        notas.append(f"Sem posição bancária anterior conhecida: {', '.join(sem_posicao)}.")
    if encadeadas:
        notas.append("Saldo inicial projetado, encadeado do saldo final calculado da coluna "
                     f"anterior: {', '.join(encadeadas)}.")

    liquidez = dados.get("projecao_liquidez")
    if liquidez:
        if liquidez["colunas_abaixo_colchao"]:
            meses = ", ".join(colunas[c] for c in liquidez["colunas_abaixo_colchao"])
            notas.append(f"Meses projetados abaixo do colchão mínimo de liquidez: {meses}.")
        if liquidez["colunas_negativas"]:
            meses = ", ".join(colunas[c] for c in liquidez["colunas_negativas"])
            notas.append(f"Meses com saldo projetado negativo: {meses}.")

    origem = dados.get("projecao_origem")
    fora_do_horizonte = [a for a in (dados.get("avisos") or []) if a.startswith("O cenário projeta")]
    notas += fora_do_horizonte  # o cenário não projeta o ano consultado: não afirmar previsão
    # previsao R38: ressalva da versão e rubricas sem correspondente no plano
    notas += [a for a in ((origem or {}).get("avisos") or []) if a not in notas]
    if origem and not fora_do_horizonte:
        nome = origem["nom_cenario"]
        projetados = [colunas[m - 1] for m in (dados.get("meses_projetados") or [])]
        if periodo == "mes":
            notas.append(f"A coluna TOTAIS traz a previsão do mês pelo cenário {nome}.")
        elif len(projetados) == 1:
            notas.append(f"A coluna {projetados[0]} traz a previsão pelo cenário {nome}.")
        elif projetados:
            notas.append(f"As colunas de {projetados[0]} a {projetados[-1]} trazem a previsão "
                         f"pelo cenário {nome}.")
    if origem:
        nome = origem["nom_cenario"]
        if origem.get("ao_vivo"):
            notas.append(f'Projeção calculada ao vivo a partir do cenário "{nome}" — não oficializada.')
        else:
            notas.append(f'Células projetadas com a versão publicada "{origem["nom_versao"]}" '
                         f'do cenário "{nome}".')
    return notas


def gerar(dados: dict, cabecalho: Cabecalho) -> bytes:
    headers = dados["headers"]
    colunas = list(headers[1:])
    tem_totais = bool(colunas) and colunas[-1] == "TOTAIS"
    sem_totais = colunas[:-1] if tem_totais else colunas

    wb = Workbook()
    ws = wb.active
    ws.title = "DFC"
    _texto(ws, 1, 1, TITULO).font = Font(bold=True, size=14)
    linha = 2
    for texto in cabecalho.linhas:
        _texto(ws, linha, 1, texto)
        linha += 1
    linha += 1

    cab = linha
    for j, rotulo in enumerate(["Qualificador"] + colunas, start=1):
        cell = _texto(ws, cab, j, rotulo, negrito=True)
        cell.alignment = Alignment(horizontal="center")
        cell.fill = _CABECALHO
    linha += 1

    def _negrito(j: int, base: bool) -> bool:
        return base or (tem_totais and j == len(colunas) - 1)

    def _linha_de_valores(rotulo, valores, negrito=True, profundidade=0):
        nonlocal linha
        cell = _texto(ws, linha, 1, rotulo, negrito=negrito)
        if profundidade:
            cell.alignment = Alignment(indent=profundidade)
        for j, valor in enumerate(valores or []):
            _numero(ws, linha, j + 2, valor, _negrito(j, negrito))
        linha += 1

    larguras = [len("Qualificador")]
    _linha_de_valores(ROTULO_SALDO_INICIAL, dados["saldos_banco_anterior"])
    for no, prof in _linhas_da_arvore(dados["dre_data"]):
        rotulo = f"{no['number']} {no['name']}"
        larguras.append(len(rotulo) + 2 * prof)
        inicio = linha
        _linha_de_valores(rotulo, no["values"], negrito=prof == 0, profundidade=prof)
        if prof:
            ws.row_dimensions[inicio].outline_level = min(prof, 7)
    _linha_de_valores(ROTULO_SALDO_DIA if cabecalho.periodo == "mes" else ROTULO_SALDO_MES,
                      dados["totals"])
    _linha_de_valores(ROTULO_SALDO_FINAL, dados["saldos_banco_final"])
    _linha_de_valores(ROTULO_EXTRATO, dados.get("saldo_final_bancario"))
    larguras += [len(ROTULO_SALDO_INICIAL), len(ROTULO_SALDO_FINAL), len(ROTULO_EXTRATO)]

    ws.sheet_properties.outlinePr.summaryBelow = False
    ws.freeze_panes = ws.cell(cab + 1, 2)
    ws.column_dimensions["A"].width = min(max(larguras) + 4, 70)
    for j in range(len(colunas)):
        ws.column_dimensions[get_column_letter(j + 2)].width = 15

    notas = _notas(dados, sem_totais, cabecalho.periodo)
    contas = [(sem_totais[i], c) for i, lista in
              enumerate((dados.get("saldo_inicial_contas_sem_posicao") or [])[:len(sem_totais)])
              for c in lista]
    if notas or contas:
        linha += 1
        _texto(ws, linha, 1, "Notas", negrito=True)
        linha += 1
        for nota in notas:
            _texto(ws, linha, 1, nota)
            linha += 1
    if contas:
        linha += 1
        _texto(ws, linha, 1, TITULO_CONTAS, negrito=True)
        linha += 1
        for j, rotulo in enumerate(CABECALHO_CONTAS, start=1):
            _texto(ws, linha, j, rotulo, negrito=True).fill = _CABECALHO
        linha += 1
        for coluna, c in contas:
            valores = [coluna, f"{c['nome_banco']} ({c['cod_banco']})", c["num_agencia"], c["num_conta"],
                       c.get("dsc_conta") or "", _br(c["data_ultima_posicao"]),
                       SITUACAO.get(c["situacao"], c["situacao"])]
            for j, v in enumerate(valores, start=1):
                _texto(ws, linha, j, str(v))
            linha += 1

    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()


def nome_do_arquivo(periodo: str, ano: int, mes: int | None) -> str:
    return f"dfc-mensal-{mes:02d}-{ano}.xlsx" if periodo == "mes" else f"dfc-anual-{ano}.xlsx"


def _linhas_do_cabecalho(dados, periodo, ano, mes, meses, estrategia, grupo, marcadas, conjunto) -> list[str]:
    from ...models import DomicilioBancario, AgrupamentoConta
    from ...utils import relogio
    from ..classificacao_conta_service import TODAS_AS_CONTAS, rotulo_da_conta

    linhas = [f"Período: Mensal — {MONTH_NAME_PT[mes].lower()}/{ano}" if periodo == "mes"
              else f"Período: Anual — {ano}"]
    from .dfc_service import _e_projetado

    if not _e_projetado(estrategia):
        linhas.append("Estratégia: Realizado")
    elif dados.get("projecao_origem"):
        linhas.append(f"Estratégia: Projetado — cenário {dados['projecao_origem']['nom_cenario']}")
    else:
        linhas.append("Estratégia: Projetado (período fechado: valores realizados, sem previsão)")

    if grupo == TODAS_AS_CONTAS:
        linhas.append("Grupo de contas (saldo): Todas as contas")
    else:
        g = AgrupamentoConta.query.filter_by(txt_sigla=grupo).first()
        linhas.append(f"Grupo de contas (saldo): {g.dsc_grupo_conta if g else grupo}")
    if not marcadas:
        linhas.append("Contas (saldo): Todas as contas" if grupo == TODAS_AS_CONTAS
                      else "Contas (saldo): Todas as contas do grupo")
    else:  # marcadas: só as que valem no filtro (interseção); nenhuma = "Nenhuma"
        contas = DomicilioBancario.query.filter(DomicilioBancario.seq_conta.in_(conjunto or [])).all()
        contas.sort(key=lambda c: (c.cod_banco or "", c.num_agencia or "", c.num_conta or ""))
        linhas.append("Contas (saldo): " + ("; ".join(rotulo_da_conta(c) for c in contas) or "Nenhuma"))
    if periodo == "ano" and len(set(meses)) < 12:
        linhas.append("Meses para análise: " + ", ".join(MONTH_ABBR_PT[m] for m in sorted(set(meses))))
    linhas.append(NOTA_FILTRO)
    linhas.append(f"Gerado em: {relogio.agora():%d/%m/%Y %H:%M} (fuso {relogio.nome_do_fuso()})")
    liquidez = dados.get("projecao_liquidez")
    if liquidez:
        if liquidez["colchao_minimo"] is not None:
            linhas.append(f"Colchão mínimo de liquidez: {reais(liquidez['colchao_minimo'])} "
                          f"(posição de {_br(liquidez['colchao_data_referencia'])})")
        else:
            linhas.append("Colchão mínimo de liquidez: não informado")
    return linhas


def planilha_dfc(periodo: str, ano: int, mes: int | None, meses: list[int], estrategia: str,
                 cenario_id: int | None, grupo_saldo: str, contas_saldo: list[int]) -> tuple[str, bytes]:
    """Consulta o DFC com os mesmos argumentos da tela e gera a planilha."""
    from ..classificacao_conta_service import contas_do_filtro_de_saldo
    from .dfc_service import get_dfc_data

    grupo, conjunto = contas_do_filtro_de_saldo(grupo_saldo, contas_saldo)
    dados = get_dfc_data(periodo, ano, mes, meses, estrategia, cenario_id, contas_do_saldo=conjunto)
    linhas = _linhas_do_cabecalho(dados, periodo, ano, mes, meses, estrategia, grupo,
                                  contas_saldo, conjunto)
    return nome_do_arquivo(periodo, ano, mes), gerar(dados, Cabecalho(tuple(linhas), periodo))
