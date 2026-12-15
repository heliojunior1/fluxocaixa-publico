"""Relatório de resumo das liberações em XLSX (desembolso R67–R68; CH-47a).

Três partes, como o par `gerar` / `planilha_dfc` do DFC:

- `gerar(linhas) -> bytes`: PURO (sem banco). Recebe as linhas da aba `dados`
  e monta as sete abas.
- `montar_linhas(seqs)`: lê os lotes liberados, os itens do documento na
  última posição até o dia da aprovação e o pago de cada item do lote.
- `planilha_liberacoes(texto_lotes)`: valida a seleção e devolve (nome, bytes).

Texto de cadastro nunca vira fórmula (`utils.planilha.celula_texto`).
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import tuple_
from sqlalchemy.orm import selectinload

from ...utils.planilha import celula_numero, celula_texto
from ..validacao import RegraNegocioError

NOME_ARQUIVO = "resumo-liberacoes.xlsx"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_LOTES = 200
MSG_VAZIO = "Selecione ao menos um lote para o relatório."
MSG_NENHUM_LIBERADO = "O relatório só traz lotes liberados: nenhum dos lotes selecionados está liberado."
MSG_MUITOS = f"O relatório aceita no máximo {MAX_LOTES} lotes por vez."
FORMATO = "#,##0.00"

COLUNAS_DADOS = ["Lote", "Órgão", "Nome do órgão", "Documento", "Emissão", "Programação", "Competência",
                 "Tipo do documento", "Credor", "Nome do credor", "Pagamentos", "Fonte", "Fonte detalhada",
                 "Natureza", "Item", "Classe de prioridade", "Classe", "Tipo", "Valor", "Pago", "A pagar"]
TIPOS = {'O': 'Obrigatória', 'D': 'Discricionária'}
ABAS_CRUZADAS = (("Relatório Completo", "Órgão › Classe"), ("Total por Classe", "Classe"),
                 ("Total por Órgão", "Órgão"))
PREFIXO_A_PAGAR = "A pagar - "

_CABECALHO = PatternFill(fill_type="solid", fgColor="D9D9D9")


@dataclass
class LinhaResumo:
    lote: int
    cod_orgao: int
    nom_orgao: str
    documento: str
    emissao: date | None
    programacao: date
    competencia: str
    tipo_documento: str
    credor: str
    nome_credor: str
    pagamentos: str
    fonte: str
    fonte_detalhada: str
    natureza: str
    item: str
    classe_prioridade: str
    classe: str
    tipo: str
    valor: Decimal
    pago: Decimal = Decimal(0)

    @property
    def a_pagar(self) -> Decimal:
        return max(self.valor - self.pago, Decimal(0))


# ------------------------------------------------------------------ seleção

def ler_lotes(valores) -> list:
    """Números dos lotes na ordem, sem repetir; recusa vazio, inválido e excesso."""
    from ..lote_documento_service import msg_nao_encontrado

    saida: list = []
    vistos: set = set()
    for valor in valores or []:
        texto = str(valor).strip()
        if not texto:
            continue
        if not (texto.isascii() and texto.isdigit()) or len(texto) > 9 or int(texto) == 0:
            raise RegraNegocioError(msg_nao_encontrado(texto[:20]))
        if int(texto) not in vistos:
            vistos.add(int(texto))
            saida.append(int(texto))
            if len(saida) > MAX_LOTES:
                raise RegraNegocioError(MSG_MUITOS)
    if not saida:
        raise RegraNegocioError(MSG_VAZIO)
    return saida


# ------------------------------------------------------------------ montagem (lê o banco)

def _br(dia) -> str:
    return dia.strftime("%d/%m/%Y") if dia else ""


def _fonte_stn(codigo: str) -> str:
    from ..fonte_recurso_service import parsear_codigo

    try:
        _ident, fonte, _det = parsear_codigo(codigo)
    except RegraNegocioError:
        return ""
    return fonte or ""


def _linhas_da_posicao(itens) -> dict:
    """{(órgão, documento, posição): [linhas da fila]} na posição que a aprovação
    conferiu (`item.dat_posicao`), em blocos de 500 — sem consulta por lote."""
    from ..fila_documentos_service import _ORDEM_ITENS
    from ...models import DocumentoPagar as D

    chaves = sorted({(i.dat_posicao, i.cod_orgao, i.cod_documento) for i in itens})
    saida: dict = {}
    for inicio in range(0, len(chaves), 500):
        parte = chaves[inicio:inicio + 500]
        consulta = (D.query.filter(D.ind_status == 'A', tuple_(D.dat_posicao, D.cod_orgao, D.cod_documento).in_(parte))
                    .order_by(*(getattr(D, c) for c in _ORDEM_ITENS)))
        for linha in consulta:
            saida.setdefault((linha.cod_orgao, linha.cod_documento, linha.dat_posicao), []).append(linha)
    return saida


def _distribuir(linhas: list, pago: Decimal) -> None:
    restante = pago
    for linha in linhas:
        parte = min(restante, max(linha.valor, Decimal(0)))
        linha.pago = parte
        restante -= parte


def montar_linhas(seqs) -> list:
    """Linhas da aba `dados` dos lotes liberados entre `seqs` (R67)."""
    from ...models import LoteDocumento, Orgao
    from ...models.lote_documento import ITEM_ANULADO, LIBERADO
    from ..fila_documentos_service import natureza_com_pontos
    from ..lote_documento_service import _liberacoes_de_lote, financeiro_por, pagamentos_dos_documentos

    lotes = (LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(list(seqs) or [-1]),
                                        LoteDocumento.ind_status == 'A', LoteDocumento.cod_situacao == LIBERADO)
             .options(selectinload(LoteDocumento.itens)).order_by(LoteDocumento.seq_lote_documento).all())
    itens_por_lote = [(lote, [i for i in lote.itens if i.ind_status == 'A' and i.cod_situacao != ITEM_ANULADO])
                      for lote in lotes]
    todos = [i for _lote, itens in itens_por_lote for i in itens]
    financeiro = financeiro_por('item', _liberacoes_de_lote(filtro_itens=[i.seq_lote_documento_item for i in todos]))
    pagamentos = pagamentos_dos_documentos({(i.cod_orgao, i.cod_documento) for i in todos})
    orgaos = {o.cod_orgao: o.nom_orgao for o in
              Orgao.query.filter(Orgao.cod_orgao.in_({i.cod_orgao for i in todos} or {-1}))}
    da_posicao = _linhas_da_posicao(todos)
    saida: list = []
    for lote, itens in itens_por_lote:
        for item in sorted(itens, key=lambda i: (i.cod_orgao, i.dsc_classe_obrigacao, i.cod_documento)):
            chave = (item.cod_orgao, item.cod_documento)
            numeros = ", ".join(p.numero for p in pagamentos.get(chave, []) if not p.cancelado)
            base = dict(lote=lote.seq_lote_documento, cod_orgao=item.cod_orgao,
                        nom_orgao=orgaos.get(item.cod_orgao, ""), documento=item.cod_documento,
                        programacao=item.dat_programacao, pagamentos=numeros, classe=item.dsc_classe_obrigacao,
                        tipo=TIPOS.get(item.cod_tipo_obrigacao, item.cod_tipo_obrigacao))
            linhas = [LinhaResumo(**base, emissao=d.dat_emissao,
                                  competencia=(f"{d.num_mes_competencia:02d}/{d.num_ano_competencia:04d}"
                                               if d.num_mes_competencia and d.num_ano_competencia else ""),
                                  tipo_documento=d.cod_tipo_documento or "", credor=d.cod_credor or "",
                                  nome_credor=d.nom_credor or "", fonte=_fonte_stn(d.cod_fonte),
                                  fonte_detalhada=d.cod_fonte or "", natureza=natureza_com_pontos(d.cod_natureza),
                                  item=d.dsc_item or "", classe_prioridade=d.cod_classe_prioridade or "",
                                  valor=Decimal(d.val_documento))
                      for d in da_posicao.get((*chave, item.dat_posicao), [])]
            if not linhas:   # sem posição até a aprovação: o retrato do item do lote
                linhas = [LinhaResumo(**base, emissao=None, competencia="", tipo_documento="", credor="",
                                      nome_credor="", fonte=_fonte_stn(item.cod_fonte),
                                      fonte_detalhada=item.cod_fonte or "", natureza="", item="",
                                      classe_prioridade="", valor=Decimal(item.val_documento))]
            _distribuir(linhas, financeiro.get(item.seq_lote_documento_item, (None, Decimal(0)))[1])
            saida.extend(linhas)
    return saida


# ------------------------------------------------------------------ gerador (puro)

def _cabecalho(ws, titulos) -> None:
    for coluna, titulo in enumerate(titulos, 1):
        celula_texto(ws, 1, coluna, titulo, negrito=True).fill = _CABECALHO
        ws.column_dimensions[get_column_letter(coluna)].width = max(12, min(40, len(titulo) + 4))


def _aba_dados(ws, linhas) -> None:
    _cabecalho(ws, COLUNAS_DADOS)
    for n, l in enumerate(linhas, 2):
        textos = [str(l.lote), str(l.cod_orgao), l.nom_orgao, l.documento, _br(l.emissao), _br(l.programacao),
                  l.competencia, l.tipo_documento, l.credor, l.nome_credor, l.pagamentos, l.fonte,
                  l.fonte_detalhada, l.natureza, l.item, l.classe_prioridade, l.classe, l.tipo]
        for coluna, texto in enumerate(textos, 1):
            celula_texto(ws, n, coluna, texto)
        for coluna, valor in enumerate((l.valor, l.pago, l.a_pagar), len(textos) + 1):
            celula_numero(ws, n, coluna, valor, formato=FORMATO)


def _rotulo_orgao(linha) -> str:
    return f"{linha.cod_orgao} {linha.nom_orgao}".strip()


_CHAVES = {
    "Órgão › Classe": lambda l: ((l.cod_orgao, l.classe), f"{_rotulo_orgao(l)} › {l.classe}"),
    "Classe": lambda l: ((0, l.classe), l.classe),
    "Órgão": lambda l: ((l.cod_orgao, ""), _rotulo_orgao(l)),
}


def _aba_cruzada(ws, linhas, rotulo_chave: str, campo: str) -> None:
    datas = sorted({l.programacao for l in linhas})
    somas: dict = {}
    rotulos: dict = {}
    for l in linhas:
        ordem, rotulo = _CHAVES[rotulo_chave](l)
        rotulos[ordem] = rotulo
        por_data = somas.setdefault(ordem, {})
        por_data[l.programacao] = por_data.get(l.programacao, Decimal(0)) + getattr(l, campo)
    _cabecalho(ws, [rotulo_chave] + [_br(d) for d in datas] + ["Total"])
    total_por_data = {d: Decimal(0) for d in datas}
    n = 1
    for n, ordem in enumerate(sorted(somas), 2):
        celula_texto(ws, n, 1, rotulos[ordem])
        for coluna, d in enumerate(datas, 2):
            valor = somas[ordem].get(d, Decimal(0))
            total_por_data[d] += valor
            celula_numero(ws, n, coluna, valor, formato=FORMATO)
        celula_numero(ws, n, len(datas) + 2, sum(somas[ordem].values(), Decimal(0)), formato=FORMATO)
    n += 1
    celula_texto(ws, n, 1, "Total", negrito=True)
    for coluna, d in enumerate(datas, 2):
        celula_numero(ws, n, coluna, total_por_data[d], negrito=True, formato=FORMATO)
    celula_numero(ws, n, len(datas) + 2, sum(total_por_data.values(), Decimal(0)), negrito=True, formato=FORMATO)
    ws.column_dimensions["A"].width = 50


def gerar(linhas) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "dados"
    _aba_dados(ws, linhas)
    for prefixo, campo in (("", "valor"), (PREFIXO_A_PAGAR, "a_pagar")):
        for titulo, rotulo_chave in ABAS_CRUZADAS:
            _aba_cruzada(wb.create_sheet(prefixo + titulo), linhas, rotulo_chave, campo)
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()


def planilha_liberacoes(valores) -> tuple:
    """(nome do arquivo, bytes) do resumo dos lotes selecionados (R67)."""
    seqs = ler_lotes(valores)
    linhas = montar_linhas(seqs)
    if not linhas:
        from ...models import LoteDocumento
        from ...models.lote_documento import LIBERADO

        liberado = (LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(seqs),
                                               LoteDocumento.ind_status == 'A',
                                               LoteDocumento.cod_situacao == LIBERADO).first())
        if liberado is None:
            raise RegraNegocioError(MSG_NENHUM_LIBERADO)
    return NOME_ARQUIVO, gerar(linhas)
