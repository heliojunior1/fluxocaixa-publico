"""Processamento da staging em lançamentos (spec automacao-lancamentos R12–R15).

Fecha o circuito: linha PENDENTE → lançamento com origem `Automático`.

**Sem bookmark, sem janela, sem cold start.** A linha pendente É o marco, e é
exato. A F4.1 construiu status por linha, indexado; varrer por janela de data
não serviria (a data contábil RETROAGE; o marco tem de ser monotônico).
"""
import json
import time
import logging
from collections import defaultdict
from decimal import Decimal

from ..auth.contexto import cod_pessoa_atual
from ..models import (
    EtlStaging,
    ClassificacaoRodada,
    FonteExtracao,
    Movimento,
    Classificacao,
)
from ..models.base import db
from ..models.etl_staging import STATUS_ERRO as STATUS_ERRO_LINHA
from ..models.etl_staging import STATUS_PENDENTE
from ..models.execucao_mapeamento import (
    DISPARO_MANUAL,
    LIMITE_DETALHE_ERROS,
    STATUS_ERRO,
    STATUS_PARCIAL,
    STATUS_SEM_DADOS,
    STATUS_SUCESSO,
    TIPO_INCREMENTAL,
    TIPO_LIMPEZA,
    TIPO_RECONSTRUCAO,
    TIPO_RECUPERACAO,
)
from ..models.item_mapeamento import INVERSAO_SIM
from ..models.lancamento import TIPO_CREDITO, TIPO_DEBITO
from ..models.reconstrucao_exercicio import (
    RECONSTRUCAO_CONCLUIDA,
    RECONSTRUCAO_EM_EXECUCAO,
    RECONSTRUCAO_ERRO,
)
from . import staging_service
from .dominio_lancamento import ORIGEM_AUTOMATICO, resolver_origem
from .regra import traduzir_regra
from .validacao import RegraNegocioError
from ..utils import relogio

logger = logging.getLogger(__name__)


