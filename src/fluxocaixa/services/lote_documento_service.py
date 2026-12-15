"""Lote de documentos a pagar: registrar, conferir, recusar e editar o pendente
(desembolso R38–R46, CH-45a/45b).

Porte da implementação de referência (registrar, dados do item,
tipo, incluir, retirar, recusar). Aprovação, anulação e geração das
liberações ficam na 45d.

- Retrato (design D2): do documento na posição VIGENTE (última até hoje),
  itens ativos: valor = soma; fonte, tipo e classe do primeiro item na ordem
  da fila; programação = a menor.
- "Um lote vivo por documento": `ind_vivo` no item, escrito só por
  `_marcar_vivo`, com o índice único parcial como última linha de defesa.
- Concorrência (D4): trava global (`pg_advisory_xact_lock` no PostgreSQL e
  um `threading.Lock` de processo) e releitura do lote com bloqueio de linha.
"""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import func, tuple_
from sqlalchemy.exc import IntegrityError

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..utils import relogio
from .fila_documentos_service import MSG_SEM_POSICAO, _ORDEM_ITENS, eco
from .validacao import ConflitoError, RegraNegocioError

MAX_DOCUMENTOS = 2000
MAX_FINALIDADE = 1000
MAX_JUSTIFICATIVA = 500
CHAVE_TRAVA_LOTE = 0x464C4C  # "FLL"

MSG_VAZIO = "O lote precisa ter ao menos um documento."
MSG_CHAVE = "Informe o órgão e o número de cada documento do lote."
MSG_FINALIDADE = "A finalidade do lote é obrigatória."
MSG_FINALIDADE_LONGA = f"A finalidade do lote tem no máximo {MAX_FINALIDADE} caracteres."
MSG_MAXIMO = f"O lote tem no máximo {MAX_DOCUMENTOS} documentos."
MSG_SO_PENDENTE = "Só um lote pendente pode ser aprovado ou recusado."
MSG_JUSTIFICATIVA = "A justificativa é obrigatória."
MSG_JUSTIFICATIVA_LONGA = f"A justificativa tem no máximo {MAX_JUSTIFICATIVA} caracteres."
MSG_INCLUIR_VAZIO = "Informe ao menos um documento para incluir no lote."
MSG_LOTE_VAZIO = "O lote não pode ficar vazio: para desistir de todos os documentos, recuse o lote."
MSG_SO_PENDENTE_EDITAR = "Só um lote pendente pode ser editado."
MSG_CONFLITO = "Conflito com dado gravado ao mesmo tempo. Confira o lote e tente de novo."
MSG_CORRIDA = "Um dos documentos entrou em outro lote ao mesmo tempo. Confira a seleção e tente de novo."
MSG_MES = "Mês inválido: {valor}. Use AAAA-MM."


def _chave(orgao, documento) -> str:
    return f"{orgao}/{documento}"


def msg_repetido(orgao, documento) -> str:
    return f"Documento repetido no lote: {_chave(orgao, documento)}."


def msg_fora(orgao, documento, dia: date) -> str:
    return (f"O documento {_chave(orgao, documento)} não está na fila de {dia:%d/%m/%Y} "
            "(já liberado, pago ou cancelado).")


def msg_erro_execucao(orgao, documento) -> str:
    return (f"O documento {_chave(orgao, documento)} está com erro de execução no sistema contábil "
            "e não pode ser liberado.")


def msg_outra_conta(orgao, documento) -> str:
    return f"O documento {_chave(orgao, documento)} é pago por outra conta e não entra em lote."


def msg_valor(orgao, documento) -> str:
    return f"O documento {_chave(orgao, documento)} tem valor zero ou negativo e não pode ser liberado."


def msg_em_lote(orgao, documento, lote) -> str:
    return f"O documento {_chave(orgao, documento)} já está no lote {lote}."


def msg_nao_encontrado(lote) -> str:
    return f"Lote de liberação {eco(lote)} não encontrado."


def msg_nao_esta_no_lote(orgao, documento) -> str:
    return f"O documento {_chave(orgao, documento)} não está no lote."


# ------------------------------------------------------------------ pedido

def ler_selecao(texto, vazio: str = MSG_VAZIO) -> list:
    """O campo único `selecao` (JSON `[{"orgao": n, "documento": "x"}]`) →
    lista de (órgão, documento) na ordem do pedido. Repetição é recusada
    depois (`validar_documentos`), com a chave."""
    if texto is None or not str(texto).strip():
        raise RegraNegocioError(vazio)
    if len(str(texto)) > MAX_DOCUMENTOS * 120:
        raise RegraNegocioError(MSG_MAXIMO)
    try:
        bruto = json.loads(texto)
    except (ValueError, TypeError, RecursionError):   # aninhamento profundo: recusa, não 500 (revisão M1)
        raise RegraNegocioError(MSG_CHAVE) from None
    if not isinstance(bruto, list):
        raise RegraNegocioError(MSG_CHAVE)
    if not bruto:
        raise RegraNegocioError(vazio)
    if len(bruto) > MAX_DOCUMENTOS:
        raise RegraNegocioError(MSG_MAXIMO)
    chaves = []
    for item in bruto:
        if not isinstance(item, dict):
            raise RegraNegocioError(MSG_CHAVE)
        orgao, documento = item.get('orgao'), item.get('documento')
        texto_orgao = str(orgao).strip() if isinstance(orgao, (int, str)) and not isinstance(orgao, bool) else ''
        if not (texto_orgao.isascii() and texto_orgao.isdigit()) or len(texto_orgao) > 9:
            raise RegraNegocioError(MSG_CHAVE)
        documento = documento.replace('\x00', '').strip() if isinstance(documento, str) else ''
        if not documento or len(documento) > 60 or not _codifica(documento):
            raise RegraNegocioError(MSG_CHAVE)
        chaves.append((int(texto_orgao), documento))
    return chaves


def _codifica(texto: str) -> bool:
    """Surrogate isolado vindo do JSON não vai ao banco (revisão M1)."""
    try:
        texto.encode('utf-8')
    except UnicodeEncodeError:
        return False
    return True


def _texto_livre(valor) -> str:
    """Campo de texto do formulário: o que não for texto (arquivo enviado no
    lugar) é vazio (revisão M2); \r\n conta como uma quebra, como no
    `maxlength` do navegador (M4)."""
    if not isinstance(valor, str):
        return ''
    return valor.replace('\r\n', '\n').replace('\x00', '').strip()


def _finalidade(texto) -> str:
    finalidade = _texto_livre(texto)
    if not finalidade:
        raise RegraNegocioError(MSG_FINALIDADE)
    if len(finalidade) > MAX_FINALIDADE:
        raise RegraNegocioError(MSG_FINALIDADE_LONGA)
    return finalidade


def posicao_vigente() -> date:
    from .documento_pagar_service import ultima_posicao

    dia = ultima_posicao(relogio.hoje())
    if dia is None:
        raise RegraNegocioError(MSG_SEM_POSICAO)
    return dia


