"""Cadastro de filtros reutilizáveis de regra (automacao-lancamentos R23–R27).

Porte da implementação de referência (change
`criar-filtros-reutilizaveis-de-regra`), com mensagens literais. Desvios
deliberados (design): expansão atômica pela árvore; sem tipo
receita/despesa; controle otimista por `num_versao_regra`; confirmação do
impacto no SERVIDOR (`ConfirmacaoNecessariaError`); a pendência dos itens é o
marco `dat_ultima_execucao` LIMPO na transação do filtro.
"""
from __future__ import annotations

from ..auth.contexto import cod_pessoa_atual
from ..models import FiltroRegra, RegraClassificacao, Classificacao, db
from ..utils import relogio
from .regra import filtros as filtros_regra
from .regra.parser import parsear
from .validacao import ConfirmacaoNecessariaError, ConflitoError, RegraNegocioError

TAMANHO_REGRA = 2000
TAMANHO_DESCRICAO = 255

# Mensagens literais da referência (o rótulo "nome filtro" é o da referência)
REGRA_OBRIGATORIA = "O campo nome filtro é obrigatório."
REGRA_LONGA = f"O campo nome filtro deve ter no máximo {TAMANHO_REGRA} caracteres."
DESCRICAO_OBRIGATORIA = "O campo descrição filtro é obrigatório."
DESCRICAO_LONGA = f"O campo descrição filtro deve ter no máximo {TAMANHO_DESCRICAO} caracteres."
AUTORREFERENCIA = "O filtro não pode referenciar a si próprio."
NAO_ENCONTRADO = "Filtro não encontrado."
JA_INATIVO = "O filtro já está inativo."
JA_ATIVO = "O filtro já está ativo."
EM_USO_ITEM = ("Não é possível desativar este filtro pois está sendo utilizado em Itens de "
               "Mapeamento ativos.")
EM_USO_FILTRO = ("Não é possível desativar este filtro pois está sendo utilizado por outros "
                 "Filtros ativos.")
EDITADO_POR_OUTRO = ("O filtro foi alterado por outro usuário depois que você o abriu. "
                     "Recarregue a tela e refaça a alteração.")
INATIVADO = "Filtro inativado com sucesso."
REATIVADO = "Filtro reativado com sucesso."


def mensagem_descricao_duplicada(dsc: str) -> str:
    return f"Não é possível salvar este filtro pois já existe outro filtro com a descrição: {dsc}"


def _regra_do_filtro(mensagem: str) -> str:
    # a referência troca "A regra do item " por "A regra do filtro "
    return mensagem.replace("A regra do item ", "A regra do filtro ")


# ------------------------------------------------------------------ leitura

def _get(seq: int) -> FiltroRegra:
    filtro = db.session.get(FiltroRegra, seq)
    if filtro is None:
        raise RegraNegocioError(NAO_ENCONTRADO)
    return filtro


def listar(situacao: str = 'ativo', busca: str | None = None) -> list[FiltroRegra]:
    """Ordem da referência: descrição decrescente, depois identificador."""
    q = FiltroRegra.query
    if situacao in ('ativo', 'inativo'):
        q = q.filter(FiltroRegra.ind_status == ('A' if situacao == 'ativo' else 'I'))
    filtros = q.all()
    if busca:
        alvo = busca.strip().casefold()
        filtros = [f for f in filtros if alvo in (f.dsc_filtro or "").casefold()]
    return sorted(filtros, key=lambda f: ((f.dsc_filtro or "").casefold(), f.seq_filtro_regra),
                  reverse=True)


def _itens_ativos(qualquer_mapeamento: bool = False):
    """Itens ATIVOS (de mapeamentos ATIVOS, salvo `qualquer_mapeamento`),
    com o ano do mapeamento."""
    q = (db.session.query(RegraClassificacao, Classificacao.num_ano_exercicio)
         .join(Classificacao, Classificacao.seq_mapeamento == RegraClassificacao.seq_mapeamento)
         .filter(RegraClassificacao.ind_status == 'A'))
    if not qualquer_mapeamento:
        q = q.filter(Classificacao.ind_status == 'A')
    return q.all()


