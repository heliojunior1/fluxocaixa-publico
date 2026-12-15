"""Tipo e grupo de conta bancária (spec cadastros-nucleo R35).

Change: classificar-contas-por-tipo-e-grupo. Cadastros com soft delete e
auditoria; a associação grupo ↔ conta é N:N e desassociar apaga a linha (não
há histórico próprio a preservar). No máximo um grupo ATIVO é o padrão do DFC.

Consultas para os consumidores (CH-19 lançamento automático, CH-30 DFC):
`contas_ativas_do_tipo`, `grupo_padrao_dfc`, `contas_do_grupo`.
"""
import re

from ..auth.contexto import cod_pessoa_atual
from ..models import DomicilioBancario, AgrupamentoConta, AgrupamentoContaItem, TipoDomicilioBancario
from ..models.base import db
from ..utils import relogio
from .validacao import RegraNegocioError

TIPOS_PADRAO = (
    ("CONTA_UNICA", "Conta única do tesouro"),
    ("MOVIMENTO", "Conta movimento"),
    ("VINCULADA", "Conta vinculada a recurso específico"),
)

_SIGLA = re.compile(r"^[A-Z0-9_]{1,30}$")


# --------------------------------------------------------------------------
# validações comuns
# --------------------------------------------------------------------------

def _sigla(sigla: str | None) -> str:
    valor = (sigla or "").strip().upper()
    if not _SIGLA.match(valor):
        raise RegraNegocioError(
            "Sigla deve ter de 1 a 30 caracteres: letras sem acento, números ou '_'.")
    return valor


def _descricao(descricao: str | None) -> str:
    valor = (descricao or "").strip()
    if not valor:
        raise RegraNegocioError("Descrição é obrigatória.")
    if len(valor) > 100:
        raise RegraNegocioError("Descrição deve ter no máximo 100 caracteres.")
    return valor


def _carimbar_alteracao(obj) -> None:
    obj.dat_alteracao = relogio.hoje()
    obj.cod_pessoa_alteracao = cod_pessoa_atual()


def _mudar_situacao(obj, nova: str, rotulo: str) -> None:
    if obj.ind_status == nova:
        estado = "ativo" if nova == 'A' else "inativo"
        raise RegraNegocioError(f"{rotulo} já está {estado}.")
    obj.ind_status = nova
    _carimbar_alteracao(obj)


# --------------------------------------------------------------------------
# tipos
# --------------------------------------------------------------------------

def _tipo(seq_tipo_conta: int) -> TipoDomicilioBancario:
    tipo = db.session.get(TipoDomicilioBancario, seq_tipo_conta)
    if tipo is None:
        raise RegraNegocioError("Tipo de conta não encontrado.")
    return tipo


def listar_tipos(somente_ativos: bool = False) -> list[TipoDomicilioBancario]:
    q = TipoDomicilioBancario.query
    if somente_ativos:
        q = q.filter(TipoDomicilioBancario.ind_status == 'A')
    return q.order_by(TipoDomicilioBancario.txt_sigla).all()