@dataclass
class Retrato:
    cod_orgao: int
    cod_documento: str
    val_documento: Decimal
    cod_fonte: str
    dat_programacao: date
    cod_tipo_obrigacao: str
    dsc_classe_obrigacao: str
    erro_execucao: bool
    outra_conta: bool


def _retratos(dia: date, chaves: list) -> dict:
    """{(órgão, documento): Retrato} dos documentos da posição (itens ativos)."""
    from ..models import DocumentoPagar as D

    saida: dict = {}
    for inicio in range(0, len(chaves), 500):
        parte = chaves[inicio:inicio + 500]
        itens = (D.query.filter(D.dat_posicao == dia, D.ind_status == 'A',
                                tuple_(D.cod_orgao, D.cod_documento).in_(parte))
                 .order_by(*(getattr(D, c) for c in _ORDEM_ITENS)).all())
        for item in itens:
            chave = (item.cod_orgao, item.cod_documento)
            r = saida.get(chave)
            if r is None:
                saida[chave] = Retrato(item.cod_orgao, item.cod_documento, Decimal(item.val_documento),
                                       item.cod_fonte, item.dat_programacao, item.cod_tipo_obrigacao,
                                       item.dsc_classe_obrigacao, item.cod_situacao == 'E',
                                       item.ind_outra_conta == 'S')
            else:
                r.val_documento += Decimal(item.val_documento)
                r.dat_programacao = min(r.dat_programacao, item.dat_programacao)
                r.erro_execucao = r.erro_execucao or item.cod_situacao == 'E'
                r.outra_conta = r.outra_conta or item.ind_outra_conta == 'S'
    return saida


def lotes_vivos(chaves: list) -> dict:
    """{(órgão, documento): número do lote vivo}."""
    from ..models import LoteDocumentoItem as I

    saida: dict = {}
    for inicio in range(0, len(chaves), 500):
        parte = chaves[inicio:inicio + 500]
        for orgao, documento, lote in (db.session.query(I.cod_orgao, I.cod_documento, I.seq_lote_documento)
                                       .filter(I.ind_vivo == 'S',
                                               tuple_(I.cod_orgao, I.cod_documento).in_(parte))):
            saida[(orgao, documento)] = lote
    return saida


def validar_documentos(chaves: list, dia: date) -> dict:
    """Recusas do registro e da inclusão (R40), na ordem da referência:
    repetido no pedido; depois, documento a documento, fora da posição, erro
    de execução, outra conta, valor, lote vivo. Devolve os retratos."""
    vistos = set()
    for chave in chaves:
        if chave in vistos:
            raise RegraNegocioError(msg_repetido(*chave))
        vistos.add(chave)
    retratos = _retratos(dia, chaves)
    vivos = lotes_vivos(chaves)
    for chave in chaves:
        r = retratos.get(chave)
        if r is None:
            raise ConflitoError(msg_fora(*chave, dia))
        if r.erro_execucao:
            raise RegraNegocioError(msg_erro_execucao(*chave))
        if r.outra_conta:
            raise RegraNegocioError(msg_outra_conta(*chave))
        if r.val_documento <= 0:
            raise RegraNegocioError(msg_valor(*chave))
        if chave in vivos:
            raise ConflitoError(msg_em_lote(*chave, vivos[chave]))
    return retratos


def tipo_do_lote(tipos) -> str:
    """O, D ou M (misto), derivado dos documentos."""
    tipos = set(tipos)
    if not tipos:
        return ''
    return tipos.pop() if len(tipos) == 1 else 'M'


def _agrupar(retratos: list) -> list:
    """[(órgão, nome, subtotal, [(fonte, subtotal, [retratos])])] — órgão ›
    fonte, como a conferência e o detalhe da referência."""
    from ..models import Orgao

    nomes = {o.cod_orgao: o.nom_orgao for o in Orgao.query.filter(
        Orgao.cod_orgao.in_({r.cod_orgao for r in retratos}))} if retratos else {}
    por_orgao: dict = {}
    for r in sorted(retratos, key=lambda r: (r.cod_orgao, r.cod_fonte, r.cod_documento)):
        por_orgao.setdefault(r.cod_orgao, {}).setdefault(r.cod_fonte, []).append(r)
    grupos = []
    for orgao, fontes in por_orgao.items():
        # anulado aparece, mas não soma (revisão M3 da 45d)
        linhas = [(fonte, sum((r.val_documento for r in docs if getattr(r, 'cod_situacao', 'S') != 'A'), Decimal(0)),
                   docs) for fonte, docs in fontes.items()]
        grupos.append((orgao, nomes.get(orgao, ''), sum((s for _f, s, _d in linhas), Decimal(0)), linhas))
    return grupos


def conferir(texto_selecao) -> SimpleNamespace:
    """Página de conferência (R41): nada é gravado."""
    chaves = ler_selecao(texto_selecao)
    dia = posicao_vigente()
    retratos = validar_documentos(chaves, dia)
    lista = [retratos[c] for c in chaves]
    componentes, limite, cabe, desconta, _valor = _calcular_trava(
        [(r.val_documento, r.cod_tipo_obrigacao) for r in lista], excluir_chaves=chaves)
    from .trava_lote_service import trava_ligada

    return SimpleNamespace(
        trava=componentes, limite=limite, cabe=cabe, desconta=desconta, trava_ligada=trava_ligada(),
        posicao=dia, grupos=_agrupar(lista), quantidade=len(lista),
        total=sum((r.val_documento for r in lista), Decimal(0)),
        tipo=tipo_do_lote(r.cod_tipo_obrigacao for r in lista),
        selecao=json.dumps([{'orgao': o, 'documento': d} for o, d in chaves], ensure_ascii=False))


# ------------------------------------------------------------------ trava

# reentrante: a apropriação pelo documento (CH-46b1) também usa esta trava
_TRAVA_PROCESSO = threading.RLock()


@contextmanager
def _trava():
    """Trava global do lote até o fim da transação (D4)."""
    from sqlalchemy import text

    from .exercicio_service import _usa_trava

    with _TRAVA_PROCESSO:
        if _usa_trava():
            db.session.execute(text("SELECT pg_advisory_xact_lock(:chave)"), {"chave": CHAVE_TRAVA_LOTE})
        yield


def _lote_para_mudar(seq) -> object:
    from ..models import LoteDocumento

    lote = None
    if isinstance(seq, int) and 0 < seq <= 2 ** 31 - 1:
        lote = (db.session.query(LoteDocumento).filter_by(seq_lote_documento=seq, ind_status='A')
                .with_for_update().first())
    if lote is None:
        raise RegraNegocioError(msg_nao_encontrado(seq))
    return lote


def _marcar_vivo(item, lote) -> None:
    """ÚNICO ponto que escreve `ind_vivo` (design D1)."""
    from ..models.lote_documento import ITEM_ANULADO, LIBERADO, PENDENTE

    vivo = lote.cod_situacao in (PENDENTE, LIBERADO) and item.ind_status == 'A' and item.cod_situacao != ITEM_ANULADO
    item.ind_vivo = 'S' if vivo else 'N'