def itens_que_alcancam(seq: int, catalogo: dict[int, str]) -> list[tuple]:
    """`(item, ano)` cujas regras alcançam o filtro (direta ou indiretamente)."""
    return [(item, ano) for item, ano in _itens_ativos()
            if seq in filtros_regra.alcancados(item.txt_regra or "", catalogo)]


def filtros_que_alcancam(seq: int, catalogo: dict[int, str]) -> list[int]:
    return [outro for outro, txt in catalogo.items()
            if outro != seq and seq in filtros_regra.alcancados(txt, catalogo)]


def mensagem_impacto(itens: int, anos: list[int]) -> str:
    if itens == 1:
        return (f"A alteração da regra afeta 1 item de mapeamento do exercício {anos[0]}. "
                "Esse item será refeito na próxima carga.")
    if len(anos) == 1:
        lista = str(anos[0])
    else:
        lista = ", ".join(str(a) for a in anos[:-1]) + f" e {anos[-1]}"
    rotulo = "do exercício" if len(anos) == 1 else "dos exercícios"
    return (f"A alteração da regra afeta {itens} itens de mapeamento {rotulo} {lista}. "
            "Esses itens serão refeitos na próxima carga.")


def _so_abertos(pares):
    """O impacto conta só exercícios ABERTOS: fechado não é
    processado — tem aviso próprio."""
    from .exercicio_service import fechado

    abertos = {ano: not fechado(ano) for ano in {a for _, a in pares}}
    return [(item, ano) for item, ano in pares if abertos[ano]]


def impacto(seq: int) -> dict:
    """Itens e exercícios ABERTOS que a alteração da regra refaz (sem gravar)."""
    _get(seq)
    catalogo = filtros_regra.carregar_filtros()
    pares = _so_abertos(itens_que_alcancam(seq, catalogo))
    anos = sorted({ano for _, ano in pares})
    return {"itens": len(pares), "exercicios": anos,
            "mensagem": mensagem_impacto(len(pares), anos) if pares else None}


def anos_fechados(seq: int) -> list[int]:
    """Exercícios FECHADOS com item que usa o filtro (aviso da edição)."""
    from .exercicio_service import fechado

    catalogo = filtros_regra.carregar_filtros()
    return sorted({ano for _, ano in itens_que_alcancam(seq, catalogo) if fechado(ano)})


def mensagem_anos_fechados(anos: list[int]) -> str | None:
    """Aviso ÚNICO, singular/plural (texto da tela da referência)."""
    if not anos:
        return None
    lista = ", ".join(str(a) for a in anos)
    if len(anos) == 1:
        return (f"O exercício fechado {lista} usa este filtro. Alterar o filtro não reprocessa "
                f"{lista}; os itens afetados serão reconstruídos com o filtro vigente se o "
                "exercício for reaberto.")
    return (f"Os exercícios fechados {lista} usam este filtro. Alterar o filtro não os "
            "reprocessa; os itens afetados serão reconstruídos com o filtro vigente se o "
            "exercício for reaberto.")


# ------------------------------------------------------------------ validação

def _validar_campos(dsc: str | None, txt: str | None, seq_atual: int | None) -> tuple[str, str]:
    txt = (txt or "").strip()
    dsc = (dsc or "").strip()
    if not txt:
        raise RegraNegocioError(REGRA_OBRIGATORIA)
    if not dsc:
        raise RegraNegocioError(DESCRICAO_OBRIGATORIA)
    if len(txt) > TAMANHO_REGRA:
        raise RegraNegocioError(REGRA_LONGA)
    if len(dsc) > TAMANHO_DESCRICAO:
        raise RegraNegocioError(DESCRICAO_LONGA)
    for outro in FiltroRegra.query.all():  # entre TODOS (ativos e inativos)
        if outro.seq_filtro_regra != seq_atual and \
                (outro.dsc_filtro or "").strip().casefold() == dsc.casefold():
            raise RegraNegocioError(mensagem_descricao_duplicada(dsc))
    return dsc, txt


