"""Ciclo de vida da conta bancária (spec cadastros-nucleo R19–R23).

Cadastro manual, alteração com a tripla banco/agência/conta protegida por
vínculos, inativação lógica bloqueada por saldo ativo, reativação e listagem
filtrada. A unicidade da tripla é validada aqui com mensagem pt-BR; a
constraint do banco (migração 0004) permanece como rede de segurança contra
gravações concorrentes.
"""

from ..auth.contexto import cod_pessoa_atual
from ..models import DomicilioBancario, Movimento, PosicaoFundo
from ..models.base import db
from .validacao import ConfirmacaoNecessariaError, RegraNegocioError
from ..utils import relogio

BANCO_MAX, AGENCIA_MAX, CONTA_MAX, DSC_MAX = 10, 20, 30, 100
ANTERIOR_MAX = 30


def exigir_conta_aceita(conta: DomicilioBancario, dia) -> None:
    """ORIGEM ÚNICA da recusa de movimento em conta inativa (cadastros-nucleo
    R34): saldo e lançamento só ANTES da data de inativação."""
    if conta.aceita_movimento_em(dia):
        return
    if conta.dat_inativacao is None:
        raise RegraNegocioError("A conta bancária informada está inativa.")
    raise RegraNegocioError(
        f"Conta bancária inativa desde {conta.dat_inativacao.strftime('%d/%m/%Y')}.")


def _validar_identificadores(cod_banco: str, num_agencia: str, num_conta: str):
    cod_banco = (cod_banco or "").strip()
    num_agencia = (num_agencia or "").strip()
    num_conta = (num_conta or "").strip()
    if not cod_banco:
        raise RegraNegocioError("O campo código do banco é obrigatório.")
    if not num_agencia:
        raise RegraNegocioError("O campo agência é obrigatório.")
    if not num_conta:
        raise RegraNegocioError("O campo número da conta é obrigatório.")
    if len(cod_banco) > BANCO_MAX:
        raise RegraNegocioError(f"Código do banco deve ter até {BANCO_MAX} caracteres.")
    if len(num_agencia) > AGENCIA_MAX:
        raise RegraNegocioError(f"Agência deve ter até {AGENCIA_MAX} caracteres.")
    if len(num_conta) > CONTA_MAX:
        raise RegraNegocioError(f"Número da conta deve ter até {CONTA_MAX} caracteres.")
    if not cod_banco.isdigit():
        raise RegraNegocioError("O código do banco deve conter apenas números.")
    if not num_agencia.isdigit():
        raise RegraNegocioError("A agência deve conter apenas números.")
    return cod_banco, num_agencia, num_conta


def _validar_descricao(dsc_conta: str | None) -> str:
    dsc_conta = (dsc_conta or "").strip()
    if not dsc_conta:
        raise RegraNegocioError("O campo descrição da conta é obrigatório.")
    if len(dsc_conta) > DSC_MAX:
        raise RegraNegocioError(f"Descrição da conta deve ter até {DSC_MAX} caracteres.")
    return dsc_conta


def _validar_anterior(num_conta_anterior: str | None) -> str | None:
    anterior = (num_conta_anterior or "").strip() or None
    if anterior and len(anterior) > ANTERIOR_MAX:
        raise RegraNegocioError(
            f"Número anterior da conta deve ter até {ANTERIOR_MAX} caracteres.")
    return anterior


def _validar_unicidade(cod_banco, num_agencia, num_conta, ignorar_seq=None):
    q = DomicilioBancario.query.filter_by(
        cod_banco=cod_banco, num_agencia=num_agencia, num_conta=num_conta
    )
    if ignorar_seq is not None:
        q = q.filter(DomicilioBancario.seq_conta != ignorar_seq)
    if q.first() is not None:
        raise RegraNegocioError(
            "Já existe uma conta bancária com este banco, agência e conta."
        )