def _aplicar_retrato(item, r: Retrato, dia: date) -> None:
    item.dat_posicao = dia
    item.val_documento = r.val_documento
    item.cod_fonte = r.cod_fonte
    item.dat_programacao = r.dat_programacao
    item.cod_tipo_obrigacao = r.cod_tipo_obrigacao
    item.dsc_classe_obrigacao = r.dsc_classe_obrigacao


def _gravar(chaves: list, operacao) -> object:
    """Executa `operacao` sob a trava e confirma; a corrida que escapa da
    validação (índice parcial) vira conflito com a mensagem do documento."""
    with _trava():
        try:
            resultado = operacao()
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            vivos = lotes_vivos(chaves)
            for chave in chaves:
                if chave in vivos:
                    raise ConflitoError(msg_em_lote(*chave, vivos[chave])) from None
            raise ConflitoError(MSG_CORRIDA if chaves else MSG_CONFLITO) from None
        except Exception:
            db.session.rollback()
            raise
    return resultado


def _calcular_trava(valores_tipos, excluir_lote=None, excluir_chaves=()) -> tuple:
    """desembolso R54–R55: (componentes, limite, cabe, desconta) do lote com
    esses (valor, tipo)."""
    from . import trava_lote_service as t

    componentes = t.componentes(excluir_lote=excluir_lote, excluir_chaves=excluir_chaves)
    valor = sum((Decimal(v) for v, _tipo in valores_tipos), Decimal(0))
    desconta = any(tipo == 'D' for _v, tipo in valores_tipos)
    limite, cabe = t.conferir(valor, desconta, componentes)
    return componentes, limite, cabe, desconta, valor


def _aplicar_trava(lote, momento: str, valores_tipos, excluir_lote=None, excluir_chaves=(), recusa=True) -> None:
    """Recusa acima do limite (parâmetro ligado) e grava o retrato (R55–R56)."""
    from . import trava_lote_service as t

    componentes, limite, cabe, desconta, valor = _calcular_trava(valores_tipos, excluir_lote, excluir_chaves)
    if recusa and not cabe and t.trava_ligada():
        raise RegraNegocioError(t.msg_excede(valor, limite, componentes, desconta))
    if lote is not None:
        t.gravar_retrato(lote, momento, componentes, limite)


def registrar(texto_selecao, finalidade) -> object:
    """Registra o lote pendente (R38–R41); revalida tudo sob a trava."""
    from ..models import LoteDocumento, LoteDocumentoItem

    chaves = ler_selecao(texto_selecao)
    finalidade = _finalidade(finalidade)

    def operacao():
        dia = posicao_vigente()
        retratos = validar_documentos(chaves, dia)
        valores_tipos = [(retratos[c].val_documento, retratos[c].cod_tipo_obrigacao) for c in chaves]
        _aplicar_trava(None, 'registro', valores_tipos, excluir_chaves=chaves)   # recusa antes de gravar
        pessoa = cod_pessoa_atual()
        lote = LoteDocumento(dat_posicao=dia, num_ano_exercicio=dia.year, dsc_finalidade=finalidade,
                             cod_situacao='P', ind_status='A', dat_inclusao=relogio.hoje(),
                             cod_pessoa_inclusao=pessoa)
        db.session.add(lote)
        db.session.flush()
        for chave in chaves:
            item = LoteDocumentoItem(seq_lote_documento=lote.seq_lote_documento, cod_orgao=chave[0],
                                     cod_documento=chave[1], cod_situacao='S', ind_status='A',
                                     dat_inclusao=relogio.hoje(), cod_pessoa_inclusao=pessoa)
            _aplicar_retrato(item, retratos[chave], dia)
            _marcar_vivo(item, lote)
            db.session.add(item)
        db.session.flush()
        _aplicar_trava(lote, 'registro', valores_tipos, excluir_lote=lote.seq_lote_documento,
                       excluir_chaves=chaves, recusa=False)
        return lote

    return _gravar(chaves, operacao)


def recusar(seq: int, justificativa) -> object:
    """R43: só o pendente, com justificativa; os documentos voltam à fila."""
    texto = _texto_livre(justificativa)

    def operacao():
        lote = _lote_para_mudar(seq)
        if lote.cod_situacao != 'P':
            raise RegraNegocioError(MSG_SO_PENDENTE)
        if not texto:
            raise RegraNegocioError(MSG_JUSTIFICATIVA)
        if len(texto) > MAX_JUSTIFICATIVA:
            raise RegraNegocioError(MSG_JUSTIFICATIVA_LONGA)
        pessoa = cod_pessoa_atual()
        lote.cod_situacao = 'R'
        lote.cod_pessoa_encerramento = pessoa
        lote.dat_encerramento = relogio.agora()
        lote.dsc_justificativa_encerramento = texto
        lote.dat_alteracao, lote.cod_pessoa_alteracao = relogio.hoje(), pessoa
        for item in lote.itens:
            _marcar_vivo(item, lote)
        return lote

    return _gravar([], operacao)


def retirar(seq: int, orgao: int, documento: str) -> object:
    """R45: sempre aceito no pendente, menos o último documento."""

    def operacao():
        lote = _lote_para_mudar(seq)
        if lote.cod_situacao != 'P':
            raise RegraNegocioError(MSG_SO_PENDENTE_EDITAR)
        ativos = [i for i in lote.itens if i.ind_status == 'A']
        item = next((i for i in ativos if (i.cod_orgao, i.cod_documento) == (orgao, documento)), None)
        if item is None:
            raise RegraNegocioError(msg_nao_esta_no_lote(orgao, eco(documento)))
        if len(ativos) == 1:
            raise RegraNegocioError(MSG_LOTE_VAZIO)
        item.ind_status = 'I'
        item.dat_alteracao, item.cod_pessoa_alteracao = relogio.hoje(), cod_pessoa_atual()
        _marcar_vivo(item, lote)
        db.session.flush()
        restantes = [(i.val_documento, i.cod_tipo_obrigacao) for i in _itens_valendo(lote)]
        _aplicar_trava(lote, 'registro', restantes, excluir_lote=lote.seq_lote_documento, recusa=False)
        return lote

    return _gravar([], operacao)


def incluir(seq: int, texto_selecao) -> object:
    """R46: mesmas validações do registro; retirado e reincluído reativa a
    linha com novo retrato."""
    from ..models import LoteDocumentoItem

    chaves = ler_selecao(texto_selecao, vazio=MSG_INCLUIR_VAZIO)

    def operacao():
        lote = _lote_para_mudar(seq)
        if lote.cod_situacao != 'P':
            raise RegraNegocioError(MSG_SO_PENDENTE_EDITAR)
        ativos = sum(1 for i in lote.itens if i.ind_status == 'A')
        if ativos + len(chaves) > MAX_DOCUMENTOS:
            raise RegraNegocioError(MSG_MAXIMO)
        dia = posicao_vigente()
        retratos = validar_documentos(chaves, dia)
        pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
        existentes = {(i.cod_orgao, i.cod_documento): i for i in lote.itens}
        for chave in chaves:
            item = existentes.get(chave)
            if item is None:
                item = LoteDocumentoItem(seq_lote_documento=lote.seq_lote_documento, cod_orgao=chave[0],
                                         cod_documento=chave[1], dat_inclusao=hoje, cod_pessoa_inclusao=pessoa)
                db.session.add(item)
                lote.itens.append(item)
            else:
                item.dat_alteracao, item.cod_pessoa_alteracao = hoje, pessoa
            item.ind_status, item.cod_situacao = 'A', 'S'
            _aplicar_retrato(item, retratos[chave], dia)
            _marcar_vivo(item, lote)
        db.session.flush()
        total = [(i.val_documento, i.cod_tipo_obrigacao) for i in _itens_valendo(lote)]
        _aplicar_trava(lote, 'registro', total, excluir_lote=lote.seq_lote_documento, excluir_chaves=chaves)
        return lote

    return _gravar(chaves, operacao)