def _validar_regra_do_filtro(txt: str, catalogo: dict[int, str], seq: int | None) -> None:
    if seq is not None and seq in filtros_regra.citacoes(txt):
        raise RegraNegocioError(AUTORREFERENCIA)
    try:
        parsear(txt, catalogo, pilha=(seq,) if seq is not None else ())
    except RegraNegocioError as exc:
        raise RegraNegocioError(_regra_do_filtro(exc.mensagem)) from None


def _valida(txt: str, catalogo: dict[int, str], termos=None) -> str | None:
    try:
        parsear(txt, catalogo, termos=termos)
        return None
    except RegraNegocioError as exc:
        return exc.mensagem


def _nome_do_item(item) -> str:
    q = item.qualificador if hasattr(item, 'qualificador') else None
    return f"{q.num_qualificador} - {q.dsc_qualificador}" if q else str(item.seq_qualificador)


def _revalidar_dependentes(seq: int, antigo: dict[int, str], novo: dict[int, str],
                           tolerar_ja_invalidas: bool = True) -> None:
    """Itens ativos de mapeamentos ativos de exercícios ABERTOS e filtros
    ativos que alcançam o filtro: se a alteração invalida alguma regra, nada
    é gravado. Regra que já era inválida antes não bloqueia (referência)."""
    from ..models import FiltroRegra
    from .regra.substituicao import carregar_termos

    termos = carregar_termos()  # uma vez por operação
    for item, _ano in _so_abertos(itens_que_alcancam(seq, novo)):
        erro = _valida(item.txt_regra, novo, termos)
        if erro and not (tolerar_ja_invalidas and _valida(item.txt_regra, antigo, termos)):
            raise RegraNegocioError(
                f"A alteração invalida a regra do item {_nome_do_item(item)} do mapeamento "
                f"{item.mapeamento.dsc_mapeamento}: {erro}")
    for outro in filtros_que_alcancam(seq, novo):
        erro = _valida(novo[outro], novo, termos)
        if erro and not (tolerar_ja_invalidas and _valida(antigo.get(outro, ""), antigo, termos)):
            dsc = db.session.get(FiltroRegra, outro).dsc_filtro
            raise RegraNegocioError(
                f"A alteração invalida a regra do filtro {dsc}: {_regra_do_filtro(erro)}")


def _sujar_itens(seq: int, catalogo: dict[int, str]) -> int:
    """Itens que alcançam o filtro ficam SUJOS (marco limpo): o próximo
    processamento os refaz. Exercício fechado não processa; a reabertura os
    encontra sujos."""
    n = 0
    for item, _ano in itens_que_alcancam(seq, catalogo):
        if item.dat_ultima_execucao is not None:
            item.dat_ultima_execucao = None
            n += 1
    return n


# ------------------------------------------------------------------ escrita

def criar(dsc_filtro: str, txt_filtro: str) -> FiltroRegra:
    dsc, txt = _validar_campos(dsc_filtro, txt_filtro, None)
    _validar_regra_do_filtro(txt, filtros_regra.carregar_filtros(), None)
    filtro = FiltroRegra(dsc_filtro=dsc, txt_filtro=txt, ind_status='A', num_versao_regra=1,
                         dat_alteracao_regra=relogio.hoje(), cod_pessoa_inclusao=cod_pessoa_atual())
    db.session.add(filtro)
    db.session.commit()
    return filtro