def _linhas_candidatas(mapeamento):
    """Linhas PENDENTES do sistema de origem + ano do mapeamento, com valor ≠ 0.

    Mesmo join do preview (F4.2): o recorte é a chave do cabeçalho.

    Defesa em profundidade (R12): linha que JÁ possui lançamento ativo
    referenciando-a não é candidata, ainda que esteja pendente — estado que só
    aparece se uma janela se abrir por fora da transação única (restore
    parcial, escrita manual no banco). A transação resolve o defeito; este
    filtro faz a duplicação exigir dois erros independentes, não um.
    """
    ja_lancada = (db.session.query(Movimento.seq_lancamento)
                  .filter(Movimento.seq_etl_staging == EtlStaging.seq_etl_staging)
                  .filter(Movimento.ind_status == 'A')
                  .exists())
    return (EtlStaging.query
            .join(FonteExtracao,
                  FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
            .filter(FonteExtracao.seq_sistema_origem == mapeamento.seq_sistema_origem)
            .filter(EtlStaging.num_ano_exercicio == mapeamento.num_ano_exercicio)
            .filter(EtlStaging.ind_status_processamento == STATUS_PENDENTE)
            .filter(EtlStaging.val_referencia != 0)
            .filter(~ja_lancada))


def _itens_ativos(mapeamento):
    return [i for i in mapeamento.itens if i.ind_status == 'A']


def _casamentos(mapeamento, itens) -> dict:
    """`{seq_etl_staging: [item, ...]}` — o filtro pesado fica no banco.

    Uma consulta por item (o predicado é expressão SQLAlchemy da F4.2); a
    decisão por linha fica em Python, testável.
    """
    from .regra.filtros import carregar_filtros
    from .regra.substituicao import carregar_termos

    por_linha = defaultdict(list)
    filtros, termos = carregar_filtros(), carregar_termos()  # uma vez por mapeamento
    for item in itens:
        predicado = traduzir_regra(item.txt_regra, filtros, termos)
        for (seq,) in (_linhas_candidatas(mapeamento)
                       .filter(predicado)
                       .with_entities(EtlStaging.seq_etl_staging).all()):
            por_linha[seq].append(item)
    return por_linha


SEM_CONTA_UNICA = "Nenhuma conta bancária ativa do tipo Conta Única cadastrada."


def mensagem_mais_de_uma_conta_unica(contas) -> str:
    return ("Há mais de uma conta bancária ativa do tipo Conta Única: "
            + ", ".join(c.display() for c in contas) + ".")


def _norm(valor) -> str:
    """Chave de comparação de banco/agência/conta: só os dígitos, sem zeros à
    esquerda (coluna numérica na origem perde o zero; '12345-6' = '123456';
    '991001.0' de coluna float vira '991001'). Sem dígitos, o texto aparado."""
    texto = str(valor or "").strip()
    if texto.endswith(".0"):
        texto = texto[:-2]
    digitos = "".join(ch for ch in texto if ch.isdigit())
    return digitos.lstrip("0") or ("0" if digitos else texto.upper())


class _ContaDeDestino:
    """Conta do lançamento automático (automacao-lancamentos R46/R48),
    resolvida por linha, nesta ordem: conta trazida pela LINHA (banco, agência e
    conta na staging) → conta configurada na FONTE da linha → a ÚNICA conta
    ativa do tipo Conta Única. Na referência só existe o segundo nível (o
    documento de origem não traz a conta); a conta na fonte é do público.

    A Conta Única é resolvida no máximo uma vez por execução, e só quando
    alguma linha cai nela: zero ou mais de uma recusa o processamento inteiro
    (`RegraNegocioError` dentro da transação única → rollback, linhas seguem
    pendentes).
    """

    def __init__(self):
        self._por_fonte = {}
        self._conta_unica = None
        self._por_chave = None  # contas por chave normalizada (uma leitura)

    def _da_fonte(self, seq_fonte):
        if seq_fonte not in self._por_fonte:
            fonte = db.session.get(FonteExtracao, seq_fonte)
            self._por_fonte[seq_fonte] = fonte.conta_destino if fonte else None
        return self._por_fonte[seq_fonte]

    def _unica(self):
        if self._conta_unica is None:
            from .classificacao_conta_service import contas_ativas_do_tipo

            contas = contas_ativas_do_tipo("CONTA_UNICA")
            if not contas:
                raise RegraNegocioError(SEM_CONTA_UNICA)
            if len(contas) > 1:
                raise RegraNegocioError(mensagem_mais_de_uma_conta_unica(contas))
            self._conta_unica = contas[0]
        return self._conta_unica

    def _da_linha(self, linha):
        """`(conta, erro)`: sem agência/conta na linha desce de nível; trazida
        e não cadastrada é ERRO da linha (descer gravaria na conta errada em
        silêncio)."""
        from ..models import DomicilioBancario

        if not (linha.num_agencia and linha.num_conta):
            return None, None
        if self._por_chave is None:
            self._por_chave = {}
            for c in DomicilioBancario.query.all():
                self._por_chave.setdefault((_norm(c.num_agencia), _norm(c.num_conta)), []).append(c)
        contas = self._por_chave.get((_norm(linha.num_agencia), _norm(linha.num_conta)), [])
        if linha.cod_banco:
            contas = [c for c in contas if _norm(c.cod_banco) == _norm(linha.cod_banco)]
        rotulo = "/".join(p for p in (linha.cod_banco, linha.num_agencia, linha.num_conta) if p)
        if not contas:
            return None, f"Conta bancária {rotulo} da linha não está cadastrada."
        if len(contas) > 1:
            return None, (f"Conta bancária {rotulo} da linha é ambígua: informe o banco "
                          "no layout da fonte.")
        return contas[0], None

    def para(self, linha) -> tuple[int | None, str | None]:
        """`(seq_conta, erro_da_linha)`."""
        from .conta_bancaria_service import exigir_conta_aceita

        conta, erro = self._da_linha(linha)
        if erro:
            return None, erro
        conta = conta or self._da_fonte(linha.seq_fonte_extracao) or self._unica()
        try:  # conta inativa vale até a véspera (cadastros-nucleo R34)
            exigir_conta_aceita(conta, linha.dat_referencia)
        except RegraNegocioError as exc:
            return None, exc.mensagem
        return conta.seq_conta, None


def _gravar_lancamento(linha, item, mapeamento, cod_origem, pessoa, seq_conta=None,
                       anulacoes=None):
    """Grava o lançamento derivando o tipo do SINAL do valor efetivo (R10).

    A inversão do item é aplicada ANTES da derivação — assim a flag segue com
    a função de corrigir a convenção da origem, e o sinal resultante é que
    decide crédito/débito. Diferente da porta manual, aqui não há usuário para
    avisar: a staging traz o valor já assinado pelo `CASE` contábil da fonte.

    Consequência deliberada: um estorno (valor efetivo negativo) sob um
    item de rubrica de RECEITA vira 'D' — reversão de crédito é débito — e
    continua no qualificador de receita do item, netando corretamente na
    árvore. O "tipo esperado" do antigo `ind_tipo` morreu com o change
    mapeamento-sem-dimensao-receita-despesa: só o sinal decide.
    """
    valor = Decimal(linha.val_referencia)
    if item.ind_inversao_sinal == INVERSAO_SIM:
        # aplicada IGUALMENTE a receita e despesa
        valor = -valor

    # Fonte de recursos (R17): dimensão OPCIONAL estampada do json_atributos —
    # ausente/não parseável = sem fonte, nunca erro de linha. Import tardio
    # (fonte_recurso_service importa validacao, sem ciclo com este módulo).
    from .fonte_recurso_service import resolver_fonte_de_atributos

    seq_fonte = resolver_fonte_de_atributos(
        linha.json_atributos, linha.num_ano_exercicio or linha.dat_referencia.year)
    anulacao = (anulacoes or {}).get(linha.cod_documento) if linha.cod_documento else None

    db.session.add(Movimento(
        dat_lancamento=linha.dat_referencia,
        seq_qualificador=item.seq_qualificador,
        val_lancamento=abs(valor).quantize(Decimal("0.01")),
        cod_tipo_lancamento=TIPO_CREDITO if valor >= 0 else TIPO_DEBITO,
        cod_origem_lancamento=cod_origem,
        seq_etl_staging=linha.seq_etl_staging,   # a âncora (R12)
        seq_fonte_recurso=seq_fonte,
        seq_conta=seq_conta,
        # anulação registrada do documento (automacao R54): nasce marcado
        cod_documento_anulacao=anulacao[0] if anulacao else None,
        dat_cancelamento=anulacao[1] if anulacao else None,
        cod_pessoa_inclusao=pessoa,
        ind_status='A',
    ))


def _fora_do_exercicio(item, mapeamento) -> str | None:
    """Item cuja rubrica não é do exercício do mapeamento (automacao R20) —
    dado anterior à regra R19; com o ano tendo plano próprio, a linha vira
    erro explícito, nunca lançamento na rubrica de outro ano."""
    from .qualificador_service import validar_qualificador_do_exercicio

    try:
        validar_qualificador_do_exercicio(item.qualificador, mapeamento.num_ano_exercicio)
    except RegraNegocioError as exc:
        return f"item do mapeamento aponta rubrica de outro exercício: {exc.mensagem}"
    return None


def _classificar_linhas(mapeamento, itens) -> tuple[int, list, list, list]:
    """`(gerados, seqs_ok, erros, detalhe)`.

    - 1 item  → lançamento
    - 2+ itens → erro explícito na linha (classificação dá UM destino)
    - 0 itens  → segue pendente (outro mapeamento pode ser o dono)
    """
    por_linha = _casamentos(mapeamento, itens)
    if not por_linha:
        return 0, [], [], []

    linhas = {l.seq_etl_staging: l for l in
              _linhas_candidatas(mapeamento)
              .filter(EtlStaging.seq_etl_staging.in_(list(por_linha))).all()}

    cod_origem = resolver_origem(ORIGEM_AUTOMATICO).cod_origem_lancamento
    pessoa = cod_pessoa_atual()
    contas = _ContaDeDestino()
    from .anulacao_service import anulacoes_do_escopo

    anulacoes = anulacoes_do_escopo(mapeamento.seq_sistema_origem, mapeamento.num_ano_exercicio)

    gerados, seqs_ok, erros, detalhe = 0, [], [], []
    for seq, casados in por_linha.items():
        linha = linhas.get(seq)
        if linha is None:  # pragma: no cover - corrida improvável
            continue
        fora = _fora_do_exercicio(casados[0], mapeamento) if len(casados) == 1 else None
        if fora:
            erros.append((seq, fora))
            detalhe.append({"linha": seq, "mensagem": fora})
            continue
        if len(casados) > 1:
            quals = ', '.join(sorted(
                i.qualificador.num_qualificador for i in casados))
            mensagem = (f"linha casa com {len(casados)} itens do mapeamento "
                        f"(qualificadores {quals}) — as regras devem ser "
                        f"mutuamente exclusivas")
            erros.append((seq, mensagem))
            detalhe.append({"linha": seq, "mensagem": mensagem})
            continue
        seq_conta, erro_conta = contas.para(linha)
        if erro_conta:
            erros.append((seq, erro_conta))
            detalhe.append({"linha": seq, "mensagem": erro_conta})
            continue
        _gravar_lancamento(linha, casados[0], mapeamento, cod_origem, pessoa, seq_conta,
                           anulacoes)
        seqs_ok.append(seq)
        gerados += 1

    db.session.flush()
    return gerados, seqs_ok, erros, detalhe


def _itens_sujos(itens):
    """Sujo := sem marco de execução — nunca processado, ou processado numa
    forma que já não é a atual (`alterar_mapeamento` zera o marco quando o
    conteúdo muda).

    Deliberadamente NÃO compara `dat_alteracao > dat_ultima_execucao`: as
    colunas são `Date` — editar
    a regra e processar no mesmo dia jamais acusaria sujeira.
    """
    return [i for i in itens if i.dat_ultima_execucao is None]


def _resync(item, cod_origem, mapeamento) -> int:
    """Remove os lançamentos do item e devolve à staging EXATAMENTE as linhas
    que os originaram. Devolve quantos foram removidos.

    É aqui que a FK (R12) paga: só as linhas do item sujo voltam, não o ano
    inteiro. Apaga (não inativa) — ver design D5: é linha de máquina,
    reproduzível a partir da staging, e inativar acumularia lixo que todo
    relatório teria de filtrar para sempre.

    O escopo é o do MAPEAMENTO dono do item (R14): qualificador + ano de
    exercício + sistema de origem, via join com a staging e a fonte. O mesmo
    qualificador-folha é destino de itens em mapeamentos de exercícios
    diferentes no uso normal (um mapeamento por ano) — sem o recorte, o resync
    de um item de um exercício apagaria os lançamentos dos outros, que este
    mapeamento não é capaz de regerar. O inner join com a staging já garante
    a FK não-nula.
    """
    lancamentos = (Movimento.query
                   .join(EtlStaging,
                         EtlStaging.seq_etl_staging == Movimento.seq_etl_staging)
                   .join(FonteExtracao,
                         FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
                   .filter(Movimento.seq_qualificador == item.seq_qualificador)
                   .filter(Movimento.cod_origem_lancamento == cod_origem)
                   .filter(EtlStaging.num_ano_exercicio == mapeamento.num_ano_exercicio)
                   .filter(FonteExtracao.seq_sistema_origem
                           == mapeamento.seq_sistema_origem)
                   .all())
    if not lancamentos:
        return 0

    seqs = {l.seq_etl_staging for l in lancamentos}
    for lancamento in lancamentos:
        db.session.delete(lancamento)
    db.session.flush()

    for linha in EtlStaging.query.filter(
            EtlStaging.seq_etl_staging.in_(list(seqs))).all():
        linha.ind_status_processamento = STATUS_PENDENTE
        linha.dsc_erro = None
    db.session.flush()
    return len(lancamentos)


_FATIA_IN = 10_000

MENSAGEM_LIMPEZA = ("Lançamentos automáticos de qualificador sem item ativo no "
                    "mapeamento ativo removidos.")


def _orfaos(ano: int, seq_sistema_origem: int, cod_origem, qualificadores_com_item: set):
    """Lançamentos AUTOMÁTICOS (com linha da staging) do escopo (exercício +
    sistema de origem) cujo qualificador não tem item ativo em mapeamento ativo
    do escopo — inclusive os inativos."""
    consulta = (Movimento.query
                .join(EtlStaging, EtlStaging.seq_etl_staging == Movimento.seq_etl_staging)
                .join(FonteExtracao,
                      FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
                .filter(Movimento.cod_origem_lancamento == cod_origem)
                .filter(EtlStaging.num_ano_exercicio == ano)
                .filter(FonteExtracao.seq_sistema_origem == seq_sistema_origem))
    if qualificadores_com_item:
        consulta = consulta.filter(Movimento.seq_qualificador.notin_(qualificadores_com_item))
    return consulta.all()


def _limpar_orfaos(ano, seq_sistema_origem, cod_origem, qualificadores_com_item,
                   seq_mapeamento, disparo) -> int:
    """Apaga os órfãos e devolve as linhas da staging a PENDENTE (sem isso um
    item reativado ou novo nunca reencontraria as linhas — o modelo do público
    marca a linha; a referência reconstrói o ano). Grava uma execução LIMPEZA
    por qualificador, na MESMA transação de quem chama."""
    lancamentos = _orfaos(ano, seq_sistema_origem, cod_origem, qualificadores_com_item)
    if not lancamentos:
        return 0
    por_qualificador = defaultdict(int)
    seqs = set()
    for lancamento in lancamentos:
        por_qualificador[lancamento.seq_qualificador] += 1
        seqs.add(lancamento.seq_etl_staging)
        db.session.delete(lancamento)
    db.session.flush()
    # em fatias: o escopo inteiro pode passar do limite de variáveis do SQLite
    lista = sorted(seqs)
    for inicio in range(0, len(lista), _FATIA_IN):
        (EtlStaging.query
         .filter(EtlStaging.seq_etl_staging.in_(lista[inicio:inicio + _FATIA_IN]))
         .update({EtlStaging.ind_status_processamento: STATUS_PENDENTE,
                  EtlStaging.dsc_erro: None}, synchronize_session=False))
    agora = relogio.agora()
    for seq_qualificador, quantidade in sorted(por_qualificador.items()):
        db.session.add(ClassificacaoRodada(
            seq_mapeamento=seq_mapeamento, cod_tipo_execucao=TIPO_LIMPEZA,
            num_ano_exercicio=ano,
            seq_qualificador=seq_qualificador, dat_inicio_execucao=agora,
            num_duracao_segundos=0, cod_disparo=disparo, cod_status=STATUS_SUCESSO,
            qtd_lancamentos_removidos=quantidade, txt_detalhe_erros=MENSAGEM_LIMPEZA,
            cod_pessoa_inclusao=cod_pessoa_atual()))
    db.session.flush()
    return len(lancamentos)


def _lancamentos_do_escopo(ano: int, seq_sistema_origem: int, cod_origem):
    return (Movimento.query
            .join(EtlStaging, EtlStaging.seq_etl_staging == Movimento.seq_etl_staging)
            .join(FonteExtracao,
                  FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
            .filter(Movimento.cod_origem_lancamento == cod_origem,
                    EtlStaging.num_ano_exercicio == ano,
                    FonteExtracao.seq_sistema_origem == seq_sistema_origem))


def _linhas_do_escopo(ano: int, seq_sistema_origem: int):
    return (EtlStaging.query
            .join(FonteExtracao,
                  FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
            .filter(EtlStaging.num_ano_exercicio == ano,
                    FonteExtracao.seq_sistema_origem == seq_sistema_origem))


def _zerar_escopo(ano: int, seq_sistema_origem: int, cod_origem) -> int:
    """Reconstrução (R52): apaga os automáticos do escopo (ativos ou não) e
    devolve TODAS as linhas da staging do escopo a pendente (inclusive as em
    erro e as já processadas). Manual e importado nunca são tocados."""
    lancamentos = _lancamentos_do_escopo(ano, seq_sistema_origem, cod_origem).all()
    for lancamento in lancamentos:
        db.session.delete(lancamento)
    db.session.flush()
    seqs = [seq for (seq,) in _linhas_do_escopo(ano, seq_sistema_origem)
            .with_entities(EtlStaging.seq_etl_staging).all()]
    for inicio in range(0, len(seqs), _FATIA_IN):
        (EtlStaging.query.filter(EtlStaging.seq_etl_staging.in_(seqs[inicio:inicio + _FATIA_IN]))
         .update({EtlStaging.ind_status_processamento: STATUS_PENDENTE,
                  EtlStaging.dsc_erro: None}, synchronize_session=False))
    db.session.flush()
    return len(lancamentos)


MENSAGEM_RECONSTRUCAO = ("A reconstrução de {ano} apaga {n} lançamento(s) automático(s) e os "
                         "refaz a partir de {linhas} linha(s) da staging. Lançamentos manuais e "
                         "importados não são tocados. Confirme a reconstrução.")


def _escopos_da_reconstrucao(ano: int) -> tuple[set, set]:
    """`(a_refazer, so_remover)`: sistemas com mapeamento ATIVO no ano (refeitos)
    e sistemas com mapeamento só inativo no ano (só limpos — sem mapeamento
    nenhum a limpeza não alcança)."""
    ativos = {m.seq_sistema_origem for m in Classificacao.query.filter_by(
        num_ano_exercicio=ano, ind_status='A').all()}
    com_mapeamento = {m.seq_sistema_origem for m in Classificacao.query.filter_by(
        num_ano_exercicio=ano).all()}
    return ativos, com_mapeamento - ativos


def impacto_reconstrucao(ano: int) -> dict:
    """Prévia (sem gravar) da reconstrução do exercício (R52). `lancamentos_
    automaticos` é TUDO o que será apagado (ativos e inativos); `so_remover`, a
    parte de sistemas sem mapeamento ativo (não é refeita); `linhas_staging`,
    as linhas (valor ≠ 0) que serão reclassificadas."""
    cod_origem = resolver_origem(ORIGEM_AUTOMATICO).cod_origem_lancamento
    refazer, remover = _escopos_da_reconstrucao(ano)
    a_refazer = sum(_lancamentos_do_escopo(ano, s, cod_origem).count() for s in refazer)
    so_remover = sum(_lancamentos_do_escopo(ano, s, cod_origem).count() for s in remover)
    linhas = sum(_linhas_do_escopo(ano, s).filter(EtlStaging.val_referencia != 0).count()
                 for s in refazer)
    return {'ano': ano, 'lancamentos_automaticos': a_refazer + so_remover,
            'so_remover': so_remover, 'linhas_staging': linhas, 'mapeamentos': len(refazer)}


class ResultadoReconstrucao(list):
    """Execuções de cada escopo refeito + `pulados` (escopo que fechou ou cujo
    mapeamento foi inativado no meio do laço: os anteriores já comitaram)."""

    def __init__(self):
        super().__init__()
        self.pulados = []


def reconstruir_exercicio(ano: int, confirmado: bool = False,
                          disparo: str = DISPARO_MANUAL,
                          lancamentos_previstos: int | None = None) -> ResultadoReconstrucao:
    """Reconstrói os lançamentos automáticos do exercício a partir da staging
    (automacao R52): cada mapeamento ativo do ano é
    processado em modo reconstrução (uma transação por escopo); escopos sem
    mapeamento ativo têm os automáticos removidos pela limpeza. Exige o
    exercício aberto e, com algo a apagar, `confirmado` (o público confirma)."""
    from . import exercicio_service
    from .validacao import ConfirmacaoNecessariaError

    if not 1 <= int(ano) <= 9999:
        raise RegraNegocioError("Exercício inválido para a reconstrução.")
    exercicio_service.exigir_aberto(ano, "reconstruir os lançamentos")
    # em andamento: recusa ANTES do impacto (a outra está mudando a base, e o
    # pedido de confirmação viria antes da recusa)
    _exigir_sem_reconstrucao_viva(ano)
    impacto = impacto_reconstrucao(ano)
    # o número confirmado é o visto: se a base mudou entre a prévia e o pedido,
    # pergunta de novo (padrão das outras confirmações)
    mudou = (lancamentos_previstos is not None
             and lancamentos_previstos != impacto['lancamentos_automaticos'])
    if impacto['lancamentos_automaticos'] and (not confirmado or mudou):
        raise ConfirmacaoNecessariaError(
            MENSAGEM_RECONSTRUCAO.format(ano=ano, n=impacto['lancamentos_automaticos'],
                                         linhas=impacto['linhas_staging']),
            operacao="reconstruir_exercicio", impacto=impacto)
    _, so_remover = _escopos_da_reconstrucao(ano)
    registro = _iniciar_reconstrucao(ano)  # comita: solta a trava da leitura e liga o aviso
    resultado = ResultadoReconstrucao()
    try:
        for m in Classificacao.query.filter_by(num_ano_exercicio=ano, ind_status='A').order_by(
                Classificacao.seq_mapeamento).all():
            try:
                resultado.append(processar_mapeamento(m.seq_mapeamento, disparo=disparo,
                                                      reconstruir=True))
            except RegraNegocioError as exc:
                # fechou ou foi inativado no meio: os escopos anteriores já
                # comitaram — segue e relata (como o disparo por sistema)
                db.session.rollback()
                resultado.pulados.append(f"{m.dsc_mapeamento}: {exc.mensagem}")
            _renovar_atividade(registro)
        for seq_sistema in sorted(so_remover):
            # só o exercício pedido: a confirmação falou só dele
            limpar_escopos_sem_mapeamento(seq_sistema, disparo=disparo, anos={ano})
            _renovar_atividade(registro)
    except Exception:
        logger.exception("Reconstrução de %s interrompida por erro", ano)
        db.session.rollback()
        try:
            _encerrar_reconstrucao(registro, RECONSTRUCAO_ERRO, "Interrompida por erro (ver o log).")
        except Exception:  # não mascara a causa; o registro vira abandonado em 60 min
            db.session.rollback()
            logger.exception("Falha ao encerrar o registro da reconstrução de %s", ano)
        raise
    _encerrar_reconstrucao(registro, RECONSTRUCAO_CONCLUIDA, (
        f"{len(resultado)} mapeamento(s) refeito(s)"
        + (f"; {len(resultado.pulados)} pulado(s)" if resultado.pulados else "")))
    return resultado


# automacao R55: aviso "exercício em reconstrução" (definição própria)
MINUTOS_PARA_ABANDONO_RECONSTRUCAO = 60


def _limite_de_abandono():
    from datetime import timedelta

    return relogio.agora() - timedelta(minutes=MINUTOS_PARA_ABANDONO_RECONSTRUCAO)


def _mensagem_em_andamento(ano: int, inicio) -> str:
    return (f"A reconstrução de {ano} já está em andamento desde "
            f"{inicio.strftime('%d/%m/%Y %H:%M')}.")


def _em_execucao(ano: int):
    from ..models.reconstrucao_exercicio import ReconstrucaoExercicio

    return ReconstrucaoExercicio.query.filter_by(
        num_ano_exercicio=ano, cod_situacao=RECONSTRUCAO_EM_EXECUCAO).first()


def _exigir_sem_reconstrucao_viva(ano: int) -> None:
    em_execucao = _em_execucao(ano)
    if em_execucao is not None and em_execucao.dat_atividade > _limite_de_abandono():
        db.session.rollback()
        raise RegraNegocioError(_mensagem_em_andamento(ano, em_execucao.dat_inicio))


def _iniciar_reconstrucao(ano: int):
    """Grava a reconstrução EM EXECUÇÃO e comita (o aviso aparece para os
    outros). Outra com atividade há menos de 60 min recusa; a parada há mais
    tempo é dada como abandonada (processo morto no meio). A corrida entre
    duas vira conflito pelo índice único parcial."""
    from sqlalchemy.exc import IntegrityError

    from ..models.reconstrucao_exercicio import ReconstrucaoExercicio
    from .validacao import ConflitoError

    _exigir_sem_reconstrucao_viva(ano)
    em_execucao = _em_execucao(ano)
    if em_execucao is not None:
        em_execucao.cod_situacao = RECONSTRUCAO_ERRO
        em_execucao.dat_fim = relogio.agora()
        em_execucao.dsc_resultado = "Abandonada (sem atividade em 60 minutos)."
        db.session.flush()
    agora = relogio.agora()
    registro = ReconstrucaoExercicio(num_ano_exercicio=ano, dat_inicio=agora,
                                     dat_atividade=agora,
                                     cod_situacao=RECONSTRUCAO_EM_EXECUCAO,
                                     cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(registro)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise ConflitoError(f"A reconstrução de {ano} já está em andamento.")
    return registro.seq_reconstrucao_exercicio


def _renovar_atividade(seq: int) -> None:
    from ..models.reconstrucao_exercicio import ReconstrucaoExercicio

    registro = db.session.get(ReconstrucaoExercicio, seq)
    if registro is not None and registro.cod_situacao == RECONSTRUCAO_EM_EXECUCAO:
        registro.dat_atividade = relogio.agora()
        db.session.commit()


def _encerrar_reconstrucao(seq: int, situacao: str, resultado: str) -> None:
    """Encerra só o registro ainda EM EXECUÇÃO: se outra reconstrução já o
    deu como abandonado, o X dela fica (o histórico não é reescrito)."""
    from ..models.reconstrucao_exercicio import ReconstrucaoExercicio

    db.session.expire_all()
    registro = db.session.get(ReconstrucaoExercicio, seq)
    if registro is None or registro.cod_situacao != RECONSTRUCAO_EM_EXECUCAO:
        logger.warning("Reconstrução %s já encerrada por outra (%s): mantido", seq,
                       registro.cod_situacao if registro else "inexistente")
        return
    registro.cod_situacao, registro.dat_fim = situacao, relogio.agora()
    registro.dsc_resultado = resultado[:500]
    db.session.commit()


def reconstrucoes_em_andamento() -> list:
    """`[(ano, início)]` das reconstruções em execução (as abandonadas não
    contam) — alimenta o aviso global da tela."""
    from ..models.reconstrucao_exercicio import ReconstrucaoExercicio

    return [(r.num_ano_exercicio, r.dat_inicio) for r in ReconstrucaoExercicio.query.filter(
        ReconstrucaoExercicio.cod_situacao == RECONSTRUCAO_EM_EXECUCAO,
        ReconstrucaoExercicio.dat_atividade > _limite_de_abandono()).order_by(
        ReconstrucaoExercicio.num_ano_exercicio).all()]


def _reabrir_linhas_em_erro(mapeamento) -> int:
    """Devolve a pendente as linhas em ERRO do escopo do mapeamento.

    A linha em erro por sobreposição nunca gerou lançamento, então o resync por
    FK (`_resync`) não a alcança — e, estando em `2`, ela deixou de ser
    candidata. Mas o erro é propriedade do **conjunto de regras**, não da linha:
    se qualquer item ficou sujo, a linha tem de ser reavaliada, senão corrigir a
    regra nunca a traria de volta.
    """
    linhas = (EtlStaging.query
              .join(FonteExtracao,
                    FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
              .filter(FonteExtracao.seq_sistema_origem == mapeamento.seq_sistema_origem)
              .filter(EtlStaging.num_ano_exercicio == mapeamento.num_ano_exercicio)
              .filter(EtlStaging.ind_status_processamento == STATUS_ERRO_LINHA)
              .all())
    for linha in linhas:
        linha.ind_status_processamento = STATUS_PENDENTE
        linha.dsc_erro = None
    if linhas:
        db.session.flush()
    return len(linhas)


def _detalhe(itens_detalhe) -> str | None:
    if not itens_detalhe:
        return None
    return json.dumps(itens_detalhe, ensure_ascii=False)[:LIMITE_DETALHE_ERROS]


def processar_mapeamento(seq_mapeamento: int,
                         disparo: str = DISPARO_MANUAL,
                         reconstruir: bool = False) -> ClassificacaoRodada:
    """Processa um mapeamento e SEMPRE registra a execução. `reconstruir`
    (automacao R52): antes de classificar, apaga TODOS os automáticos do
    escopo e devolve TODAS as linhas da staging do escopo a pendente — o
    escopo é refeito do zero a partir da staging, na mesma transação."""
    mapeamento = Classificacao.query.get(seq_mapeamento)
    if mapeamento is None or mapeamento.ind_status != 'A':
        raise RegraNegocioError("Mapeamento inexistente ou inativo")
    from .exercicio_service import exigir_aberto

    # automacao R20: exercício fechado não processa
    exigir_aberto(mapeamento.num_ano_exercicio, "processar o mapeamento")
    from .exercicio_service import travar_regras

    travar_regras()  # R27: a alteração de filtro espera o processamento em curso
    from .exercicio_service import travar_processamento

    # R49: um processamento por escopo; depois da espera, relê tudo do banco
    # (o marco dos itens em memória é de antes de o outro comitar)
    travar_processamento(mapeamento.seq_sistema_origem, mapeamento.num_ano_exercicio)
    db.session.expire_all()
    mapeamento = Classificacao.query.get(seq_mapeamento)
    if mapeamento is None or mapeamento.ind_status != 'A':
        db.session.rollback()
        raise RegraNegocioError("Mapeamento inexistente ou inativo")

    ano_da_execucao = mapeamento.num_ano_exercicio
    inicio = relogio.agora()
    cronometro = time.monotonic()
    gerados = erros = removidos = 0
    detalhe = None
    status = STATUS_ERRO

    try:
        itens = _itens_ativos(mapeamento)
        cod_origem = resolver_origem(ORIGEM_AUTOMATICO).cod_origem_lancamento

        if reconstruir:
            removidos += _zerar_escopo(mapeamento.num_ano_exercicio,
                                       mapeamento.seq_sistema_origem, cod_origem)

        # 0) limpeza dos órfãos do escopo — item inativado ou
        # retirado, ou qualificador trocado: o resync só alcança item ATIVO
        _limpar_orfaos(mapeamento.num_ano_exercicio, mapeamento.seq_sistema_origem,
                       cod_origem, {i.seq_qualificador for i in itens},
                       mapeamento.seq_mapeamento, disparo)

        # 1) resync dos itens sujos (R14) — antes de classificar
        sujos = _itens_sujos(itens)
        for item in sujos:
            removidos += _resync(item, cod_origem, mapeamento)
        if sujos:
            # regra mudou ⇒ reavaliar também as linhas que estavam em erro
            _reabrir_linhas_em_erro(mapeamento)

        # 2) classifica as pendentes (R13)
        gerados, seqs_ok, pares_erro, itens_detalhe = _classificar_linhas(
            mapeamento, itens)
        erros = len(pares_erro)

        # 3) status das linhas, na MESMA transação dos inserts (R12) —
        # comitar antes de marcar abria a janela em que o lançamento existe
        # com a linha ainda pendente: queda do processo ali e o próximo
        # processamento reclassificava as mesmas linhas, duplicando o caixa
        staging_service.marcar_ok_lote(seqs_ok, commit=False)
        staging_service.marcar_erro_lote(pares_erro, commit=False)

        # 4) carimba dat_ultima_execucao — primeiro escritor da coluna
        hoje = relogio.hoje()
        for item in itens:
            item.dat_ultima_execucao = hoje

        # 5) transação ÚNICA: lançamentos + resync + status + marco,
        # tudo-ou-nada — interrupção em qualquer ponto deixa o banco
        # ou com tudo aplicado, ou com nada
        db.session.commit()

        detalhe = _detalhe(itens_detalhe)
        if gerados == 0 and erros == 0 and removidos == 0:
            status = STATUS_SEM_DADOS
        elif gerados == 0 and erros > 0:
            status = STATUS_ERRO
        elif erros > 0:
            status = STATUS_PARCIAL
        else:
            status = STATUS_SUCESSO
    except Exception as exc:
        db.session.rollback()
        status = STATUS_ERRO
        # com a transação única, zerar é VERDADE: o rollback desfez tudo o que
        # esta execução tentou — os contadores descrevem o banco (R15)
        gerados = erros = removidos = 0
        # erro de negócio mostra a própria mensagem; qualquer outro (inclusive
        # do banco, com tabela e SQL no texto) vai ao log e a tela recebe um
        # texto genérico — infraestrutura-banco R20
        mensagem = getattr(exc, "mensagem", None)
        if mensagem is None:
            logging.getLogger(__name__).exception(
                "Falha no processamento do mapeamento %s", seq_mapeamento)
            mensagem = "Erro inesperado no processamento — nada foi gravado; detalhe no log."
        detalhe = _detalhe([{"mensagem": mensagem}])

    execucao = ClassificacaoRodada(
        seq_mapeamento=seq_mapeamento,
        num_ano_exercicio=ano_da_execucao,
        cod_tipo_execucao=(TIPO_RECONSTRUCAO if reconstruir
                           else _tipo_da_execucao(ano_da_execucao)),
        dat_inicio_execucao=inicio,
        num_duracao_segundos=round(time.monotonic() - cronometro, 3),
        cod_disparo=disparo,
        cod_status=status,
        qtd_lancamentos_gerados=gerados,
        qtd_linhas_erro=erros,
        qtd_lancamentos_removidos=removidos,
        txt_detalhe_erros=detalhe,
        cod_pessoa_inclusao=cod_pessoa_atual(),
    )
    db.session.add(execucao)
    db.session.commit()
    return execucao


def _tipo_da_execucao(ano: int) -> str:
    """RECUPERACAO enquanto o exercício tem recuperação EM EXECUÇÃO (a
    reabertura reexecuta as fontes, que disparam o processamento — R50);
    senão INCREMENTAL."""
    from ..models.exercicio import RECUPERACAO_EM_EXECUCAO, RecuperacaoExercicio

    from .recuperacao_exercicio_service import abandonada

    em_curso = [r for r in RecuperacaoExercicio.query
                .filter_by(num_ano_exercicio=ano, cod_situacao=RECUPERACAO_EM_EXECUCAO).all()
                if not abandonada(r)]  # processo morto no meio não conta
    return TIPO_RECUPERACAO if em_curso else TIPO_INCREMENTAL


def processar_sistema_origem(seq_sistema_origem: int,
                             disparo: str = DISPARO_MANUAL) -> list:
    """Processa os mapeamentos ativos de um sistema de origem.

    O grão é o mapeamento (um sistema tem N fontes) — daí processar por sistema
    e não por fonte, sem repetir o mesmo mapeamento.
    """
    from . import exercicio_service

    fechados = exercicio_service.anos_fechados()
    # automacao R20: mapeamento de exercício FECHADO é pulado no disparo
    mapeamentos = [m for m in Classificacao.query.filter_by(
        seq_sistema_origem=seq_sistema_origem, ind_status='A').all()
        if m.num_ano_exercicio not in fechados]
    execucoes = []
    limpar_escopos_sem_mapeamento(seq_sistema_origem, disparo=disparo)
    for m in mapeamentos:
        try:
            execucoes.append(processar_mapeamento(m.seq_mapeamento, disparo=disparo))
        except RegraNegocioError:
            # R36: o ano fechou entre a lista e a guarda (que relê com a
            # trava) — pula como os já fechados; R49: o mapeamento foi
            # inativado durante a espera da trava — pula também; outro erro
            # de negócio sobe
            db.session.rollback()
            if not exercicio_service.fechado(m.num_ano_exercicio, fresca=True):
                inativo = (Classificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento,
                                                      ind_status='I').first())
                if inativo is None:
                    raise
                logger.info("Mapeamento %s pulado: inativado durante o disparo",
                            m.seq_mapeamento)
                continue
            logger.info("Mapeamento %s pulado: exercício %s fechou durante o disparo",
                        m.seq_mapeamento, m.num_ano_exercicio)
    return execucoes


def limpar_escopos_sem_mapeamento(seq_sistema_origem: int,
                                  disparo: str = DISPARO_MANUAL,
                                  anos: set | None = None) -> int:
    anos_pedidos = anos
    """Limpeza dos exercícios ABERTOS do sistema que têm lançamento automático
    e nenhum mapeamento ativo (mapeamento inativado): todos são órfãos. O
    rastro vai para o mapeamento mais recente do escopo (a coluna é obrigatória).
    """
    from . import exercicio_service

    cod_origem = resolver_origem(ORIGEM_AUTOMATICO).cod_origem_lancamento
    ativos = {m.num_ano_exercicio for m in Classificacao.query.filter_by(
        seq_sistema_origem=seq_sistema_origem, ind_status='A').all()}
    anos = {ano for (ano,) in (db.session.query(EtlStaging.num_ano_exercicio)
                               .join(Movimento, Movimento.seq_etl_staging == EtlStaging.seq_etl_staging)
                               .join(FonteExtracao, FonteExtracao.seq_fonte_extracao
                                     == EtlStaging.seq_fonte_extracao)
                               .filter(FonteExtracao.seq_sistema_origem == seq_sistema_origem,
                                       Movimento.cod_origem_lancamento == cod_origem)
                               .distinct().all())}
    removidos = 0
    if anos_pedidos is not None:
        anos &= set(anos_pedidos)
    for ano in sorted(anos - ativos):
        if exercicio_service.fechado(ano):
            continue
        dono = (Classificacao.query.filter_by(seq_sistema_origem=seq_sistema_origem,
                                           num_ano_exercicio=ano)
                .order_by(Classificacao.seq_mapeamento.desc()).first())
        if dono is None:
            continue
        try:
            exercicio_service.exigir_aberto(ano, "limpar lançamentos automáticos")
            exercicio_service.travar_regras()
            exercicio_service.travar_processamento(seq_sistema_origem, ano)
            # relido DEPOIS das travas: um mapeamento reativado no meio já não é órfão
            if Classificacao.query.filter_by(seq_sistema_origem=seq_sistema_origem,
                                          num_ano_exercicio=ano, ind_status='A').first():
                db.session.rollback()
                continue
            removidos += _limpar_orfaos(ano, seq_sistema_origem, cod_origem, set(),
                                        dono.seq_mapeamento, disparo)
            db.session.commit()
        except RegraNegocioError:
            db.session.rollback()
            if not exercicio_service.fechado(ano, fresca=True):
                logger.warning("Limpeza de %s/%s recusada", seq_sistema_origem, ano,
                               exc_info=True)
        except Exception:
            # uma falha aqui não pode impedir o processamento dos mapeamentos
            # ativos do sistema (que roda logo depois)
            db.session.rollback()
            logger.exception("Falha na limpeza de órfãos do sistema %s, exercício %s",
                             seq_sistema_origem, ano)
    return removidos


__all__ = ['impacto_reconstrucao', 'limpar_escopos_sem_mapeamento', 'processar_mapeamento',
           'processar_sistema_origem', 'reconstruir_exercicio']