# ------------------------------------------------------------------ consulta

def _nome_pessoa(cod_pessoa) -> str:
    from .projecao_versao_service import _nome_pessoa as nome

    return nome(cod_pessoa)


def _mes(texto) -> tuple:
    texto = (texto or '').strip()
    if not texto:
        hoje = relogio.hoje()
        return hoje.year, hoje.month
    partes = texto.split('-')
    if (len(partes) == 2 and all(p.isascii() and p.isdigit() for p in partes) and len(partes[0]) == 4
            and len(partes[1]) == 2 and 1 <= int(partes[1]) <= 12 and 1900 <= int(partes[0]) <= 9998):
        return int(partes[0]), int(partes[1])
    raise RegraNegocioError(MSG_MES.format(valor=eco(texto)))


def listar(mes: str | None = None, situacao: str | None = None) -> SimpleNamespace:
    """R42: lotes do mês do registro, mais recentes primeiro."""
    from ..models import LoteDocumento as L
    from ..models import LoteDocumentoItem as I
    from ..models.lote_documento import SITUACOES_LOTE

    ano, numero_mes = _mes(mes)
    inicio = date(ano, numero_mes, 1)
    fim = date(ano + (numero_mes == 12), numero_mes % 12 + 1, 1)
    consulta = L.query.filter(L.ind_status == 'A', L.dat_inclusao >= inicio, L.dat_inclusao < fim)
    situacao = (situacao or '').strip().upper()
    if situacao in SITUACOES_LOTE:
        consulta = consulta.filter(L.cod_situacao == situacao)
    else:
        situacao = ''
    lotes = consulta.order_by(L.seq_lote_documento.desc()).all()
    numeros = [l.seq_lote_documento for l in lotes]
    resumo: dict = {}
    if numeros:
        for seq, docs, valor, orgaos, fontes in (
                db.session.query(I.seq_lote_documento, func.count(), func.sum(I.val_documento),
                                 func.count(func.distinct(I.cod_orgao)), func.count(func.distinct(I.cod_fonte)))
                .filter(I.seq_lote_documento.in_(numeros), I.ind_status == 'A', I.cod_situacao != 'A')
                .group_by(I.seq_lote_documento)):
            resumo[seq] = (docs, Decimal(str(valor or 0)), orgaos, fontes)
        tipos: dict = {}
        for seq, tipo in (db.session.query(I.seq_lote_documento, I.cod_tipo_obrigacao)
                          .filter(I.seq_lote_documento.in_(numeros), I.ind_status == 'A', I.cod_situacao != 'A')
                          .distinct()):
            tipos.setdefault(seq, set()).add(tipo)
    financeiro = financeiro_por('lote', _liberacoes_de_lote(numeros)) if numeros else {}
    linhas = []
    for lote in lotes:
        docs, valor, orgaos, fontes = resumo.get(lote.seq_lote_documento, (0, Decimal(0), 0, 0))
        liberado, pago = financeiro.get(lote.seq_lote_documento, (None, None))
        linhas.append(SimpleNamespace(
            seq=lote.seq_lote_documento, data=lote.dat_inclusao, finalidade=lote.dsc_finalidade,
            tipo=tipo_do_lote(tipos.get(lote.seq_lote_documento, ())), orgaos=orgaos, fontes=fontes,
            documentos=docs, valor=valor.quantize(Decimal('0.01')), situacao=lote.cod_situacao,
            nome_situacao=SITUACOES_LOTE[lote.cod_situacao], registrou=_nome_pessoa(lote.cod_pessoa_inclusao),
            caixa_registro=lote.val_caixa_registro, limite_registro=lote.val_limite_registro,
            liberado=liberado, pago=pago, a_pagar=(liberado - pago) if liberado is not None else None))
    return SimpleNamespace(mes=f"{ano:04d}-{numero_mes:02d}", situacao=situacao, lotes=linhas)


def detalhe(seq: int) -> SimpleNamespace:
    """R42: o lote com os documentos ativos por órgão › fonte."""
    from ..models import LoteDocumento
    from ..models.lote_documento import SITUACOES_LOTE

    lote = db.session.get(LoteDocumento, seq) if isinstance(seq, int) and 0 < seq <= 2 ** 31 - 1 else None
    if lote is None or lote.ind_status != 'A':
        raise RegraNegocioError(msg_nao_encontrado(seq))
    ativos = [i for i in lote.itens if i.ind_status == 'A']
    valendo = [i for i in ativos if i.cod_situacao != 'A']
    financeiro = financeiro_por('item', _liberacoes_de_lote(filtro_itens=[i.seq_lote_documento_item for i in ativos]))
    pagamentos = (pagamentos_dos_documentos({(i.cod_orgao, i.cod_documento) for i in ativos})
                  if lote.cod_situacao in ('L', 'A') else {})
    for item in ativos:   # R63: pago e a pagar por documento, com os pagamentos e as devoluções
        liberado, pago = financeiro.get(item.seq_lote_documento_item, (None, None))
        item.liberado, item.pago = liberado, pago
        item.a_pagar = (liberado - pago) if liberado is not None else None
        item.pagamentos = pagamentos.get((item.cod_orgao, item.cod_documento), [])
    return SimpleNamespace(
        lote=lote, nome_situacao=SITUACOES_LOTE[lote.cod_situacao], grupos=_agrupar(ativos),
        quantidade=len(valendo), total=sum((i.val_documento for i in valendo), Decimal(0)),
        tipo=tipo_do_lote(i.cod_tipo_obrigacao for i in valendo),
        registrou=_nome_pessoa(lote.cod_pessoa_inclusao),
        encerrou=_nome_pessoa(lote.cod_pessoa_encerramento) if lote.cod_pessoa_encerramento else '',
        aprovou=_nome_pessoa(lote.cod_pessoa_aprovacao) if lote.cod_pessoa_aprovacao else '')


def passagens(orgao: int, documento: str) -> list:
    """R44: lotes por onde o documento passou, mais recentes primeiro."""
    from ..models import LoteDocumento as L
    from ..models import LoteDocumentoItem as I
    from ..models.lote_documento import SITUACOES_LOTE

    linhas = (db.session.query(I, L).join(L, L.seq_lote_documento == I.seq_lote_documento)
              .filter(I.cod_orgao == orgao, I.cod_documento == documento, L.ind_status == 'A')
              .order_by(L.seq_lote_documento.desc()).all())
    return [SimpleNamespace(lote=l.seq_lote_documento, situacao=SITUACOES_LOTE[l.cod_situacao],
                            registro=l.dat_inclusao, retirado=i.ind_status != 'A', valor=i.val_documento,
                            vivo=i.ind_vivo == 'S') for i, l in linhas]


