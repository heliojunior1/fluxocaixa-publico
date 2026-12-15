"""Repository for Fórmulas Parametrizáveis."""


from ..models import db
from ..models.formula import CenarioPremissa, VariavelMacro, RubricaCalculo

# ==================== RubricaFormula ====================

def get_all_formulas() -> list[RubricaCalculo]:
    """Retorna todas as fórmulas ativas."""
    return (
        RubricaCalculo.query
        .filter_by(ind_status='A')
        .order_by(RubricaCalculo.nom_formula)
        .all()
    )


def get_formula_by_id(seq_rubrica_formula: int) -> RubricaCalculo | None:
    """Busca fórmula por ID."""
    return RubricaCalculo.query.get(seq_rubrica_formula)


def get_formula_by_qualificador(seq_qualificador: int) -> RubricaCalculo | None:
    """Busca fórmula pelo qualificador associado."""
    return (
        RubricaCalculo.query
        .filter_by(seq_qualificador=seq_qualificador, ind_status='A')
        .first()
    )


def get_formulas_by_qualificadores(seq_qualificadores: list[int]) -> list[RubricaCalculo]:
    """Busca fórmulas para uma lista de qualificadores."""
    return (
        RubricaCalculo.query
        .filter(
            RubricaCalculo.seq_qualificador.in_(seq_qualificadores),
            RubricaCalculo.ind_status == 'A',
        )
        .all()
    )


def create_formula(formula: RubricaCalculo) -> RubricaCalculo:
    """Cria nova fórmula."""
    db.session.add(formula)
    db.session.commit()
    return formula


def update_formula(formula: RubricaCalculo) -> RubricaCalculo:
    """Atualiza fórmula (commit)."""
    db.session.commit()
    return formula


def delete_formula(seq_rubrica_formula: int) -> RubricaCalculo | None:
    """Inativa logicamente uma fórmula."""
    formula = get_formula_by_id(seq_rubrica_formula)
    if formula:
        formula.ind_status = 'I'
        db.session.commit()
    return formula


# ==================== ParametroGlobal ====================

def get_all_parametros_globais() -> list[VariavelMacro]:
    """Retorna todos os parâmetros globais ativos."""
    return (
        VariavelMacro.query
        .filter_by(ind_status='A')
        .order_by(VariavelMacro.nom_parametro)
        .all()
    )


def get_parametro_global_by_id(seq_parametro_global: int) -> VariavelMacro | None:
    """Busca parâmetro global por ID."""
    return VariavelMacro.query.get(seq_parametro_global)


def get_parametro_global_by_nome(nom_parametro: str) -> VariavelMacro | None:
    """Busca parâmetro global pelo nome."""
    return (
        VariavelMacro.query
        .filter_by(nom_parametro=nom_parametro, ind_status='A')
        .first()
    )


def create_parametro_global(parametro: VariavelMacro) -> VariavelMacro:
    """Cria novo parâmetro global."""
    db.session.add(parametro)
    db.session.commit()
    return parametro


def update_parametro_global(parametro: VariavelMacro) -> VariavelMacro:
    """Atualiza parâmetro global (commit)."""
    db.session.commit()
    return parametro


def delete_parametro_global(seq_parametro_global: int) -> VariavelMacro | None:
    """Inativa logicamente um parâmetro global."""
    parametro = get_parametro_global_by_id(seq_parametro_global)
    if parametro:
        parametro.ind_status = 'I'
        db.session.commit()
    return parametro


# ==================== CenarioParametroValor ====================

def get_valores_cenario(seq_simulador_cenario: int) -> list[CenarioPremissa]:
    """Retorna todos os valores de parâmetros de um cenário."""
    return (
        CenarioPremissa.query
        .filter_by(seq_simulador_cenario=seq_simulador_cenario)
        .all()
    )


def get_valor_cenario(
    seq_simulador_cenario: int,
    nom_parametro: str,
) -> CenarioPremissa | None:
    """Busca o valor de um parâmetro específico num cenário."""
    return (
        CenarioPremissa.query
        .filter_by(
            seq_simulador_cenario=seq_simulador_cenario,
            nom_parametro=nom_parametro,
        )
        .first()
    )


def set_valor_cenario(valor: CenarioPremissa) -> CenarioPremissa:
    """Cria ou atualiza o valor de um parâmetro num cenário."""
    existente = get_valor_cenario(
        valor.seq_simulador_cenario,
        valor.nom_parametro,
    )
    if existente:
        existente.val_parametro = valor.val_parametro
        db.session.commit()
        return existente
    else:
        db.session.add(valor)
        db.session.commit()
        return valor


def delete_valores_cenario(seq_simulador_cenario: int):
    """Remove todos os valores de parâmetros de um cenário."""
    CenarioPremissa.query.filter_by(
        seq_simulador_cenario=seq_simulador_cenario,
    ).delete()
    db.session.commit()


def set_valores_cenario_batch(
    seq_simulador_cenario: int,
    parametros: dict,
):
    """Define valores de parâmetros em lote para um cenário.

    Args:
        seq_simulador_cenario: ID do cenário
        parametros: Dict {nom_parametro: val_parametro}
    """
    # Remover valores antigos
    CenarioPremissa.query.filter_by(
        seq_simulador_cenario=seq_simulador_cenario,
    ).delete()

    # Criar novos
    for nom, val in parametros.items():
        valor = CenarioPremissa(
            seq_simulador_cenario=seq_simulador_cenario,
            nom_parametro=nom,
            val_parametro=val,
        )
        db.session.add(valor)

    db.session.commit()


# ==================== Commit ====================

def commit():
    """Commit manual para operações em lote."""
    db.session.commit()
