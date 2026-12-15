"""Cadastro de mapeamento e itens (spec automacao-lancamentos R6).

Cabeçalho (ano + sistema de origem) agrupando itens que ligam um
qualificador **folha** a uma regra de classificação sobre a staging.
Um mapeamento reúne itens de receita E de despesa: a classificação vem do
QUALIFICADOR do item (change mapeamento-sem-dimensao-receita-despesa).

Regras portadas da implementação de referência, mais a do projeto:
- unicidade (ano, sistema_origem) entre ATIVOS — a origem entra na chave
  porque o projeto é multi-origem por construção;
- ao menos um item ativo;
- qualificador não repetido entre itens ativos;
- qualificador deve ser folha (lançamento só nasce em folha).

`ind_inversao_sinal` é só persistido aqui — sua aplicação ao valor é da F4.3.
"""

from ..auth.contexto import cod_pessoa_atual
from ..models import RegraClassificacao, Classificacao, Qualificador, SistemaExterno
from ..models.base import db
from ..models.item_mapeamento import INVERSAO_NAO, INVERSAO_SIM
from .regra import validar_regra
from .validacao import RegraNegocioError
from ..utils import relogio

_INVERSOES = (INVERSAO_NAO, INVERSAO_SIM)


def _validar_cabecalho(num_ano_exercicio, seq_sistema_origem, seq_atual=None):
    if not num_ano_exercicio:
        raise RegraNegocioError("O ano de exercício é obrigatório")
    sistema = SistemaExterno.query.get(seq_sistema_origem)
    if sistema is None or sistema.ind_status != 'A':
        raise RegraNegocioError("Sistema de origem inexistente ou inativo")

    consulta = Classificacao.query.filter_by(
        num_ano_exercicio=num_ano_exercicio,
        seq_sistema_origem=seq_sistema_origem,
        ind_status='A',
    )
    if seq_atual is not None:
        consulta = consulta.filter(Classificacao.seq_mapeamento != seq_atual)
    if consulta.first() is not None:
        raise RegraNegocioError(
            f"Já existe um mapeamento ativo para {num_ano_exercicio} e "
            f"origem '{sistema.txt_sigla}' — reúna os itens nele (receita e "
            f"despesa convivem no mesmo mapeamento)"
        )


def _validar_posse(mapeamento, itens):
    """Item que traz PK precisa pertencer a ESTE mapeamento.

    Sem isso, um POST forjado sequestraria item de outro mapeamento.
    """
    proprios = {i.seq_item_mapeamento for i in mapeamento.itens}
    for item in itens:
        seq = item.get('seq_item_mapeamento')
        if seq is not None and seq not in proprios:
            raise RegraNegocioError(
                f"O item {seq} não pertence a este mapeamento"
            )


def _mudou(item, dados) -> bool:
    """Conteúdo do item mudou? É o que decide carimbar `dat_alteracao`.

    Só o conteúdo conta — reenviar o item igual (o que a tela faz a cada save)
    NÃO pode marcá-lo como sujo, senão a F4.3 reprocessa tudo.
    """
    return (
        item.seq_qualificador != dados['seq_qualificador']
        or (item.txt_regra or '') != (dados.get('txt_regra') or '')
        or item.ind_inversao_sinal != dados.get('ind_inversao_sinal', INVERSAO_NAO)
        or item.ind_status != dados.get('ind_status', 'A')
    )


