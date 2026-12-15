"""Arquivo de remessa do lote liberado (desembolso R69–R73; CH-47b).

- O layout ativo (no máximo um) é retratado na APROVAÇÃO: a remessa
  individual é gravada na mesma transação, com as linhas já renderizadas e o
  SHA-256 do conteúdo. O download remonta o arquivo do que foi gravado e
  confere o hash — nunca lê a fila.
- Linha individual = documento × (fonte, classe de prioridade), com o
  abatimento dos grupos ≤ 0 da aprovação: a soma das linhas do documento é o
  valor do documento.
- O modo agrupado é derivado das linhas da versão 1 (o retrato da aprovação),
  só com os documentos não anulados; trocar de modo grava nova versão.
- Anular um documento marca as linhas dele como anuladas e refaz a agrupada.
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

from sqlalchemy import func

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..utils import relogio
from . import remessa_layout as rl
from .validacao import ConflitoError, RegraNegocioError

MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MSG_SO_LIBERADO = "O arquivo de remessa só existe para lotes liberados."
MSG_SEM_REMESSA = "Este lote foi aprovado sem layout de remessa ativo e não tem arquivo de remessa."
MSG_SEM_LAYOUT = "Nenhum layout de remessa ativo."
MSG_EXPIRADA = ("Este lote tem remessa expirada (os documentos voltaram à fila com aviso); o modo da remessa não "
                "pode ser trocado.")
MSG_REFEITA = ("O arquivo agrupado deste lote foi refeito depois da anulação de documento. Carregue no sistema "
               "contábil só o arquivo novo: o anterior traz documento anulado.")
MSG_VAZIA = "Nenhum documento do lote está valendo: não há arquivo agrupado a gerar."


def msg_confirmada(modo) -> str:
    return (f"A remessa deste lote já foi confirmada no sistema contábil no modo {rl.MODOS[modo]}; gerar no outro "
            f"modo liberaria os documentos duas vezes.")


def msg_ja_baixado(modo) -> str:
    return (f"O arquivo deste lote já foi baixado no modo {rl.MODOS[modo]}. Carregue no sistema contábil só o "
            f"arquivo novo: os dois juntos liberariam os documentos duas vezes.")


def msg_hash(lote) -> str:
    return (f"O conteúdo gravado da remessa do lote {lote} não confere com o registro da geração. O arquivo não "
            f"foi gerado.")


# ------------------------------------------------------------------ layout


def layout_ativo():
    from ..models import LayoutRemessa

    return LayoutRemessa.query.filter_by(ind_status='A').first()


def retrato(layout) -> dict:
    return {'nom_aba': layout.nom_aba, 'ind_cabecalho': layout.ind_cabecalho,
            'cod_modo_padrao': layout.cod_modo_padrao, 'colunas': json.loads(layout.json_colunas),
            'agrupamento': json.loads(layout.json_agrupamento)}


def gravar_layout(dados: dict):
    """R69: valida, inativa o ativo e inclui o novo (trilha)."""
    from ..models import LayoutRemessa
    from .lote_documento_service import _gravar

    normal = rl.validar(dados)

    def operacao():
        pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
        atual = layout_ativo()
        if atual is not None:
            atual.ind_status = 'I'
            atual.dat_alteracao, atual.cod_pessoa_alteracao = hoje, pessoa
            db.session.flush()
        novo = LayoutRemessa(nom_layout=normal['nom_layout'], nom_aba=normal['nom_aba'],
                             ind_cabecalho=normal['ind_cabecalho'], cod_modo_padrao=normal['cod_modo_padrao'],
                             json_colunas=json.dumps(normal['colunas'], ensure_ascii=False),
                             json_agrupamento=json.dumps(normal['agrupamento']), ind_status='A',
                             dat_inclusao=hoje, cod_pessoa_inclusao=pessoa)
        db.session.add(novo)
        return novo

    return _gravar([], operacao)


def inativar_layout():
    from .lote_documento_service import _gravar

    def operacao():
        atual = layout_ativo()
        if atual is None:
            raise RegraNegocioError(MSG_SEM_LAYOUT)
        atual.ind_status = 'I'
        atual.dat_alteracao, atual.cod_pessoa_alteracao = relogio.hoje(), cod_pessoa_atual()
        return atual

    return _gravar([], operacao)


# ------------------------------------------------------------------ valores e células


def _br(dia) -> str:
    return dia.strftime("%d/%m/%Y") if dia else ""


def _dinheiro(valor) -> str:
    return str(Decimal(valor).quantize(Decimal("0.01")))


def _valores_lote(lote) -> dict:
    return {'lote': str(lote.seq_lote_documento), 'data_aprovacao': _br(lote.dat_aprovacao),
            'exercicio': str(lote.num_ano_exercicio), 'finalidade': lote.dsc_finalidade or ""}


def _celulas(colunas: list, valores: dict, modo: str) -> tuple:
    """([[tipo, conteúdo]], truncada) da linha; número gravado como texto decimal."""
    celulas, truncada = [], False
    for coluna in colunas:
        modelo = (coluna.get('conteudo_agrupado') or coluna['conteudo']) if modo == rl.AGRUPADO else coluna['conteudo']
        if coluna['tipo'] == 'N':
            celulas.append(['N', str(valores[rl.campos(modelo)[0]])])
            continue
        texto, cortado = rl.renderizar_limitado(modelo, valores, coluna.get('tamanho'))
        celulas.append(['T', texto])
        truncada = truncada or cortado
    return celulas, truncada


def conteudo_canonico(layout: dict, celulas_das_linhas: list) -> str:
    cabecalho = [c['titulo'] for c in layout['colunas']] if layout['ind_cabecalho'] == 'S' else None
    return json.dumps({'aba': layout['nom_aba'], 'cabecalho': cabecalho, 'linhas': celulas_das_linhas},
                      ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _hash(layout: dict, celulas_das_linhas: list) -> str:
    return hashlib.sha256(conteudo_canonico(layout, celulas_das_linhas).encode('utf-8')).hexdigest()


# ------------------------------------------------------------------ geração


def _proxima_ordem(seq_lote: int) -> int:
    from ..models import RemessaLoteLinha

    maior = (db.session.query(func.max(RemessaLoteLinha.num_ordem))
             .filter(RemessaLoteLinha.seq_lote_documento == seq_lote).scalar())
    return (maior or 0) + 1


def _gravar_versao(lote, modo: str, layout: dict, linhas: list, versao: int, situacao: str, pessoa,
                   exportacao=(None, None)) -> object:
    """linhas: [(valores, valor, [(item, parte)])] → RemessaLote com as linhas e o hash
    (um flush para a versão e um para as linhas; revisão M5)."""
    from ..models import RemessaLote, RemessaLoteLinha, RemessaLoteLinhaItem

    remessa = RemessaLote(seq_lote_documento=lote.seq_lote_documento, num_versao=versao, cod_modo=modo,
                          json_layout=json.dumps(layout, ensure_ascii=False), txt_hash="", ind_status='A',
                          dat_inclusao=relogio.agora(), cod_pessoa_inclusao=pessoa)
    db.session.add(remessa)
    db.session.flush()
    ordem = _proxima_ordem(lote.seq_lote_documento)
    todas = []
    for valores, valor, partes in linhas:
        celulas, truncada = _celulas(layout['colunas'], valores, modo)
        todas.append(celulas)
        linha = RemessaLoteLinha(seq_remessa_lote=remessa.seq_remessa_lote, seq_lote_documento=lote.seq_lote_documento,
                                 num_ordem=ordem, cod_situacao=situacao,
                                 val_linha=Decimal(valor).quantize(Decimal("0.01")),
                                 json_campos=json.dumps(valores, ensure_ascii=False, sort_keys=True),
                                 json_celulas=json.dumps(celulas, ensure_ascii=False),
                                 ind_truncada='S' if truncada else 'N')
        if situacao == 'X':   # herança de "arquivo baixado": quem e quando do primeiro download (revisão B5)
            linha.dat_exportacao, linha.cod_pessoa_exportacao = exportacao
        linha.itens = [RemessaLoteLinhaItem(seq_lote_documento_item=item.seq_lote_documento_item,
                                            val_parte=Decimal(parte).quantize(Decimal("0.01")))
                       for item, parte in partes]
        remessa.linhas.append(linha)
        ordem += 1
    remessa.txt_hash = _hash(layout, todas)
    db.session.flush()
    return remessa


def _por_fonte_e_classe(grupos_liberacao: dict, linhas_doc: list) -> dict:
    """{(fonte, classe de prioridade): valor} do documento, fonte a fonte igual
    às liberações (revisão M1): o total da fonte é o que a aprovação liberou
    nela (grupos (fonte, rubrica) já abatidos); dentro da fonte, os negativos
    de classe e o que a fonte perdeu para negativos de outra fonte são
    abatidos das classes maiores, com a mesma regra."""
    from .lote_documento_service import _abater_negativos

    por_fonte: dict = {}
    for (fonte, _rubrica), valor in grupos_liberacao.items():
        por_fonte[fonte] = por_fonte.get(fonte, Decimal(0)) + valor
    classes: dict = {}
    for d in linhas_doc:
        chave = (d.cod_fonte, d.cod_classe_prioridade or "")
        classes[chave] = classes.get(chave, Decimal(0)) + Decimal(d.val_documento)
    saida: dict = {}
    for fonte, alvo in por_fonte.items():
        da_fonte = {classe: v for (f, classe), v in classes.items() if f == fonte}
        positivos = _abater_negativos(da_fonte)
        excesso = sum(positivos.values(), Decimal(0)) - alvo
        if excesso > 0:
            positivos = _abater_negativos(dict(positivos, **{"\x00excesso": -excesso}))
        elif excesso < 0:
            # a fonte liberou mais do que a soma das classes: o negativo de
            # rubrica dela foi abatido de outra fonte. A diferença vai para a
            # maior classe (ou para a primeira, se nenhuma ficou positiva)
            maior = (max(positivos, key=lambda k: (positivos[k], k)) if positivos
                     else min(da_fonte) if da_fonte else "")
            positivos[maior] = positivos.get(maior, Decimal(0)) - excesso
        for classe, v in positivos.items():
            saida[(fonte, classe)] = v
    return saida


def _linhas_individuais(lote, plano, linhas_posicao) -> list:
    """[(valores, valor, [(item, valor)])] por documento × (fonte, classe de
    prioridade), das MESMAS linhas que a aprovação leu (revisão M3)."""
    from ..models import Orgao
    from .fila_documentos_service import _ORDEM_ITENS, natureza_com_pontos

    por_doc: dict = {}
    for d in sorted(linhas_posicao, key=lambda l: (l.cod_orgao, l.cod_documento,
                                                   *(getattr(l, c) or "" for c in _ORDEM_ITENS))):
        por_doc.setdefault((d.cod_orgao, d.cod_documento), []).append(d)
    orgaos = {o.cod_orgao: o.nom_orgao for o in
              Orgao.query.filter(Orgao.cod_orgao.in_({i.cod_orgao for i, _r, _g in plano} or {-1}))}
    base = _valores_lote(lote)
    saida = []
    for item, _retrato, grupos in sorted(plano, key=lambda p: (p[0].cod_orgao, p[0].cod_documento)):
        linhas_doc = por_doc.get((item.cod_orgao, item.cod_documento), [])
        primeiros: dict = {}
        for d in linhas_doc:
            primeiros.setdefault((d.cod_fonte, d.cod_classe_prioridade or ""), d)
        valores_grupo = _por_fonte_e_classe(grupos, linhas_doc)
        for grupo in sorted(valores_grupo):
            d = primeiros[grupo]
            valor = valores_grupo[grupo]
            valores = dict(base, orgao=str(d.cod_orgao), nome_orgao=orgaos.get(d.cod_orgao, ""),
                           documento=d.cod_documento, fonte=d.cod_fonte or "", classe_prioridade=grupo[1],
                           natureza=d.cod_natureza or "", natureza_pontos=natureza_com_pontos(d.cod_natureza),
                           descricao_item=d.dsc_item or "", credor=d.cod_credor or "", nome_credor=d.nom_credor or "",
                           complemento=d.cod_complemento or "", data_programacao=_br(item.dat_programacao),
                           competencia=(f"{d.num_mes_competencia:02d}/{d.num_ano_competencia:04d}"
                                        if d.num_mes_competencia and d.num_ano_competencia else ""),
                           classe=item.dsc_classe_obrigacao, tipo_obrigacao=item.cod_tipo_obrigacao,
                           tipo_documento=d.cod_tipo_documento or "", banco=d.cod_banco or "",
                           agencia=d.num_agencia or "", conta=d.num_conta or "", valor=_dinheiro(valor),
                           documentos=d.cod_documento, quantidade=1)
            saida.append((valores, valor, [(item, valor)]))
    return saida


def gerar_na_aprovacao(lote, plano, linhas_posicao):
    """R70: com layout ativo, grava a remessa individual (versão 1) na
    transação da aprovação; sem layout, nada."""
    layout = layout_ativo()
    if layout is None:
        return None
    return _gravar_versao(lote, rl.INDIVIDUAL, retrato(layout), _linhas_individuais(lote, plano, linhas_posicao), 1,
                          'G', cod_pessoa_atual())


def tem_remessa(seq_lote: int) -> bool:
    return _ativa(seq_lote) is not None


# ------------------------------------------------------------------ agrupado


def _versoes(seq_lote: int) -> list:
    from sqlalchemy.orm import selectinload

    from ..models import RemessaLote, RemessaLoteLinha

    return (RemessaLote.query.filter_by(seq_lote_documento=seq_lote)
            .options(selectinload(RemessaLote.linhas).selectinload(RemessaLoteLinha.itens))
            .order_by(RemessaLote.num_versao).all())


def _ativa(seq_lote: int):
    from ..models import RemessaLote

    return RemessaLote.query.filter_by(seq_lote_documento=seq_lote, ind_status='A').first()


def _itens_do_lote(lote) -> dict:
    return {i.seq_lote_documento_item: i for i in lote.itens}


def _valido(item) -> bool:
    from ..models.lote_documento import ITEM_ANULADO

    return item.ind_status == 'A' and item.cod_situacao != ITEM_ANULADO


def _partes_validas(linha, itens: dict) -> list:
    return [(itens[p.seq_lote_documento_item], Decimal(p.val_parte)) for p in linha.itens
            if _valido(itens[p.seq_lote_documento_item])]


def _rotulo_documento(campos: dict, com_orgao: bool) -> str:
    return f"{campos['orgao']}/{campos['documento']}" if com_orgao else campos['documento']


def _valores_grupo(base_lote: dict, chave: dict, documentos: list, valor: Decimal) -> dict:
    return dict(base_lote, **chave, valor=_dinheiro(valor), documentos=", ".join(documentos),
                quantidade=len(documentos))


def _cabe(colunas: list, valores: dict) -> bool:
    for coluna in colunas:
        modelo = coluna.get('conteudo_agrupado') or coluna['conteudo']
        if coluna['tipo'] == 'T' and 'documentos' in rl.campos(modelo):
            limite = min(coluna.get('tamanho') or rl.LIMITE_CELULA, rl.LIMITE_CELULA)   # revisão M4
            if len(rl.renderizar(modelo, valores)) > limite:
                return False
    return True


def _linhas_agrupadas(base, layout: dict, itens: dict) -> list:
    """Grupos pelo critério do layout retratado, na ordem da primeira linha;
    grupo cuja lista de documentos estoura vira mais de uma linha. Documento é
    (órgão, documento): sem órgão no critério, a lista traz "órgão/documento"
    (revisão M2)."""
    criterio = layout['agrupamento']
    com_orgao = 'orgao' not in criterio
    grupos: dict = {}
    base_lote = None
    for linha in base.linhas:
        partes = _partes_validas(linha, itens)
        if not partes:
            continue
        campos = json.loads(linha.json_campos)
        base_lote = base_lote or {c: campos.get(c, "") for c in rl.CAMPOS_LOTE}
        chave = tuple(campos.get(c, "") for c in criterio)
        grupo = grupos.setdefault(chave, {'chave': {c: campos.get(c, "") for c in criterio}, 'docs': {}})
        documento = (int(campos['orgao']), campos['documento'])
        doc = grupo['docs'].setdefault(documento, {'rotulo': _rotulo_documento(campos, com_orgao), 'partes': []})
        doc['partes'].extend(partes)
    saida = []
    for grupo in grupos.values():
        atual: list = []
        valor_atual = Decimal(0)
        for documento in sorted(grupo['docs']):
            valor_doc = sum((p for _i, p in grupo['docs'][documento]['partes']), Decimal(0))
            rotulos = [grupo['docs'][d]['rotulo'] for d in atual + [documento]]
            valores = _valores_grupo(base_lote, grupo['chave'], rotulos, valor_atual + valor_doc)
            if atual and not _cabe(layout['colunas'], valores):
                saida.append(_fechar_grupo(base_lote, grupo, atual))
                atual, valor_atual = [documento], valor_doc
            else:
                atual.append(documento)
                valor_atual += valor_doc
        if atual:
            saida.append(_fechar_grupo(base_lote, grupo, atual))
    return saida


def _fechar_grupo(base_lote, grupo, documentos) -> tuple:
    partes = [(item, parte) for d in documentos for item, parte in grupo['docs'][d]['partes']]
    valor = sum((p for _i, p in partes), Decimal(0))
    return _valores_grupo(base_lote, grupo['chave'], [grupo['docs'][d]['rotulo'] for d in documentos], valor), \
        valor, partes


def _conferir(remessa, lote) -> None:
    if _hash(json.loads(remessa.json_layout), _celulas_gravadas(remessa)) != remessa.txt_hash:
        raise RegraNegocioError(msg_hash(lote.seq_lote_documento))


def _primeira_exportacao(versoes) -> tuple:
    baixadas = [l for v in versoes for l in v.linhas if l.dat_exportacao is not None]
    if not baixadas:
        return relogio.agora(), cod_pessoa_atual()
    primeira = min(baixadas, key=lambda l: l.dat_exportacao)
    return primeira.dat_exportacao, primeira.cod_pessoa_exportacao


def _nova_versao(lote, ativa, modo: str, pessoa, versoes=None):
    """Inativa a ativa e grava a do `modo`, herdando "arquivo baixado".
    A base (versão 1, o retrato da aprovação) tem o hash conferido antes de
    derivar (revisão B1)."""
    versoes = versoes or _versoes(lote.seq_lote_documento)
    base = versoes[0]
    _conferir(base, lote)
    layout = json.loads(base.json_layout)
    itens = _itens_do_lote(lote)
    baixada = any(l.cod_situacao == 'X' for v in versoes for l in v.linhas)
    if modo == rl.AGRUPADO:
        linhas = _linhas_agrupadas(base, layout, itens)
        if not linhas:
            raise RegraNegocioError(MSG_VAZIA)
    else:   # o individual é sempre o da aprovação, inclusive o anulado depois
        linhas = [(json.loads(l.json_campos), Decimal(l.val_linha),
                   [(itens[p.seq_lote_documento_item], Decimal(p.val_parte)) for p in l.itens]) for l in base.linhas]
    ativa.ind_status = 'I'
    db.session.flush()
    nova = _gravar_versao(lote, modo, layout, linhas, versoes[-1].num_versao + 1, 'X' if baixada else 'G', pessoa,
                          _primeira_exportacao(versoes) if baixada else (None, None))
    if modo == rl.INDIVIDUAL:
        for linha, original in zip(nova.linhas, base.linhas):
            if original.cod_situacao == 'A':
                linha.cod_situacao = 'A'
    return nova


def _celulas_gravadas(remessa) -> list:
    return [json.loads(l.json_celulas) for l in remessa.linhas]


# ------------------------------------------------------------------ download


def montar_xlsx(layout: dict, celulas_das_linhas: list) -> bytes:
    from openpyxl import Workbook

    from ..utils.planilha import celula_numero, celula_texto

    wb = Workbook()
    ws = wb.active
    ws.title = layout['nom_aba']
    n = 1
    if layout['ind_cabecalho'] == 'S':
        for coluna, definicao in enumerate(layout['colunas'], 1):
            celula_texto(ws, 1, coluna, definicao['titulo'], negrito=True)
        n = 2
    for celulas in celulas_das_linhas:
        for coluna, (tipo, conteudo) in enumerate(celulas, 1):
            if tipo == 'N':
                celula_numero(ws, n, coluna, Decimal(conteudo), formato="0.00")
            else:
                celula_texto(ws, n, coluna, conteudo).number_format = "@"
        n += 1
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()


def baixar(seq: int, modo) -> SimpleNamespace:
    """R71/R72: (nome, bytes, aviso) do arquivo no `modo`, remontado do gravado."""
    from ..models.lote_documento import LIBERADO
    from .lote_documento_service import _gravar, _lote_para_mudar

    if modo not in rl.MODOS:
        raise RegraNegocioError(rl.MSG_MODO)

    def operacao():
        lote = _lote_para_mudar(seq)
        if lote.cod_situacao != LIBERADO:
            raise RegraNegocioError(MSG_SO_LIBERADO)
        versoes = _versoes(lote.seq_lote_documento)
        ativa = next((v for v in versoes if v.ind_status == 'A'), None)
        if ativa is None:
            raise RegraNegocioError(MSG_SEM_REMESSA)
        pessoa, aviso = cod_pessoa_atual(), None
        if ativa.cod_modo != modo:
            situacoes = {l.cod_situacao for l in ativa.linhas}
            if 'C' in situacoes:
                raise ConflitoError(msg_confirmada(ativa.cod_modo))
            if 'E' in situacoes:
                raise ConflitoError(MSG_EXPIRADA)
            if 'X' in situacoes:
                aviso = msg_ja_baixado(ativa.cod_modo)
            ativa = _nova_versao(lote, ativa, modo, pessoa, versoes)
        _conferir(ativa, lote)
        layout = json.loads(ativa.json_layout)
        celulas = _celulas_gravadas(ativa)
        agora = relogio.agora()
        for linha in ativa.linhas:
            if linha.cod_situacao == 'G':
                linha.cod_situacao = 'X'
                linha.dat_exportacao, linha.cod_pessoa_exportacao = agora, pessoa
        return SimpleNamespace(nome=f"lote-{lote.seq_lote_documento}-remessa.xlsx",
                               conteudo=montar_xlsx(layout, celulas), aviso=aviso)

    return _gravar([], operacao)


# ------------------------------------------------------------------ anulação


def ao_anular(lote) -> None:
    """R73: linha cujos documentos estão todos anulados vira anulada (em todas
    as versões, salvo a confirmada); a agrupada ativa que perdeu documento —
    parte da linha ou a linha inteira (revisão A1) — é refeita sem eles."""
    versoes = _versoes(lote.seq_lote_documento)
    if not versoes:
        return
    itens = _itens_do_lote(lote)
    mudou_agrupada = False
    ativa = next((v for v in versoes if v.ind_status == 'A'), None)
    for versao in versoes:
        for linha in versao.linhas:
            if linha.cod_situacao in ('C', 'A'):
                continue
            validas = _partes_validas(linha, itens)
            if len(validas) < len(linha.itens) and versao is ativa and versao.cod_modo == rl.AGRUPADO:
                mudou_agrupada = True
            if not validas:
                linha.cod_situacao = 'A'
    db.session.flush()
    restam = any(_valido(i) for i in itens.values())
    if mudou_agrupada and restam and not any(l.cod_situacao == 'C' for l in ativa.linhas):
        _nova_versao(lote, ativa, rl.AGRUPADO, cod_pessoa_atual(), versoes)


# ------------------------------------------------------------------ consulta


def situacao_por_documento(linhas) -> dict:
    """{seq do item do lote: situação derivada} das linhas de uma versão."""
    por_item: dict = {}
    for linha in linhas:
        for parte in linha.itens:
            por_item.setdefault(parte.seq_lote_documento_item, set()).add(linha.cod_situacao)
    saida = {}
    for item, situacoes in por_item.items():
        if 'E' in situacoes:
            saida[item] = 'E'
        elif situacoes == {'A'}:
            saida[item] = 'A'
        elif situacoes <= {'C', 'A'}:
            saida[item] = 'C'
        elif situacoes <= {'X', 'C', 'A'}:
            saida[item] = 'X'
        else:
            saida[item] = 'G'
    return saida


def do_lote(lote) -> SimpleNamespace | None:
    """Seção "Arquivo de remessa" do detalhe do lote."""
    from ..models.remessa import SITUACOES_LINHA

    versoes = _versoes(lote.seq_lote_documento)
    ativa = next((v for v in versoes if v.ind_status == 'A'), None)
    if ativa is None:
        return None
    layout = json.loads(ativa.json_layout)
    itens = _itens_do_lote(lote)
    linhas = [SimpleNamespace(ordem=l.num_ordem, situacao=SITUACOES_LINHA[l.cod_situacao], valor=l.val_linha,
                              documentos=json.loads(l.json_campos).get('documentos', ''),
                              truncada=l.ind_truncada == 'S') for l in ativa.linhas]
    baixadas = [v for v in versoes if v.ind_status == 'I' and any(l.cod_situacao == 'X' for l in v.linhas)]
    aviso = None
    if baixadas:   # revisão B2: o agrupado refeito pela anulação também avisa
        aviso = msg_ja_baixado(baixadas[-1].cod_modo) if baixadas[-1].cod_modo != ativa.cod_modo else MSG_REFEITA
    return SimpleNamespace(
        versao=ativa.num_versao, modo=ativa.cod_modo, nome_modo=rl.MODOS[ativa.cod_modo], hash=ativa.txt_hash,
        modo_padrao=layout.get('cod_modo_padrao', rl.INDIVIDUAL), linhas=linhas,
        truncadas=sum(1 for l in linhas if l.truncada),
        baixado=any(l.cod_situacao == 'X' for l in ativa.linhas),
        # desembolso R77: documentos com remessa expirada
        # (só documento vivo: o agrupado expirado que perdeu documento não o lista — revisão B4 da 47c)
        expirados=sorted({itens[p.seq_lote_documento_item].cod_documento for l in ativa.linhas
                          if l.cod_situacao == 'E' for p in l.itens
                          if itens[p.seq_lote_documento_item].ind_vivo == 'S'}),
        aviso=aviso)
