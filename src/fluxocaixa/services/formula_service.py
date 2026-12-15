"""Cadastro da biblioteca de fórmulas e prévia por qualificador (previsao R35).

Porte da implementação de referência (change
`alinhar-avaliador-e-cadastro-de-formula-a-referencia`):
- UMA fórmula por qualificador em QUALQUER situação (a coluna é única no
  banco) — a existente, ativa ou inativa, é alterada, nunca duplicada;
- nome obrigatório (até 100), SEM unicidade;
- a edição pode trocar o qualificador (validado como na criação) e mudar a
  situação (reativa ou inativa); inativar o inativo só regrava;
- a fórmula NÃO tem base própria (regra da referência): grava sempre o método
  `MEDIA_SIMPLES` e config vazia — a base é a do cenário;
- variáveis só `base` e parâmetros globais ATIVOS;
- editar ou inativar fórmula que cenários usam por referência pede
  confirmação citando-os (sempre que houver afetados).
"""
import json

from ..models.formula import RubricaCalculo
from ..models.base import db
from .validacao import ConfirmacaoNecessariaError, RegraNegocioError

METODO_BASE_NAO_USADO = 'MEDIA_SIMPLES'
TAMANHO_NOME = 100


def validar_variaveis(expressao: str) -> list[str]:
    """Sintaxe (avaliador restrito) + variáveis conhecidas (como na
    referência). Devolve as variáveis da expressão."""
    from ..repositories import formula_repository as repo
    from . import avaliador_formula

    arvore = avaliador_formula.analisar(expressao)  # ErroFormula já traz a posição
    usadas = avaliador_formula.variaveis(arvore)
    conhecidas = {p.nom_parametro for p in repo.get_all_parametros_globais()}
    desconhecidas = [v for v in usadas if v != avaliador_formula.VARIAVEL_BASE and v not in conhecidas]
    if desconhecidas:
        um = len(desconhecidas) == 1
        raise RegraNegocioError(
            ("A variável " if um else "As variáveis ") + ", ".join(desconhecidas)
            + (" não é" if um else " não são")
            + " a base nem parâmetro global ativo. Cadastre o parâmetro antes de usá-lo na fórmula.")
    return usadas


def _qualificador_valido(seq_qualificador: int):
    from ..models import Qualificador

    if not seq_qualificador:
        raise RegraNegocioError("A rubrica (qualificador financeiro) da fórmula é obrigatória.")
    q = db.session.get(Qualificador, seq_qualificador)
    if q is None:
        raise RegraNegocioError("Qualificador financeiro não encontrado.")
    if q.ind_status != 'A':
        raise RegraNegocioError("A fórmula só se aplica a qualificador ativo.")
    if not q.is_folha():
        raise RegraNegocioError("A fórmula só se aplica a qualificador folha.")
    return q


def _nome(nom_formula: str | None) -> str:
    nome = (nom_formula or '').strip()
    if not nome:
        raise RegraNegocioError("O nome da fórmula é obrigatório.")
    if len(nome) > TAMANHO_NOME:
        raise RegraNegocioError(f"O nome da fórmula deve ter no máximo {TAMANHO_NOME} caracteres.")
    return nome


def _situacao(ind_status: str | None) -> str | None:
    if ind_status in (None, ''):
        return None
    if ind_status not in ('A', 'I'):
        raise RegraNegocioError("Situação da fórmula deve ser A (ativa) ou I (inativa).")
    return ind_status


def _existente_do_qualificador(seq_qualificador: int):
    return RubricaCalculo.query.filter_by(seq_qualificador=seq_qualificador).first()


def criar(seq_qualificador: int, nom_formula: str, expressao: str,
          ind_status: str | None = None) -> RubricaCalculo:

    q = _qualificador_valido(seq_qualificador)
    existente = _existente_do_qualificador(q.seq_qualificador)
    if existente is not None:
        raise RegraNegocioError(
            f"Já existe fórmula cadastrada para a rubrica {q.num_qualificador} de "
            f"{q.num_ano_exercicio} (\"{existente.nom_formula}\", "
            f"{'ativa' if existente.ind_status == 'A' else 'inativa'}): altere a existente.")
    nome = _nome(nom_formula)
    expressao = (expressao or '').strip()
    validar_variaveis(expressao)
    formula = RubricaCalculo(seq_qualificador=q.seq_qualificador, nom_formula=nome,
                             dsc_formula_expressao=expressao,
                             cod_metodo_base=METODO_BASE_NAO_USADO, json_config_base='{}',
                             ind_status=_situacao(ind_status) or 'A')
    db.session.add(formula)
    db.session.commit()
    return formula


def cenarios_afetados(seq_rubrica_formula: int) -> list[str]:
    """Cenários ATIVOS que projetam a rubrica pela fórmula da biblioteca, por
    referência (sem fórmula própria) — mudam ao vivo com ela."""
    from .formula_cenario_service import cenarios_afetados_pela_biblioteca

    formula = _buscar(seq_rubrica_formula)
    return [c.nom_cenario for c in cenarios_afetados_pela_biblioteca(formula.seq_qualificador)]


def _buscar(seq_rubrica_formula: int) -> RubricaCalculo:
    formula = db.session.get(RubricaCalculo, seq_rubrica_formula)
    if formula is None:
        raise RegraNegocioError("Fórmula não encontrada.")
    return formula


def _confirmar_afetados(formula, confirmado: bool, acao: str, operacao: str) -> None:
    if confirmado:
        return
    afetados = cenarios_afetados(formula.seq_rubrica_formula)
    if afetados:
        raise ConfirmacaoNecessariaError(
            f"{len(afetados)} cenário(s) usam esta fórmula por referência e terão a projeção "
            f"alterada ao {acao}: {', '.join(afetados)} — confirme",
            operacao=operacao, impacto={"cenarios": afetados})