def _validar_itens(itens, num_ano_exercicio=None):
    # o mapeamento pode nascer vazio: sem item ativo ele só
    # não gera lançamentos
    ativos = [i for i in itens if i.get('ind_status', 'A') == 'A']

    vistos = set()
    for item in ativos:
        seq_q = item.get('seq_qualificador')
        qualificador = Qualificador.query.get(seq_q) if seq_q else None
        if qualificador is None or qualificador.ind_status != 'A':
            raise RegraNegocioError("Qualificador inexistente ou inativo")
        if not qualificador.is_folha():
            raise RegraNegocioError(
                "Itens de mapeamento só podem apontar para qualificadores folha"
            )
        # automacao-lancamentos R19: a rubrica do item é do exercício do
        # mapeamento (regra de transição da F10.1: só quando o ano tem plano)
        from .qualificador_service import validar_qualificador_do_exercicio

        validar_qualificador_do_exercicio(qualificador, num_ano_exercicio)
        if seq_q in vistos:
            raise RegraNegocioError(
                f"Qualificador repetido entre os itens ativos: "
                f"'{qualificador.num_qualificador}'"
            )
        vistos.add(seq_q)

        inversao = item.get('ind_inversao_sinal', INVERSAO_NAO)
        if inversao not in _INVERSOES:
            raise RegraNegocioError(
                f"Inversão de sinal inválida: '{inversao}' (0=não, 1=sim)"
            )

        # A regra é validada pelo tradutor: nada não reconhecido chega ao banco
        ok, erro = validar_regra(item.get('txt_regra'))
        if not ok:
            raise RegraNegocioError(erro)


# --- ciclo de vida (change ciclo-de-vida-do-cadastro-de-mapeamento) -------------

MAPEAMENTO_REATIVADO = "Mapeamento reativado com sucesso."
MAPEAMENTO_JA_ATIVO = "O mapeamento já está ativo."


def mensagem_inativacao_mapeamento(n: int, ano: int) -> str:
    return (f"A inativação do mapeamento remove, na próxima execução da carga, {n} "
            f"lançamentos automáticos de {ano}. Confirme a inativação.")


def mensagem_inativacao_itens(n: int, ano: int) -> str:
    return (f"A inativação dos itens remove, na próxima execução da carga, {n} "
            f"lançamentos automáticos de {ano}. Confirme a inativação.")


def mensagem_item_inativo(codigo: str) -> str:
    return (f"O qualificador '{codigo}' já tem item inativo neste mapeamento: reative o "
            "item em vez de incluir outro.")