# ------------------------------------------------------------------ aprovação e anulação (45d)

PARAMETRO_SEGREGACAO = 'EXIGIR_SEGREGACAO_LOTE'
MSG_SEGREGACAO = "O aprovador deve ser diferente de quem registrou ou alterou o lote."
MSG_SO_LIBERADO = "Só um lote liberado pode ser anulado."
MSG_LOTE_PAGO = "Lote com documento já pago não pode ser anulado por inteiro."
MSG_NAO_PERTENCE = "O documento informado não pertence ao lote."
MSG_POSICAO_MUDOU = "A posição da fila mudou durante a aprovação. Tente de novo."


def _lista_curta(textos, limite: int = 10) -> str:
    """Lista para mensagem que vai ao cookie de sessão (revisão M2 da 45d)."""
    textos = list(textos)
    mais = f" e mais {len(textos) - limite}" if len(textos) > limite else ""
    return ", ".join(textos[:limite]) + mais


def msg_fora_na_aprovacao(dia: date, chaves) -> str:
    lista = _lista_curta(_chave(o, d) for o, d in chaves)
    return (f"Documentos já liberados ou pagos na origem (fora da fila de {dia:%d/%m/%Y}): {lista}. "
            "Retire-os do lote antes de aprovar.")


def msg_mudou(orgao, documento, dia: date, valor_antes, valor_agora, fonte_antes, fonte_agora) -> str:
    from ..utils.formatters import reais

    return (f"O documento {_chave(orgao, documento)} mudou na fila de {dia:%d/%m/%Y} desde o registro "
            f"(valor {reais(valor_antes)} -> {reais(valor_agora)}, fonte {fonte_antes or '—'} -> {fonte_agora or '—'}). "
            "Retire o documento do lote e inclua-o de novo, ou recuse o lote e registre-o com a posição atual.")


def msg_sem_rubrica(ano, naturezas) -> str:
    return (f"Naturezas sem rubrica correspondente em {ano}: {_lista_curta(naturezas)}. "
            "Cadastre a correspondência antes de aprovar.")


def msg_fonte_invalida(codigo, orgao, documento) -> str:
    return f"A fonte {eco(codigo)} do documento {_chave(orgao, documento)} não é um código de fonte válido."


def msg_orgao_inativo(orgao) -> str:
    return f"O órgão {orgao} está inativo: retire os documentos dele do lote antes de aprovar."


def msg_ja_anulado(orgao, documento) -> str:
    return f"O documento {_chave(orgao, documento)} já está anulado."


def msg_ja_pago(orgao, documento) -> str:
    return f"O documento {_chave(orgao, documento)} já foi pago e não pode ser anulado."


def _parametro_segregacao():
    from ..models import ParametroDesembolso as P

    return (P.query.filter_by(cod_parametro=PARAMETRO_SEGREGACAO, ind_status='A')
            .filter(P.cod_grupo.is_(None)).order_by(P.seq_parametro_desembolso.desc()).first())


def exige_segregacao() -> bool:
    """desembolso R50: parâmetro sem grupo; AUSENTE = LIGADO (CH-59) — a
    instalação sem decisão gravada protege; desligar é escolha registrada."""
    linha = _parametro_segregacao()
    return linha is None or Decimal(linha.val_parametro) != 0


def situacao_segregacao() -> SimpleNamespace:
    """desembolso R103: situação e trilha ("ligada por F em dd/mm/aaaa hh:mm")."""
    linha = _parametro_segregacao()
    ligada = linha is None or Decimal(linha.val_parametro) != 0
    situacao = 'ligada' if ligada else 'desligada'
    if linha is None:
        return SimpleNamespace(ligada=ligada, texto="padrão, sem decisão gravada")
    momento = linha.dat_registro.strftime('%d/%m/%Y %H:%M') if linha.dat_registro \
        else linha.dat_inclusao.strftime('%d/%m/%Y')
    return SimpleNamespace(ligada=ligada,
                           texto=f"{situacao} por {_nome_pessoa(linha.cod_pessoa_inclusao)} em {momento}")


def definir_segregacao(ligado: bool) -> None:
    from ..models import ParametroDesembolso as P

    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    # trilha (revisão M4): as linhas vigentes são inativadas — TODAS, para uma
    # corrida antiga não deixar duas ativas — e uma nova é inserida, como os
    # demais parâmetros do desembolso; quem mudou e quando fica
    for linha in (P.query.filter_by(cod_parametro=PARAMETRO_SEGREGACAO, ind_status='A')
                  .filter(P.cod_grupo.is_(None)).all()):
        linha.ind_status = 'I'
        linha.dat_alteracao, linha.cod_pessoa_alteracao = hoje, pessoa
    db.session.add(P(cod_parametro=PARAMETRO_SEGREGACAO, cod_grupo=None, val_parametro=Decimal(int(ligado)),
                     ind_status='A', dat_inclusao=hoje, cod_pessoa_inclusao=pessoa,
                     dat_registro=relogio.agora()))
    db.session.commit()


def _participantes(lote) -> set:
    """desembolso R50 (CH-59): quem registrou o lote e quem incluiu, reincluiu
    ou retirou documento — inclusive itens retirados (ficam na tabela). O
    último autor de cada item basta: a ação sobrescrita não está em vigor."""
    pessoas = {lote.cod_pessoa_inclusao}
    for item in lote.itens:
        pessoas.update((item.cod_pessoa_inclusao, item.cod_pessoa_alteracao))
    pessoas.discard(None)
    return pessoas


def _itens_valendo(lote) -> list:
    return [i for i in lote.itens if i.ind_status == 'A' and i.cod_situacao != 'A']


