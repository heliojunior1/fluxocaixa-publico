"""Relatório Previsão × Realizado (spec relatorios R32, change reescrever-previsao-x-realizado).

Para cada um dos 3 anos até o de referência:

- **Inicial** = a primeira versão publicada interpretável do cenário escolhido
  para o ano (pela data de publicação; o id desempata) e **final** = a última.
  Só entram os valores do ano-base da versão (R37), levados ao mês pela
  periodicidade da própria versão; cenário ANUAL só tem o total do ano.
- **Realizado** = soma com sinal dos lançamentos ativos pela raiz da rubrica,
  só nos meses encerrados (até o mês anterior ao do relógio). Mês encerrado
  sem lançamento vale zero; mês aberto fica vazio.
- **Uma linha por perna e raiz:** a rubrica renumerada aparece uma vez, com o
  código de cada ano no plano resolvido do ano. As linhas da versão sem
  rubrica formam a linha "não detalhada" da perna, sem realizado.

O desvio é calculado aqui (design D2): (previsão − realizado) ÷ |realizado| ×
100, só nos meses com realizado. Sem versão publicada a previsão fica vazia —
o cálculo antigo (base do ano anterior ± ajustes do rascunho) saiu.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import extract, func

from ..models import Movimento, ProjecaoValor, ProjecaoVersao, Qualificador, SimuladorCenario
from ..models.base import db
from ..models.lancamento import TIPO_CREDITO, TIPO_DEBITO
from ..models.qualificador import chave_codigo
from ..utils import relogio
from ..utils.constants import MONTH_ABBR_PT
from . import periodo_resolver
from .projecao_versao_service import aviso_ressalva, aviso_sem_metadados, interpretavel, ressalva_da_versao
from .qualificador_service import resolver_exercicio_do_plano
from .validacao import RegraNegocioError

ANOS = 3
MESES = range(1, 13)

MSG_ANO = "Informe o ano de referência do relatório."
MSG_CENARIO_NAO_ENCONTRADO = "Cenário de previsão {id} não encontrado."
MSG_CENARIO_FORA = 'O cenário "{nome}" projeta {ano}, fora dos anos do relatório ({primeiro} a {ultimo}).'
MSG_UM_CENARIO_POR_ANO = 'Informe um cenário por ano: "{outro}" e "{este}" projetam {ano}.'
MSG_PERNA = "Perna inválida: use receita (C) ou despesa (D)."
MSG_ANO_FORA = "Ano de referência inválido: use um ano entre {minimo} e {maximo}."
MSG_CENARIO_SETORIAL = 'O cenário "{nome}" é uma proposta setorial, não a previsão oficial.'
ANO_MINIMO, ANO_MAXIMO = 1900, 9998
MAIOR_ID = 2_147_483_647
ROTULO_NAO_DETALHADA = "Projeção do cenário (não detalhada) — "

_PERNAS = {'C': TIPO_CREDITO, 'RECEITA': TIPO_CREDITO, 'D': TIPO_DEBITO, 'DESPESA': TIPO_DEBITO}
_CENTAVO = Decimal('0.01')
_DECIMO = Decimal('0.1')


def perna_do_filtro(perna: str | None) -> str | None:
    """'C', 'D' ou `None` (as duas). Aceita C/RECEITA/D/DESPESA, sem caixa."""
    valor = (perna or '').strip().upper()
    if not valor:
        return None
    if valor not in _PERNAS:
        raise RegraNegocioError(MSG_PERNA)
    return _PERNAS[valor]


class _Projecao:
    """Projeção de uma versão numa linha e num ano: por mês e o total."""

    def __init__(self):
        self.mensal: dict[int, Decimal] = {}
        self.total: Decimal | None = None

    def somar(self, mes: int | None, valor: Decimal) -> None:
        if mes is not None:  # ANUAL: só no total
            self.mensal[mes] = self.mensal.get(mes, Decimal('0')) + valor
        self.total = valor if self.total is None else self.total + valor


class _Valores:
    def __init__(self):
        self.inicial = _Projecao()
        self.final = _Projecao()
        self.realizado: dict[int, Decimal] = {}


def gerar(ano: int | None, cenarios: list[int] | None = None, perna: str | None = None) -> dict:
    if ano is None:
        raise RegraNegocioError(MSG_ANO)
    if not ANO_MINIMO <= ano <= ANO_MAXIMO:
        raise RegraNegocioError(MSG_ANO_FORA.format(minimo=ANO_MINIMO, maximo=ANO_MAXIMO))
    tipo = perna_do_filtro(perna)
    anos = list(range(ano - ANOS + 1, ano + 1))
    ultimo = relogio.ultimo_mes_encerrado()
    avisos: list[str] = []
    linhas: dict[tuple, dict[int, _Valores]] = {}
    raizes: dict[int, int] = {}

    usados = [_projetar(cenario, tipo, linhas, avisos, raizes)
              for cenario in _cenarios_por_ano(cenarios, anos).values()]
    for cod_tipo, raiz, ano_linha, mes, valor in _realizado_por_raiz(tipo, anos[0], ano):
        if (ano_linha, mes) <= ultimo:
            realizado = linhas.setdefault((cod_tipo, raiz), {}).setdefault(ano_linha, _Valores()).realizado
            realizado[mes] = realizado.get(mes, Decimal('0')) + valor

    planos = {a: _plano_do_ano(a) for a in anos}
    cenario_do_ano = {u['ano']: u for u in usados}
    saida = [_linha(chave, por_ano, anos, planos, ultimo, cenario_do_ano)
             for chave, por_ano in linhas.items()]
    saida = [linha for linha in saida if linha['anos']]
    saida.sort(key=_ordem)
    return {
        'ano_referencia': ano,
        'anos': anos,
        'ultimo_mes_encerrado': f'{ultimo[0]:04d}-{ultimo[1]:02d}',
        'cenarios': usados,
        'anos_usados': [_ano_usado(a, cenario_do_ano.get(a), ultimo) for a in anos],
        'avisos': avisos,
        'linhas': saida,
    }


# ------------------------------------------------------------------ cenários

def _cenarios_por_ano(ids: list[int] | None, anos: list[int]) -> dict[int, SimuladorCenario]:
    """Um cenário por ano projetado (o ano-base do cenário), mais recente primeiro."""
    por_ano: dict[int, SimuladorCenario] = {}
    for seq in dict.fromkeys(ids or []):
        cenario = db.session.get(SimuladorCenario, seq) if 0 < seq <= MAIOR_ID else None
        if cenario is None:
            raise RegraNegocioError(MSG_CENARIO_NAO_ENCONTRADO.format(id=seq))
        if cenario.seq_setor_previsao is not None:
            raise RegraNegocioError(MSG_CENARIO_SETORIAL.format(nome=cenario.nom_cenario))
        ano_projetado = cenario.ano_base
        if ano_projetado not in anos:
            raise RegraNegocioError(MSG_CENARIO_FORA.format(
                nome=cenario.nom_cenario, ano=ano_projetado, primeiro=anos[0], ultimo=anos[-1]))
        outro = por_ano.get(ano_projetado)
        if outro is not None:
            raise RegraNegocioError(MSG_UM_CENARIO_POR_ANO.format(
                outro=outro.nom_cenario, este=cenario.nom_cenario, ano=ano_projetado))
        por_ano[ano_projetado] = cenario
    return dict(sorted(por_ano.items(), reverse=True))


def publicadas_em_ordem(seq_simulador_cenario: int) -> tuple[list, list]:
    """(interpretáveis da primeira à última publicação, omitidas sem metadados)."""
    publicadas = (ProjecaoVersao.query
                  .filter_by(seq_simulador_cenario=seq_simulador_cenario, ind_publicado='S')
                  .all())
    interpretaveis = sorted((v for v in publicadas if interpretavel(v)), key=_ordem_de_publicacao)
    omitidas = sorted((v for v in publicadas if not interpretavel(v)),
                      key=lambda v: v.seq_projecao_versao, reverse=True)
    return interpretaveis, omitidas


def _projetar(cenario, tipo, linhas, avisos, raizes) -> dict:
    interpretaveis, sem_metadados = publicadas_em_ordem(cenario.seq_simulador_cenario)
    omitidas = []
    for versao in sem_metadados:
        omitidas.append(versao.nom_versao)
        avisos.append(aviso_sem_metadados(versao, cenario, onde="do relatório"))
    inicial = interpretaveis[0] if interpretaveis else None
    final = interpretaveis[-1] if interpretaveis else None
    if inicial is not None:
        _acumular(inicial, 'inicial', tipo, linhas, raizes)
        _acumular(final, 'final', tipo, linhas, raizes)
        for versao in (inicial, final):
            aviso = aviso_ressalva(versao)
            if aviso and aviso not in avisos:
                avisos.append(aviso)
    return {
        'ano': cenario.ano_base,
        'seq_simulador_cenario': cenario.seq_simulador_cenario,
        'nom_cenario': cenario.nom_cenario,
        'cod_periodicidade': cenario.cod_periodicidade,
        'versao_inicial': _versao(inicial),
        'versao_final': _versao(final),
        'mesma_versao': inicial is not None and inicial is final,
        'versoes_omitidas': omitidas,
    }


def _ordem_de_publicacao(versao):
    return (versao.dat_publicacao or datetime.min, versao.seq_projecao_versao)


def _acumular(versao, qual: str, tipo, linhas, raizes) -> None:
    periodicidade = periodo_resolver.normalizar(versao.cod_periodicidade)
    ano_projetado = versao.num_ano_base
    consulta = ProjecaoValor.query.filter(
        ProjecaoValor.seq_projecao_versao == versao.seq_projecao_versao,
        ProjecaoValor.ano == ano_projetado)
    if tipo is not None:
        consulta = consulta.filter(ProjecaoValor.cod_tipo == tipo)
    for valor in consulta.all():
        if valor.val_projetado is None:
            continue
        mes = periodo_resolver.mes_do_periodo(periodicidade, valor.ano, valor.num_periodo)
        raiz = None if valor.seq_qualificador is None else _raiz(valor.seq_qualificador, raizes)
        magnitude = abs(Decimal(valor.val_projetado))
        com_sinal = -magnitude if valor.cod_tipo == TIPO_DEBITO else magnitude
        valores = linhas.setdefault((valor.cod_tipo, raiz), {}).setdefault(ano_projetado, _Valores())
        getattr(valores, qual).somar(mes, com_sinal)


def _raiz(seq_qualificador: int, cache: dict) -> int:
    """Raiz do qualificador; sem raiz (legado), a própria linha (design D9)."""
    if seq_qualificador not in cache:
        qualificador = db.session.get(Qualificador, seq_qualificador)
        cache[seq_qualificador] = (qualificador.cod_rubrica_raiz
                                   if qualificador is not None and qualificador.cod_rubrica_raiz
                                   else seq_qualificador)
    return cache[seq_qualificador]


def _versao(versao) -> dict | None:
    if versao is None:
        return None
    ressalva = ressalva_da_versao(versao)
    return {
        'seq_projecao_versao': versao.seq_projecao_versao,
        'nom_versao': versao.nom_versao,
        'data_publicacao': versao.dat_publicacao.strftime('%d/%m/%Y') if versao.dat_publicacao else None,
        'ano_base': versao.num_ano_base,
        'cod_periodicidade': versao.cod_periodicidade,
        'ressalva': None if ressalva is None else {
            'lacunas': ressalva.get('lacunas', 0),
            'pendentes': ressalva.get('pendentes', 0),
            'rubricas_aceitas': list(ressalva.get('rubricas_aceitas') or []),
            'justificativa': ressalva.get('justificativa', ''),
        },
    }


# ------------------------------------------------------------------ realizado

def _realizado_por_raiz(tipo, ano_inicial: int, ano_final: int):
    """(tipo, raiz, ano, mês, soma com sinal) dos lançamentos ativos."""
    raiz = func.coalesce(Qualificador.cod_rubrica_raiz, Qualificador.seq_qualificador)
    ano = extract('year', Movimento.dat_lancamento)
    mes = extract('month', Movimento.dat_lancamento)
    consulta = (db.session.query(Movimento.cod_tipo_lancamento, raiz.label('raiz'),
                                 ano.label('ano'), mes.label('mes'),
                                 func.sum(Movimento.valor_com_sinal))
                .join(Qualificador, Qualificador.seq_qualificador == Movimento.seq_qualificador)
                .filter(Movimento.ind_status == 'A',
                        Movimento.dat_lancamento.between(date(ano_inicial, 1, 1), date(ano_final, 12, 31))))
    if tipo is not None:
        consulta = consulta.filter(Movimento.cod_tipo_lancamento == tipo)
    linhas = consulta.group_by(Movimento.cod_tipo_lancamento, raiz, ano, mes).all()
    return [(cod_tipo, int(r), int(a), int(m), Decimal(str(total or 0)))
            for cod_tipo, r, a, m, total in linhas]


# ------------------------------------------------------------------ linhas

def _plano_do_ano(ano: int) -> dict[int, Qualificador]:
    """Raiz → qualificador do plano resolvido do ano (o ativo vence o inativo)."""
    plano = resolver_exercicio_do_plano(ano)
    if plano is None:
        return {}
    por_raiz: dict[int, Qualificador] = {}
    linhas = Qualificador.query.filter_by(num_ano_exercicio=plano).all()
    for qualificador in sorted(linhas, key=lambda q: (chave_codigo(q.num_qualificador), q.seq_qualificador)):
        raiz = qualificador.cod_rubrica_raiz or qualificador.seq_qualificador
        atual = por_raiz.get(raiz)
        if atual is None or (atual.ind_status != 'A' and qualificador.ind_status == 'A'):
            por_raiz[raiz] = qualificador
    return por_raiz


def _linha(chave, por_ano, anos, planos, ultimo, cenario_do_ano) -> dict:
    cod_tipo, raiz = chave
    nao_detalhado = raiz is None
    if nao_detalhado:
        descricao = ROTULO_NAO_DETALHADA + ('receita' if cod_tipo == TIPO_CREDITO else 'despesa')
    else:
        descricao = _descricao(raiz, anos, planos)
    linha_anos = []
    for ano in reversed(anos):  # mais recente primeiro
        valores = por_ano.get(ano)
        if valores is None:
            continue
        qualificador = None if nao_detalhado else planos[ano].get(raiz)
        linha_anos.append(_ano(ano, valores, qualificador, ultimo, nao_detalhado, cenario_do_ano.get(ano)))
    return {
        'seq_rubrica_raiz': raiz,
        'cod_tipo': cod_tipo,
        'perna': 'Receita' if cod_tipo == TIPO_CREDITO else 'Despesa',
        'nao_detalhado': nao_detalhado,
        'descricao': descricao,
        'codigos': _codigos(linha_anos, len(anos)),
        'renumerada': len({a['codigo'] for a in linha_anos if a['codigo']}) > 1,
        'codigo_recente': None if nao_detalhado else next(
            (planos[a][raiz].num_qualificador for a in reversed(anos) if raiz in planos[a]), None),
        'anos': linha_anos,
    }


def _descricao(raiz, anos, planos) -> str:
    for ano in reversed(anos):
        qualificador = planos[ano].get(raiz)
        if qualificador is not None:
            return qualificador.dsc_qualificador
    linhas = Qualificador.query.filter(
        func.coalesce(Qualificador.cod_rubrica_raiz, Qualificador.seq_qualificador) == raiz).all()
    if linhas:
        return max(linhas, key=lambda q: (q.num_ano_exercicio, -q.seq_qualificador)).dsc_qualificador
    return f'Rubrica {raiz}'


def _codigos(linha_anos: list[dict], total_anos: int) -> str:
    """"1.1.1 nos 3 anos" ou "1.2.5 em 2024–2025 → 1.1.3 em 2026"."""
    por_codigo: dict[str, list[int]] = {}
    for item in sorted(linha_anos, key=lambda a: a['ano']):
        if item['codigo']:
            por_codigo.setdefault(item['codigo'], []).append(item['ano'])
    if len(por_codigo) == 1 and total_anos > 1:
        (codigo, lista), = por_codigo.items()
        if len(lista) == total_anos:
            return f'{codigo} nos {total_anos} anos'
    return ' → '.join(f'{codigo} em {_faixa(lista)}' for codigo, lista in por_codigo.items())


def _faixa(anos: list[int]) -> str:
    contiguos = all(a == anos[i - 1] + 1 for i, a in enumerate(anos) if i)
    return f'{anos[0]}–{anos[-1]}' if len(anos) > 1 and contiguos else ', '.join(map(str, anos))


def meses_encerrados(ano: int, ultimo: tuple[int, int]) -> int:
    if ano < ultimo[0]:
        return 12
    return 0 if ano > ultimo[0] else ultimo[1]


def _nome_mes(mes: int) -> str:
    return MONTH_ABBR_PT[mes].lower()


def _intervalo(de: int, ate: int) -> str:
    return _nome_mes(de) if de == ate else f'{_nome_mes(de)}–{_nome_mes(ate)}'


def _rotulo_parcial(ano, ultimo) -> str:
    meses = meses_encerrados(ano, ultimo)
    if meses == 12:
        return ''
    return '(sem mês encerrado)' if meses == 0 else f'({_intervalo(1, meses)})'


def _meses_abertos(ano, ultimo) -> str:
    meses = meses_encerrados(ano, ultimo)
    return '' if meses == 12 else _intervalo(meses + 1, 12)


def _ano(ano, valores: _Valores, qualificador, ultimo, nao_detalhado, cenario) -> dict:
    encerrados = meses_encerrados(ano, ultimo)
    periodos = []
    realizado_ano = None
    for mes in MESES:
        realizado = None
        if not nao_detalhado and mes <= encerrados:
            realizado = valores.realizado.get(mes, Decimal('0'))
            realizado_ano = realizado if realizado_ano is None else realizado_ano + realizado
        periodos.append({
            'mes': mes,
            'inicial': valores.inicial.mensal.get(mes),
            'final': valores.final.mensal.get(mes),
            'realizado': realizado,
        })
    desvio_inicial, favoravel_inicial = (None, None) if nao_detalhado else _desvio_do_ano(
        periodos, 'inicial', valores.inicial.total, realizado_ano, encerrados)
    desvio_final, favoravel_final = (None, None) if nao_detalhado else _desvio_do_ano(
        periodos, 'final', valores.final.total, realizado_ano, encerrados)
    sem_previsao = valores.inicial.total is None and valores.final.total is None
    return {
        'ano': ano,
        'codigo': qualificador.num_qualificador if qualificador is not None else None,
        'rotulo_parcial': _rotulo_parcial(ano, ultimo),
        'meses_abertos': '' if nao_detalhado else _meses_abertos(ano, ultimo),
        'sem_previsao': sem_previsao,
        'motivo_sem_previsao': _motivo_sem_previsao(cenario) if sem_previsao else None,
        'inicial': _fmt(valores.inicial.total),
        'final': _fmt(valores.final.total),
        'realizado': _fmt(realizado_ano),
        'desvio_inicial': _fmt_desvio(desvio_inicial),
        'desvio_final': _fmt_desvio(desvio_final),
        'favoravel_inicial': favoravel_inicial,
        'favoravel_final': favoravel_final,
        'periodos': [{'mes': p['mes'], 'inicial': _fmt(p['inicial']), 'final': _fmt(p['final']),
                      'realizado': _fmt(p['realizado'])} for p in periodos],
    }


def _desvio_do_ano(periodos, qual, total, realizado_ano, encerrados):
    """(desvio, favorável) só nos meses com realizado (design D2)."""
    if not any(p[qual] is not None for p in periodos):
        # Sem previsão mensal (cenário ANUAL): só com o ano inteiro encerrado
        if encerrados == 12:
            return _desvio(total, realizado_ano)
        return None, None
    comparaveis = [p for p in periodos if p['realizado'] is not None]
    if not any(p[qual] is not None for p in comparaveis):
        return None, None
    previsto = sum((p[qual] or Decimal('0') for p in comparaveis), Decimal('0'))
    realizado = sum((p['realizado'] for p in comparaveis), Decimal('0'))
    return _desvio(previsto, realizado)


def _desvio(previsto, realizado):
    if previsto is None or realizado is None or realizado == 0:
        return None, None
    desvio = ((previsto - realizado) / abs(realizado) * 100).quantize(_DECIMO, rounding=ROUND_HALF_UP)
    return desvio, realizado - previsto >= 0


def _motivo_sem_previsao(cenario) -> str:
    if cenario is None:
        return 'sem cenário escolhido'
    if cenario['versao_inicial'] is not None:
        return 'sem projeção'
    if cenario['versoes_omitidas']:
        return 'versão publicada sem metadados de interpretação (omitida)'
    return 'sem versão publicada no ano'


def _ano_usado(ano, cenario, ultimo) -> dict:
    encerrados = meses_encerrados(ano, ultimo)
    realizado_ate = None
    if encerrados:
        dia = calendar.monthrange(ano, encerrados)[1]
        realizado_ate = f'{dia:02d}/{encerrados:02d}/{ano}'
    return {
        'ano': ano,
        'cenario': cenario,
        'realizado_ate': realizado_ate,
        'meses_abertos': _meses_abertos(ano, ultimo),
    }


def _ordem(linha):
    """Receita antes de despesa; não detalhada no fim da perna; código mais recente; raiz."""
    codigo = linha['codigo_recente']
    raiz = linha['seq_rubrica_raiz']
    return (linha['cod_tipo'] != TIPO_CREDITO, linha['nao_detalhado'],
            (codigo is None, chave_codigo(codigo) if codigo else ()),
            (raiz is None, raiz or 0))


def _fmt(valor: Decimal | None) -> str | None:
    return None if valor is None else str(valor.quantize(_CENTAVO, rounding=ROUND_HALF_UP))


def _fmt_desvio(valor: Decimal | None) -> str | None:
    return None if valor is None else str(valor)