def _get_ou_erro(seq_conta: int) -> DomicilioBancario:
    conta = DomicilioBancario.query.get(seq_conta)
    if conta is None:
        raise RegraNegocioError("Conta bancária inexistente.")
    return conta


def _tem_vinculos(seq_conta: int) -> bool:
    """A conta tem saldos por fundo ou lançamentos (ativos ou não)? Origem
    única da pergunta — protege a tripla identificadora (R21)."""
    if PosicaoFundo.query.filter_by(seq_conta=seq_conta).first() is not None:
        return True
    return Movimento.query.filter_by(seq_conta=seq_conta).first() is not None


def conta_tem_vinculos(seq_conta: int) -> bool:
    """Versão pública do `_tem_vinculos` — a tela usa para desabilitar a
    tripla no modal de edição (conveniência; a proteção real é o serviço)."""
    return _tem_vinculos(seq_conta)


def criar_conta(cod_banco: str, num_agencia: str, num_conta: str,
                dsc_conta: str | None = None,
                num_conta_anterior: str | None = None,
                seq_tipo_conta=None) -> DomicilioBancario:
    """Cadastro manual: nasce ativa, com auditoria de inclusão (R20); tipo
    opcional (R35)."""
    from .classificacao_conta_service import validar_tipo_da_conta

    cod_banco, num_agencia, num_conta = _validar_identificadores(
        cod_banco, num_agencia, num_conta)
    _validar_unicidade(cod_banco, num_agencia, num_conta)
    conta = DomicilioBancario(
        cod_banco=cod_banco,
        num_agencia=num_agencia,
        num_conta=num_conta,
        dsc_conta=_validar_descricao(dsc_conta),
        num_conta_anterior=_validar_anterior(num_conta_anterior),
        seq_tipo_conta=validar_tipo_da_conta(seq_tipo_conta),
        ind_status='A',
        cod_pessoa_inclusao=cod_pessoa_atual(),
    )
    db.session.add(conta)
    db.session.commit()
    return conta


def alterar_conta(seq_conta: int, cod_banco: str, num_agencia: str,
                  num_conta: str, dsc_conta: str | None,
                  num_conta_anterior: str | None = None,
                  seq_tipo_conta=...) -> DomicilioBancario:
    """Descrição sempre editável; tripla só sem vínculos (R21). Tipo (R35):
    omitido (`...`) preserva o atual; vazio desclassifica."""
    from .classificacao_conta_service import validar_tipo_da_conta

    conta = _get_ou_erro(seq_conta)
    cod_banco, num_agencia, num_conta = _validar_identificadores(
        cod_banco, num_agencia, num_conta)
    tripla_mudou = (cod_banco, num_agencia, num_conta) != (
        conta.cod_banco, conta.num_agencia, conta.num_conta)
    if tripla_mudou:
        if _tem_vinculos(seq_conta):
            raise RegraNegocioError(
                "A conta possui saldos ou lançamentos vinculados; "
                "banco, agência e conta não podem ser alterados."
            )
        _validar_unicidade(cod_banco, num_agencia, num_conta, ignorar_seq=seq_conta)
        conta.cod_banco = cod_banco
        conta.num_agencia = num_agencia
        conta.num_conta = num_conta
    conta.dsc_conta = _validar_descricao(dsc_conta)
    conta.num_conta_anterior = _validar_anterior(num_conta_anterior)
    if seq_tipo_conta is not ...:
        conta.seq_tipo_conta = validar_tipo_da_conta(
            seq_tipo_conta, atual=conta.seq_tipo_conta)
    conta.dat_alteracao = relogio.hoje()
    conta.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return conta