def criar_tipo(sigla: str, descricao: str) -> TipoDomicilioBancario:
    sigla = _sigla(sigla)
    if TipoDomicilioBancario.query.filter_by(txt_sigla=sigla).first():
        raise RegraNegocioError(f"Já existe tipo de conta com a sigla '{sigla}'.")
    tipo = TipoDomicilioBancario(txt_sigla=sigla, dsc_tipo_conta=_descricao(descricao),
                             ind_status='A', cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(tipo)
    db.session.commit()
    return tipo


def alterar_tipo(seq_tipo_conta: int, descricao: str) -> TipoDomicilioBancario:
    """Só a descrição: a sigla é o identificador que os consumidores usam."""
    tipo = _tipo(seq_tipo_conta)
    tipo.dsc_tipo_conta = _descricao(descricao)
    _carimbar_alteracao(tipo)
    db.session.commit()
    return tipo


def inativar_tipo(seq_tipo_conta: int) -> TipoDomicilioBancario:
    """Contas que já têm o tipo o mantêm; só não pode ser escolhido de novo."""
    tipo = _tipo(seq_tipo_conta)
    _mudar_situacao(tipo, 'I', "Tipo de conta")
    db.session.commit()
    return tipo


def reativar_tipo(seq_tipo_conta: int) -> TipoDomicilioBancario:
    tipo = _tipo(seq_tipo_conta)
    _mudar_situacao(tipo, 'A', "Tipo de conta")
    db.session.commit()
    return tipo


def validar_tipo_da_conta(seq_tipo_conta, atual: int | None = None) -> int | None:
    """Tipo escolhido para a conta: vazio = não classificada; inexistente ou
    inativo é recusado — exceto o tipo que a conta já tem (`atual`)."""
    if seq_tipo_conta in (None, ""):
        return None
    try:
        seq = int(seq_tipo_conta)
    except (TypeError, ValueError):
        raise RegraNegocioError("Tipo de conta inválido.") from None
    tipo = db.session.get(TipoDomicilioBancario, seq)
    if tipo is None:
        raise RegraNegocioError("Tipo de conta não encontrado.")
    if tipo.ind_status != 'A' and seq != atual:
        raise RegraNegocioError(f"O tipo de conta '{tipo.txt_sigla}' está inativo.")
    return seq


def garantir_tipos_padrao(session=None) -> int:
    """Carga do boot: cria os tipos genéricos que faltam. Consulta SEM filtrar
    situação — tipo que o ente inativou ou alterou nunca volta. Devolve o
    número de tipos criados."""
    session = session or db.session
    existentes = {t.txt_sigla for t in TipoDomicilioBancario.query.all()}
    criados = 0
    for sigla, descricao in TIPOS_PADRAO:
        if sigla not in existentes:
            session.add(TipoDomicilioBancario(txt_sigla=sigla, dsc_tipo_conta=descricao,
                                          ind_status='A'))
            criados += 1
    if criados:
        session.commit()
    return criados


def contas_ativas_do_tipo(sigla: str) -> list[DomicilioBancario]:
    """Contas ATIVAS do tipo ATIVO de sigla dada (consumidor: CH-19)."""
    return (DomicilioBancario.query
            .join(TipoDomicilioBancario,
                  TipoDomicilioBancario.seq_tipo_conta == DomicilioBancario.seq_tipo_conta)
            .filter(TipoDomicilioBancario.txt_sigla == (sigla or "").strip().upper(),
                    TipoDomicilioBancario.ind_status == 'A',
                    DomicilioBancario.ind_status == 'A')
            .order_by(DomicilioBancario.cod_banco, DomicilioBancario.num_agencia,
                      DomicilioBancario.num_conta)
            .all())


# --------------------------------------------------------------------------
# grupos
# --------------------------------------------------------------------------

def _grupo(seq_grupo_conta: int) -> AgrupamentoConta:
    grupo = db.session.get(AgrupamentoConta, seq_grupo_conta)
    if grupo is None:
        raise RegraNegocioError("Grupo de contas não encontrado.")
    return grupo


def listar_grupos(somente_ativos: bool = False) -> list[AgrupamentoConta]:
    q = AgrupamentoConta.query
    if somente_ativos:
        q = q.filter(AgrupamentoConta.ind_status == 'A')
    return q.order_by(AgrupamentoConta.txt_sigla).all()


def criar_grupo(sigla: str, descricao: str) -> AgrupamentoConta:
    sigla = _sigla(sigla)
    if AgrupamentoConta.query.filter_by(txt_sigla=sigla).first():
        raise RegraNegocioError(f"Já existe grupo de contas com a sigla '{sigla}'.")
    grupo = AgrupamentoConta(txt_sigla=sigla, dsc_grupo_conta=_descricao(descricao),
                       ind_padrao_dfc='N', ind_status='A',
                       cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(grupo)
    db.session.commit()
    return grupo


def alterar_grupo(seq_grupo_conta: int, descricao: str) -> AgrupamentoConta:
    grupo = _grupo(seq_grupo_conta)
    grupo.dsc_grupo_conta = _descricao(descricao)
    _carimbar_alteracao(grupo)
    db.session.commit()
    return grupo


def inativar_grupo(seq_grupo_conta: int) -> AgrupamentoConta:
    """Inativar o grupo padrão tira a marca: padrão inativo não existe."""
    grupo = _grupo(seq_grupo_conta)
    _mudar_situacao(grupo, 'I', "Grupo de contas")
    grupo.ind_padrao_dfc = 'N'
    db.session.commit()
    return grupo


def reativar_grupo(seq_grupo_conta: int) -> AgrupamentoConta:
    grupo = _grupo(seq_grupo_conta)
    _mudar_situacao(grupo, 'A', "Grupo de contas")
    db.session.commit()
    return grupo


def definir_padrao_dfc(seq_grupo_conta: int | None) -> AgrupamentoConta | None:
    """Marca o grupo como padrão do DFC e desmarca os demais na mesma
    transação; `None` deixa a instalação sem padrão (DFC com todas as contas)."""
    grupo = None
    if seq_grupo_conta is not None:
        grupo = _grupo(seq_grupo_conta)
        if grupo.ind_status != 'A':
            raise RegraNegocioError(
                f"O grupo '{grupo.txt_sigla}' está inativo e não pode ser o padrão do DFC.")
    for outro in AgrupamentoConta.query.filter(AgrupamentoConta.ind_padrao_dfc == 'S').all():
        if grupo is None or outro.seq_grupo_conta != grupo.seq_grupo_conta:
            outro.ind_padrao_dfc = 'N'
            _carimbar_alteracao(outro)
    # desmarcar ANTES de marcar: o índice único parcial não admite dois 'S'
    db.session.flush()
    if grupo is not None and grupo.ind_padrao_dfc != 'S':
        grupo.ind_padrao_dfc = 'S'
        _carimbar_alteracao(grupo)
    db.session.commit()
    return grupo


def retirar_padrao_dfc(seq_grupo_conta: int) -> None:
    """Retira a marca DESTE grupo — recusa se outro virou o padrão nesse
    meio-tempo (a tela não pode apagar a escolha de outra pessoa)."""
    grupo = _grupo(seq_grupo_conta)
    if grupo.ind_padrao_dfc != 'S':
        raise RegraNegocioError(
            f"O grupo '{grupo.txt_sigla}' não é o padrão do DFC; nada foi alterado.")
    grupo.ind_padrao_dfc = 'N'
    _carimbar_alteracao(grupo)
    db.session.commit()


def grupo_padrao_dfc() -> AgrupamentoConta | None:
    """Grupo ativo marcado como padrão do DFC, ou None (consumidor: CH-30)."""
    return AgrupamentoConta.query.filter(AgrupamentoConta.ind_padrao_dfc == 'S',
                                   AgrupamentoConta.ind_status == 'A').first()


def associar_conta(seq_grupo_conta: int, seq_conta: int) -> None:
    grupo = _grupo(seq_grupo_conta)
    if grupo.ind_status != 'A':
        raise RegraNegocioError(f"O grupo '{grupo.txt_sigla}' está inativo.")
    conta = db.session.get(DomicilioBancario, seq_conta)
    if conta is None:
        raise RegraNegocioError("Conta bancária não encontrada.")
    if AgrupamentoContaItem.query.filter_by(seq_grupo_conta=seq_grupo_conta,
                                       seq_conta=seq_conta).first():
        raise RegraNegocioError(
            f"A conta {conta.cod_banco}/{conta.num_agencia}/{conta.num_conta} "
            f"já está no grupo '{grupo.txt_sigla}'.")
    db.session.add(AgrupamentoContaItem(seq_grupo_conta=seq_grupo_conta, seq_conta=seq_conta,
                                   cod_pessoa_inclusao=cod_pessoa_atual()))
    db.session.commit()


def desassociar_conta(seq_grupo_conta: int, seq_conta: int) -> None:
    vinculo = AgrupamentoContaItem.query.filter_by(seq_grupo_conta=seq_grupo_conta,
                                              seq_conta=seq_conta).first()
    if vinculo is None:
        raise RegraNegocioError("A conta não está neste grupo.")
    db.session.delete(vinculo)
    db.session.commit()


def contas_do_grupo(seq_grupo_conta: int) -> list[DomicilioBancario]:
    """Todas as contas do grupo, inclusive inativas (o consumidor aplica a
    regra de data da conta — cadastros-nucleo R34)."""
    return (DomicilioBancario.query
            .join(AgrupamentoContaItem, AgrupamentoContaItem.seq_conta == DomicilioBancario.seq_conta)
            .filter(AgrupamentoContaItem.seq_grupo_conta == seq_grupo_conta)
            .order_by(DomicilioBancario.cod_banco, DomicilioBancario.num_agencia,
                      DomicilioBancario.num_conta)
            .all())


# --------------------------------------------------------------------------
# filtro de saldo do DFC (relatorios R26)
# --------------------------------------------------------------------------

TODAS_AS_CONTAS = "todas-as-contas"  # fora do alfabeto da sigla ([A-Z0-9_])


def msg_grupo_invalido(sigla: str) -> str:
    return f"Grupo de contas inválido: {sigla}."


def contas_do_filtro_de_saldo(grupo: str | None, contas: list | None):
    """Resolve o filtro "saldo inicial de" do DFC: `(sigla efetiva, conjunto)`.

    `grupo` ausente/vazio = o grupo PADRÃO do DFC (sem padrão, todas as
    contas); `TODAS_AS_CONTAS` = sem grupo; senão a sigla EXATA de um grupo
    ATIVO — inexistente ou inativo é "Grupo de contas inválido: X.".
    `contas` ausente/vazio = todas do grupo; com grupo, a interseção (conta
    fora do grupo é descartada). Conjunto `None` = sem filtro; `set()` =
    nada somado (grupo vazio nunca vira "todas")."""
    grupo = (grupo or "").strip()
    escolhido = None
    if not grupo:
        escolhido = grupo_padrao_dfc()
    elif grupo != TODAS_AS_CONTAS:
        escolhido = AgrupamentoConta.query.filter(AgrupamentoConta.txt_sigla == grupo).first()
        if escolhido is None or escolhido.ind_status != 'A':
            raise RegraNegocioError(msg_grupo_invalido(grupo))
    marcadas = {int(c) for c in (contas or [])}
    if escolhido is None:
        return TODAS_AS_CONTAS, (marcadas or None)
    do_grupo = {c.seq_conta for c in contas_do_grupo(escolhido.seq_grupo_conta)}
    return escolhido.txt_sigla, (do_grupo & marcadas if marcadas else do_grupo)


def rotulo_da_conta(c) -> str:
    """"banco/agência/conta — descrição" (+ " (inativa)"): o mesmo na tela do
    filtro de saldo e no cabeçalho da planilha do DFC."""
    texto = f"{c.cod_banco}/{c.num_agencia}/{c.num_conta}"
    if c.dsc_conta:
        texto += f" — {c.dsc_conta}"
    return texto + (" (inativa)" if c.ind_status != 'A' else "")


def opcoes_do_filtro_de_saldo() -> dict:
    """Grupos ativos e, por grupo (e "todas"), as contas a oferecer: ativas
    primeiro, inativas marcadas — o mapa vai para a tela via `tojson`."""
    def lista(contas):
        ordenadas = sorted(contas, key=lambda c: (c.ind_status != 'A', c.cod_banco or "",
                                                  c.num_agencia or "", c.num_conta or ""))
        return [{"seq": c.seq_conta, "rotulo": rotulo_da_conta(c)} for c in ordenadas]

    grupos = listar_grupos(somente_ativos=True)
    mapa = {g.txt_sigla: lista(contas_do_grupo(g.seq_grupo_conta)) for g in grupos}
    mapa[TODAS_AS_CONTAS] = lista(DomicilioBancario.query.all())
    return {"grupos": [{"sigla": g.txt_sigla, "descricao": g.dsc_grupo_conta} for g in grupos],
            "contas_por_grupo": mapa}


def grupos_da_conta(seq_conta: int) -> list[AgrupamentoConta]:
    return (AgrupamentoConta.query
            .join(AgrupamentoContaItem, AgrupamentoContaItem.seq_grupo_conta == AgrupamentoConta.seq_grupo_conta)
            .filter(AgrupamentoContaItem.seq_conta == seq_conta)
            .order_by(AgrupamentoConta.txt_sigla)
            .all())
