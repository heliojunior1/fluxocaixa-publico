"""Método por qualificador (docs/previsao-metodo-por-qualificador.md, RN01–RN17).

Um cenário pode misturar, na mesma árvore, métodos diferentes por rubrica:
valor fixo, percentual, fórmula, modelo, LOA, proposta de setor ou "sem
projeção" declarada. A marcação fica em QUALQUER nó (`fluxo_cenario_tecnica`) e
as folhas herdam — **a marcação mais próxima vence**, o mesmo desempate da
categoria fiscal.

⚠️ **Origem única** (RN03): `marcacao_resolvida` é a ÚNICA resposta para
"qual método projeta esta folha?" — mesmo estatuto de `is_folha()`,
`valor_com_sinal` e `periodo_resolver`. O método resolvido nunca é persistido:
reapontar um pai o mudaria para a subárvore inteira.

⚠️ **Saída sempre por folha** (RN14): todo método entrega linhas
`(data, seq_qualificador folha, valor_projetado, cod_metodo,
seq_qualificador_calculo)` em MAGNITUDE — o sinal vem da perna (R6). Métodos
calculados num bloco (modelo treinado no total, valor fixo do bloco) são
DISTRIBUÍDOS às folhas pela participação no realizado do ano anterior
(RN05); a soma distribuída é exatamente o total do nó (RN13).

⚠️ **Nó de cálculo exclui subárvore com marcação própria** (RN06): se o bloco
está em SARIMA e uma folha dele tem proposta setorial, a folha sai do treino
e da distribuição do bloco — senão seria projetada duas vezes.

⚠️ **Falha nunca é silenciosa**: histórico insuficiente, folha sem fórmula,
proposta inválida viram STATUS da folha (lacuna com a nota), não zero com cara
de dado apurado — a cobertura (RN11) os exibe.

Compatibilidade: cenário SEM marcação não passa por aqui — `executar_simulacao`
segue idêntico (a configuração da perna é o "método padrão").
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date

from ..auth.contexto import cod_pessoa_atual
from . import periodo_resolver
from .modelos_economicos_service import JANELA_EM_ANOS, MINIMO_DE_MESES
from .validacao import RegraNegocioError
from ..utils import relogio

VALOR_FIXO = 'VALOR_FIXO'
PERCENTUAL = 'PERCENTUAL'
FORMULA = 'FORMULA'
MODELO = 'MODELO'
LOA = 'LOA'
PROPOSTA_SETORIAL = 'PROPOSTA_SETORIAL'
SEM_PROJECAO = 'SEM_PROJECAO'
PROGRAMACAO = 'PROGRAMACAO'  # R47: cotas da programação de desembolso

METODOS = {
    VALOR_FIXO: 'Valor fixo',
    PERCENTUAL: 'Percentual sobre o realizado',
    FORMULA: 'Fórmula',
    MODELO: 'Modelo',
    LOA: 'LOA',
    PROPOSTA_SETORIAL: 'Proposta setorial',
    SEM_PROJECAO: 'Sem projeção (declarado)',
    PROGRAMACAO: 'Programação de desembolso',
}

# Modelos oferecidos na marcação → (janela de treino em anos, mínimo de
# pontos). Os dois de crescimento não treinam série: leem acumulados. Janela e
# mínimo vêm das origens únicas `JANELA_EM_ANOS` (R26) e `MINIMO_DE_MESES`
# (R19) do serviço de modelos — nunca copiados aqui.
MODELOS_DE_SERIE = {
    **{modelo: (JANELA_EM_ANOS[modelo], MINIMO_DE_MESES[modelo])
       for modelo in ('HOLT_WINTERS', 'ARIMA', 'SARIMA', 'XGBOOST', 'LIGHTGBM',
                      'MEDIA_HISTORICA')},
    'CRESCIMENTO_ANO': None,
    'MEDIA_CRESCIMENTO': None,
}
ROTULO_MODELO = {
    'HOLT_WINTERS': 'Holt-Winters',
    'ARIMA': 'ARIMA',
    'SARIMA': 'SARIMA',
    'XGBOOST': 'XGBoost',
    'LIGHTGBM': 'LightGBM',
    'MEDIA_HISTORICA': 'Média histórica',
    'CRESCIMENTO_ANO': 'Crescimento do ano',
    'MEDIA_CRESCIMENTO': 'Média de crescimento',
}

# Status de uma folha na cobertura (RN11)
STATUS_PROJETADA = 'PROJETADA'
STATUS_LACUNA = 'LACUNA'
STATUS_DECLARADA = 'DECLARADA'
STATUS_SEM_PARTICIPACAO = 'SEM_PARTICIPACAO'
# Destino de desdobramento sem divisão fundamentada (previsao R32): projetado
# no GRUPO dos destinos, sem rubrica — publicar exige confirmação.
STATUS_DISTRIBUICAO_PENDENTE = 'DISTRIBUICAO_PENDENTE'
# Desdobramento com vigência anterior a esta distância do ano-base não afeta
# a janela de nenhum modelo (a maior é a do SARIMA, 4 anos).
ALCANCE_DA_PENDENCIA = 4
STATUS_FORA_DO_RECORTE = 'FORA_DO_RECORTE'


# ---------------------------------------------------------------------------
# Catálogo e validação
# ---------------------------------------------------------------------------

def perna_do_qualificador(qualificador) -> str | None:
    """'C' receita / 'D' despesa, pela raiz da árvore (`tipo_fluxo`)."""
    return {'receita': 'C', 'despesa': 'D'}.get(qualificador.tipo_fluxo)


def pernas_do_metodo(cod_metodo: str, config: dict | None) -> tuple:
    """Pernas em que o método se aplica (RN04). Tupla vazia = inexistente.

    MODELO usa o catálogo do simulador (`CATALOGO_MODELOS`): os
    econométricos só em receita — com uma exceção, média histórica nas duas
    pernas (ver abaixo).
    """
    from ..models.simulador_cenario import pernas_do_modelo

    if cod_metodo in (LOA, PROGRAMACAO):
        return ('D',)
    if cod_metodo == MODELO:
        modelo = (config or {}).get('modelo')
        if modelo not in MODELOS_DE_SERIE:
            return ()
        if modelo == 'MEDIA_HISTORICA':
            # Na marcação vale para as DUAS pernas: o backtest avalia e
            # recomenda média histórica para receita, e a recomendação
            # sumia em silêncio de "Aplicar recomendações". A restrição
            # "só despesa" do `CATALOGO_MODELOS` é da configuração da perna
            # (legado das tabelas separadas, spec R2) e continua lá.
            return ('C', 'D')
        return pernas_do_modelo(modelo)
    if cod_metodo in METODOS:
        return ('C', 'D')
    return ()


def rotulo(cod_metodo: str | None, config: dict | None = None) -> str:
    """Descrição curta para tela ("Modelo · SARIMA", "Valor fixo · 170,00")."""
    config = config or {}
    if not cod_metodo:
        return 'Sem método'
    if cod_metodo == MODELO:
        return f"Modelo · {ROTULO_MODELO.get(config.get('modelo'), config.get('modelo'))}"
    if cod_metodo == VALOR_FIXO and config.get('valor_anual') is not None:
        valor = f"{float(config['valor_anual']):,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')
        return f"Valor fixo · {valor}/ano"
    if cod_metodo == VALOR_FIXO:
        return 'Valor fixo · mensal'
    if cod_metodo == PERCENTUAL:
        pct = float(config.get('percentual', 0))
        texto = f"Percentual · {pct:+.2f}%".replace('.', ',')
        return texto if config.get('anos_base') else f"{texto} · base do cenário"
    if cod_metodo == PROPOSTA_SETORIAL:
        return f"Proposta setorial · versão {config.get('seq_projecao_versao')}"
    if cod_metodo == PROGRAMACAO:
        from . import previsao_programacao_service as programacao

        return programacao.rotulo(config)
    return METODOS.get(cod_metodo, cod_metodo)


def _numero(valor, campo: str) -> float:
    try:
        return float(str(valor).replace(',', '.'))
    except (TypeError, ValueError):
        raise RegraNegocioError(f"Informe um número válido em {campo}")


def normalizar_config(cod_metodo: str, config: dict | None,
                      ano_base: int | None = None) -> dict:
    """Valida e normaliza a configuração do método (RN04, RN07, RN08).

    Devolve só as chaves que o método usa — configuração com lixo de outro
    método (troca de método na tela) não é gravada.
    """
    config = dict(config or {})
    if cod_metodo == VALOR_FIXO:
        if config.get('valores_mensais'):
            mensais = {}
            for mes, valor in dict(config['valores_mensais']).items():
                mes = int(mes)
                if not 1 <= mes <= 12:
                    raise RegraNegocioError("Mês inválido nos valores mensais")
                v = _numero(valor, f"valor do mês {mes}")
                if v < 0:
                    raise RegraNegocioError(
                        "Valor projetado é magnitude — informe valor positivo "
                        "(o sinal vem da receita/despesa)")
                mensais[str(mes)] = v
            return {'valores_mensais': mensais}
        if config.get('valor_anual') in (None, ''):
            raise RegraNegocioError("Informe o valor anual do valor fixo")
        valor = _numero(config['valor_anual'], 'valor anual')
        if valor < 0:
            raise RegraNegocioError(
                "Valor projetado é magnitude — informe valor positivo "
                "(o sinal vem da receita/despesa)")
        return {'valor_anual': valor}
    if cod_metodo == PERCENTUAL:
        pct = _numero(config.get('percentual', 0), 'percentual')
        if config.get('anos_base') in (None, ''):
            # sem anos próprios = base multi-ano do cenário (R40); marcações
            # já gravadas têm `anos_base` explícito e não mudam
            return {'percentual': pct}
        anos = int(_numero(config['anos_base'], 'anos da base do percentual'))
        if not 1 <= anos <= 10:
            raise RegraNegocioError("A base do percentual usa de 1 a 10 anos")
        return {'percentual': pct, 'anos_base': anos}
    if cod_metodo == MODELO:
        modelo = config.get('modelo')
        if modelo not in MODELOS_DE_SERIE:
            raise RegraNegocioError(f"Modelo '{modelo}' não disponível para marcação")
        saida = {'modelo': modelo,
                 'por_folha': str(config.get('por_folha', '')).lower() in ('1', 'true', 'on', 's')}
        if modelo in ('CRESCIMENTO_ANO', 'MEDIA_CRESCIMENTO'):
            # R41: mês 1..12 (ausente = último mês encerrado, não mais 6),
            # anos de ano−10 a ano−1; a média exige ao menos um ano
            from .formula_engine import normalizar_crescimento

            if ano_base is None:
                from ..utils import relogio

                ano_base = relogio.hoje().year + 1
            saida.update(normalizar_crescimento(modelo, config, ano_base))
        return saida
    if cod_metodo == SEM_PROJECAO:
        motivo = (config.get('motivo') or '').strip()
        if not motivo:
            raise RegraNegocioError(
                "Informe o motivo: projeção zero declarada precisa de justificativa")
        return {'motivo': motivo[:200]}
    if cod_metodo == PROPOSTA_SETORIAL:
        try:
            return {'seq_projecao_versao': int(config.get('seq_projecao_versao'))}
        except (TypeError, ValueError):
            raise RegraNegocioError("Escolha a versão da proposta do setor")
    if cod_metodo == PROGRAMACAO:
        from . import previsao_programacao_service as programacao

        return programacao.normalizar(config)
    if cod_metodo in (FORMULA, LOA):
        return {}
    raise RegraNegocioError(f"Método '{cod_metodo}' não existe")


# ---------------------------------------------------------------------------
# Leitura e resolução (origem única)
# ---------------------------------------------------------------------------

def carregar_marcacoes(seq_simulador_cenario: int) -> dict:
    """{seq_qualificador: CenarioMetodo} do cenário."""
    from ..models import CenarioTecnica

    return {
        m.seq_qualificador: m
        for m in CenarioTecnica.query.filter_by(
            seq_simulador_cenario=seq_simulador_cenario).all()
    }


def config_da_marcacao(marcacao) -> dict:
    if marcacao is None or not marcacao.json_configuracao:
        return {}
    try:
        return json.loads(marcacao.json_configuracao)
    except (json.JSONDecodeError, TypeError):
        return {}


def marcacao_resolvida(qualificador, marcacoes: dict, memo: dict | None = None):
    """(marcação efetiva, é_própria) do qualificador — ou (None, False).

    Sobe pela cadeia de pais com conjunto de VISITADOS separado do memo (a
    lição da `categoria_resolvida`: sem ele a subida numa árvore ciclada não
    terminava). O memo guarda o caminho inteiro, para os irmãos reusarem.
    """
    if qualificador is None:
        return None, False
    if memo is None:
        memo = {}
    caminho = []
    vistos = set()
    no = qualificador
    resolvida = None
    while no is not None:
        if no.seq_qualificador in memo:
            resolvida = memo[no.seq_qualificador]
            break
        if no.seq_qualificador in vistos:
            raise no._erro_ciclo()
        vistos.add(no.seq_qualificador)
        caminho.append(no)
        if no.seq_qualificador in marcacoes:
            resolvida = marcacoes[no.seq_qualificador]
            break
        no = no.pai
    for visitado in caminho:
        memo[visitado.seq_qualificador] = resolvida
    propria = resolvida is not None and resolvida.seq_qualificador == qualificador.seq_qualificador
    return resolvida, propria


def exercicio_do_cenario(simulador) -> int | None:
    from .qualificador_service import resolver_exercicio_do_plano

    return resolver_exercicio_do_plano(simulador.ano_base)


# ---------------------------------------------------------------------------
# Abertura de exercício (previsao R21)
# ---------------------------------------------------------------------------

def planos_dos_cenarios() -> dict[int, int | None]:
    """Plano resolvido de cada cenário ATIVO — a fotografia que a abertura de
    exercício tira ANTES da cópia, para saber quem mudou de plano."""
    from ..models import SimuladorCenario

    return {c.seq_simulador_cenario: exercicio_do_cenario(c)
            for c in SimuladorCenario.query.filter_by(ind_status='A').all()}


def reapontar_cenarios_para_exercicio(ano_novo: int,
                                      planos_antes: dict[int, int | None]) -> int:
    """Re-aponta para o plano de `ano_novo` a configuração dos cenários cujo
    plano resolvido PASSOU a ser ele (R21, design D4): marcações, fórmulas
    próprias, ajustes e `seq_qualificador(es)` do JSON da perna.

    O casamento é pela `cod_rubrica_raiz` (única entre ativos do exercício —
    R30), não pelo mapa origem → espelho: o plano antigo do cenário pode não
    ser o de origem da cópia. Referência sem correspondente (qualificador
    inativo na origem, que já não é projetado) fica como está — nada é
    apagado. Sem commit: roda na transação da abertura, e falha aqui desfaz a
    abertura inteira. Devolve o número de cenários re-apontados.
    """
    from ..models import (
        CenarioDefinicao,
        CenarioExpressao,
        CenarioTecnica,
        Qualificador,
        SimuladorCenario,
    )
    from ..models.base import db

    afetados = [
        c.seq_simulador_cenario
        for c in SimuladorCenario.query.filter(
            SimuladorCenario.seq_simulador_cenario.in_(list(planos_antes))).all()
        if planos_antes[c.seq_simulador_cenario] != ano_novo
        and exercicio_do_cenario(c) == ano_novo
    ]
    if not afetados:
        return 0

    por_raiz = {
        q.cod_rubrica_raiz: q.seq_qualificador
        for q in Qualificador.query.filter_by(
            num_ano_exercicio=ano_novo, ind_status='A').all()
        if q.cod_rubrica_raiz is not None
    }
    traduzidos: dict[int, int] = {}

    def _no_plano_novo(seq):
        seq = int(seq)
        if seq not in traduzidos:
            q = Qualificador.query.get(seq)
            if q is None or q.num_ano_exercicio == ano_novo:
                traduzidos[seq] = seq
            else:
                traduzidos[seq] = por_raiz.get(q.cod_rubrica_raiz, seq)
        return traduzidos[seq]

    for modelo in (CenarioTecnica, CenarioExpressao):
        for linha in modelo.query.filter(
                modelo.seq_simulador_cenario.in_(afetados)).all():
            linha.seq_qualificador = _no_plano_novo(linha.seq_qualificador)

    for config in CenarioDefinicao.query.filter(
            CenarioDefinicao.seq_simulador_cenario.in_(afetados)).all():
        for ajuste in config.ajustes:
            ajuste.seq_qualificador = _no_plano_novo(ajuste.seq_qualificador)
        cfg = json.loads(config.json_configuracao or '{}')
        if not (cfg.get('seq_qualificador') or cfg.get('seq_qualificadores')):
            continue
        if cfg.get('seq_qualificador'):
            cfg['seq_qualificador'] = _no_plano_novo(cfg['seq_qualificador'])
        if cfg.get('seq_qualificadores'):
            cfg['seq_qualificadores'] = [_no_plano_novo(s)
                                         for s in cfg['seq_qualificadores']]
        config.json_configuracao = json.dumps(cfg)
    db.session.flush()
    return len(afetados)


def folhas_da_perna(perna: str, exercicio: int | None) -> list:
    from ..repositories import qualificador_repository as repo

    if perna == 'C':
        return repo.get_receita_qualificadores_folha(exercicio)
    return repo.get_despesa_qualificadores_folha(exercicio)


def folhas_sob(qualificador) -> list:
    """Folhas ativas da subárvore (o próprio nó, se for folha)."""
    if qualificador.is_folha():
        return [qualificador]
    return [q for q in qualificador.get_todos_filhos() if q.is_folha()]


# ---------------------------------------------------------------------------
# Escrita de marcações
# ---------------------------------------------------------------------------

def validar_no_do_cenario(simulador, qualificador, recorte: bool = True) -> None:
    """O nó pode receber marcação neste cenário? Ativo, do plano do
    exercício do cenário e (cenário setorial) dentro do recorte — origem única
    da gravação e da prévia da programação (R48)."""
    if qualificador is None or qualificador.ind_status != 'A':
        raise RegraNegocioError("Qualificador inexistente ou inativo")
    exercicio = exercicio_do_cenario(simulador)
    if exercicio is not None and qualificador.num_ano_exercicio != exercicio:
        raise RegraNegocioError(
            f"O qualificador {qualificador.num_qualificador} é do exercício "
            f"{qualificador.num_ano_exercicio}; o cenário de {simulador.ano_base} "
            f"usa o plano de {exercicio}")
    if recorte:
        _validar_recorte(simulador, qualificador)


def _validar_recorte(simulador, qualificador) -> None:
    if simulador.seq_setor_previsao is not None:
        from .setor_previsao_service import no_no_recorte

        if not no_no_recorte(qualificador, simulador.seq_setor_previsao):
            raise RegraNegocioError(
                f"O qualificador {qualificador.num_qualificador} está fora do "
                "recorte do setor deste cenário")


def definir_marcacao(seq_simulador_cenario: int, seq_qualificador: int,
                     cod_metodo: str, config: dict | None = None,
                     user_id: int | None = None, commit: bool = True):
    """Grava (insere ou substitui) a marcação do nó (RN02, RN04, RN09, RN24).

    Validações: cenário ativo; qualificador ativo do plano do exercício do
    cenário; método aplicável à perna; configuração válida; em cenário
    SETORIAL, nó dentro do recorte do setor; proposta setorial válida e sem
    sobreposição com outra proposta na mesma linhagem da árvore (RN28).
    """
    from ..models import CenarioTecnica, Qualificador
    from ..models.base import db

    from .simulador_cenario_service import cenario_ativo

    simulador = cenario_ativo(seq_simulador_cenario)  # R37
    qualificador = Qualificador.query.get(seq_qualificador)
    validar_no_do_cenario(simulador, qualificador, recorte=False)

    perna = perna_do_qualificador(qualificador)
    if perna is None:
        raise RegraNegocioError(
            f"O qualificador {qualificador.num_qualificador} não é de receita nem de despesa")

    bruto = config or {}
    if perna in pernas_do_metodo(cod_metodo, bruto):
        # R45: catálogo ANTES da configuração (a perna primeiro, a situação
        # depois — como a referência); MODELO vale pelo modelo interno
        from .catalogo_metodos_service import exigir_metodo_ativo

        exigir_metodo_ativo(bruto.get('modelo') if cod_metodo == MODELO else cod_metodo)
    config = normalizar_config(cod_metodo, config, simulador.ano_base)
    pernas = pernas_do_metodo(cod_metodo, config)
    if perna not in pernas:
        nome_perna = 'receita' if perna == 'C' else 'despesa'
        raise RegraNegocioError(
            f"{rotulo(cod_metodo, config)} não se aplica a {nome_perna}")

    _validar_recorte(simulador, qualificador)

    if cod_metodo == PROPOSTA_SETORIAL:
        _validar_proposta(simulador, qualificador, config['seq_projecao_versao'])
        _validar_sem_sobreposicao_de_propostas(seq_simulador_cenario, qualificador)

    marcacao = CenarioTecnica.query.filter_by(
        seq_simulador_cenario=seq_simulador_cenario,
        seq_qualificador=seq_qualificador).first()
    autor = user_id or cod_pessoa_atual()
    if marcacao is None:
        marcacao = CenarioTecnica(
            seq_simulador_cenario=seq_simulador_cenario,
            seq_qualificador=seq_qualificador,
            cod_pessoa_inclusao=autor)
        db.session.add(marcacao)
    else:
        marcacao.dat_alteracao = relogio.hoje()
        marcacao.cod_pessoa_alteracao = autor
    marcacao.cod_metodo = cod_metodo
    marcacao.json_configuracao = json.dumps(config)
    # `commit=False`: o chamador é dono da transação (criar/atualizar cenário
    # com as marcações do formulário — tudo ou nada, previsao R13).
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return marcacao


def remover_marcacao(seq_simulador_cenario: int, seq_qualificador: int,
                     commit: bool = True) -> bool:
    """Remove a marcação própria — o nó volta a herdar."""
    from ..models import CenarioTecnica
    from ..models.base import db
    from .simulador_cenario_service import cenario_ativo

    cenario_ativo(seq_simulador_cenario)  # R37: inativo é somente leitura

    marcacao = CenarioTecnica.query.filter_by(
        seq_simulador_cenario=seq_simulador_cenario,
        seq_qualificador=seq_qualificador).first()
    if marcacao is None:
        return False
    db.session.delete(marcacao)
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return True


# ---------------------------------------------------------------------------
# Marcações vindas do FORMULÁRIO do cenário (modo "por qualificador")
# ---------------------------------------------------------------------------

MANTER = '__MANTER__'  # linha com método que o formulário não edita (proposta, mensal)


def opcoes_do_formulario(perna: str, ativas: set | None = ...) -> list[tuple[str, str]]:
    """(valor, rótulo) do seletor de método de uma linha da árvore no
    formulário do cenário. Modelo vai achatado como `MODELO:<tipo>`."""
    from .catalogo_metodos_service import ativo, siglas_ativas

    if ativas is ...:  # R45: inativo fica fora das opções
        ativas = siglas_ativas()
    opcoes = [(cod, nome) for cod, nome in ((VALOR_FIXO, 'Valor fixo (anual)'),
                                            (PERCENTUAL, 'Percentual sobre o ano anterior'),
                                            (FORMULA, 'Fórmula')) if ativo(cod, ativas)]
    if perna in pernas_do_metodo(LOA, {}) and ativo(LOA, ativas):
        opcoes.append((LOA, 'LOA'))
    for modelo, nome in ROTULO_MODELO.items():
        # a média de crescimento exige anos de referência (R41), que o
        # formulário rápido não tem — fica na tela de métodos
        if modelo != 'MEDIA_CRESCIMENTO' and perna in pernas_do_metodo(MODELO, {'modelo': modelo}) \
                and ativo(modelo, ativas):
            opcoes.append((f'{MODELO}:{modelo}', f'Modelo · {nome}'))
    if ativo(SEM_PROJECAO, ativas):
        opcoes.append((SEM_PROJECAO, 'Sem projeção (informe o motivo)'))
    return opcoes


def valor_do_formulario(marcacao) -> tuple[str, str]:
    """(valor do seletor, parâmetro) de uma marcação existente, para o
    formulário. Métodos que o formulário não edita voltam como MANTER."""
    if marcacao is None:
        return '', ''
    config = config_da_marcacao(marcacao)
    metodo = marcacao.cod_metodo
    if metodo == VALOR_FIXO and config.get('valor_anual') is not None:
        return VALOR_FIXO, f"{float(config['valor_anual']):.2f}"
    if metodo == PERCENTUAL and config.get('anos_base') in (1, '1'):
        return PERCENTUAL, f"{float(config.get('percentual', 0)):g}"
    if metodo == MODELO:
        modelo = config.get('modelo')
        # o formulário só expressa o modelo com os defaults; ajuste fino
        # (treino por folha, mês/anos de referência) fica na tela de métodos
        editavel = not config.get('por_folha') and (
            modelo not in ('CRESCIMENTO_ANO', 'MEDIA_CRESCIMENTO')
            or (not config.get('anos_referencia')
                and config.get('mes_referencia') in (None, '')))
        return (f"{MODELO}:{modelo}", '') if editavel else (MANTER, '')
    if metodo in (FORMULA, LOA):
        return metodo, ''
    if metodo == SEM_PROJECAO:
        return SEM_PROJECAO, config.get('motivo', '')
    return MANTER, ''


def marcacoes_do_formulario(form) -> dict:
    """{seq_qualificador: (cod_metodo | '' | MANTER, config)} lidas do
    formulário (`metodo_<seq>` + `param_<seq>`). '' = herdar (sem marcação)."""
    saida = {}
    for chave in form.keys():
        if not chave.startswith('metodo_'):
            continue
        try:
            seq = int(chave[len('metodo_'):])
        except ValueError:
            continue
        valor = (form.get(chave) or '').strip()
        param = (form.get(f'param_{seq}') or '').strip()
        if valor in ('', MANTER):
            saida[seq] = (valor, {})
        elif valor.startswith(f'{MODELO}:'):
            saida[seq] = (MODELO, {'modelo': valor.split(':', 1)[1]})
        elif valor == VALOR_FIXO:
            saida[seq] = (VALOR_FIXO, {'valor_anual': param})
        elif valor == PERCENTUAL:
            # o formulário rápido é "sobre o ano anterior": grava os anos
            # EXPLÍCITOS — sem eles seria a base do cenário (R40)
            saida[seq] = (PERCENTUAL, {'percentual': param or '0', 'anos_base': 1})
        elif valor == SEM_PROJECAO:
            saida[seq] = (SEM_PROJECAO, {'motivo': param})
        else:
            saida[seq] = (valor, {})
    return saida


def aplicar_marcacoes_do_formulario(seq_simulador_cenario: int, marcacoes: dict,
                                    user_id: int | None = None) -> int:
    """Sincroniza as marcações do cenário com o formulário SEM commit (o
    serviço do cenário é o dono da transação). Linha '' remove a marcação
    própria; MANTER preserva a existente. Devolve quantas ficaram gravadas.

    Erro de negócio cita a rubrica — a mensagem sozinha ("informe o valor
    anual") não diria qual das quarenta linhas corrigir.
    """
    from ..models import Qualificador

    gravadas = 0
    for seq, (cod_metodo, config) in marcacoes.items():
        if cod_metodo == MANTER:
            gravadas += 1
            continue
        if not cod_metodo:
            remover_marcacao(seq_simulador_cenario, seq, commit=False)
            continue
        try:
            definir_marcacao(seq_simulador_cenario, seq, cod_metodo, config,
                             user_id, commit=False)
        except RegraNegocioError as exc:
            q = Qualificador.query.get(seq)
            rotulo_q = f"{q.num_qualificador} {q.dsc_qualificador}" if q else str(seq)
            raise RegraNegocioError(f"{rotulo_q}: {exc.mensagem}")
        gravadas += 1
    return gravadas


def nos_do_plano(exercicio: int | None) -> list[dict]:
    """Árvore do plano em profundidade (para o formulário do cenário)."""
    from ..repositories import qualificador_repository as repo

    linhas: list[dict] = []

    def visitar(q, nivel, vistos):
        if q.seq_qualificador in vistos:
            raise q._erro_ciclo()
        vistos = vistos | {q.seq_qualificador}
        filhos = sorted((f for f in q.filhos if f.ind_status == 'A'),
                        key=lambda f: f.num_qualificador)
        linhas.append({'q': q, 'nivel': nivel, 'folha': not filhos,
                       'perna': perna_do_qualificador(q)})
        for filho in filhos:
            visitar(filho, nivel + 1, vistos)

    for raiz in repo.get_root_qualificadores(exercicio):
        visitar(raiz, 0, frozenset())
    return linhas


def _validar_proposta(simulador, qualificador, seq_projecao_versao: int) -> None:
    """RN27/RN29: versão publicada de cenário setorial, não devolvida,
    homogênea (ano-base e periodicidade) e cujo setor cobre o nó marcado."""
    from ..models import ProjecaoVersao, SimuladorCenario
    from .setor_previsao_service import no_no_recorte

    versao = ProjecaoVersao.query.get(seq_projecao_versao)
    if versao is None or versao.ind_publicado != 'S':
        raise RegraNegocioError("A proposta precisa ser uma versão publicada")
    origem = SimuladorCenario.query.get(versao.seq_simulador_cenario)
    if origem is None or origem.seq_setor_previsao is None:
        raise RegraNegocioError("A versão escolhida não é de um cenário setorial")
    if origem.seq_simulador_cenario == simulador.seq_simulador_cenario:
        raise RegraNegocioError("Um cenário não pode usar a própria versão como proposta")
    if versao.cod_situacao_proposta == 'D':
        raise RegraNegocioError(
            "Esta versão foi devolvida ao setor — escolha outra versão")
    from .projecao_versao_service import MSG_SEM_METADADOS, interpretavel

    # R37: a versão é lida com os metadados DO CÁLCULO, não com o cenário atual
    if not interpretavel(versao):
        raise RegraNegocioError(MSG_SEM_METADADOS)
    if (versao.num_ano_base != simulador.ano_base
            or periodo_resolver.normalizar(versao.cod_periodicidade)
            != periodo_resolver.normalizar(simulador.cod_periodicidade)):
        raise RegraNegocioError(
            "A proposta tem ano-base ou periodicidade diferente deste cenário "
            f"({versao.num_ano_base}/{versao.cod_periodicidade} × "
            f"{simulador.ano_base}/{simulador.cod_periodicidade})")
    if not no_no_recorte(qualificador, origem.seq_setor_previsao):
        raise RegraNegocioError(
            f"O qualificador {qualificador.num_qualificador} está fora do "
            f"recorte do setor {origem.setor.sgl_setor if origem.setor else ''}")


def _validar_sem_sobreposicao_de_propostas(seq_simulador_cenario: int,
                                           qualificador) -> None:
    """RN28 — conflito é erro: duas propostas não podem cobrir a mesma folha.

    Com herança, proposta num ancestral e outra num descendente fariam a mais
    próxima vencer em SILÊNCIO; a regra recusa a sobreposição na gravação.
    """
    marcacoes = carregar_marcacoes(seq_simulador_cenario)
    propostas = {seq for seq, m in marcacoes.items()
                 if m.cod_metodo == PROPOSTA_SETORIAL
                 and seq != qualificador.seq_qualificador}
    if not propostas:
        return
    ancestrais = set()
    no = qualificador.pai
    while no is not None and no.seq_qualificador not in ancestrais:
        ancestrais.add(no.seq_qualificador)
        no = no.pai
    descendentes = {q.seq_qualificador for q in qualificador.get_todos_filhos()}
    conflito = propostas & (ancestrais | descendentes)
    if conflito:
        from ..models import Qualificador

        outro = Qualificador.query.get(next(iter(conflito)))
        raise RegraNegocioError(
            f"Conflito de propostas: {outro.num_qualificador} já recebe proposta "
            f"setorial e cobre as mesmas folhas de {qualificador.num_qualificador}")


# ---------------------------------------------------------------------------
# Realizado (bases de participação, perfil e percentual)
# ---------------------------------------------------------------------------

class _Realizado:
    """Realizado mensal por folha (ou grupo), em MAGNITUDE, pela série de
    previsão (raiz + correspondência entre exercícios).

    Memoizado por (folha, ano) numa execução — a mesma folha é consultada para
    participação, perfil e percentual.
    """

    def __init__(self):
        self._cache: dict = {}

    def mensal(self, seq_folha: int, ano: int) -> dict[int, float]:
        return self.mensal_conjunto((seq_folha,), ano)

    def mensal_conjunto(self, seqs, ano: int) -> dict[int, float]:
        """Magnitude por mês do ano para uma folha ou um GRUPO de folhas
        (destinos de desdobramento pendente, R32), pela série de previsão —
        origem única `serie_historica.serie_mensal` (raiz + correspondência)."""
        chave = (tuple(sorted(seqs)), ano)
        if chave in self._cache:
            return self._cache[chave]
        from .serie_historica import serie_mensal

        serie = serie_mensal(list(seqs), date(ano, 1, 1), date(ano, 12, 31))
        valores = {mes: abs(float(total or 0))
                   for (a, mes), total in serie.valores.items() if a == ano}
        self._cache[chave] = valores
        return valores

    def anual(self, seq_folha: int, ano: int) -> float:
        return sum(self.mensal(seq_folha, ano).values())

    def media_percentual(self, seqs, ano: int, anos: int, perna: str):
        """`(valores por mês, motivo de lacuna)` do percentual sobre N anos
        (R40, porte da referência): média do mês nos anos
        de ano−N a ano−1 em que o MÊS está no período carregado da perna
        (zero dentro dele; ausente fora). Nenhuma média ≠ 0 → lacuna."""
        from .serie_historica import periodo_carregado

        primeiro, ultimo = ano - anos, ano - 1
        motivo = ("Sem realizado na base do percentual ("
                  + (str(ultimo) if anos == 1 else f"{primeiro} a {ultimo}") + ").")
        periodo = periodo_carregado(perna, primeiro, ultimo)
        if periodo is None:
            return {}, motivo
        por_ano = {a: self.mensal_conjunto(seqs, a) for a in range(primeiro, ultimo + 1)}
        valores = {}
        for mes in range(1, 13):
            presentes = [por_ano[a].get(mes, 0.0) for a in range(primeiro, ultimo + 1)
                         if periodo.contem(a, mes)]
            if presentes:
                valores[mes] = sum(presentes) / len(presentes)
        if not any(valores.values()):
            return {}, motivo
        return valores, None

    def perfil_ultimo_ano_completo(self, seq_folhas, ano: int, perna: str) -> dict[int, float]:
        """Perfil mensal do ano COMPLETO mais recente antes de `ano` (R40,
        porte da referência): o ano conta se
        dezembro está no período carregado da perna e se o conjunto teve
        realizado nele; ano completo com soma zero é pulado. Nenhum → 1/12.
        Antes usava sempre o ano anterior, mesmo incompleto (out–dez em zero)."""
        from .serie_historica import periodo_carregado

        # janela ampla de 10 anos (a mesma do percentual, ANOS_MAXIMOS)
        periodo = periodo_carregado(perna, ano - 10, ano - 1)
        if periodo is not None:
            for candidato in range(periodo.fim[0], periodo.inicio[0] - 1, -1):
                if not periodo.contem(candidato, 12):
                    continue
                soma = Counter()
                for seq in seq_folhas:
                    soma.update(self.mensal(seq, candidato))
                total = sum(soma.values())
                if total > 0:
                    return {m: soma.get(m, 0.0) / total for m in range(1, 13)}
        return {m: 1 / 12 for m in range(1, 13)}


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------

class _Execucao:
    """Estado de uma execução das marcações de um cenário."""

    def __init__(self, simulador, marcacoes: dict):
        self.simulador = simulador
        self.marcacoes = marcacoes
        self.ano = simulador.ano_base
        self.periodicidade = periodo_resolver.normalizar(
            simulador.cod_periodicidade or periodo_resolver.MENSAL)
        self.datas = periodo_resolver.serie_de_datas(
            self.periodicidade, self.ano, simulador.num_periodos or 12)
        self.quota = Counter((d.year, d.month) for d in self.datas)
        self.realizado = _Realizado()
        self.linhas: dict[str, list] = {'C': [], 'D': []}
        self.status: dict[int, dict] = {}
        self.cobertas: dict[str, set] = {'C': set(), 'D': set()}
        self.avisos: list[str] = []
        self._parametros = None
        self._grupos: dict[int, object] = {}
        self._base = None
        self._base_avisada: set = set()
        #: folha → método efetivo quando o modelo recuou (R42)
        self.degradados: dict[int, str | None] = {}
        #: R47: grade das cotas (lida na 1ª marcação PROGRAMACAO) e o que
        #: cada marcação leu — vai para a versão
        self._grade_programacao = None
        self.programacao_usada: list[dict] = []
        #: R48: (marcação, configuração) das marcações que leram a grade
        self.programacao_marcacoes: list = []

    def grade_programacao(self) -> dict:
        if self._grade_programacao is None:
            from .programacao_service import grade

            self._grade_programacao = grade(self.ano)
        return self._grade_programacao

    def avisar(self, texto: str) -> None:
        if texto not in self.avisos:
            self.avisos.append(texto)

    # -- base do cenário (R40) ----------------------------------------------
    def base_do_cenario(self) -> tuple[dict, str]:
        """`(config, método)` da base do cenário (anos, pesos ou valor fixo)."""
        if self._base is None:
            try:
                config = json.loads(self.simulador.json_config_base or '{}')
            except (json.JSONDecodeError, TypeError):
                config = {}
            self._base = (config, self.simulador.cod_metodo_base or 'MEDIA_SIMPLES')
        return self._base

    def avisar_base(self, perna: str):
        """Aviso dos anos da base descartados — uma vez por perna."""
        from .formula_engine import aviso_anos_descartados

        config, metodo = self.base_do_cenario()
        if perna in self._base_avisada or metodo == 'VALOR_FIXO':
            return
        self._base_avisada.add(perna)
        aviso = aviso_anos_descartados(perna, config)
        if aviso:
            self.avisos.append(aviso)

    # -- emissão ----------------------------------------------------------
    def emitir_mensal(self, perna, seq_folha, valores_mes: dict[int, float],
                      cod_metodo, seq_calculo):
        """Emite a série na periodicidade do cenário a partir de valores por
        MÊS. ANUAL soma os meses; quinzenal/semanal rateiam o mês pela quota
        de períodos que ele tem na série (mecanismo do R15)."""
        if self.periodicidade == periodo_resolver.ANUAL:
            total = sum(valores_mes.get(m, 0.0) for m in range(1, 13))
            for d in self.datas:
                self._linha(perna, d, seq_folha, total, cod_metodo, seq_calculo)
            return
        for d in self.datas:
            quota = self.quota[(d.year, d.month)] or 1
            valor = valores_mes.get(d.month, 0.0) / quota
            self._linha(perna, d, seq_folha, valor, cod_metodo, seq_calculo)

    def _linha(self, perna, data, seq_folha, valor, cod_metodo, seq_calculo,
               seq_correspondencia=None):
        self.linhas[perna].append({
            'data': data,
            'seq_qualificador': seq_folha,
            'valor_projetado': abs(float(valor or 0)),
            'cod_metodo': cod_metodo,
            'seq_qualificador_calculo': seq_calculo,
            'seq_correspondencia_rubrica': seq_correspondencia,
        })

    def emitir_grupo(self, perna, grupo, valores_mes: dict[int, float], cod_metodo,
                     seq_no):
        """Valor do GRUPO de destinos com distribuição pendente (R32): linhas
        sem rubrica, identificadas pela correspondência — contadas UMA vez;
        os destinos ficam com status de distribuição pendente."""
        estado, membros = grupo
        inicio = len(self.linhas[perna])
        self.emitir_mensal(perna, None, valores_mes, cod_metodo, seq_no)
        for linha in self.linhas[perna][inicio:]:
            linha['seq_correspondencia_rubrica'] = estado.seq
        codigos = ', '.join(sorted(f.num_qualificador for f in membros))
        for folha in membros:
            self.marcar(folha.seq_qualificador, STATUS_DISTRIBUICAO_PENDENTE,
                        f"Desdobramento sem divisão definida: o valor foi projetado no "
                        f"grupo ({codigos}) e aparece na linha não detalhada — registre "
                        "o rateio na tela de correspondências", cod_metodo, seq_no)

    def grupo_pendente(self, folha):
        """Desdobramento PENDENTE de que a folha é destino e que alcança a
        janela de histórico deste ano-base — ou None. Memoizado."""
        seq = folha.seq_qualificador
        if seq not in self._grupos:
            from .serie_historica import grupo_pendente_da

            estado = grupo_pendente_da(seq)
            if estado is not None and estado.ano_vigencia <= self.ano - ALCANCE_DA_PENDENCIA:
                estado = None
            self._grupos[seq] = estado
        return self._grupos[seq]

    def marcar(self, seq_folha, status, nota='', metodo=None, seq_no=None):
        self.status[seq_folha] = {'status': status, 'nota': nota,
                                  'cod_metodo': metodo, 'seq_no': seq_no}

    # -- participação -----------------------------------------------------
    def participacao(self, folhas: list) -> dict[int, float]:
        """Peso de cada folha no realizado do ano anterior ao ano-base.

        Sem realizado no ano anterior em NENHUMA folha, usa a média dos três
        anos anteriores; persistindo zero, pesos zero (folha sem participação,
        visível na cobertura — nunca rateio igual inventado).
        """
        pesos = {q.seq_qualificador: self.realizado.anual(q.seq_qualificador, self.ano - 1)
                 for q in folhas}
        if sum(pesos.values()) <= 0:
            pesos = {q.seq_qualificador: sum(
                self.realizado.anual(q.seq_qualificador, self.ano - k) for k in (1, 2, 3))
                for q in folhas}
        total = sum(pesos.values())
        if total <= 0:
            return {seq: 0.0 for seq in pesos}
        return {seq: peso / total for seq, peso in pesos.items()}

    def participacao_unidades(self, unidades: list) -> dict:
        """Peso de cada UNIDADE (folha ou grupo pendente) no realizado do ano
        anterior (fallback três anos) — o grupo pesa pelo realizado conjunto,
        que inclui a origem antes da vigência (R31)."""
        def _anual(unidade, ano):
            return sum(self.realizado.mensal_conjunto(_seqs_da_unidade(unidade), ano).values())

        pesos = {_chave(u): _anual(u, self.ano - 1) for u in unidades}
        if sum(pesos.values()) <= 0:
            pesos = {_chave(u): sum(_anual(u, self.ano - k) for k in (1, 2, 3))
                     for u in unidades}
        total = sum(pesos.values())
        if total <= 0:
            return {chave: 0.0 for chave in pesos}
        return {chave: peso / total for chave, peso in pesos.items()}

    def parametros(self) -> dict:
        if self._parametros is None:
            from ..repositories import formula_repository as f_repo

            self._parametros = {
                v.nom_parametro: float(v.val_parametro)
                for v in f_repo.get_valores_cenario(self.simulador.seq_simulador_cenario)}
        return self._parametros


def projetar(simulador, marcacoes: dict | None = None) -> dict:
    """Executa as marcações do cenário.

    Devolve `{'linhas': {'C': [...], 'D': [...]}, 'cobertas': {'C': set, 'D': set},
    'status': {seq_folha: {...}}, 'avisos': [...]}` — `cobertas` são as folhas
    cujo método vem de uma marcação (a configuração da perna não as projeta).
    """
    if marcacoes is None:
        marcacoes = carregar_marcacoes(simulador.seq_simulador_cenario)
    ex = _Execucao(simulador, marcacoes)
    if not marcacoes:
        return _saida(ex)

    exercicio = exercicio_do_cenario(simulador)
    setor = simulador.seq_setor_previsao
    if setor is not None:
        from .setor_previsao_service import no_no_recorte
    memo: dict = {}
    memo_setor: dict = {}
    grupos: dict[int, list] = {}
    for perna in ('C', 'D'):
        for folha in folhas_da_perna(perna, exercicio):
            # Cenário setorial só projeta o recorte do setor (RN24) — um bloco
            # marcado pode conter folha de outro setor (marcação própria).
            if setor is not None and not no_no_recorte(folha, setor, memo_setor):
                continue
            marcacao, _propria = marcacao_resolvida(folha, marcacoes, memo)
            if marcacao is None:
                continue
            ex.cobertas[perna].add(folha.seq_qualificador)
            grupos.setdefault(marcacao.seq_qualificador, []).append(folha)

    for seq_no, folhas in grupos.items():
        marcacao = marcacoes[seq_no]
        perna = perna_do_qualificador(folhas[0])
        config = config_da_marcacao(marcacao)
        try:
            _projetar_grupo(ex, perna, marcacao, config, folhas)
        except RegraNegocioError as exc:
            for folha in folhas:
                ex.marcar(folha.seq_qualificador, STATUS_LACUNA, str(exc),
                          marcacao.cod_metodo, seq_no)
    _avisar_cotas_em_comum(ex)
    return _saida(ex)


def _avisar_cotas_em_comum(ex) -> None:
    """R48: dois nós PROGRAMACAO não aninhados com cota em comum na grade
    — o valor pode estar contado duas vezes. Aninhados já têm o aviso de
    descendente com método próprio."""
    if len(ex.programacao_marcacoes) < 2:
        return
    from . import previsao_programacao_service as programacao

    linhas = ex.grade_programacao()['linhas']
    pares = sorted(((m, c) for m, c in ex.programacao_marcacoes if m.qualificador is not None),
                   key=lambda par: par[0].qualificador.num_qualificador)
    acima = {m.seq_qualificador: {q.seq_qualificador for q in programacao._ancestrais(m.qualificador)}
             for m, _ in pares}
    for i, (a, config_a) in enumerate(pares):
        for b, config_b in pares[i + 1:]:
            if a.seq_qualificador in acima[b.seq_qualificador] \
                    or b.seq_qualificador in acima[a.seq_qualificador]:
                continue
            comum = programacao.em_comum(linhas, config_a, config_b)
            if comum:
                ex.avisar(programacao.MSG_EM_COMUM.format(
                    a=a.qualificador.num_qualificador, b=b.qualificador.num_qualificador,
                    ano=ex.ano, valor=programacao.moeda(comum)))


def _saida(ex: _Execucao) -> dict:
    _anotar_degradados(ex)
    saida = {'linhas': ex.linhas, 'cobertas': ex.cobertas,
             'status': ex.status, 'avisos': ex.avisos}
    if ex._grade_programacao is not None:
        # R47: a versão guarda o que foi lido — retificar a cota depois não
        # muda a explicação deste número
        saida['programacao'] = {'ano': ex.ano,
                                'lido_em': ex._grade_programacao['lido_em'].isoformat(),
                                'marcacoes': ex.programacao_usada}
    return saida


def _chave(unidade):
    return ('G', unidade[0].seq) if isinstance(unidade, tuple) else ('F', unidade.seq_qualificador)


def _seqs_da_unidade(unidade) -> tuple:
    if isinstance(unidade, tuple):
        return tuple(f.seq_qualificador for f in unidade[1])
    return (unidade.seq_qualificador,)


def _unidades(ex: _Execucao, folhas: list, metodo, seq_no) -> list:
    """Folhas comuns + GRUPOS de destinos de desdobramento pendente (R32).

    Grupo só existe com TODOS os destinos presentes; destino cujo grupo está
    incompleto vira lacuna citando os que faltam — a rubrica sozinha não tem
    a série anterior à vigência, e projetá-la sem ela inventaria a divisão.
    """
    from .correspondencia_rubrica_service import rubrica_da_raiz

    unidades, por_corr = [], {}
    for folha in folhas:
        estado = ex.grupo_pendente(folha)
        if estado is None:
            unidades.append(folha)
        else:
            por_corr.setdefault(estado.seq, (estado, []))[1].append(folha)
    for estado, membros in por_corr.values():
        presentes = {f.cod_rubrica_raiz for f in membros}
        faltam = set(estado.destinos) - presentes
        if not faltam:
            unidades.append((estado, membros))
            continue
        codigos = ', '.join(sorted(
            (rubrica_da_raiz(r).num_qualificador if rubrica_da_raiz(r) else str(r))
            for r in faltam))
        for folha in membros:
            ex.marcar(folha.seq_qualificador, STATUS_LACUNA,
                      f"Destino de desdobramento sem divisão definida: projete junto com "
                      f"{codigos} (marque o bloco que reúne todos os destinos) ou registre "
                      "o rateio", metodo, seq_no)
    return unidades


def _projetar_grupo(ex: _Execucao, perna: str, marcacao, config: dict, folhas: list):
    metodo = marcacao.cod_metodo
    seq_no = marcacao.seq_qualificador
    no_folha = len(folhas) == 1 and folhas[0].seq_qualificador == seq_no
    calc = None if no_folha else seq_no

    if metodo == SEM_PROJECAO:
        for folha in folhas:
            ex.emitir_mensal(perna, folha.seq_qualificador, {}, metodo, calc)
            ex.marcar(folha.seq_qualificador, STATUS_DECLARADA,
                      config.get('motivo', ''), metodo, seq_no)
        return

    if metodo == PERCENTUAL:
        fator = 1 + float(config.get('percentual', 0)) / 100
        for unidade in _unidades(ex, folhas, metodo, seq_no):
            seqs = _seqs_da_unidade(unidade)
            if config.get('anos_base'):
                valores, motivo = ex.realizado.media_percentual(
                    seqs, ex.ano, int(config['anos_base']), perna)
            else:
                valores, motivo = _base_do_cenario_percentual(ex, perna, seqs)
            valores = {m: v * fator for m, v in valores.items()}
            if isinstance(unidade, tuple):
                if motivo:
                    for membro in unidade[1]:
                        ex.marcar(membro.seq_qualificador, STATUS_LACUNA, motivo,
                                  metodo, seq_no)
                    continue
                ex.emitir_grupo(perna, unidade, valores, metodo, seq_no)
                continue
            if motivo:
                ex.marcar(unidade.seq_qualificador, STATUS_LACUNA, motivo, metodo, seq_no)
                continue
            ex.emitir_mensal(perna, unidade.seq_qualificador, valores, metodo, calc)
            _status_por_valor(ex, unidade, valores, metodo, seq_no,
                              'Sem realizado na base do percentual')
        return

    if metodo == LOA:
        from ..models import Loa

        for folha in folhas:
            # LOA é orçamento DO EXERCÍCIO (linha do plano), não série.
            loa = Loa.query.filter_by(seq_qualificador=folha.seq_qualificador,  # guarda-raiz: não é série
                                      num_ano=ex.ano, ind_status='A').first()
            if loa is None:
                ex.marcar(folha.seq_qualificador, STATUS_LACUNA,
                          f"Sem LOA {ex.ano} para a rubrica", metodo, seq_no)
                continue
            perfil = ex.realizado.perfil_ultimo_ano_completo(
                [folha.seq_qualificador], ex.ano, perna)
            valores = {m: float(loa.val_loa) * perfil[m] for m in range(1, 13)}
            ex.emitir_mensal(perna, folha.seq_qualificador, valores, metodo, calc)
            ex.marcar(folha.seq_qualificador, STATUS_PROJETADA, '', metodo, seq_no)
        return

    if metodo == FORMULA:
        _projetar_formula(ex, perna, folhas, metodo, seq_no, calc)
        return

    if metodo == PROPOSTA_SETORIAL:
        _projetar_proposta(ex, perna, config, folhas, seq_no)
        return

    if metodo == PROGRAMACAO:
        _projetar_programacao(ex, perna, marcacao, config, folhas, calc)
        return

    if metodo in (VALOR_FIXO, MODELO):
        unidades = _unidades(ex, folhas, metodo, seq_no)
        if not unidades:
            return
        if metodo == MODELO and (config.get('por_folha') or no_folha):
            for unidade in unidades:
                membros = list(unidade[1]) if isinstance(unidade, tuple) else [unidade]
                total_mes = _treinar(ex, perna, config, membros, seq_no)
                if total_mes is None:
                    continue
                if isinstance(unidade, tuple):
                    ex.emitir_grupo(perna, unidade, total_mes, metodo, seq_no)
                    continue
                ex.emitir_mensal(perna, unidade.seq_qualificador, total_mes, metodo,
                                 None if no_folha else seq_no)
                _status_por_valor(ex, unidade, total_mes, metodo, seq_no,
                                  'O modelo projetou zero')
            return
        alcancadas = [f for u in unidades
                      for f in (u[1] if isinstance(u, tuple) else [u])]
        if metodo == VALOR_FIXO:
            total_mes = _valor_fixo_mensal(ex, perna, config, alcancadas)
        else:
            total_mes = _treinar(ex, perna, config, alcancadas, seq_no)
            if total_mes is None:
                return
        _distribuir(ex, perna, unidades, total_mes, metodo, seq_no, calc)
        return

    raise RegraNegocioError(f"Método '{metodo}' não existe")


def _base_do_cenario_percentual(ex, perna, seqs):
    """`(valores, motivo)` do percentual SEM anos próprios: a base
    multi-ano do cenário (R40, porte da referência)."""
    from .formula_engine import MSG_SEM_REALIZADO_NA_BASE, base_mensal

    config, metodo = ex.base_do_cenario()
    ex.avisar_base(perna)
    try:
        valores = base_mensal(seqs, metodo, config, perna)
    except RegraNegocioError as exc:
        return {}, str(exc)
    if not valores:
        return {}, MSG_SEM_REALIZADO_NA_BASE
    return valores, None


def _status_por_valor(ex, folha, valores, metodo, seq_no, nota_zero):
    if sum(valores.values()) > 0:
        ex.marcar(folha.seq_qualificador, STATUS_PROJETADA, '', metodo, seq_no)
    else:
        ex.marcar(folha.seq_qualificador, STATUS_LACUNA, nota_zero, metodo, seq_no)


def _projetar_programacao(ex, perna, marcacao, config, folhas, calc):
    """R47: Σ das cotas filtradas de `ano_base` × fator. Folha (ou nó com
    uma só unidade) recebe o total inteiro, mesmo sem realizado; nó rateia
    pela participação. Sem cronograma, sem valor no horizonte ou sem realizado
    para ratear viram lacuna com aviso — nunca valor inventado."""
    from . import previsao_programacao_service as programacao

    seq_no = marcacao.seq_qualificador
    codigo_no = marcacao.qualificador.num_qualificador if marcacao.qualificador else str(seq_no)

    def lacuna(motivo, alvo=folhas, aviso=None):
        for folha in alvo:
            ex.marcar(folha.seq_qualificador, STATUS_LACUNA, motivo, PROGRAMACAO, seq_no)
        ex.avisar(aviso or motivo)

    _avisar_descendentes_proprios(ex, marcacao, codigo_no)
    grade = ex.grade_programacao()
    if not grade['linhas']:
        lacuna(programacao.MSG_SEM_CRONOGRAMA.format(ano=ex.ano))
        return
    totais = programacao.totais(grade['linhas'], config)
    # os totais vão para a versão ANTES do teste do tudo zero (como a referência)
    ex.programacao_usada.append({'codigo': codigo_no, 'configuracao': config,
                                 'totais_mensais': [float(totais[m]) for m in range(1, 13)]})
    ex.programacao_marcacoes.append((marcacao, config))
    # só os meses do HORIZONTE contam: cenário de 6 meses com cota só em
    # setembro é lacuna, não projeção zero (R40)
    meses = (set(range(1, 13)) if ex.periodicidade == periodo_resolver.ANUAL
             else {d.month for d in ex.datas})
    if not any(totais[m] for m in meses):
        lacuna(programacao.MSG_SEM_VALOR.format(ano=ex.ano, no=codigo_no,
                                                descricao=programacao.descricao(config)))
        return
    zerados = sorted(m for m in meses if not totais[m])
    if zerados:
        ex.avisar(programacao.MSG_MESES_ZERADOS.format(
            no=codigo_no, meses=programacao.lista_de_meses(zerados), ano=ex.ano))
    if (ex.simulador.num_periodos or 12) > periodo_resolver.MAXIMO_POR_PERIODICIDADE[ex.periodicidade]:
        ex.avisar(programacao.MSG_HORIZONTE.format(ano=ex.ano))
    total_mes = {m: float(v) for m, v in totais.items()}

    unidades = _unidades(ex, folhas, PROGRAMACAO, seq_no)
    if not unidades:
        return
    if len(unidades) == 1:
        unidade = unidades[0]
        if isinstance(unidade, tuple):
            ex.emitir_grupo(perna, unidade, total_mes, PROGRAMACAO, seq_no)
            return
        ex.emitir_mensal(perna, unidade.seq_qualificador, total_mes, PROGRAMACAO, calc)
        ex.marcar(unidade.seq_qualificador, STATUS_PROJETADA, '', PROGRAMACAO, seq_no)
        return
    if not any(ex.participacao_unidades(unidades).values()):
        # só as folhas das unidades: o destino de desdobramento incompleto
        # mantém a nota própria que `_unidades` gravou (R32)
        lacuna(programacao.MSG_SEM_REALIZADO,
               [f for u in unidades for f in (u[1] if isinstance(u, tuple) else [u])],
               programacao.MSG_SEM_REALIZADO_AVISO.format(no=codigo_no))
        return
    _distribuir(ex, perna, unidades, total_mes, PROGRAMACAO, seq_no, calc)


def _avisar_descendentes_proprios(ex, marcacao, codigo_no):
    """Descendente com método próprio sob nó PROGRAMACAO fica fora do total
    do nó e é projetado por fora — o valor pode estar contado duas vezes
    (antecipado da CH-39c, achado da revisão da 39b)."""
    from . import previsao_programacao_service as programacao

    for outra in ex.marcacoes.values():
        if outra.seq_qualificador == marcacao.seq_qualificador or outra.qualificador is None:
            continue
        no, vistos = outra.qualificador.pai, set()
        while no is not None and no.seq_qualificador not in vistos:
            if no.seq_qualificador == marcacao.seq_qualificador:
                sigla = outra.cod_metodo
                if sigla == MODELO:
                    sigla = config_da_marcacao(outra).get('modelo') or MODELO
                ex.avisar(programacao.MSG_DESCENDENTE.format(
                    outra=outra.qualificador.num_qualificador, sigla=sigla, no=codigo_no))
                break
            vistos.add(no.seq_qualificador)
            no = no.pai


def _valor_fixo_mensal(ex, perna, config, folhas) -> dict[int, float]:
    """Total do NÓ por mês: anual × perfil do ÚLTIMO ANO COMPLETO com
    realizado do nó (R40; fallback 1/12) ou os doze valores informados."""
    if config.get('valores_mensais'):
        return {int(m): float(v) for m, v in config['valores_mensais'].items()}
    perfil = ex.realizado.perfil_ultimo_ano_completo(
        [q.seq_qualificador for q in folhas], ex.ano, perna)
    return _ratear_em_centavos(float(config.get('valor_anual') or 0), perfil)


def _ratear_em_centavos(total: float, pesos: dict) -> dict:
    """Reparte `total` pelos pesos em CENTAVOS, com o resíduo do
    arredondamento no maior peso — a soma das partes é exatamente o total
    (RN13). Sem isso, R$ 5.000.000,00 distribuídos pelo perfil mensal viravam
    R$ 4.999.999,99 nas folhas."""
    partes = {chave: round(total * peso, 2) for chave, peso in pesos.items()}
    if partes:
        maior = max(pesos, key=pesos.get)
        partes[maior] = round(partes[maior] + round(total, 2) - round(sum(partes.values()), 2), 2)
    return partes


def _distribuir(ex, perna, unidades, total_mes, metodo, seq_no, calc):
    """RN05/RN13: total do nó → UNIDADES (folhas e grupos pendentes) pela
    participação histórica; a de maior peso absorve o arredondamento (soma de
    controle exata). Grupo pendente recebe a sua parte inteira, sem rubrica
    (R32) — a divisão entre os destinos não é inventada."""
    pesos = ex.participacao_unidades(unidades)
    folhas = [f for u in unidades for f in (u[1] if isinstance(u, tuple) else [u])]
    if not any(pesos.values()):
        for folha in folhas:
            ex.marcar(folha.seq_qualificador, STATUS_SEM_PARTICIPACAO,
                      'Nenhuma folha do bloco tem realizado para ratear', metodo, seq_no)
        ex.avisos.append(
            f"Bloco {folhas[0].pai.num_qualificador if folhas[0].pai else ''}: "
            "sem realizado para distribuir — o total não foi projetado")
        return
    por_mes = {m: _ratear_em_centavos(v, pesos) for m, v in total_mes.items()}
    for unidade in unidades:
        chave = _chave(unidade)
        valores = {m: partes[chave] for m, partes in por_mes.items()}
        if isinstance(unidade, tuple):
            ex.emitir_grupo(perna, unidade, valores, metodo, seq_no)
            continue
        seq = unidade.seq_qualificador
        ex.emitir_mensal(perna, seq, valores, metodo, calc)
        if pesos[chave] <= 0:
            ex.marcar(seq, STATUS_SEM_PARTICIPACAO,
                      'Sem realizado: participação zero no bloco', metodo, seq_no)
        else:
            ex.marcar(seq, STATUS_PROJETADA, '', metodo, seq_no)


def _treinar(ex, perna, config, folhas, seq_no) -> dict[int, float] | None:
    """Treina o modelo na série das folhas (soma costurada por raiz) e devolve
    o total projetado por MÊS do ano-base. Insuficiência vira lacuna com nota
    — nunca projeção zero em silêncio (R12)."""

    from . import modelos_economicos_service as modelos

    modelo = config.get('modelo')
    seqs = [q.seq_qualificador for q in folhas]

    def _lacuna(nota):
        for folha in folhas:
            ex.marcar(folha.seq_qualificador, STATUS_LACUNA, nota, MODELO, seq_no)
        return None

    if modelo in ('CRESCIMENTO_ANO', 'MEDIA_CRESCIMENTO'):
        from .formula_engine import (
            normalizar_crescimento,
            projetar_crescimento_ultimo_ano,
            projetar_media_crescimento_anos,
        )

        try:
            # R41: revalida no cálculo — o ano-base pode ter mudado depois
            # da gravação (marcação mantida); erro de negócio vira lacuna
            normalizada = normalizar_crescimento(modelo, config, ex.ano)
            mes_ref = normalizada.get('mes_referencia')
            anos = normalizada['anos_referencia']
            if modelo == 'CRESCIMENTO_ANO':
                # só o crescimento do ano tem o ano anterior como padrão
                df = projetar_crescimento_ultimo_ano(
                    seq_qualificadores=seqs, ano_projecao=ex.ano,
                    ano_referencia=max(anos) if anos else ex.ano - 1,
                    mes_referencia=mes_ref, num_periodos=12)
            else:
                df = projetar_media_crescimento_anos(
                    seq_qualificadores=seqs, ano_projecao=ex.ano,
                    anos_referencia=anos, mes_referencia=mes_ref, num_periodos=12)
        except RegraNegocioError as exc:  # R41: ano sem mês encerrado, média sem anos
            return _lacuna(str(exc))
        degradacao = getattr(df, 'attrs', {}).get('degradacao')
        if degradacao:
            ex.avisos.append(degradacao)  # a mensagem já traz o rótulo
        return _df_por_mes(df, ex.ano)

    janela, _ = MODELOS_DE_SERIE[modelo]
    minimo = modelos.MINIMO_DE_MESES[modelo]
    # R40: série do período carregado da perna (zeros dentro dele contam);
    # os zeros à esquerda só saem se sobrar o mínimo do modelo
    presentes = modelos.obter_serie_do_ano_base(seqs, ex.ano, janela, perna=perna)
    if modelo == 'MEDIA_HISTORICA':
        historico = presentes
        if len(historico) < minimo:
            return _lacuna(
                f"Histórico insuficiente para a média histórica: {len(historico)} "
                f"meses, mínimo {minimo}.")
    else:
        historico = modelos.serie_de_treino(presentes, minimo)
        if len(historico) < minimo:
            return _lacuna(
                f"Histórico insuficiente para {ROTULO_MODELO[modelo]}: "
                f"{len(presentes)} de {minimo} meses. Sugestão: projete no nó pai "
                "(a marcação no pai treina a série somada das folhas).")
    motor = {
        'HOLT_WINTERS': modelos.projetar_holt_winters,
        'ARIMA': modelos.projetar_arima,
        'SARIMA': modelos.projetar_sarima,
        'XGBOOST': modelos.projetar_xgboost,
        'LIGHTGBM': modelos.projetar_lightgbm,
        'MEDIA_HISTORICA': modelos.projetar_media_historica,
    }[modelo]
    try:
        df = modelos.projetar_com_memoria(modelo, motor, historico, 12,
                                          config.get('parametros') or {}, ex.ano)
    except RegraNegocioError:
        raise
    except Exception as exc:  # rede de segurança: a queda da R42 cobre os motores
        return _lacuna(f"{ROTULO_MODELO[modelo]} indisponível ({type(exc).__name__})")
    attrs = getattr(df, 'attrs', {})
    avisos = attrs.get('avisos') or ([attrs['degradacao']] if attrs.get('degradacao') else [])
    if avisos:
        codigo = _codigo_do_no(seq_no, folhas)
        # R42: aviso por rubrica, prefixado pelo CÓDIGO (o texto já traz o modelo)
        ex.avisos.extend(f"{codigo}: {aviso}" for aviso in avisos)
    if attrs.get('degradado'):
        for folha in folhas:
            ex.degradados[folha.seq_qualificador] = attrs.get('metodo_efetivo')
    return _df_por_mes(df, ex.ano)


def _codigo_do_no(seq_no, folhas) -> str:
    from ..models import Qualificador
    from ..models.base import db

    if len(folhas) == 1 and getattr(folhas[0], 'num_qualificador', None):
        return folhas[0].num_qualificador
    no = db.session.get(Qualificador, seq_no) if seq_no else None
    return no.num_qualificador if no is not None else str(seq_no)


MSG_RECUO = "Projetada por um método mais simples que o pedido, por recuo do modelo"


def _anotar_degradados(ex) -> None:
    """Folhas PROJETADAS por recuo (R42) ganham `degradado` e o método
    efetivo no status — a cobertura explica."""
    for seq, efetivo in ex.degradados.items():
        info = ex.status.get(seq)
        if info and info['status'] == STATUS_PROJETADA:
            info['degradado'] = True
            info['metodo_efetivo'] = efetivo


def _df_por_mes(df, ano: int) -> dict[int, float]:
    import pandas as pd

    if df is None or len(df) == 0:
        return {}
    saida = Counter()
    for _, linha in df.iterrows():
        data = pd.Timestamp(linha['data'])
        if data.year != ano:
            continue
        saida[data.month] += abs(float(linha.get('valor_projetado', 0) or 0))
    return dict(saida)


def formula_da_folha(seq_simulador_cenario: int, seq_qualificador: int):
    """(expressão, origem) — própria do cenário vence a da biblioteca (RN18).
    `(None, None)` quando a folha não tem fórmula nenhuma."""
    from ..models import CenarioExpressao, RubricaCalculo

    propria = CenarioExpressao.query.filter_by(
        seq_simulador_cenario=seq_simulador_cenario,
        seq_qualificador=seq_qualificador).first()
    if propria is not None:
        return propria.dsc_formula_expressao, 'CENARIO'
    biblioteca = RubricaCalculo.query.filter_by(
        seq_qualificador=seq_qualificador, ind_status='A').first()
    if biblioteca is not None:
        return biblioteca.dsc_formula_expressao, 'BIBLIOTECA'
    return None, None


def _projetar_formula(ex, perna, folhas, metodo, seq_no, calc):
    from .formula_engine import (
        avaliar_formula, base_anual, base_mensal, motivo_da_formula, usa_base,
    )

    config_base, metodo_base = ex.base_do_cenario()
    for folha in folhas:
        seq = folha.seq_qualificador
        expressao, _origem = formula_da_folha(ex.simulador.seq_simulador_cenario, seq)
        if expressao is None:
            ex.marcar(seq, STATUS_LACUNA,
                      'Folha sem fórmula (nem própria do cenário, nem na biblioteca)',
                      metodo, seq_no)
            continue
        try:
            if usa_base(expressao):
                # R40: base mês a mês; ano descartado avisa uma vez (antes do
                # cálculo, mesmo que toda folha caia em lacuna); nenhum ano
                # carregado / rubrica sem série viram LACUNA da folha
                ex.avisar_base(perna)
                bases = base_mensal([seq], metodo_base, config_base, perna)
            else:
                bases = {mes: 0.0 for mes in range(1, 13)}
            if ex.periodicidade == periodo_resolver.ANUAL:
                total = avaliar_formula(expressao, {**ex.parametros(),
                                                    'base': base_anual(bases, metodo_base)})
                valores = {1: total}  # ANUAL: emitir_mensal soma os meses
            else:
                valores = {mes: avaliar_formula(expressao, {**ex.parametros(), 'base': base})
                           for mes, base in sorted(bases.items())}
        except RegraNegocioError as exc:
            ex.marcar(seq, STATUS_LACUNA, motivo_da_formula(exc), metodo, seq_no)
            continue
        except ValueError as exc:
            ex.marcar(seq, STATUS_LACUNA,
                      f"Fórmula não pôde ser avaliada: {exc}", metodo, seq_no)
            continue
        ex.emitir_mensal(perna, seq, valores, metodo, calc)
        _status_por_valor(ex, folha, valores, metodo, seq_no, 'A fórmula resultou em zero')


def _projetar_proposta(ex, perna, config, folhas, seq_no):
    """Copia da versão fixada as linhas das folhas do nó marcado (RN27/RN28)."""
    from ..models import ProjecaoValor, ProjecaoVersao, SimuladorCenario

    seq_versao = config.get('seq_projecao_versao')
    versao = ProjecaoVersao.query.get(seq_versao) if seq_versao else None
    origem = SimuladorCenario.query.get(versao.seq_simulador_cenario) if versao else None
    problema = None
    if versao is None or origem is None:
        problema = 'A versão da proposta não existe mais'
    elif versao.cod_situacao_proposta == 'D':
        problema = 'A versão fixada foi devolvida ao setor'
    elif versao.num_ano_base is None or not versao.cod_periodicidade:
        problema = 'A versão da proposta não tem metadados de interpretação'
    elif (versao.num_ano_base != ex.ano or periodo_resolver.normalizar(versao.cod_periodicidade)
          != ex.periodicidade):
        problema = 'Proposta com ano-base ou periodicidade diferente do cenário'
    if problema:
        for folha in folhas:
            ex.marcar(folha.seq_qualificador, STATUS_LACUNA, problema,
                      PROPOSTA_SETORIAL, seq_no)
        return

    alvo = {q.seq_qualificador for q in folhas}
    recebidas = set()
    ignoradas = set()
    for linha in ProjecaoValor.query.filter_by(
            seq_projecao_versao=seq_versao, cod_tipo=perna).all():
        if linha.seq_qualificador not in alvo:
            ignoradas.add(linha.seq_qualificador)
            continue
        recebidas.add(linha.seq_qualificador)
        data = periodo_resolver.data_inicial_do_periodo(
            ex.periodicidade, linha.ano, linha.num_periodo)
        ex._linha(perna, data, linha.seq_qualificador, linha.val_projetado,
                  PROPOSTA_SETORIAL, seq_no)
    for folha in folhas:
        if folha.seq_qualificador in recebidas:
            ex.marcar(folha.seq_qualificador, STATUS_PROJETADA,
                      f"Versão {seq_versao} de {origem.nom_cenario}",
                      PROPOSTA_SETORIAL, seq_no)
        else:
            ex.marcar(folha.seq_qualificador, STATUS_LACUNA,
                      'A proposta fixada não traz valor para esta folha',
                      PROPOSTA_SETORIAL, seq_no)
    ignoradas.discard(None)
    if ignoradas:
        ex.avisos.append(
            f"Proposta {seq_versao}: {len(ignoradas)} rubrica(s) fora do nó "
            "marcado foram ignoradas")


# ---------------------------------------------------------------------------
# Saída por folha dos modelos agregados da configuração da perna (RN05/RN14)
# ---------------------------------------------------------------------------

def distribuir_projecao_agregada(projecao, seq_qualificadores, ano_base: int):
    """Distribui uma projeção AGREGADA (sem qualificador) entre os
    qualificadores do modelo, pela participação no realizado do ano anterior
    (fallback: três anos). O total por período é preservado.

    Devolve `None` quando não há por onde ratear (vários qualificadores e
    nenhum realizado): a projeção segue agregada, como antes — nunca um
    rateio igual inventado.
    """
    import pandas as pd

    if projecao is None or len(projecao) == 0:
        return None
    if 'seq_qualificador' in projecao.columns:
        return projecao.copy()
    seqs = [int(s) for s in (seq_qualificadores or [])]
    if not seqs:
        return None
    if len(seqs) == 1:
        pesos = {seqs[0]: 1.0}
    else:
        realizado = _Realizado()
        pesos = {s: realizado.anual(s, ano_base - 1) for s in seqs}
        if sum(pesos.values()) <= 0:
            pesos = {s: sum(realizado.anual(s, ano_base - k) for k in (1, 2, 3))
                     for s in seqs}
        total = sum(pesos.values())
        if total <= 0:
            return None
        pesos = {s: p / total for s, p in pesos.items()}
    linhas = []
    for _, linha in projecao.iterrows():
        valor = float(linha['valor_projetado'] or 0)
        for seq, peso in pesos.items():
            linhas.append({'data': linha['data'], 'seq_qualificador': seq,
                           'valor_projetado': valor * peso})
    detalhe = pd.DataFrame(linhas, columns=['data', 'seq_qualificador', 'valor_projetado'])
    detalhe.attrs = dict(getattr(projecao, 'attrs', {}))
    return detalhe


# ---------------------------------------------------------------------------
# Combinação com a configuração da perna
# ---------------------------------------------------------------------------

COLUNAS = ['data', 'seq_qualificador', 'valor_projetado', 'cod_metodo',
           'seq_qualificador_calculo', 'seq_correspondencia_rubrica']


def combinar(pernas: dict, simulador, marcacoes: dict) -> tuple[dict, dict]:
    """Junta a saída da configuração da perna (padrão) com a das marcações.

    Linhas do padrão para folhas cobertas por marcação saem (a marcação vence);
    linhas das marcações entram. Devolve `(pernas, execucao)` — o mesmo shape
    `{chave: (projecao, detalhada)}` que `executar_simulacao` já monta.
    """
    import pandas as pd

    execucao = projetar(simulador, marcacoes)
    saida = {}
    for chave, perna in (('receita', 'C'), ('despesa', 'D')):
        projecao, detalhada = pernas[chave]
        base = detalhada if detalhada is not None and len(detalhada) else projecao
        cobertas = execucao['cobertas'][perna]
        partes = []
        if base is not None and len(base):
            base = base.copy()
            if 'seq_qualificador' not in base.columns:
                base['seq_qualificador'] = None
                if cobertas:
                    execucao['avisos'].append(
                        f"O padrão da {chave} não é distribuído por qualificador "
                        "e foi mantido inteiro — confira se não duplica as marcações")
            else:
                base = base[~base['seq_qualificador'].isin(cobertas)]
            partes.append(base)
        novas = pd.DataFrame(execucao['linhas'][perna], columns=COLUNAS)
        if len(novas):
            partes.append(novas)
        partes = [p for p in partes if len(p)]
        if partes:
            detalhe = pd.concat(partes, ignore_index=True)
            detalhe['data'] = pd.to_datetime(detalhe['data'])
            total = (detalhe.groupby('data', as_index=False)['valor_projetado'].sum()
                     .sort_values('data').reset_index(drop=True))
        else:
            detalhe = pd.DataFrame(columns=COLUNAS)
            total = pd.DataFrame({'data': [], 'valor_projetado': []})
        saida[chave] = (total, detalhe)
    return saida, execucao


# ---------------------------------------------------------------------------
# Cobertura (RN11–RN13)
# ---------------------------------------------------------------------------

def cobertura(simulador, resultado: dict) -> dict:
    """Situação de cada folha relevante da perna após a execução.

    Folha relevante = folha ativa do plano do exercício do cenário (e, em
    cenário setorial, do recorte do setor) com movimento nos três anos
    anteriores ao ano-base OU com método declarado. Lacuna = relevante e sem
    projeção — "não projetei" nunca se confunde com "projetei zero".
    """
    status_marcacoes = (resultado.get('execucao_marcacoes') or {}).get('status', {})
    exercicio = exercicio_do_cenario(simulador)
    realizado = _Realizado()
    projetadas = {'C': set(), 'D': set()}
    agregado = []
    for chave, perna in (('receita', 'C'), ('despesa', 'D')):
        df = resultado.get(f'projecao_{chave}_detalhada')
        if df is None or not len(df):
            df = resultado.get(f'projecao_{chave}')
        if df is None or not len(df):
            continue
        positivos = df[df['valor_projetado'].astype(float).abs() > 0]
        if 'seq_qualificador' not in df.columns:
            if len(positivos):
                agregado.append(chave)
            continue
        sem_rubrica = positivos['seq_qualificador'].isna()
        if 'seq_correspondencia_rubrica' in positivos.columns:
            # valor do GRUPO pendente (R32): sem rubrica de propósito, contado
            # pela distribuição pendente — não é modelo agregado
            sem_rubrica &= positivos['seq_correspondencia_rubrica'].isna()
        if sem_rubrica.any():
            agregado.append(chave)
        projetadas[perna] = {int(s) for s in positivos['seq_qualificador'].dropna()}

    setor = simulador.seq_setor_previsao
    memo_setor: dict = {}
    if setor is not None:
        from .setor_previsao_service import no_no_recorte

    saida = {'C': [], 'D': [], 'lacunas': 0, 'distribuicoes_pendentes': 0, 'avisos': list(
        (resultado.get('execucao_marcacoes') or {}).get('avisos', []))}
    for chave in agregado:
        saida['avisos'].append(
            f"Parte da projeção da {chave} vem de um modelo sem qualificador "
            "(LOA/regressão da configuração da perna): o total existe, mas não "
            "chega às rubricas — elas aparecem como lacuna. Use o método por "
            "qualificador para distribuí-lo.")
    for perna in ('C', 'D'):
        for folha in folhas_da_perna(perna, exercicio):
            seq = folha.seq_qualificador
            if setor is not None and not no_no_recorte(folha, setor, memo_setor):
                continue
            historico = sum(realizado.anual(seq, simulador.ano_base - k) for k in (1, 2, 3))
            info = status_marcacoes.get(seq)
            if info:
                status, nota = info['status'], info['nota']
                if info.get('degradado'):
                    efetivo = info.get('metodo_efetivo')
                    nota = f"{MSG_RECUO} ({efetivo})." if efetivo else f"{MSG_RECUO}."
            elif seq in projetadas[perna]:
                status, nota = STATUS_PROJETADA, ''
            elif historico > 0:
                status, nota = STATUS_LACUNA, 'Sem método: nenhuma marcação e o padrão da perna não a projeta'
            else:
                continue  # sem histórico e sem método: não é lacuna (RN11)
            item = {
                'seq_qualificador': seq,
                'num_qualificador': folha.num_qualificador,
                'dsc_qualificador': folha.dsc_qualificador,
                'status': status,
                'nota': nota,
                'historico': round(historico, 2),
                'cod_metodo': info['cod_metodo'] if info else None,
                # R42: projetada por recuo do modelo
                'degradado': bool(info and info.get('degradado')),
                'metodo_efetivo': info.get('metodo_efetivo') if info else None,
            }
            saida[perna].append(item)
            if status == STATUS_LACUNA:
                saida['lacunas'] += 1
            elif status == STATUS_DISTRIBUICAO_PENDENTE:
                saida['distribuicoes_pendentes'] += 1
    return saida


def resumo_cobertura(cob: dict) -> dict:
    """Forma curta gravada no `json_resumo` da versão (RN12)."""
    lacunas = [i['num_qualificador'] for p in ('C', 'D') for i in cob[p]
               if i['status'] == STATUS_LACUNA]
    pendentes = [i['num_qualificador'] for p in ('C', 'D') for i in cob[p]
                 if i['status'] == STATUS_DISTRIBUICAO_PENDENTE]
    degradadas = [{'codigo': i['num_qualificador'], 'metodo_efetivo': i.get('metodo_efetivo')}
                  for p in ('C', 'D') for i in cob[p] if i.get('degradado')]
    return {'lacunas': len(lacunas), 'rubricas_sem_projecao': lacunas[:50],
            'distribuicoes_pendentes': len(pendentes),
            'rubricas_distribuicao_pendente': pendentes[:50],
            # R42: o método EFETIVO fica aqui (a coluna da versão guarda o pedido)
            'folhas_degradadas': degradadas[:200]}


# ---------------------------------------------------------------------------
# Árvore para a tela (método resolvido por nó, próprio × herdado)
# ---------------------------------------------------------------------------

ROTULO_PADRAO = {
    'MANUAL': 'Manual (ajustes)',
    'FORMULA': 'Fórmula',
    'LOA': 'LOA',
    'REGRESSAO': 'Regressão',
    **ROTULO_MODELO,
}


def arvore(simulador, status: dict | None = None) -> list[dict]:
    """Linhas da árvore do plano do cenário, em profundidade, com o método
    RESOLVIDO de cada nó e de onde ele vem (próprio, herdado de um ancestral,
    padrão da perna ou nenhum). `status` é o da execução, por folha.

    A tela mostra a herança — "por que esta rubrica está em SARIMA?" não pode
    ser pergunta que só o código responde (lição da categoria fiscal).
    """
    from ..models import CenarioDefinicao
    from ..repositories import qualificador_repository as repo

    seq = simulador.seq_simulador_cenario
    marcacoes = carregar_marcacoes(seq)
    padroes = {c.cod_tipo_lancamento: c for c in CenarioDefinicao.query.filter_by(
        seq_simulador_cenario=seq).all()}
    exercicio = exercicio_do_cenario(simulador)
    setor = simulador.seq_setor_previsao
    if setor is not None:
        from .setor_previsao_service import no_no_recorte
    memo: dict = {}
    memo_setor: dict = {}
    status = status or {}
    linhas: list[dict] = []

    def visitar(q, nivel, vistos):
        if q.seq_qualificador in vistos:
            raise q._erro_ciclo()
        vistos = vistos | {q.seq_qualificador}
        filhos = sorted((f for f in q.filhos if f.ind_status == 'A'),
                        key=lambda f: f.num_qualificador)
        perna = perna_do_qualificador(q)
        marcacao, propria = marcacao_resolvida(q, marcacoes, memo)
        if marcacao is not None:
            config = config_da_marcacao(marcacao)
            metodo, rot = marcacao.cod_metodo, rotulo(marcacao.cod_metodo, config)
            origem = 'PROPRIA' if propria else 'HERDADA'
            de = marcacao.qualificador
        else:
            padrao = padroes.get(perna)
            config = {}
            metodo = None
            de = None
            if padrao is not None:
                rot = f"Padrão da perna · {ROTULO_PADRAO.get(padrao.cod_tipo_modelo, padrao.cod_tipo_modelo)}"
                origem = 'PADRAO'
            else:
                rot, origem = 'Sem método', 'NENHUM'
        linhas.append({
            'q': q,
            'nivel': nivel,
            'folha': not filhos,
            'perna': perna,
            'cod_metodo': metodo,
            'config': config,
            'rotulo': rot,
            'origem': origem,
            'de': de,
            'marcacao_propria': marcacoes.get(q.seq_qualificador),
            'fora_do_recorte': setor is not None and not no_no_recorte(q, setor, memo_setor),
            'status': status.get(q.seq_qualificador),
        })
        for filho in filhos:
            visitar(filho, nivel + 1, vistos)

    for raiz in repo.get_root_qualificadores(exercicio):
        visitar(raiz, 0, frozenset())
    return linhas


# ---------------------------------------------------------------------------
# Recomendações do backtest (RN10)
# ---------------------------------------------------------------------------

MSG_NENHUMA_RECOMENDACAO = "Informe ao menos uma recomendação aceita."
MSG_RECOMENDACOES_APLICADAS = "{n} recomendação(ões) aplicada(s) ao cenário."


def _rotulo_do_atual(metodo: str | None) -> str:
    if metodo is None:
        return 'Sem método'
    return ROTULO_PADRAO.get(metodo) or METODOS.get(metodo) or metodo


def metodo_atual_da_folha(q, marcacoes: dict, padroes: dict, memo: dict) -> dict:
    """R46: o método que vale hoje para a folha e de onde vem — a mesma
    resolução da árvore (própria, herdada de um ancestral, padrão da perna ou
    nenhum). Em MODELO, o método atual é o modelo interno."""
    marcacao, propria = marcacao_resolvida(q, marcacoes, memo)
    if marcacao is not None:
        metodo = marcacao.cod_metodo
        if metodo == MODELO:
            metodo = (config_da_marcacao(marcacao).get('modelo') or MODELO).upper()
        origem = 'PROPRIA' if propria else 'HERDADA'
        de = None if propria else marcacao.qualificador
        return {'metodo_atual': metodo, 'origem': origem,
                'herdado_de': de.num_qualificador if de is not None else None}
    padrao = padroes.get(perna_do_qualificador(q))
    if padrao is not None:
        return {'metodo_atual': padrao.cod_tipo_modelo, 'origem': 'PADRAO', 'herdado_de': None}
    return {'metodo_atual': None, 'origem': 'NENHUM', 'herdado_de': None}


def recomendacoes_aplicaveis(simulador, seq_backtest: int | None = None) -> list[dict]:
    """Recomendações gravadas pelo backtest que viram marcação MODELO.

    Só entram modelos do catálogo de marcação e aplicáveis à perna da folha.
    É SUGESTÃO — gravar é ação explícita do usuário (padrão da repartição).

    Ordem e erro pelo WMAPE, o critério de seleção do backtest (R28). A folha
    recomendada (do exercício mais recente — `_uma_por_raiz`) é traduzida
    pela RAIZ para o plano do cenário: antes, cenário de outro exercício
    simplesmente não via recomendação nenhuma.
    """
    from types import SimpleNamespace

    from ..models import Qualificador
    from ..models import CenarioDefinicao
    from .backtest_execucao_service import recomendacoes_da_fonte
    from .catalogo_metodos_service import ativo, siglas_ativas

    ativas = siglas_ativas()  # R45: recomendação de modelo inativo não é oferecida
    fonte = recomendacoes_da_fonte(seq_backtest)  # R46: recusa execução não concluída
    marcacoes = carregar_marcacoes(simulador.seq_simulador_cenario)
    padroes = {c.cod_tipo_lancamento: c for c in CenarioDefinicao.query.filter_by(
        seq_simulador_cenario=simulador.seq_simulador_cenario).all()}
    memo: dict = {}

    exercicio = exercicio_do_cenario(simulador)
    # R44: recomendações da última execução CONCLUÍDA de cada perna (a tabela
    # global antiga deixou de ser lida)
    # R46: a mesma folha do plano pode vir de mais de uma folha avaliada (a
    # tradução pela raiz): vale a execução MAIS RECENTE; a ordem da tela é pelo erro
    recomendacoes = sorted(
        (SimpleNamespace(seq_qualificador=seq, cod_modelo=r['modelo'], val_wmape=r['wmape'],
                         seq_execucao=r.get('seq_backtest_execucao') or 0)
         for seq, r in fonte.items()),
        key=lambda r: -r.seq_execucao)
    saida = []
    for rec in recomendacoes:
        modelo = (rec.cod_modelo or '').upper()
        if modelo not in MODELOS_DE_SERIE or not ativo(modelo, ativas):
            continue
        q = Qualificador.query.get(rec.seq_qualificador)
        if q is not None and exercicio is not None and q.num_ano_exercicio != exercicio:
            q = Qualificador.query.filter_by(
                cod_rubrica_raiz=q.cod_rubrica_raiz, num_ano_exercicio=exercicio,
                ind_status='A').first() if q.cod_rubrica_raiz is not None else None
        if q is None or q.ind_status != 'A':
            continue
        perna = perna_do_qualificador(q)
        if perna not in pernas_do_metodo(MODELO, {'modelo': modelo}):
            continue
        if any(r['seq_qualificador'] == q.seq_qualificador for r in saida):
            continue
        saida.append({
            'seq_qualificador': q.seq_qualificador,
            'num_qualificador': q.num_qualificador,
            'dsc_qualificador': q.dsc_qualificador,
            'modelo': modelo,
            'rotulo_modelo': ROTULO_MODELO[modelo],
            'erro': float(rec.val_wmape) if rec.val_wmape is not None else None,
        })
        atual = metodo_atual_da_folha(q, marcacoes, padroes, memo)
        atual['rotulo_atual'] = _rotulo_do_atual(atual['metodo_atual'])
        atual['muda_metodo'] = atual['metodo_atual'] != modelo
        saida[-1].update(atual)
    saida.sort(key=lambda r: (r['erro'] is None, r['erro'] if r['erro'] is not None else 0.0))
    return saida


MSG_RECOMENDACAO_INDISPONIVEL = ("A recomendação de {codigo} não está mais disponível nesta "
                                 "fonte; recarregue a tela.")
MSG_RECOMENDACAO_MUDOU = "A recomendação de {codigo} mudou de {antes} para {agora}; recarregue a tela."


def aplicar_recomendacoes(seq_simulador_cenario: int, seq_qualificadores: list[int],
                          user_id: int | None = None, seq_backtest: int | None = None,
                          modelos: dict | None = None) -> int:
    """Grava as recomendações escolhidas como marcação PRÓPRIA da folha, da
    mesma fonte que a tela mostrou (R46). Tudo ou nada, como a referência:
    folha que saiu das recomendações ou cujo modelo mudou desde a tela
    (`modelos`, {seq: modelo exibido}) recusa o pedido inteiro."""

    from .simulador_cenario_service import cenario_ativo
    from .validacao import RegraNegocioError

    simulador = cenario_ativo(seq_simulador_cenario)  # R37
    escolhidas = set(seq_qualificadores)
    if not escolhidas:
        raise RegraNegocioError(MSG_NENHUMA_RECOMENDACAO)
    n = 0
    from ..models.base import db

    from ..models import Qualificador

    recs = {r['seq_qualificador']: r for r in recomendacoes_aplicaveis(simulador, seq_backtest)}
    for seq in sorted(escolhidas):
        rec = recs.get(seq)
        if rec is None:
            q = db.session.get(Qualificador, seq)
            raise RegraNegocioError(MSG_RECOMENDACAO_INDISPONIVEL.format(
                codigo=q.num_qualificador if q is not None else seq))
        exibido = (modelos or {}).get(seq)
        if exibido is not None and exibido.upper() != rec['modelo']:
            raise RegraNegocioError(MSG_RECOMENDACAO_MUDOU.format(
                codigo=rec['num_qualificador'], antes=exibido.upper(), agora=rec['modelo']))
    try:
        for seq in sorted(escolhidas):
            definir_marcacao(seq_simulador_cenario, seq, MODELO, {'modelo': recs[seq]['modelo']},
                             user_id, commit=False)
            n += 1
        db.session.commit()  # tudo ou nada: nunca grava pela metade
    except Exception:
        db.session.rollback()
        raise
    return n
