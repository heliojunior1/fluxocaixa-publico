"""Cadastro de parâmetro global — variáveis das fórmulas (spec previsao R34).

Porte da implementação de referência (change
`alinhar-parametro-global-e-fundo-a-referencia`). O NOME é o elo com as
fórmulas e os cenários: identificador ASCII (`[A-Za-z_]\\w*`, até 50 — o
avaliador próprio lê `_x` e maiúsculas como variável), único (a coluna é
única no banco, inclusive para inativos) e imutável depois de criado. Só
`base` é reservado, sem distinguir caixa (o motor usa a variável para a base
do cenário). Tipo vazio vira `P`. A situação muda pela EDIÇÃO (inativo é
editável); `inativar`/`reativar` são atalhos idempotentes da tela.
"""
import re

from ..models.base import db
from ..models.formula import VariavelMacro
from .validacao import RegraNegocioError

TIPOS = {'P': 'percentual', 'V': 'valor'}
SITUACOES = ('ativo', 'inativo', 'todos')
TAMANHO_NOME = 50
TAMANHO_DESCRICAO = 255
# identificador só com letras, dígitos e sublinhado ASCII
_NOME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*', re.ASCII)
# o aparo tira só caracteres até U+0020 (o NBSP fica), como na referência
_BRANCOS_ATE_ESPACO = ''.join(chr(c) for c in range(0x21))


def _aparar(texto: str | None) -> str:
    return (texto or '').strip(_BRANCOS_ATE_ESPACO)


def _nome(nome: str | None) -> str:
    limpo = _aparar(nome)
    if not limpo:
        raise RegraNegocioError("O nome do parâmetro é obrigatório.")
    if len(limpo) > TAMANHO_NOME:
        raise RegraNegocioError(
            f"O nome do parâmetro deve ter no máximo {TAMANHO_NOME} caracteres.")
    if not _NOME.fullmatch(limpo):
        raise RegraNegocioError(
            "O nome do parâmetro deve começar com letra ou sublinhado e ter só letras, dígitos "
            "ou sublinhado (sem espaço nem acento), como ipca ou pib_real.")
    if limpo.lower() == 'base':
        raise RegraNegocioError("O nome base é reservado para a base do cenário.")
    return limpo


def _tipo(cod_tipo: str | None) -> str:
    valor = _aparar(cod_tipo).upper() or 'P'
    if valor not in TIPOS:
        raise RegraNegocioError("O tipo do parâmetro deve ser P (percentual) ou V (valor).")
    return valor


def _descricao(dsc: str | None) -> str | None:
    valor = (dsc or '').strip() or None
    if valor and len(valor) > TAMANHO_DESCRICAO:
        raise RegraNegocioError(
            f"A descrição do parâmetro deve ter no máximo {TAMANHO_DESCRICAO} caracteres.")
    return valor


def _situacao(ind_status: str | None) -> str | None:
    """Como na referência: vazio = não
    informado; aceita A/I ou Ativo/Inativo, com espaço e em qualquer caixa."""
    valor = _aparar(ind_status).upper()
    if not valor:
        return None
    if valor in ('A', 'ATIVO'):
        return 'A'
    if valor in ('I', 'INATIVO'):
        return 'I'
    raise RegraNegocioError("Situação inválida: informe Ativo ou Inativo.")


def _get(seq: int) -> VariavelMacro:
    parametro = db.session.get(VariavelMacro, seq)
    if parametro is None:
        raise RegraNegocioError("Parâmetro global não encontrado.")
    return parametro


def listar(situacao: str = 'ativo') -> list[VariavelMacro]:
    if situacao not in SITUACOES:
        raise RegraNegocioError("Situação inválida: use ativo, inativo ou todos")
    q = VariavelMacro.query
    if situacao != 'todos':
        q = q.filter(VariavelMacro.ind_status == ('A' if situacao == 'ativo' else 'I'))
    return q.order_by(VariavelMacro.nom_parametro).all()


def criar(nom_parametro: str, dsc_parametro: str | None, cod_tipo: str | None,
          ind_status: str | None = None) -> VariavelMacro:
    nome = _nome(nom_parametro)
    # único entre TODOS, comparação exata (a coluna é única no banco)
    if VariavelMacro.query.filter_by(nom_parametro=nome).first() is not None:
        raise RegraNegocioError(f"Já existe um parâmetro global com o nome {nome}.")
    parametro = VariavelMacro(nom_parametro=nome, dsc_parametro=_descricao(dsc_parametro),
                                cod_tipo=_tipo(cod_tipo), ind_status=_situacao(ind_status) or 'A')
    db.session.add(parametro)
    db.session.commit()
    return parametro


def alterar(seq: int, dsc_parametro: str | None, cod_tipo: str | None,
            nom_parametro: str | None = None, ind_status: str | None = None) -> VariavelMacro:
    """Descrição, tipo e situação (inativo é editável; a situação informada
    reativa ou inativa). O NOME é imutável; nome em branco ou igual ao atual
    é aceito (o formulário reenvia o campo)."""
    parametro = _get(seq)
    if _aparar(nom_parametro) and _aparar(nom_parametro) != parametro.nom_parametro:
        raise RegraNegocioError(
            "O nome do parâmetro não pode ser alterado: fórmulas e valores de cenário o "
            "referenciam pelo nome.")
    parametro.dsc_parametro = _descricao(dsc_parametro)
    parametro.cod_tipo = _tipo(cod_tipo)
    situacao = _situacao(ind_status)
    if situacao:
        parametro.ind_status = situacao
    db.session.commit()
    return parametro


def inativar(seq: int) -> VariavelMacro:
    """Atalho da tela: mesma regra da edição (idempotente)."""
    parametro = _get(seq)
    parametro.ind_status = 'I'
    db.session.commit()
    return parametro


def reativar(seq: int) -> VariavelMacro:
    """Atalho da tela: mesma regra da edição (idempotente)."""
    parametro = _get(seq)
    parametro.ind_status = 'A'
    db.session.commit()
    return parametro


__all__ = ['TIPOS', 'listar', 'criar', 'alterar', 'inativar', 'reativar']