def _planejar_aprovacao(lote, pessoa) -> tuple:
    """Confere o lote para aprovar (desembolso R49–R50) e devolve
    (posição, [(item, retrato, {(código da fonte, seq da rubrica): valor})], linhas da posição).
    Só lê: pode rodar antes e dentro da trava."""
    from ..models import DocumentoPagar as D
    from .fonte_recurso_service import parsear_codigo
    from .fila_documentos_service import natureza_com_pontos
    from .natureza_rubrica_service import PlanoRubricas, regras_em_ordem, resolver

    if lote.cod_situacao != 'P':
        raise RegraNegocioError(MSG_SO_PENDENTE)
    if exige_segregacao() and pessoa in _participantes(lote):
        raise RegraNegocioError(MSG_SEGREGACAO)
    dia = posicao_vigente()
    itens = _itens_valendo(lote)
    chaves = [(i.cod_orgao, i.cod_documento) for i in itens]
    retratos = _retratos(dia, chaves)
    ausentes = [c for c in chaves if c not in retratos]
    if ausentes:
        raise ConflitoError(msg_fora_na_aprovacao(dia, ausentes))
    for item in itens:
        r = retratos[(item.cod_orgao, item.cod_documento)]
        if Decimal(r.val_documento) != Decimal(item.val_documento) or r.cod_fonte != item.cod_fonte:
            raise ConflitoError(msg_mudou(item.cod_orgao, item.cod_documento, dia, item.val_documento,
                                          r.val_documento, item.cod_fonte, r.cod_fonte))
    # desembolso R76 (CH-47c): documento já liberado na origem por fora do módulo
    from .liberacao_origem_service import msg_ja_liberado, registros_por_fora

    por_fora = registros_por_fora(chaves, lote.num_ano_exercicio)
    for chave in chaves:
        if chave in por_fora:
            raise ConflitoError(msg_ja_liberado(chave[0], eco(chave[1]), eco(por_fora[chave])))
    linhas = []
    for inicio in range(0, len(chaves), 500):
        linhas += (D.query.filter(D.dat_posicao == dia, D.ind_status == 'A',
                                  tuple_(D.cod_orgao, D.cod_documento).in_(chaves[inicio:inicio + 500])).all())
    from ..models import Orgao

    inativos = sorted({o for o, _d in chaves} - {o for (o,) in db.session.query(Orgao.cod_orgao).filter(
        Orgao.cod_orgao.in_({o for o, _d in chaves}), Orgao.ind_status == 'A')})
    if inativos:   # criar_liberacao recusa órgão inativo (revisão R3)
        raise RegraNegocioError(msg_orgao_inativo(inativos[0]))
    ano = relogio.hoje().year
    regras, plano = regras_em_ordem(), PlanoRubricas(ano)
    rubricas, sem_rubrica = {}, set()
    for linha in linhas:
        if linha.cod_natureza not in rubricas:
            rubricas[linha.cod_natureza] = resolver(linha.cod_natureza, ano, regras, plano).rubrica
        if rubricas[linha.cod_natureza] is None:
            sem_rubrica.add(natureza_com_pontos(linha.cod_natureza) or "(sem natureza)")
    if sem_rubrica:
        raise RegraNegocioError(msg_sem_rubrica(ano, sorted(sem_rubrica)))
    grupos: dict = {}
    for linha in sorted(linhas, key=lambda l: (l.cod_orgao, l.cod_documento, l.cod_fonte, l.cod_natureza)):
        try:
            _ident, fonte_stn, _det = parsear_codigo(linha.cod_fonte)
        except RegraNegocioError:
            fonte_stn = None
        if not (fonte_stn and fonte_stn.isascii() and fonte_stn.isdigit() and len(fonte_stn) == 3):
            # o cadastro exige 3 dígitos ASCII (revisão R4)
            raise RegraNegocioError(msg_fonte_invalida(linha.cod_fonte, linha.cod_orgao, linha.cod_documento))
        por_doc = grupos.setdefault((linha.cod_orgao, linha.cod_documento), {})
        chave = (linha.cod_fonte, rubricas[linha.cod_natureza].seq_qualificador)
        por_doc[chave] = por_doc.get(chave, Decimal(0)) + Decimal(linha.val_documento)
    return dia, [(i, retratos[(i.cod_orgao, i.cod_documento)],
                  _abater_negativos(grupos.get((i.cod_orgao, i.cod_documento), {}))) for i in itens], linhas


def _abater_negativos(grupos: dict) -> dict:
    """Grupo (fonte, rubrica) com soma ≤ 0 é abatido dos positivos do mesmo
    documento, do maior para o menor: a soma das liberações é o valor do
    documento (revisão M1 da 45d — antes, o negativo de outra fonte se perdia
    e a liberação saía maior que o documento)."""
    deficit = -sum((v for v in grupos.values() if v < 0), Decimal(0))
    positivos = {k: v for k, v in grupos.items() if v > 0}
    for chave in sorted(positivos, key=lambda k: (-positivos[k], k)):
        if deficit <= 0:
            break
        abate = min(deficit, positivos[chave])
        positivos[chave] -= abate
        deficit -= abate
    return {k: v for k, v in positivos.items() if v > 0}


def aprovar(seq: int) -> object:
    """desembolso R49–R51: confere, gera as liberações confirmadas no livro e
    marca lote e documentos como liberados — numa transação. As fontes são
    resolvidas ANTES (o cadastro automático de fonte confirma por dentro)."""
    from ..models import AutorizacaoDesembolso
    from ..models.liberacao import EVENTO_CONFIRMACAO, EVENTO_CRIACAO, SITUACAO_CONFIRMADA
    from .fonte_recurso_service import obter_ou_criar_pendente
    from .liberacao_service import _evento

    pessoa = cod_pessoa_atual()
    _, plano_inicial, _linhas = _planejar_aprovacao(_lote_para_mudar(seq), pessoa)
    db.session.rollback()
    ano = relogio.hoje().year
    fontes = {}
    for _item, _r, grupos in plano_inicial:
        for codigo, _rubrica in grupos:
            if codigo not in fontes:
                fontes[codigo] = obter_ou_criar_pendente(codigo, ano).seq_fonte_recurso

    def operacao():
        lote = _lote_para_mudar(seq)
        dia, plano, linhas_posicao = _planejar_aprovacao(lote, pessoa)
        # desembolso R55: a trava é recalculada na aprovação, sem o próprio lote
        _aplicar_trava(lote, 'aprovacao', [(i.val_documento, i.cod_tipo_obrigacao) for i in _itens_valendo(lote)],
                       excluir_lote=lote.seq_lote_documento)
        hoje, referencia = relogio.hoje(), f"LOTE-{lote.seq_lote_documento}"
        for item, retrato, grupos in plano:
            for (codigo, seq_rubrica), valor in grupos.items():
                if codigo not in fontes:
                    raise ConflitoError(MSG_POSICAO_MUDOU)
                if valor <= 0:
                    continue
                liberacao = AutorizacaoDesembolso(
                    dat_liberacao=hoje, dat_prevista_desembolso=retrato.dat_programacao, cod_orgao=item.cod_orgao,
                    seq_qualificador=seq_rubrica, seq_fonte_recurso=fontes[codigo],
                    val_liberacao=valor.quantize(Decimal("0.01")),
                    dsc_liberacao=f"Lote {lote.seq_lote_documento} · documento {item.cod_orgao}/{item.cod_documento}"[:255],
                    cod_natureza_obrigacao='D' if item.cod_tipo_obrigacao == 'D' else 'O',
                    cod_situacao=SITUACAO_CONFIRMADA, ind_status='A', dat_inclusao=hoje, cod_pessoa_inclusao=pessoa,
                    seq_lote_documento_item=item.seq_lote_documento_item)
                db.session.add(liberacao)
                db.session.flush()
                _evento(liberacao, EVENTO_CRIACAO)
                _evento(liberacao, EVENTO_CONFIRMACAO, referencia_snapshot=referencia)
            item.cod_situacao = 'L'
            # a posição que a aprovação conferiu (o retrato bate com ela): é a
            # base do resumo (R67) e da remessa (R70), não a do registro
            item.dat_posicao = dia
            item.dat_alteracao, item.cod_pessoa_alteracao = hoje, pessoa
        lote.cod_situacao = 'L'
        lote.cod_pessoa_aprovacao, lote.dat_aprovacao = pessoa, relogio.agora()
        lote.dat_alteracao, lote.cod_pessoa_alteracao = hoje, pessoa
        for item in lote.itens:
            _marcar_vivo(item, lote)
        # desembolso R70 (CH-47b): a remessa é gravada na mesma transação
        from .remessa_service import gerar_na_aprovacao

        gerar_na_aprovacao(lote, plano, linhas_posicao)
        return lote

    aprovado = _gravar([], operacao)
    # desembolso R59 (CH-46b1): pagamentos que já citavam esses documentos
    # passam a ser apropriados sozinhos
    from .pagamento_service import sincronizar_documentos

    sincronizar_documentos([(i.cod_orgao, i.cod_documento) for i in _itens_valendo(aprovado)])
    return aprovado


