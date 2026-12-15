import re
from datetime import date, datetime
from decimal import Decimal


from ..auth.contexto import cod_pessoa_atual
from ..domain import LancamentoCreate, LancamentoOut
from ..models import (
    DomicilioBancario,
    Movimento,
    OrigemLancamento,
    Qualificador,
    TipoLancamento,
)
from ..repositories import LancamentoRepository
from .validacao import RegraNegocioError


# Mensagens da referência (cadastros-nucleo R2/R41)
MENSAGEM_INATIVO_NAO_EDITA = "Não é possível editar um lançamento inativo."
MENSAGEM_CONTA_OBRIGATORIA = "O campo conta bancária é obrigatório."
MENSAGEM_CONTA_NAO_ENCONTRADA = "Conta não encontrada."
MENSAGEM_QUALIFICADOR_INATIVO = "O qualificador selecionado está inativo."
MENSAGEM_QUALIFICADOR_NAO_FOLHA = (
    "Apenas qualificadores folha de qualquer nível podem ser associados a um lançamento.")
LANCAMENTO_CADASTRADO = "Lançamento cadastrado com sucesso."
LANCAMENTO_ATUALIZADO = "Lançamento atualizado com sucesso."
LANCAMENTO_INATIVADO = "Lançamento inativado com sucesso."
POR_PAGINA = 20
SITUACOES = ('ativo', 'inativo', 'todos')


def mensagem_data_fora_do_exercicio(ano: int) -> str:
    return (f"A data do lançamento só pode ser alterada dentro do mesmo exercício ({ano}). "
            "Para mudar de exercício, inative o lançamento e inclua outro.")


def list_lancamentos(
    start_date: date | None = None,
    end_date: date | None = None,
    tipo: int | None = None,
    qualificador_folha: int | None = None,
    seq_conta: int | None = None,
    cod_origem: int | None = None,
    seq_fonte_recurso: int | None = None,
    page: int = 1,
    per_page: int = POR_PAGINA,
    sort_by: str = 'dat_lancamento',
    sort_order: str = 'desc',
    repo: LancamentoRepository | None = None,
    situacao: str = 'ativo',
) -> tuple[list, int]:
    """Consulta (cadastros-nucleo R41). O qualificador filtra EXATAMENTE o nó
    escolhido (como a referência); situação vazia ou desconhecida não filtra."""
    if situacao not in SITUACOES:
        situacao = 'todos'
    repo = repo or LancamentoRepository()
    return repo.list(
        situacao=situacao,
        start_date=start_date,
        end_date=end_date,
        tipo=tipo,
        qualificador_folha=qualificador_folha,
        seq_conta=seq_conta,
        cod_origem=cod_origem,
        seq_fonte_recurso=seq_fonte_recurso,
        page=page,
        per_page=per_page,
        sort_by=sort_by,
        sort_order=sort_order
    )


def list_tipos_lancamento():
    from ..repositories import TipoLancamentoRepository
    repo = TipoLancamentoRepository()
    return repo.list_all()


def list_origens_lancamento():
    from ..repositories import OrigemLancamentoRepository
    repo = OrigemLancamentoRepository()
    return repo.list_all()


def list_contas_bancarias():
    from ..repositories import ContaBancariaRepository
    repo = ContaBancariaRepository()
    return repo.list_active()


def contas_para_lancamento():
    """Combos da tela de lançamentos: contas ATIVAS e INATIVAS —
    a conta inativa vale para data anterior à inativação."""
    return DomicilioBancario.query.order_by(
        DomicilioBancario.cod_banco, DomicilioBancario.num_agencia, DomicilioBancario.num_conta).all()


def list_conferencias():
    from ..repositories import ConferenciaRepository
    repo = ConferenciaRepository()
    return repo.list_all()