def alterar(seq_rubrica_formula: int, nom_formula: str, expressao: str,
            seq_qualificador: int | None = None, ind_status: str | None = None,
            confirmado: bool = False) -> RubricaCalculo:
    """Edição (referência): troca de qualificador validada como na criação;
    situação informada reativa ou inativa; sem revalidar o qualificador que
    não mudou. Com cenários afetados, pede ciência em TODA edição."""
    formula = _buscar(seq_rubrica_formula)
    if seq_qualificador and seq_qualificador != formula.seq_qualificador:
        q = _qualificador_valido(seq_qualificador)
        if _existente_do_qualificador(q.seq_qualificador) is not None:
            raise RegraNegocioError(
                f"Já existe fórmula cadastrada para a rubrica {q.num_qualificador} de "
                f"{q.num_ano_exercicio}.")
        novo_qualificador = q.seq_qualificador
    else:
        novo_qualificador = formula.seq_qualificador
    nome = _nome(nom_formula)
    expressao = (expressao or '').strip()
    validar_variaveis(expressao)
    situacao = _situacao(ind_status)
    _confirmar_afetados(formula, confirmado, "alterar", "alterar_formula")
    formula.seq_qualificador = novo_qualificador
    formula.nom_formula = nome
    formula.dsc_formula_expressao = expressao
    if situacao:
        formula.ind_status = situacao
    db.session.commit()
    return formula


def inativar(seq_rubrica_formula: int, confirmado: bool = False) -> RubricaCalculo:
    """Inativar (referência): o inativo só regrava; com cenários afetados,
    pede ciência."""
    formula = _buscar(seq_rubrica_formula)
    _confirmar_afetados(formula, confirmado, "inativar", "inativar_formula")
    formula.ind_status = 'I'
    db.session.commit()
    return formula


def previa(expressao: str, seq_qualificador: int,
           seq_simulador_cenario: int | None = None) -> dict:
    """Prévia por qualificador, sem gravar (referência): ano-base do cenário
    ou ano do qualificador − 1; base do cenário ou a padrão (média simples do
    ano-base), em MAGNITUDE; mês sem base só entra se a expressão não usa
    `base`; parâmetro sem valor e base ausente são UM erro, sem meses.
    Devolve {valida, erro, variaveis, anos_disponiveis, meses}."""
    from ..models import Qualificador, SimuladorCenario
    from ..repositories import formula_repository as repo
    from . import avaliador_formula
    from .formula_engine import base_mensal, listar_anos_disponiveis, motivo_da_formula

    resultado = {"valida": False, "erro": None, "variaveis": [], "anos_disponiveis": [],
                 "meses": []}
    try:
        expressao = (expressao or '').strip()
        variaveis = validar_variaveis(expressao)
    except RegraNegocioError as exc:
        resultado["erro"] = str(exc)
        return resultado
    resultado["valida"] = True
    resultado["variaveis"] = variaveis
    q = db.session.get(Qualificador, seq_qualificador) if seq_qualificador else None
    if q is None:
        raise RegraNegocioError("Qualificador financeiro não encontrado.")
    valores = {}
    if seq_simulador_cenario:
        cenario = db.session.get(SimuladorCenario, seq_simulador_cenario)
        if cenario is None:
            raise RegraNegocioError("Cenário de previsão não encontrado.")
        valores = {v.nom_parametro: v.val_parametro
                   for v in repo.get_valores_cenario(seq_simulador_cenario)}
        metodo = cenario.cod_metodo_base or 'MEDIA_SIMPLES'
        try:
            config = json.loads(cenario.json_config_base or '{}')
        except (json.JSONDecodeError, TypeError):
            config = {}
    else:
        metodo, config = 'MEDIA_SIMPLES', {'anos': [q.num_ano_exercicio - 1]}
    resultado["anos_disponiveis"] = listar_anos_disponiveis(q.seq_qualificador)

    faltando = sorted(v for v in variaveis if v != avaliador_formula.VARIAVEL_BASE
                      and valores.get(v) is None)
    if faltando:
        resultado["erro"] = ("Fórmula não pôde ser avaliada: "
                             + ("parâmetro " if len(faltando) == 1 else "parâmetros ")
                             + ", ".join(faltando) + " sem valor no cenário.")
        return resultado
    usa_base = avaliador_formula.VARIAVEL_BASE in variaveis
    # base mês a mês pela regra única (R40, `formula_engine.base_mensal`):
    # zero dentro do período carregado da perna, ausência fora; sem ano
    # carregado ou sem realizado na base, a prévia mostra o motivo
    try:
        meses_base = base_mensal([q.seq_qualificador], metodo, config)
    except RegraNegocioError as exc:
        if usa_base:
            resultado["erro"] = motivo_da_formula(exc)
            return resultado
        meses_base = {}
    try:
        for mes in range(1, 13):
            base = meses_base.get(mes)
            if base is None and usa_base:
                continue
            vars_mes = {**valores, **({avaliador_formula.VARIAVEL_BASE: base} if base is not None else {})}
            valor = avaliador_formula.avaliar_em_centavos(expressao, vars_mes)
            resultado["meses"].append({
                "mes": mes,
                "base": float(avaliador_formula.em_centavos(avaliador_formula._como_decimal("base", base)))
                if base is not None else None,
                "valor": float(valor)})
    except avaliador_formula.ErroFormula as exc:
        resultado["meses"] = []
        resultado["erro"] = f"Fórmula não pôde ser avaliada: {str(exc).rstrip('.')}."
    return resultado