def inativar_conta(seq_conta: int, dat_inativacao=None,
                   confirmado: bool = False) -> DomicilioBancario:
    """Inativação lógica COM DATA (R22): a conta vale até a véspera dela.

    Saldo ativo não bloqueia — toda conta encerrada tem histórico. Saldos a
    partir da data deixam de aparecer nos relatórios (nada é apagado), então
    a inativação sem confirmação os conta e pede confirmação."""
    conta = _get_ou_erro(seq_conta)
    if conta.ind_status != 'A':
        raise RegraNegocioError("Conta já está inativa.")
    hoje = relogio.hoje()
    dat_inativacao = dat_inativacao or hoje
    if dat_inativacao > hoje:
        raise RegraNegocioError("A data de inativação não pode ser futura.")
    afetados = PosicaoFundo.query.filter(
        PosicaoFundo.seq_conta == seq_conta,
        PosicaoFundo.ind_status == 'A',
        PosicaoFundo.dat_saldo >= dat_inativacao,
    ).count()
    if afetados and not confirmado:
        data_txt = dat_inativacao.strftime('%d/%m/%Y')
        raise ConfirmacaoNecessariaError(
            f"Esta conta tem {afetados} saldo(s) ativo(s) a partir de {data_txt}, que "
            "deixarão de aparecer nos relatórios. Os saldos anteriores permanecem. "
            "Confirme a inativação.",
            operacao="inativar_conta",
            impacto={"saldos": afetados, "data": dat_inativacao.isoformat()})
    conta.ind_status = 'I'
    conta.dat_inativacao = dat_inativacao
    conta.dat_alteracao = hoje
    conta.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return conta


def reativar_conta(seq_conta: int) -> DomicilioBancario:
    """Reativação de conta inativa (R22)."""
    conta = _get_ou_erro(seq_conta)
    if conta.ind_status == 'A':
        raise RegraNegocioError("Conta já está ativa.")
    conta.ind_status = 'A'
    conta.dat_inativacao = None
    conta.dat_alteracao = relogio.hoje()
    conta.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return conta


def listar_contas(cod_banco=None, num_agencia=None, num_conta=None,
                  dsc=None, status='ativo',
                  num_conta_anterior=None, tipo=None,
                  seq_grupo_conta=None) -> list[DomicilioBancario]:
    """Lista filtrada (AND), ordenada por banco/agência/conta (R19).

    Status default 'ativo' — a listagem da tela mostra só ativas a menos que
    o filtro peça 'todas'."""
    q = DomicilioBancario.query
    if cod_banco:
        q = q.filter(DomicilioBancario.cod_banco == cod_banco.strip())
    if num_agencia:
        q = q.filter(DomicilioBancario.num_agencia == num_agencia.strip())
    if num_conta:
        q = q.filter(DomicilioBancario.num_conta == num_conta.strip())
    if dsc:
        q = q.filter(DomicilioBancario.dsc_conta.ilike(f"%{dsc.strip()}%"))
    if num_conta_anterior:
        q = q.filter(DomicilioBancario.num_conta_anterior == num_conta_anterior.strip())
    # tipo (R35): seq do tipo, ou 'sem' para as não classificadas
    if tipo == 'sem':
        q = q.filter(DomicilioBancario.seq_tipo_conta.is_(None))
    elif tipo not in (None, ''):
        if not str(tipo).isdigit():
            raise RegraNegocioError("Filtro de tipo de conta inválido.")
        q = q.filter(DomicilioBancario.seq_tipo_conta == int(tipo))
    if seq_grupo_conta not in (None, ''):
        if not str(seq_grupo_conta).isdigit():
            raise RegraNegocioError("Filtro de grupo de contas inválido.")
        from ..models import AgrupamentoContaItem

        q = q.filter(DomicilioBancario.seq_conta.in_(
            db.session.query(AgrupamentoContaItem.seq_conta).filter(
                AgrupamentoContaItem.seq_grupo_conta == int(seq_grupo_conta))))
    if status in ('ativo', 'inativo'):
        q = q.filter(DomicilioBancario.ind_status == ('A' if status == 'ativo' else 'I'))
    return q.order_by(
        DomicilioBancario.cod_banco, DomicilioBancario.num_agencia, DomicilioBancario.num_conta
    ).all()