def _validar_dados_lancamento(data: LancamentoCreate) -> None:
    """Regras de negócio de lançamento (spec cadastros-nucleo R2)."""

    from .validacao import RegraNegocioError

    # Ordem da referência (inclusão): obrigatórios (conta inclusive), exercício
    # aberto, valor, conta, qualificador. Os demais obrigatórios ficam na rota.
    if data.seq_conta is None:
        raise RegraNegocioError(MENSAGEM_CONTA_OBRIGATORIA)
    from .exercicio_service import exigir_aberto

    # cadastros-nucleo R31: nenhum lançamento com data em exercício fechado
    exigir_aberto(data.dat_lancamento.year, "lançar")

    # F6.1b: o sinal do fluxo de caixa vive no tipo ('C'/'D'), então o valor
    # é sempre positivo (decisão do mantenedor; a referência aceita sinal).
    if Decimal(str(data.val_lancamento)) <= 0:
        raise RegraNegocioError(
            "O valor do lançamento deve ser positivo — o tipo (Entrada/Saída) "
            "é que define o sinal no fluxo de caixa"
        )
    if TipoLancamento.query.get(data.cod_tipo_lancamento) is None:
        raise RegraNegocioError("O tipo do lançamento deve ser C (crédito) ou D (débito).")
    if OrigemLancamento.query.get(data.cod_origem_lancamento) is None:
        raise RegraNegocioError("Origem de lançamento inexistente")

    conta = DomicilioBancario.query.get(data.seq_conta)
    if conta is None:
        raise RegraNegocioError(MENSAGEM_CONTA_NAO_ENCONTRADA)
    # conta vale até a véspera da inativação (cadastros-nucleo R34)
    from .conta_bancaria_service import exigir_conta_aceita

    exigir_conta_aceita(conta, data.dat_lancamento)

    qualificador = Qualificador.query.get(data.seq_qualificador)
    if qualificador is None:
        raise RegraNegocioError("Qualificador financeiro não encontrado.")
    if qualificador.ind_status != 'A':
        raise RegraNegocioError(MENSAGEM_QUALIFICADOR_INATIVO)
    if not qualificador.is_folha():
        raise RegraNegocioError(MENSAGEM_QUALIFICADOR_NAO_FOLHA)
    # F10.1 (R25): lançamento aponta para o qualificador do seu exercício —
    # regra de transição (só morde quando existe plano no ano do lançamento).
    from .qualificador_service import validar_qualificador_do_exercicio

    validar_qualificador_do_exercicio(qualificador, data.dat_lancamento.year)


def _exigir_origem_manual(lanc, acao: str) -> None:
    """`acao`: 'editados' ou 'inativados' (mensagens da referência)."""
    from .validacao import RegraNegocioError

    origem = OrigemLancamento.query.get(lanc.cod_origem_lancamento)
    if origem is not None and origem.dsc_origem_lancamento != 'Manual':
        raise RegraNegocioError(
            f"Lançamentos de origem {origem.dsc_origem_lancamento} não podem ser {acao}.")


def pode_editar(lanc, anos_fechados: set[int] | None = None) -> bool:
    """Editar/inativar pela tela (cadastros-nucleo R41): Manual, ativo e de
    exercício aberto. `anos_fechados` lido UMA vez por página."""
    if anos_fechados is None:
        from .exercicio_service import anos_fechados as _anos

        anos_fechados = _anos()
    origem = getattr(getattr(lanc, 'origem', None), 'dsc_origem_lancamento', None)
    return (origem == 'Manual' and lanc.ind_status == 'A'
            and lanc.dat_lancamento.year not in anos_fechados)


def create_lancamento(data: LancamentoCreate, repo: LancamentoRepository | None = None) -> LancamentoOut:
    """Inclusão MANUAL: a origem é a da operação (cadastros-nucleo R2) — o
    que o cliente enviar é ignorado."""
    from .dominio_lancamento import ORIGEM_MANUAL, resolver_origem

    repo = repo or LancamentoRepository()
    data = data.model_copy(update={
        'cod_origem_lancamento': resolver_origem(ORIGEM_MANUAL).cod_origem_lancamento})
    _validar_dados_lancamento(data)
    lanc = repo.create(data, cod_pessoa=cod_pessoa_atual())
    return LancamentoOut(
        seq_lancamento=lanc.seq_lancamento,
        dat_lancamento=lanc.dat_lancamento,
        seq_qualificador=lanc.seq_qualificador,
        val_lancamento=lanc.val_lancamento,
        cod_tipo_lancamento=lanc.cod_tipo_lancamento,
        cod_origem_lancamento=lanc.cod_origem_lancamento,
        dsc_lancamento=None,
    seq_conta=lanc.seq_conta,
    )