def _automaticos_ativos(mapeamento, seqs_qualificador=None) -> int:
    """Lançamentos automáticos ATIVOS do escopo do mapeamento (exercício da
    linha + sistema da fonte) — os que a limpeza remove (R39)."""
    from ..models import EtlStaging, FonteExtracao, Movimento
    from .dominio_lancamento import ORIGEM_AUTOMATICO, resolver_origem

    consulta = (Movimento.query
                .join(EtlStaging, EtlStaging.seq_etl_staging == Movimento.seq_etl_staging)
                .join(FonteExtracao,
                      FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
                .filter(Movimento.ind_status == 'A',
                        Movimento.cod_origem_lancamento
                        == resolver_origem(ORIGEM_AUTOMATICO).cod_origem_lancamento,
                        EtlStaging.num_ano_exercicio == mapeamento.num_ano_exercicio,
                        FonteExtracao.seq_sistema_origem == mapeamento.seq_sistema_origem))
    if seqs_qualificador is not None:
        if not seqs_qualificador:
            return 0
        consulta = consulta.filter(Movimento.seq_qualificador.in_(list(seqs_qualificador)))
    return consulta.count()


def impacto_inativacao_mapeamento(seq_mapeamento) -> dict:
    """Prévia (sem gravar): itens ativos e automáticos que a próxima carga remove."""
    mapeamento = Classificacao.query.get(seq_mapeamento)
    if mapeamento is None:
        raise RegraNegocioError("Mapeamento inexistente")
    if mapeamento.ind_status != 'A':
        return {'itens': 0, 'lancamentos_automaticos': 0,
                'ano_exercicio': mapeamento.num_ano_exercicio}
    return {'itens': len([i for i in mapeamento.itens if i.ind_status == 'A']),
            'lancamentos_automaticos': _automaticos_ativos(mapeamento),
            'ano_exercicio': mapeamento.num_ano_exercicio}


def reativar_mapeamento(seq_mapeamento) -> Classificacao:
    """Reativa o mapeamento SEM os itens: cada item é reativado
    pela edição, passando pelas regras do item ativo."""
    from .exercicio_service import exigir_aberto

    mapeamento = Classificacao.query.get(seq_mapeamento)
    if mapeamento is None:
        raise RegraNegocioError("Mapeamento inexistente")
    if mapeamento.ind_status == 'A':
        raise RegraNegocioError(MAPEAMENTO_JA_ATIVO)
    exigir_aberto(mapeamento.num_ano_exercicio, "reativar mapeamento")
    # público: a chave (exercício, sistema) é única entre os ATIVOS
    _validar_cabecalho(mapeamento.num_ano_exercicio, mapeamento.seq_sistema_origem,
                       seq_atual=seq_mapeamento)
    mapeamento.ind_status = 'A'
    mapeamento.dat_alteracao = relogio.hoje()
    mapeamento.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    return mapeamento


def _qualificadores_que_saem(mapeamento, itens) -> set:
    """Qualificadores de itens gravados ativos que não continuam ativos no
    pedido (inativar, retirar ou trocar o qualificador)."""
    continuam = {i.get('seq_qualificador') for i in itens if i.get('ind_status', 'A') == 'A'}
    return {i.seq_qualificador for i in mapeamento.itens
            if i.ind_status == 'A' and i.seq_qualificador not in continuam}


def _casar_por_qualificador(mapeamento, itens):
    """Item sem identificador cujo qualificador é de um item gravado ATIVO
    que o pedido não cita é ESSE item (como na referência):
    retirar e incluir de novo o mesmo qualificador não cria uma segunda linha."""
    citados = {d.get('seq_item_mapeamento') for d in itens if d.get('seq_item_mapeamento')}
    livres = {i.seq_qualificador: i for i in mapeamento.itens
              if i.ind_status == 'A' and i.seq_item_mapeamento not in citados}
    for dados in itens:
        if dados.get('seq_item_mapeamento') is None:
            gravado = livres.pop(dados.get('seq_qualificador'), None)
            if gravado is not None:
                dados['seq_item_mapeamento'] = gravado.seq_item_mapeamento


def _validar_reuso_de_item_inativo(mapeamento, itens):
    """Item NOVO — ou item existente trocado — para qualificador que já tem
    item inativo no mapeamento é recusado: reativa-se o existente (na
    referência o combo nem o oferece). Item que continua inativo não troca
    de qualificador."""
    por_seq = {i.seq_item_mapeamento: i for i in mapeamento.itens}
    inativos = {i.seq_qualificador: i for i in mapeamento.itens if i.ind_status != 'A'}
    for dados in itens:
        seq_q = dados.get('seq_qualificador')
        gravado = por_seq.get(dados.get('seq_item_mapeamento'))
        if gravado is not None and gravado.ind_status != 'A' \
                and dados.get('ind_status', 'A') != 'A' and seq_q != gravado.seq_qualificador:
            raise RegraNegocioError(
                "O qualificador de um item inativo não pode ser trocado: ative o item antes.")
        dono = inativos.get(seq_q)
        if dono is not None and (gravado is None or gravado.seq_item_mapeamento
                                 != dono.seq_item_mapeamento):
            q = Qualificador.query.get(seq_q)
            raise RegraNegocioError(mensagem_item_inativo(q.num_qualificador if q else ''))


def criar_mapeamento(num_ano_exercicio, seq_sistema_origem,
                     dsc_mapeamento, itens) -> Classificacao:
    from .exercicio_service import exigir_aberto

    exigir_aberto(num_ano_exercicio, "criar mapeamento")
    _validar_cabecalho(num_ano_exercicio, seq_sistema_origem)
    _validar_itens(itens, num_ano_exercicio)

    pessoa = cod_pessoa_atual()
    mapeamento = Classificacao(
        num_ano_exercicio=num_ano_exercicio,
        seq_sistema_origem=seq_sistema_origem,
        dsc_mapeamento=dsc_mapeamento,
        ind_status='A',
        cod_pessoa_inclusao=pessoa,
    )
    for item in itens:
        mapeamento.itens.append(RegraClassificacao(
            seq_qualificador=item['seq_qualificador'],
            txt_regra=item.get('txt_regra'),
            ind_inversao_sinal=item.get('ind_inversao_sinal', INVERSAO_NAO),
            ind_status=item.get('ind_status', 'A'),
            cod_pessoa_inclusao=pessoa,
        ))
    db.session.add(mapeamento)
    db.session.commit()
    return mapeamento


def _como_inteiro(valor, campo: str) -> int | None:
    """Inteiro exato (int ou texto de dígitos); qualquer outra coisa é
    recusada como erro de negócio, e não convertida por aproximação."""
    if isinstance(valor, bool):
        valor = None
    if isinstance(valor, int):
        return valor
    texto = str(valor).strip() if valor is not None else ""
    if not texto.isdigit():
        raise RegraNegocioError(f"Valor inválido para {campo}: {valor!r}")
    return int(texto)


def alterar_mapeamento(seq_mapeamento, num_ano_exercicio,
                       seq_sistema_origem, dsc_mapeamento, itens,
                       confirmado_itens: bool = False) -> Classificacao:
    """Mapeamento INATIVO também é editável e continua inativo."""
    mapeamento = Classificacao.query.get(seq_mapeamento)
    if mapeamento is None:
        raise RegraNegocioError("Mapeamento inexistente ou inativo")
    # Exercício e sistema de origem são a CHAVE do mapeamento (um por ano e
    # sistema entre os ativos) e o recorte da staging que ele classifica:
    # fixados na inclusão (automacao-lancamentos R22). Para mudar, inativa-se
    # e cria-se outro. Conferido aqui, e não só na tela — o POST é do cliente.
    if _como_inteiro(num_ano_exercicio, "exercício") != mapeamento.num_ano_exercicio:
        raise RegraNegocioError(
            f"O exercício do mapeamento ({mapeamento.num_ano_exercicio}) não pode "
            "ser alterado. Para usar outro exercício, inative este mapeamento e "
            "crie outro.")
    if _como_inteiro(seq_sistema_origem, "sistema de origem") != mapeamento.seq_sistema_origem:
        raise RegraNegocioError(
            "O sistema de origem do mapeamento não pode ser alterado. Para usar "
            "outro sistema de origem, inative este mapeamento e crie outro.")
    from .exercicio_service import exigir_aberto

    exigir_aberto(mapeamento.num_ano_exercicio, "alterar mapeamento")
    ativo = mapeamento.ind_status == 'A'
    if ativo:
        _validar_cabecalho(mapeamento.num_ano_exercicio, mapeamento.seq_sistema_origem,
                           seq_atual=seq_mapeamento)
    _validar_posse(mapeamento, itens)
    _casar_por_qualificador(mapeamento, itens)
    _validar_reuso_de_item_inativo(mapeamento, itens)
    _validar_itens(itens, mapeamento.num_ano_exercicio)
    if ativo and not confirmado_itens:
        saem = _qualificadores_que_saem(mapeamento, itens)
        n = _automaticos_ativos(mapeamento, saem) if saem else 0
        if n:
            from .validacao import ConfirmacaoNecessariaError

            raise ConfirmacaoNecessariaError(
                mensagem_inativacao_itens(n, mapeamento.num_ano_exercicio),
                operacao="inativar_itens_mapeamento",
                impacto={'lancamentos_automaticos': n,
                         'ano_exercicio': mapeamento.num_ano_exercicio})

    pessoa = cod_pessoa_atual()
    hoje = relogio.hoje()
    mapeamento.dsc_mapeamento = dsc_mapeamento
    mapeamento.dat_alteracao = hoje
    mapeamento.cod_pessoa_alteracao = pessoa

    # A IDENTIDADE DO ITEM É PRESERVADA. `dat_ultima_execucao` é o marco de
    # processamento que a F4.3 consome: recriar o item o zeraria, e todo save
    # marcaria tudo como sujo — a limpeza cirúrgica viraria recarga total.
    por_seq = {i.seq_item_mapeamento: i for i in mapeamento.itens}
    vistos = set()

    for dados in itens:
        seq = dados.get('seq_item_mapeamento')
        existente = por_seq.get(seq) if seq is not None else None

        if existente is None:
            # item novo: nasce sem marco de execução (nunca foi processado)
            mapeamento.itens.append(RegraClassificacao(
                seq_qualificador=dados['seq_qualificador'],
                txt_regra=dados.get('txt_regra'),
                ind_inversao_sinal=dados.get('ind_inversao_sinal', INVERSAO_NAO),
                ind_status=dados.get('ind_status', 'A'),
                cod_pessoa_inclusao=pessoa,
            ))
            continue

        vistos.add(seq)
        if not _mudou(existente, dados):
            continue  # reenviado igual: NÃO carimba — não é sujeira

        existente.seq_qualificador = dados['seq_qualificador']
        existente.txt_regra = dados.get('txt_regra')
        existente.ind_inversao_sinal = dados.get('ind_inversao_sinal', INVERSAO_NAO)
        existente.ind_status = dados.get('ind_status', 'A')
        existente.dat_alteracao = hoje
        existente.cod_pessoa_alteracao = pessoa
        # O conteúdo mudou ⇒ o item NÃO foi executado na sua forma atual: zera o
        # marco, que é o que a F4.3 lê para saber que ele está sujo.
        # (Comparar `dat_alteracao > dat_ultima_execucao` não serve: ambos são
        # Date, então editar e processar no MESMO DIA nunca acusaria sujeira.)
        existente.dat_ultima_execucao = None

    # Ausente do POST → inativa (preserva histórico e o marco de execução)
    for seq, existente in por_seq.items():
        if seq not in vistos and existente.ind_status == 'A':
            existente.ind_status = 'I'
            existente.dat_alteracao = hoje
            existente.cod_pessoa_alteracao = pessoa

    db.session.commit()
    return mapeamento


def inativar_mapeamento(seq_mapeamento, confirmado: bool = True) -> None:
    """Inativa o mapeamento E os itens ativos. Com
    automáticos a remover pela próxima carga, exige `confirmado`."""
    mapeamento = Classificacao.query.get(seq_mapeamento)
    if mapeamento is None or mapeamento.ind_status != 'A':
        raise RegraNegocioError("Mapeamento inexistente ou inativo")
    from .exercicio_service import exigir_aberto
    from .validacao import ConfirmacaoNecessariaError

    exigir_aberto(mapeamento.num_ano_exercicio, "inativar mapeamento")
    impacto = impacto_inativacao_mapeamento(seq_mapeamento)
    if impacto['lancamentos_automaticos'] and not confirmado:
        raise ConfirmacaoNecessariaError(
            mensagem_inativacao_mapeamento(impacto['lancamentos_automaticos'],
                                           mapeamento.num_ano_exercicio),
            operacao="inativar_mapeamento", impacto=impacto)
    hoje, pessoa = relogio.hoje(), cod_pessoa_atual()
    for item in mapeamento.itens:
        if item.ind_status == 'A':
            item.ind_status = 'I'
            item.dat_alteracao = hoje
            item.cod_pessoa_alteracao = pessoa
    mapeamento.ind_status = 'I'
    mapeamento.dat_alteracao = hoje
    mapeamento.cod_pessoa_alteracao = pessoa
    db.session.commit()


def listar_mapeamentos(apenas_ativos: bool = True) -> list[Classificacao]:
    consulta = Classificacao.query
    if apenas_ativos:
        consulta = consulta.filter_by(ind_status='A')
    return consulta.order_by(
        Classificacao.num_ano_exercicio.desc(), Classificacao.seq_mapeamento).all()


__all__ = [
    'alterar_mapeamento',
    'criar_mapeamento',
    'inativar_mapeamento',
    'listar_mapeamentos',
]
