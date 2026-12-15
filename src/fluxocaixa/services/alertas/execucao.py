"""Indicadores de execução orçamentária do motor de alertas (alertas R10, CH-41a2).

Porte da rubrica prevista e dos
indicadores realizado ÷ previsto, variação anual, estimativa de fechamento e
desvio da média histórica da referência.

- A regra guarda a RAIZ da rubrica; aqui ela é resolvida no plano do exercício
  conferido (o nó mais alto com a raiz e, no empate, o de menor código), com as
  raízes das folhas abaixo dele. A natureza vem do código do nó ("1" receita,
  "2" despesa); sem natureza, a rubrica "não existe no plano".
- Realizado: soma com sinal da identidade por mês, em valor absoluto (estorno
  reduz o mês). Fusões e desdobramentos do De/Para não são reconstruídos.
- Previsto: a primeira ou a última versão publicada interpretável do cenário
  da regra, somada por mês para a natureza e as raízes, em valor absoluto;
  valor só anual não entra em mês nenhum.
- Só os meses encerrados do ano da data conferida contam (zero em janeiro).
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .formatador import formatar
from .indicadores import Apuracao, SemDado

SEM_RUBRICA = "a rubrica não existe no plano de qualificadores do exercício"
SEM_VERSAO = "o cenário não tem versão publicada"
SEM_MES_ENCERRADO = "ainda não há mês encerrado no exercício"
SEM_PREVISTO = "sem valor previsto no período"
SEM_BASE = "sem valor no período de comparação"
ANOS_DE_HISTORICO = 5

CEM = Decimal(100)
CENTAVO = Decimal('0.01')
ZERO = Decimal(0)
MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro")


# ---------------------------------------------------------------- contas

def percentual(parte: Decimal, total: Decimal) -> Decimal:
    """parte ÷ total × 100, duas casas, HALF_UP."""
    return (parte * CEM / total).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def variacao(atual: Decimal, base: Decimal) -> Decimal:
    """(atual ÷ base − 1) × 100, duas casas, HALF_UP."""
    return ((atual - base) * CEM / base).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def periodo(de: int, ate: int, ano: int) -> str:
    """"janeiro a setembro de 2026", ou "janeiro de 2026" com um mês só."""
    nome = MESES[de - 1] if de == ate else f"{MESES[de - 1]} a {MESES[ate - 1]}"
    return f"{nome} de {ano}"


def fim_do_mes(ano: int, mes: int) -> date:
    return date(ano, mes, calendar.monthrange(ano, mes)[1])


def ultimo_mes_encerrado(data: date) -> int:
    """Último mês encerrado do ANO da data; zero em janeiro."""
    return data.month - 1


def _reais(rotulo: str, valor: Decimal) -> tuple:
    return (rotulo, formatar(valor, 'REAIS'))


def _somar_meses(por_mes: dict, ano: int, de: int, ate: int) -> Decimal:
    return sum((por_mes.get((ano, m), ZERO) for m in range(de, ate + 1)), ZERO)


# ---------------------------------------------------------------- rubrica

@dataclass
class Rubrica:
    raiz: int
    codigo: str
    natureza: str | None          # 'C' receita, 'D' despesa
    raizes: set = field(default_factory=set)


def natureza_do_codigo(codigo: str | None) -> str | None:
    codigo = (codigo or '').strip()
    return 'C' if codigo.startswith('1') else 'D' if codigo.startswith('2') else None


def _raiz(qualificador) -> int:
    return qualificador.cod_rubrica_raiz or qualificador.seq_qualificador


def _no_da_raiz(raiz: int | None, ano: int):
    from ...models import Qualificador
    from ...models.qualificador import chave_codigo
    from ..qualificador_service import resolver_exercicio_do_plano

    plano = None if raiz is None else resolver_exercicio_do_plano(ano)
    if plano is None:
        return None, []
    do_plano = Qualificador.query.filter_by(num_ano_exercicio=plano).all()
    por_id = {q.seq_qualificador: q for q in do_plano}

    def nivel(q) -> int:
        n, vistos = 0, {q.seq_qualificador}
        while q.cod_qualificador_pai in por_id and q.cod_qualificador_pai not in vistos:
            q = por_id[q.cod_qualificador_pai]
            vistos.add(q.seq_qualificador)
            n += 1
        return n

    candidatos = [q for q in do_plano if q.ind_status == 'A' and _raiz(q) == raiz]
    if not candidatos:
        return None, do_plano
    # o mais alto na hierarquia e, no empate, o de menor código: abrange os demais
    return min(candidatos, key=lambda q: (nivel(q), chave_codigo(q.num_qualificador))), do_plano


def no_da_raiz(raiz: int | None, ano: int):
    """O nó da raiz no plano do exercício — origem única para cálculo,
    validação, rótulo e formulário (nó mais alto, depois menor código)."""
    return _no_da_raiz(raiz, ano)[0]


def resolver(raiz: int | None, ano: int) -> Rubrica | None:
    """Rubrica da raiz no plano do exercício com as raízes das folhas ativas
    abaixo dela (ela mesma, se é folha); None fora do plano."""
    no, do_plano = _no_da_raiz(raiz, ano)
    if no is None:
        return None
    ativos = [q for q in do_plano if q.ind_status == 'A']
    pais = {q.cod_qualificador_pai for q in ativos}
    por_id = {q.seq_qualificador: q for q in do_plano}

    def descende(q) -> bool:
        vistos = set()
        while q is not None and q.seq_qualificador not in vistos:
            if q.seq_qualificador == no.seq_qualificador:
                return True
            vistos.add(q.seq_qualificador)
            q = por_id.get(q.cod_qualificador_pai)
        return False

    raizes = {_raiz(q) for q in ativos if q.seq_qualificador not in pais and descende(q)}
    return Rubrica(_raiz(no), no.num_qualificador, natureza_do_codigo(no.num_qualificador), raizes)


def realizado_mensal(rubrica: Rubrica, ano_inicio: int, ano_fim: int) -> dict:
    """{(ano, mês): valor absoluto da soma} das raízes da rubrica."""
    from ..serie_historica import realizado_mensal_das_identidades

    # uma consulta para todas as raízes (nó alto do plano tem centenas de folhas)
    soma = realizado_mensal_das_identidades(rubrica.raizes, ano_inicio, ano_fim)
    return {k: abs(Decimal(str(v))).quantize(CENTAVO) for k, v in soma.items()}


# ---------------------------------------------------------------- previsto

@dataclass
class VersaoPublicada:
    seq: int
    nome: str
    publicacao: date | None
    ano_projetado: int
    periodicidade: str

    def descrever(self) -> str:
        quando = self.publicacao.strftime('%d/%m/%Y') if self.publicacao else '—'
        return f"{self.nome}, publicada em {quando}"


def versao(seq_cenario: int | None, cod_versao: str | None) -> VersaoPublicada | None:
    """Primeira ('P') ou última ('U', padrão) versão publicada interpretável."""
    from ..previsao_service import publicadas_em_ordem

    if seq_cenario is None:
        return None
    interpretaveis, _omitidas = publicadas_em_ordem(seq_cenario)
    # como a referência: publicada sem data de publicação não é lida
    interpretaveis = [v for v in interpretaveis if v.dat_publicacao is not None]
    if not interpretaveis:
        return None
    escolhida = interpretaveis[0] if cod_versao == 'P' else interpretaveis[-1]
    publicacao = escolhida.dat_publicacao.date()
    return VersaoPublicada(escolhida.seq_projecao_versao, escolhida.nom_versao, publicacao,
                           escolhida.num_ano_base, escolhida.cod_periodicidade)


def previsto_mensal(v: VersaoPublicada, natureza: str, raizes: set) -> dict:
    """{mês: valor absoluto da soma} do ano projetado para a natureza e as raízes."""
    from ...models import ProjecaoValor, Qualificador
    from ...models.base import db
    from ..periodo_resolver import mes_do_periodo

    raiz_de: dict = {}
    por_mes: dict = {}
    seqs = [q.seq_qualificador for q in Qualificador.query.filter(
        Qualificador.cod_rubrica_raiz.in_(raizes) | Qualificador.seq_qualificador.in_(raizes))] if raizes else []
    if not seqs:
        return {}
    for valor in ProjecaoValor.query.filter(ProjecaoValor.seq_projecao_versao == v.seq, ProjecaoValor.cod_tipo == natureza,
                                            ProjecaoValor.ano == v.ano_projetado,
                                            ProjecaoValor.seq_qualificador.in_(seqs)):
        if valor.val_projetado is None or valor.seq_qualificador is None:
            continue
        if valor.seq_qualificador not in raiz_de:
            q = db.session.get(Qualificador, valor.seq_qualificador)
            raiz_de[valor.seq_qualificador] = _raiz(q) if q is not None else valor.seq_qualificador
        if raiz_de[valor.seq_qualificador] not in raizes:
            continue
        mes = mes_do_periodo(v.periodicidade, valor.ano, valor.num_periodo)
        if mes:
            por_mes[mes] = por_mes.get(mes, ZERO) + Decimal(valor.val_projetado)
    return {m: abs(x) for m, x in por_mes.items()}


@dataclass
class Leitura:
    ano: int
    ultimo_mes: int
    versao: VersaoPublicada
    previsto: dict
    realizado: dict

    def previsto_encerrado(self) -> Decimal:
        return sum((self.previsto.get(m, ZERO) for m in range(1, self.ultimo_mes + 1)), ZERO)

    def previsto_restante(self) -> Decimal:
        return sum((self.previsto.get(m, ZERO) for m in range(self.ultimo_mes + 1, 13)), ZERO)

    def realizado_encerrado(self) -> Decimal:
        return _somar_meses(self.realizado, self.ano, 1, self.ultimo_mes)


def ler(alvo, data: date, exige_mes_encerrado: bool):
    """Leitura previsto × realizado, ou SemDado com o motivo da referência."""
    ano, ultimo = data.year, ultimo_mes_encerrado(data)
    if exige_mes_encerrado and ultimo == 0:
        return SemDado(SEM_MES_ENCERRADO)
    rubrica = resolver(alvo.cod_rubrica_raiz, ano)
    if rubrica is None or rubrica.natureza is None:
        return SemDado(SEM_RUBRICA)
    escolhida = versao(alvo.seq_simulador_cenario, alvo.cod_versao_cenario)
    if escolhida is None:
        return SemDado(SEM_VERSAO)
    if escolhida.ano_projetado != ano:
        return SemDado(f"o cenário projeta {escolhida.ano_projetado}, não o exercício de {ano}")
    return Leitura(ano, ultimo, escolhida, previsto_mensal(escolhida, rubrica.natureza, rubrica.raizes),
                   realizado_mensal(rubrica, ano, ano))


# ---------------------------------------------------------------- indicadores

def _realizado_sobre_previsto(rotulo_realizado: str, rotulo_previsto: str):
    def calcular(alvo, data: date):
        leitura = ler(alvo, data, True)
        if isinstance(leitura, SemDado):
            return leitura
        previsto = leitura.previsto_encerrado()
        if previsto == 0:
            return SemDado(SEM_PREVISTO)
        realizado = leitura.realizado_encerrado()
        return Apuracao(percentual(realizado, previsto), fim_do_mes(leitura.ano, leitura.ultimo_mes), [
            _reais(rotulo_previsto, previsto), _reais(rotulo_realizado, realizado),
            ('Período', periodo(1, leitura.ultimo_mes, leitura.ano)),
            ('Versão do cenário', leitura.versao.descrever())])
    return calcular


def _variacao_ano_anterior(rotulo_atual: str, rotulo_anterior: str):
    def calcular(alvo, data: date):
        ano, ultimo = data.year, ultimo_mes_encerrado(data)
        if ultimo == 0:
            return SemDado(SEM_MES_ENCERRADO)
        rubrica = resolver(alvo.cod_rubrica_raiz, ano)
        if rubrica is None or rubrica.natureza is None:
            return SemDado(SEM_RUBRICA)
        realizado = realizado_mensal(rubrica, ano - 1, ano)
        anterior = _somar_meses(realizado, ano - 1, 1, ultimo)
        if anterior == 0:
            return SemDado(SEM_BASE)
        atual = _somar_meses(realizado, ano, 1, ultimo)
        return Apuracao(variacao(atual, anterior), fim_do_mes(ano, ultimo), [
            _reais(f"{rotulo_atual} em {ano}", atual), _reais(f"{rotulo_anterior} em {ano - 1}", anterior),
            ('Período', periodo(1, ultimo, ano))])
    return calcular


def _estimativa_fechamento(rotulo_realizado: str, rotulo_previsto: str):
    def calcular(alvo, data: date):
        leitura = ler(alvo, data, False)
        if isinstance(leitura, SemDado):
            return leitura
        realizado, previsto = leitura.realizado_encerrado(), leitura.previsto_restante()
        referencia = (date(data.year, 1, 1) if leitura.ultimo_mes == 0
                      else fim_do_mes(leitura.ano, leitura.ultimo_mes))
        return Apuracao(realizado + previsto, referencia, [
            _reais(rotulo_realizado, realizado), _reais(rotulo_previsto, previsto),
            ('Meses previstos', periodo(leitura.ultimo_mes + 1, 12, leitura.ano)),
            ('Versão do cenário', leitura.versao.descrever())])
    return calcular


def desvio_media_historica(alvo, data: date):
    """Pago no mês anterior à data contra a média do mesmo mês nos até 5
    exercícios anteriores com valor; em janeiro, dezembro do ano anterior."""
    ano, mes = (data.year - 1, 12) if data.month == 1 else (data.year, data.month - 1)
    rubrica = resolver(alvo.cod_rubrica_raiz, ano)
    if rubrica is None or rubrica.natureza is None:
        return SemDado(SEM_RUBRICA)
    realizado = realizado_mensal(rubrica, ano - ANOS_DE_HISTORICO, ano)
    historico = [realizado[(a, mes)] for a in range(ano - ANOS_DE_HISTORICO, ano)
                 if realizado.get((a, mes), ZERO) != 0]
    if not historico:
        return SemDado(SEM_BASE)
    media = (sum(historico, ZERO) / len(historico)).quantize(CENTAVO, rounding=ROUND_HALF_UP)
    atual = realizado.get((ano, mes), ZERO)
    return Apuracao(variacao(atual, media), fim_do_mes(ano, mes), [
        _reais(f"Pago em {periodo(mes, mes, ano)}", atual),
        _reais("Média do mesmo mês nos exercícios anteriores", media),
        ('Exercícios na média', str(len(historico)))])


CALCULOS = {
    'REC_PREV_REAL': _realizado_sobre_previsto("Arrecadado", "Previsto"),
    'DESP_PREV_REAL': _realizado_sobre_previsto("Pago", "Previsto"),
    'REC_VAR_ANO': _variacao_ano_anterior("Arrecadado", "Arrecadado"),
    'DESP_VAR_ANO': _variacao_ano_anterior("Pago", "Pago"),
    'EST_REC_ANO': _estimativa_fechamento("Arrecadado nos meses encerrados", "Previsto para os meses que faltam"),
    'EST_DESP_ANO': _estimativa_fechamento("Pago nos meses encerrados", "Previsto para os meses que faltam"),
    'DESP_MEDIA': desvio_media_historica,
}
