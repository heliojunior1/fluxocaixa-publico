"""Consulta da fila de documentos a pagar (desembolso R32–R36, CH-44c).

O filtro roda no banco (a tela é renderizada no servidor e paginada): o filtro ESCOLHE O DOCUMENTO — basta um item casar — e o
documento entra inteiro (valor = soma de todos os itens ativos; retenção =
a maior, porque é repetida nos itens).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import and_, func, or_, tuple_

from ..models.base import db
from ..utils import relogio
from .validacao import RegraNegocioError

POR_PAGINA = 50
SEM_COMPETENCIA = 'SEM'

MSG_SEM_POSICAO = "Não há posição da fila de documentos importada."
MSG_PERIODO = "A data de início da programação não pode ser posterior à data de fim."
_COMPETENCIA = re.compile(r"^(\d{4})-(\d{2})$")


def eco(valor, limite: int = 30) -> str:
    """Valor recusado devolvido na mensagem, curto (a mensagem vai na sessão)."""
    texto = str(valor)
    return texto if len(texto) <= limite else texto[:limite] + '…'


def msg_competencia(valor) -> str:
    return f"Competência inválida: {eco(valor)}. Use AAAA-MM."


def msg_posicao_inexistente(dia: date) -> str:
    return f"Não há posição da fila de documentos em {dia:%d/%m/%Y}."


def msg_fora_da_fila(orgao, documento, dia: date) -> str:
    return f"O documento {orgao}/{documento} não está na fila de {dia:%d/%m/%Y}."


@dataclass
class Filtro:
    emissao_ate: date | None = None
    programacao_de: date | None = None
    programacao_ate: date | None = None
    competencias: list = field(default_factory=list)      # 'AAAA-MM' ou 'SEM'
    orgaos: list = field(default_factory=list)            # inteiros
    fontes: list = field(default_factory=list)
    classes: list = field(default_factory=list)
    tipo: str | None = None                              # O / D
    situacao: str | None = None                          # D / E
    natureza: str = ''
    credor: str = ''
    documento: str = ''
    outra_conta: bool = False                            # True: só os de outra conta

    @classmethod
    def padrao(cls, hoje: date) -> 'Filtro':
        """Valores iniciais da tela (spec da referência): emissão até hoje,
        programação do 1º do mês até hoje, situação disponível."""
        return cls(emissao_ate=hoje, programacao_de=hoje.replace(day=1), programacao_ate=hoje, situacao='D')


def _texto(valor) -> str:
    return '' if valor is None else str(valor).replace('\x00', '').strip()


def validar(filtro: Filtro) -> Filtro:
    if filtro.programacao_de and filtro.programacao_ate and filtro.programacao_de > filtro.programacao_ate:
        raise RegraNegocioError(MSG_PERIODO)
    competencias = []
    for valor in filtro.competencias:
        texto = _texto(valor).upper()
        if not texto:
            continue
        if texto != SEM_COMPETENCIA:
            casamento = _COMPETENCIA.match(texto)
            if not casamento or not 1 <= int(casamento.group(2)) <= 12:
                raise RegraNegocioError(msg_competencia(_texto(valor)))
        competencias.append(texto)
    filtro.competencias = competencias
    filtro.natureza = ''.join(c for c in _texto(filtro.natureza) if c.isascii() and c.isdigit())
    filtro.credor = _texto(filtro.credor)
    filtro.documento = _texto(filtro.documento)
    filtro.fontes = [f for f in (_texto(x) for x in filtro.fontes) if f]
    filtro.classes = [c for c in (_texto(x) for x in filtro.classes) if c]
    filtro.tipo = _texto(filtro.tipo).upper() or None
    filtro.situacao = _texto(filtro.situacao).upper() or None
    return filtro


def posicao_da_tela(posicao: date | None) -> date | None:
    """A posição pedida ou a última até hoje (posição vazia conta). Data
    pedida sem posição importada é recusada: fila vazia é posição zerada,
    não posição ausente (revisão M5)."""
    from ..models.documento_pagar import PosicaoDocumento
    from .documento_pagar_service import ultima_posicao

    if posicao is None:
        return ultima_posicao(relogio.hoje())
    if not db.session.query(PosicaoDocumento.query.filter(
            PosicaoDocumento.dat_posicao == posicao, PosicaoDocumento.ind_status == 'A').exists()).scalar():
        raise RegraNegocioError(msg_posicao_inexistente(posicao))
    return posicao


def _de_outra_conta(dia: date):
    """(órgão, documento) com algum item ativo de outra conta: o documento
    inteiro é de outra conta (revisão M1 — a marca é do documento)."""
    from ..models import DocumentoPagar as D

    return (db.session.query(D.cod_orgao, D.cod_documento)
            .filter(D.dat_posicao == dia, D.ind_status == 'A', D.ind_outra_conta == 'S'))


def _condicoes(filtro: Filtro, dia: date) -> list:
    from ..models import DocumentoPagar as D

    chave = tuple_(D.cod_orgao, D.cod_documento)
    outra = chave.in_(_de_outra_conta(dia))
    condicoes = [D.dat_posicao == dia, D.ind_status == 'A', outra if filtro.outra_conta else ~outra]
    if filtro.emissao_ate:
        condicoes.append(D.dat_emissao <= filtro.emissao_ate)
    if filtro.programacao_de:
        condicoes.append(D.dat_programacao >= filtro.programacao_de)
    if filtro.programacao_ate:
        condicoes.append(D.dat_programacao <= filtro.programacao_ate)
    if filtro.competencias:
        partes = []
        for comp in filtro.competencias:
            if comp == SEM_COMPETENCIA:
                partes.append(or_(D.num_ano_competencia.is_(None), D.num_mes_competencia.is_(None)))
            else:
                ano, mes = comp.split('-')
                partes.append(and_(D.num_ano_competencia == int(ano), D.num_mes_competencia == int(mes)))
        condicoes.append(or_(*partes))
    if filtro.orgaos:
        condicoes.append(D.cod_orgao.in_(filtro.orgaos))
    if filtro.fontes:
        condicoes.append(D.cod_fonte.in_(filtro.fontes))
    if filtro.classes:
        condicoes.append(D.dsc_classe_obrigacao.in_(filtro.classes))
    if filtro.tipo:
        condicoes.append(D.cod_tipo_obrigacao == filtro.tipo)
    if filtro.situacao:
        condicoes.append(D.cod_situacao == filtro.situacao)
    if filtro.natureza:
        condicoes.append(D.cod_natureza.like(f"{filtro.natureza}%"))
    if filtro.credor:   # código EXATO: "contém" casaria um código de órgão dentro de um CNPJ
        condicoes.append(func.upper(D.cod_credor) == filtro.credor.upper())
    if filtro.documento:
        termo = filtro.documento.upper().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        condicoes.append(func.upper(D.cod_documento).like(f"%{termo}%", escape='\\'))
    return condicoes


@dataclass
class Pagina:
    posicao: date | None
    documentos: list
    quantidade: int
    total: Decimal
    pagina: int
    paginas: int


def consultar(filtro: Filtro, posicao: date | None = None, pagina: int = 1) -> Pagina:
    """Documentos da fila (um por linha) que casam com o filtro."""
    from ..models import DocumentoPagar as D

    dia = posicao_da_tela(posicao)
    if dia is None:
        return Pagina(None, [], 0, Decimal(0), 1, 1)
    validar(filtro)
    escolhidos = (db.session.query(D.cod_orgao, D.cod_documento).filter(*_condicoes(filtro, dia)).distinct()
                  .subquery())
    base = (db.session.query(
                D.cod_orgao.label('cod_orgao'), D.cod_documento.label('cod_documento'),
                func.sum(D.val_documento).label('valor'), func.max(D.val_retencao).label('retencao'),
                func.min(D.dat_emissao).label('emissao'), func.min(D.dat_programacao).label('programacao'),
                func.count().label('itens'))
            .filter(D.dat_posicao == dia, D.ind_status == 'A',
                    tuple_(D.cod_orgao, D.cod_documento).in_(db.session.query(escolhidos.c.cod_orgao,
                                                                              escolhidos.c.cod_documento)))
            .group_by(D.cod_orgao, D.cod_documento))
    linhas = base.subquery()
    quantidade, total = db.session.query(func.count(), func.coalesce(func.sum(linhas.c.valor), 0)).one()
    paginas = max(1, -(-quantidade // POR_PAGINA))
    pagina = min(max(1, pagina), paginas)
    agregados = (db.session.query(linhas).order_by(linhas.c.programacao, linhas.c.cod_documento, linhas.c.cod_orgao)
                 .limit(POR_PAGINA).offset((pagina - 1) * POR_PAGINA).all())
    return Pagina(dia, _com_primeiro_item(dia, agregados), quantidade,
                  Decimal(str(total)).quantize(Decimal('0.01')), pagina, paginas)


_ORDEM_ITENS = ('cod_fonte', 'cod_natureza', 'cod_complemento', 'cod_credor')


def _com_primeiro_item(dia: date, agregados: list) -> list:
    """Credor, situação e classe do PRIMEIRO item (design D2), na mesma
    ordem do detalhe — não o mínimo de cada coluna, que misturaria o código
    de um credor com o nome de outro (revisão M4)."""
    from ..models import DocumentoPagar as D

    if not agregados:
        return []
    chaves = [(a.cod_orgao, a.cod_documento) for a in agregados]
    primeiros: dict = {}
    com_erro: set = set()
    for item in (D.query.filter(D.dat_posicao == dia, D.ind_status == 'A',
                                tuple_(D.cod_orgao, D.cod_documento).in_(chaves))
                 .order_by(*(getattr(D, c) for c in _ORDEM_ITENS))):
        primeiros.setdefault((item.cod_orgao, item.cod_documento), item)
        if item.cod_situacao == 'E':   # erro de execução em qualquer item: sem seleção (R44)
            com_erro.add((item.cod_orgao, item.cod_documento))
    saida = []
    for a in agregados:
        p = primeiros[(a.cod_orgao, a.cod_documento)]
        saida.append(SimpleNamespace(**a._asdict(), cod_credor=p.cod_credor, nom_credor=p.nom_credor,
                                     classe=p.dsc_classe_obrigacao, tipo=p.cod_tipo_obrigacao,
                                     situacao=p.cod_situacao,
                                     erro_execucao=(a.cod_orgao, a.cod_documento) in com_erro))
    return saida


MAX_CHAVES = 5000


def chaves(filtro: Filtro, posicao: date | None = None) -> list:
    """Todos os documentos filtrados (sem paginar) com valor e erro de
    execução — para "selecionar todas as filtradas" (desembolso R39)."""
    from ..models import DocumentoPagar as D

    dia = posicao_da_tela(posicao)
    if dia is None:
        return []
    validar(filtro)
    escolhidos = (db.session.query(D.cod_orgao, D.cod_documento).filter(*_condicoes(filtro, dia)).distinct()
                  .subquery())
    linhas = (db.session.query(D.cod_orgao, D.cod_documento, func.sum(D.val_documento),
                               func.max(func.coalesce(D.cod_situacao, '')))
              .filter(D.dat_posicao == dia, D.ind_status == 'A',
                      tuple_(D.cod_orgao, D.cod_documento).in_(db.session.query(escolhidos.c.cod_orgao,
                                                                                escolhidos.c.cod_documento)))
              .group_by(D.cod_orgao, D.cod_documento)
              .order_by(func.min(D.dat_programacao), D.cod_documento, D.cod_orgao).limit(MAX_CHAVES).all())
    # tipo do PRIMEIRO item (o do retrato e da página), para a barra da trava
    # (revisão M3)
    tipos: dict = {}
    for orgao, documento, tipo in (db.session.query(D.cod_orgao, D.cod_documento, D.cod_tipo_obrigacao)
                                   .filter(D.dat_posicao == dia, D.ind_status == 'A')
                                   .order_by(*(getattr(D, c) for c in _ORDEM_ITENS))):
        tipos.setdefault((orgao, documento), tipo)
    return [(o, d, Decimal(str(v)).quantize(Decimal('0.01')), situacao == 'E', tipos.get((o, d), 'O'))
            for o, d, v, situacao in linhas]


def selecionavel(documento) -> bool:
    """Pode entrar em lote pela fila: sem erro de execução e com valor
    positivo (desembolso R40; revisão M5)."""
    return not documento.erro_execucao and documento.valor > 0


def opcoes(posicao: date | None = None) -> dict:
    """Opções dos filtros vindas da posição inteira, sem filtro aplicado."""
    from ..models import DocumentoPagar as D
    from ..models import Orgao

    dia = posicao_da_tela(posicao)
    vazio = {'orgaos': [], 'fontes': [], 'competencias': [], 'classes': [], 'credores': []}
    if dia is None:
        return vazio
    ativos = (D.dat_posicao == dia, D.ind_status == 'A')
    orgaos = (db.session.query(D.cod_orgao, Orgao.nom_orgao).join(Orgao, Orgao.cod_orgao == D.cod_orgao)
              .filter(*ativos).distinct().order_by(D.cod_orgao).all())
    competencias = (db.session.query(D.num_ano_competencia, D.num_mes_competencia).filter(*ativos).distinct().all())
    com = sorted({(a, m) for a, m in competencias if a and m}, reverse=True)
    rotulos = [(f"{a:04d}-{m:02d}", f"{m:02d}/{a:04d}") for a, m in com]
    if any(not (a and m) for a, m in competencias):
        rotulos.append((SEM_COMPETENCIA, "Sem competência"))
    credores = (db.session.query(D.cod_credor, func.max(D.nom_credor)).filter(*ativos, D.cod_credor != '')
                .group_by(D.cod_credor).all())
    credores.sort(key=lambda c: (c[1] is None, (c[1] or '').lower(), c[0]))
    return {
        'orgaos': [(c, f"{c} - {n}") for c, n in orgaos],
        'fontes': [f for (f,) in db.session.query(D.cod_fonte).filter(*ativos, D.cod_fonte != '').distinct()
                   .order_by(D.cod_fonte)],
        'competencias': rotulos,
        'classes': [c for (c,) in db.session.query(D.dsc_classe_obrigacao).filter(*ativos).distinct()
                    .order_by(D.dsc_classe_obrigacao)],
        'credores': [(c, f"{c} - {n}" if n else c) for c, n in credores],
    }


def natureza_com_pontos(natureza: str) -> str:
    """'339039' → '3.3.90.39'; o que passar de 6 dígitos vai no fim."""
    if not natureza or len(natureza) < 6:
        return natureza or ''
    partes = [natureza[0], natureza[1], natureza[2:4], natureza[4:6]]
    if len(natureza) > 6:
        partes.append(natureza[6:])
    return '.'.join(partes)


def detalhe(orgao: int, documento: str, posicao: date | None = None) -> dict:
    from ..models import DocumentoPagar as D

    dia = posicao_da_tela(posicao)
    if dia is None:
        raise RegraNegocioError(MSG_SEM_POSICAO)
    itens = (D.query.filter(D.dat_posicao == dia, D.ind_status == 'A', D.cod_orgao == orgao,
                            D.cod_documento == documento)
             .order_by(*(getattr(D, c) for c in _ORDEM_ITENS)).all())
    if not itens:
        raise RegraNegocioError(msg_fora_da_fila(orgao, documento, dia))
    primeiro = itens[0]
    return {
        'posicao': dia, 'cod_orgao': orgao, 'cod_documento': documento, 'cod_credor': primeiro.cod_credor,
        'nom_credor': primeiro.nom_credor, 'emissao': min(i.dat_emissao for i in itens),
        'programacao': min(i.dat_programacao for i in itens), 'situacao': primeiro.cod_situacao,
        'classe': primeiro.dsc_classe_obrigacao, 'tipo': primeiro.cod_tipo_obrigacao,
        'outra_conta': any(i.ind_outra_conta == 'S' for i in itens),   # marca do documento (M1)
        'valor': sum((i.val_documento for i in itens), Decimal(0)),
        'retencao': max(i.val_retencao for i in itens),
        'itens': [{'fonte': i.cod_fonte, 'natureza': natureza_com_pontos(i.cod_natureza),
                   'complemento': i.cod_complemento, 'descricao': i.dsc_item, 'valor': i.val_documento,
                   'retencao': i.val_retencao} for i in itens],
    }


def outra_conta(posicao: date | None = None) -> tuple:
    """(posição, [(órgão, banco, agência, conta, quantidade de documentos, valor)]).
    Entram todos os itens dos documentos de outra conta, pela conta de cada
    item: o total da lista é o desses documentos (revisão M1)."""
    from ..models import DocumentoPagar as D

    dia = posicao_da_tela(posicao)
    if dia is None:
        return None, []
    linhas = (db.session.query(D.cod_orgao, D.cod_banco, D.num_agencia, D.num_conta,
                               func.count(func.distinct(D.cod_documento)), func.sum(D.val_documento))
              .filter(D.dat_posicao == dia, D.ind_status == 'A',
                      tuple_(D.cod_orgao, D.cod_documento).in_(_de_outra_conta(dia)))
              .group_by(D.cod_orgao, D.cod_banco, D.num_agencia, D.num_conta)
              .order_by(D.cod_orgao, D.cod_banco, D.num_agencia, D.num_conta).all())
    return dia, [tuple(l[:5]) + (Decimal(str(l[5])).quantize(Decimal('0.01')),) for l in linhas]