def update_lancamento(ident: int, data: LancamentoCreate, repo: LancamentoRepository | None = None) -> LancamentoOut:
    from .validacao import RegraNegocioError

    repo = repo or LancamentoRepository()
    atual = Movimento.query.get(ident)
    if atual is None:
        raise RegraNegocioError("Lançamento não encontrado.")
    # ordem da referência: exercício aberto, inativo, data, origem
    from .exercicio_service import exigir_aberto

    exigir_aberto(atual.dat_lancamento.year, "alterar lançamento")
    if atual.ind_status != 'A':
        raise RegraNegocioError(MENSAGEM_INATIVO_NAO_EDITA)
    # R2: a data muda só DENTRO do exercício; a validação abaixo revalida
    # conta e exercício na data nova
    if data.dat_lancamento.year != atual.dat_lancamento.year:
        raise RegraNegocioError(mensagem_data_fora_do_exercicio(atual.dat_lancamento.year))
    _exigir_origem_manual(atual, 'editados')
    # a origem nunca muda na edição (R2)
    data = data.model_copy(update={'cod_origem_lancamento': atual.cod_origem_lancamento})
    _validar_dados_lancamento(data)
    lanc = repo.update(ident, data, cod_pessoa=cod_pessoa_atual())
    return LancamentoOut(
        seq_lancamento=lanc.seq_lancamento,
        dat_lancamento=lanc.dat_lancamento,
        seq_qualificador=lanc.seq_qualificador,
        val_lancamento=lanc.val_lancamento,
        cod_tipo_lancamento=lanc.cod_tipo_lancamento,
        cod_origem_lancamento=lanc.cod_origem_lancamento,
        dsc_lancamento=None,
    seq_conta=lanc.seq_conta,
    )


def delete_lancamento(ident: int, repo: LancamentoRepository | None = None):
    from .validacao import RegraNegocioError

    repo = repo or LancamentoRepository()
    atual = Movimento.query.get(ident)
    if atual is None:
        raise RegraNegocioError("Lançamento não encontrado.")
    from .exercicio_service import exigir_aberto

    exigir_aberto(atual.dat_lancamento.year, "inativar lançamento")
    _exigir_origem_manual(atual, 'inativados')
    # como a referência: inativar o que já está inativo regrava situação e autor
    repo.soft_delete(ident, cod_pessoa=cod_pessoa_atual())


# --------------------------------------------------------------------------
# Data de planilha (usada pela importação de FERIADOS). A importação de
# lançamentos tem análise própria, porte da referência:
# `importacao_lancamento_service` (importacao-arquivos R9–R16).
# --------------------------------------------------------------------------

# Dia e mês com dois dígitos; [0-9] e não \d (dígitos de outros alfabetos)
_DATA_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DATA_BR = re.compile(r"[0-9]{2}/[0-9]{2}/[0-9]{4}")


def ler_data_da_planilha(bruto) -> date:
    """ISO (`aaaa-mm-dd`) ou `dd/mm/aaaa`; data/hora de planilha XLSX também."""
    if isinstance(bruto, datetime):
        return bruto.date()
    if isinstance(bruto, date):
        return bruto
    texto = str(bruto).strip()
    for padrao, formato in ((_DATA_ISO, "%Y-%m-%d"), (_DATA_BR, "%d/%m/%Y")):
        if padrao.fullmatch(texto):
            try:
                return datetime.strptime(texto, formato).date()
            except ValueError:
                break
    raise RegraNegocioError(f"Data inválida '{bruto}' — use aaaa-mm-dd ou dd/mm/aaaa")