def _liberacoes_do_item(item) -> list:
    from ..models import AutorizacaoDesembolso
    from ..models.liberacao import SITUACAO_CANCELADA

    return (AutorizacaoDesembolso.query.filter(AutorizacaoDesembolso.seq_lote_documento_item == item.seq_lote_documento_item,
                                   AutorizacaoDesembolso.ind_status == 'A', AutorizacaoDesembolso.cod_situacao != SITUACAO_CANCELADA).all())


def _pago(liberacoes) -> bool:
    from .liberacao_service import consumo_por_liberacao

    consumos = consumo_por_liberacao(l.seq_liberacao for l in liberacoes)
    return any(v > 0 for v in consumos.values())


def _cancelar(liberacoes, justificativa: str, pessoa) -> None:
    from ..models.liberacao import EVENTO_CANCELAMENTO, SITUACAO_CANCELADA
    from .liberacao_service import _evento

    for liberacao in liberacoes:
        liberacao.cod_situacao = SITUACAO_CANCELADA
        liberacao.dat_alteracao, liberacao.cod_pessoa_alteracao = relogio.hoje(), pessoa
        _evento(liberacao, EVENTO_CANCELAMENTO, justificativa=justificativa)


def _reduzir(liberacoes, consumos: dict, justificativa: str, pessoa) -> None:
    """Liberação parcialmente paga: o valor vai ao consumido e o evento de
    redução registra o retirado (desembolso R66)."""
    from ..models import LiberacaoEvento
    from ..models.liberacao import EVENTO_REDUCAO

    for liberacao in liberacoes:
        consumido = consumos[liberacao.seq_liberacao]
        retirado = (Decimal(liberacao.val_liberacao) - consumido).quantize(Decimal("0.01"))
        liberacao.val_liberacao = consumido.quantize(Decimal("0.01"))
        liberacao.dat_alteracao, liberacao.cod_pessoa_alteracao = relogio.hoje(), pessoa
        db.session.add(LiberacaoEvento(seq_liberacao=liberacao.seq_liberacao, cod_tipo_evento=EVENTO_REDUCAO,
                                       dsc_justificativa=justificativa, val_evento=retirado,
                                       dat_evento=relogio.hoje(), cod_pessoa_evento=pessoa))


def _justificativa(texto) -> str:
    texto = _texto_livre(texto)
    if not texto:
        raise RegraNegocioError(MSG_JUSTIFICATIVA)
    if len(texto) > MAX_JUSTIFICATIVA:
        raise RegraNegocioError(MSG_JUSTIFICATIVA_LONGA)
    return texto


def _remessa_ao_anular(lote) -> None:
    """desembolso R73 (CH-47b): linhas anuladas e agrupado refeito."""
    from .remessa_service import ao_anular

    db.session.flush()
    ao_anular(lote)


def anular(seq: int, justificativa) -> object:
    """desembolso R52: lote liberado inteiro, se nenhum documento foi pago."""
    texto = _texto_livre(justificativa)

    def operacao():
        lote = _lote_para_mudar(seq)
        if lote.cod_situacao != 'L':
            raise RegraNegocioError(MSG_SO_LIBERADO)
        motivo = _justificativa(texto)
        itens = _itens_valendo(lote)
        liberacoes = [l for i in itens for l in _liberacoes_do_item(i)]
        if _pago(liberacoes):
            raise RegraNegocioError(MSG_LOTE_PAGO)
        pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
        _cancelar(liberacoes, motivo, pessoa)
        for item in itens:
            item.cod_situacao = 'A'
            item.dat_alteracao, item.cod_pessoa_alteracao = hoje, pessoa
        lote.cod_situacao = 'A'
        lote.cod_pessoa_encerramento, lote.dat_encerramento = pessoa, relogio.agora()
        lote.dsc_justificativa_encerramento = motivo
        lote.dat_alteracao, lote.cod_pessoa_alteracao = hoje, pessoa
        for item in lote.itens:
            _marcar_vivo(item, lote)
        _remessa_ao_anular(lote)
        return lote

    return _gravar([], operacao)


def anular_documento(seq: int, orgao: int, documento: str, justificativa) -> object:
    """desembolso R52/R66: anula a parcela em aberto de um documento do lote
    liberado; todos anulados → lote anulado."""
    texto = _texto_livre(justificativa)

    def operacao():
        lote = _lote_para_mudar(seq)
        if lote.cod_situacao != 'L':
            raise RegraNegocioError(MSG_SO_LIBERADO)
        item = next((i for i in lote.itens if i.ind_status == 'A'
                     and (i.cod_orgao, i.cod_documento) == (orgao, documento)), None)
        if item is None:
            raise RegraNegocioError(MSG_NAO_PERTENCE)
        if item.cod_situacao == 'A':
            raise RegraNegocioError(msg_ja_anulado(orgao, eco(documento)))
        motivo = _justificativa(texto)
        liberacoes = _liberacoes_do_item(item)
        from .liberacao_service import consumo_por_liberacao

        consumos = consumo_por_liberacao(l.seq_liberacao for l in liberacoes)
        # desembolso R66 (CH-46d): anula a PARCELA EM ABERTO; recusa só sem ela
        aberto = sum((max(Decimal(l.val_liberacao) - consumos.get(l.seq_liberacao, Decimal(0)), Decimal(0))
                      for l in liberacoes), Decimal(0))
        if aberto <= 0:
            raise RegraNegocioError(msg_ja_pago(orgao, eco(documento)))
        pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
        _cancelar([l for l in liberacoes if consumos.get(l.seq_liberacao, Decimal(0)) <= 0], motivo, pessoa)
        _reduzir([l for l in liberacoes if 0 < consumos.get(l.seq_liberacao, Decimal(0)) < Decimal(l.val_liberacao)],
                 consumos, motivo, pessoa)
        item.cod_situacao = 'A'
        item.dat_alteracao, item.cod_pessoa_alteracao = hoje, pessoa
        if not _itens_valendo(lote):
            lote.cod_situacao = 'A'
            lote.cod_pessoa_encerramento, lote.dat_encerramento = pessoa, relogio.agora()
            lote.dsc_justificativa_encerramento = motivo
        lote.dat_alteracao, lote.cod_pessoa_alteracao = hoje, pessoa
        for i in lote.itens:
            _marcar_vivo(i, lote)
        _remessa_ao_anular(lote)
        return lote

    return _gravar([], operacao)