def alterar(seq: int, dsc_filtro: str, txt_filtro: str | None = None,
            versao_lida: int | None = None, confirmado: bool = False) -> FiltroRegra:
    """Pedido sem a regra mantém a gravada. A regra é validada em TODA
    gravação. Quando a regra muda (filtro ativo): controle otimista,
    revalidação das dependentes, confirmação do impacto e itens sujos."""
    from .exercicio_service import travar_regras

    try:
        travar_regras(exclusiva=True)  # R27: espera o processamento em curso
        filtro = _get(seq)
        txt_novo = filtro.txt_filtro if txt_filtro is None else txt_filtro
        # ordem da referência: o conflito otimista antes das demais validações
        mudou_regra = (txt_novo or "").strip() != filtro.txt_filtro
        if mudou_regra and versao_lida is not None and int(versao_lida) != filtro.num_versao_regra:
            raise ConflitoError(EDITADO_POR_OUTRO)
        dsc, txt = _validar_campos(dsc_filtro, txt_novo, seq)
        mudou_regra = txt != filtro.txt_filtro
        antigo = filtros_regra.carregar_filtros()
        novo = dict(antigo)
        if filtro.ind_status == 'A':
            novo[seq] = txt
        _validar_regra_do_filtro(txt, {**novo, seq: txt}, seq)
        if mudou_regra and filtro.ind_status == 'A':
            _revalidar_dependentes(seq, antigo, novo)
            pares = _so_abertos(itens_que_alcancam(seq, novo))
            if pares and not confirmado:
                anos = sorted({ano for _, ano in pares})
                raise ConfirmacaoNecessariaError(
                    mensagem_impacto(len(pares), anos), operacao="alterar_filtro",
                    impacto={"itens": len(pares), "exercicios": anos})
        autor, hoje = cod_pessoa_atual(), relogio.hoje()
        filtro.dsc_filtro = dsc
        if mudou_regra:
            filtro.txt_filtro = txt
            filtro.num_versao_regra += 1
            filtro.dat_alteracao_regra = hoje
            if filtro.ind_status == 'A':
                _sujar_itens(seq, novo)
        filtro.dat_alteracao = hoje
        filtro.cod_pessoa_alteracao = autor
        db.session.commit()
        return filtro
    except Exception:
        db.session.rollback()
        raise


def inativar(seq: int) -> FiltroRegra:
    filtro = _get(seq)
    if filtro.ind_status != 'A':
        raise RegraNegocioError(JA_INATIVO)
    # uso DIRETO por item ativo de QUALQUER exercício (inclusive fechado) e de
    # qualquer mapeamento (como a referência)
    for item, _ano in _itens_ativos(qualquer_mapeamento=True):
        if seq in filtros_regra._citacoes_toleradas(item.txt_regra or ""):
            raise RegraNegocioError(EM_USO_ITEM)
    for outro in FiltroRegra.query.filter(FiltroRegra.ind_status == 'A',
                                          FiltroRegra.seq_filtro_regra != seq).all():
        if seq in filtros_regra._citacoes_toleradas(outro.txt_filtro):
            raise RegraNegocioError(EM_USO_FILTRO)
    filtro.ind_status = 'I'
    filtro.num_versao_regra += 1
    filtro.dat_alteracao_regra = filtro.dat_alteracao = relogio.hoje()
    filtro.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return filtro


def reativar(seq: int) -> FiltroRegra:
    """Revalida o texto gravado e as regras ativas que o usam (sem a
    tolerância do "já era inválida")."""
    filtro = _get(seq)
    if filtro.ind_status == 'A':
        raise RegraNegocioError(JA_ATIVO)
    antigo = filtros_regra.carregar_filtros()
    novo = {**antigo, seq: filtro.txt_filtro}
    _validar_regra_do_filtro(filtro.txt_filtro, novo, seq)
    _revalidar_dependentes(seq, antigo, novo, tolerar_ja_invalidas=False)
    filtro.ind_status = 'A'
    filtro.num_versao_regra += 1
    filtro.dat_alteracao_regra = filtro.dat_alteracao = relogio.hoje()
    filtro.cod_pessoa_alteracao = cod_pessoa_atual()
    _sujar_itens(seq, novo)
    db.session.commit()
    return filtro


def rotulo_da_regra(txt: str, catalogo_dsc: dict[int, str]) -> str:
    """Texto da regra para a tela: a marcação FORA de aspas vira
    `[filtro: descrição]` (dentro de aspas é literal, como no motor)."""
    partes = (txt or "").split("'")
    for i in range(0, len(partes), 2):  # índices pares: fora de aspas
        partes[i] = filtros_regra.MARCA.sub(
            lambda m: f"[filtro: {catalogo_dsc.get(int(m.group(1)), m.group(1))}]"
            if len(m.group(1)) <= filtros_regra.MAX_DIGITOS_ID else m.group(0), partes[i])
    return "'".join(partes)