# ------------------------------------------------------------------ pago e a pagar (46c, desembolso R63)

def _liberacoes_de_lote(filtro_lotes=None, filtro_itens=None) -> list:
    """(seq_lote, seq_item, liberação) das liberações confirmadas geradas por lote."""
    from ..models import AutorizacaoDesembolso
    from ..models import LoteDocumentoItem as I
    from ..models.liberacao import SITUACAO_CONFIRMADA

    consulta = (db.session.query(I.seq_lote_documento, I.seq_lote_documento_item, AutorizacaoDesembolso)
                .join(AutorizacaoDesembolso, AutorizacaoDesembolso.seq_lote_documento_item == I.seq_lote_documento_item)
                .filter(AutorizacaoDesembolso.ind_status == 'A', AutorizacaoDesembolso.cod_situacao == SITUACAO_CONFIRMADA))
    if filtro_lotes is not None:
        consulta = consulta.filter(I.seq_lote_documento.in_(list(filtro_lotes) or [-1]))
    if filtro_itens is not None:
        consulta = consulta.filter(I.seq_lote_documento_item.in_(list(filtro_itens) or [-1]))
    return consulta.all()


def financeiro_por(chave: str, linhas: list) -> dict:
    """{lote ou item: (liberado, pago)} — `chave` 'lote' ou 'item'."""
    from .liberacao_service import consumo_por_liberacao

    consumos = consumo_por_liberacao(l.seq_liberacao for _lote, _item, l in linhas)
    saida: dict = {}
    for lote, item, liberacao in linhas:
        k = lote if chave == 'lote' else item
        liberado, pago = saida.get(k, (Decimal(0), Decimal(0)))
        saida[k] = (liberado + Decimal(liberacao.val_liberacao), pago + consumos.get(liberacao.seq_liberacao, Decimal(0)))
    return saida


def totais_do_mes(mes: str | None = None) -> SimpleNamespace:
    """Cartões da lista (R63): lotes pendentes de aprovação; liberado no mês
    (lotes aprovados no mês, líquido de anulações); liberado e ainda não pago."""
    from sqlalchemy import func

    from ..models import LoteDocumento as L
    from ..models import LoteDocumentoItem as I

    ano, numero_mes = _mes(mes)
    inicio = date(ano, numero_mes, 1)
    fim = date(ano + (numero_mes == 12), numero_mes % 12 + 1, 1)
    pendentes = (db.session.query(func.count(func.distinct(L.seq_lote_documento)),
                                  func.coalesce(func.sum(I.val_documento), 0))
                 .join(I, I.seq_lote_documento == L.seq_lote_documento)
                 .filter(L.cod_situacao == 'P', L.ind_status == 'A', I.ind_status == 'A', I.cod_situacao != 'A').one())
    from sqlalchemy import case

    from ..models import AutorizacaoDesembolso, PagamentoLiberacao
    from ..models.liberacao import APROPRIACAO, ESTORNO, SITUACAO_CONFIRMADA

    # agregado no banco (revisão M4 da CH-46c): nada de carregar o histórico
    de_lote = (AutorizacaoDesembolso.ind_status == 'A', AutorizacaoDesembolso.cod_situacao == SITUACAO_CONFIRMADA,
               AutorizacaoDesembolso.seq_lote_documento_item.isnot(None))
    liberado_mes = (db.session.query(func.coalesce(func.sum(AutorizacaoDesembolso.val_liberacao), 0))
                    .join(I, I.seq_lote_documento_item == AutorizacaoDesembolso.seq_lote_documento_item)
                    .join(L, L.seq_lote_documento == I.seq_lote_documento)
                    .filter(*de_lote, L.ind_status == 'A', L.dat_aprovacao >= inicio, L.dat_aprovacao < fim).scalar())
    liberado_total = db.session.query(func.coalesce(func.sum(AutorizacaoDesembolso.val_liberacao), 0)).filter(*de_lote).scalar()
    sinal = case((PagamentoLiberacao.cod_tipo_evento == APROPRIACAO, PagamentoLiberacao.val_apropriado),
                 (PagamentoLiberacao.cod_tipo_evento == ESTORNO, -PagamentoLiberacao.val_apropriado), else_=0)
    pago_total = (db.session.query(func.coalesce(func.sum(sinal), 0))
                  .join(AutorizacaoDesembolso, AutorizacaoDesembolso.seq_liberacao == PagamentoLiberacao.seq_liberacao)
                  .filter(*de_lote).scalar())
    return SimpleNamespace(
        pendentes_quantidade=pendentes[0] or 0, pendentes_valor=Decimal(str(pendentes[1] or 0)).quantize(Decimal("0.01")),
        liberado_mes=Decimal(str(liberado_mes or 0)).quantize(Decimal("0.01")),
        nao_pago=(Decimal(str(liberado_total or 0)) - Decimal(str(pago_total or 0))).quantize(Decimal("0.01")))


def pagamentos_dos_documentos(chaves) -> dict:
    """{(órgão, documento): [pagamentos com as devoluções]} em duas consultas
    (R63; revisão M1 da CH-46c — antes, consultas por documento e por pagamento)."""
    from ..models import DevolucaoPagamento as D
    from ..models import Pagamento as P

    chaves = list(chaves)
    pagamentos = []
    for inicio in range(0, len(chaves), 500):
        pagamentos += (P.query.filter(P.ind_status == 'A',
                                      tuple_(P.cod_orgao, P.cod_documento_origem).in_(chaves[inicio:inicio + 500]))
                       .order_by(P.dat_pagamento, P.seq_pagamento).all())
    numeros = sorted({(p.cod_orgao, p.cod_documento) for p in pagamentos if p.cod_documento})
    devolucoes: dict = {}
    for inicio in range(0, len(numeros), 500):
        for dv in (D.query.filter(D.ind_status == 'A',
                                  tuple_(D.cod_orgao, D.cod_documento_pagamento).in_(numeros[inicio:inicio + 500]))
                   .order_by(D.dat_devolucao)):
            devolucoes.setdefault((dv.cod_orgao, dv.cod_documento_pagamento), []).append(dv)
    saida: dict = {}
    for p in pagamentos:
        saida.setdefault((p.cod_orgao, p.cod_documento_origem), []).append(SimpleNamespace(
            numero=p.cod_documento or f"#{p.seq_pagamento}", data=p.dat_pagamento, valor=p.val_pagamento,
            cancelado=p.dat_cancelamento, devolucoes=devolucoes.get((p.cod_orgao, p.cod_documento), [])))
    return saida


def pagamentos_do_documento(orgao: int, documento: str) -> list:
    """Pagamentos que citam o documento, com as devoluções de cada um (R63)."""
    return pagamentos_dos_documentos([(orgao, documento)]).get((orgao, documento), [])
