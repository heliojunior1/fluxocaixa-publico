import re

from ..models import Movimento, Qualificador
from ..models.qualificador import chave_codigo
from ..repositories import qualificador_repository
from .validacao import ConfirmacaoNecessariaError, RegraNegocioError
from ..utils import relogio

FORMATO_CODIGO = re.compile(r"^[0-9]+(\.[0-9]+)*$")


def _validar_qualificador(num_qualificador, dsc_qualificador, cod_qualificador_pai,
                          num_ano_exercicio):
    """Regras de negócio de qualificador (spec cadastros-nucleo R3 + R25).

    F10.1: unicidade de código e de descrição são POR EXERCÍCIO, entre
    ativos — a mesma rubrica em anos diferentes são linhas diferentes. Pai e
    filho vivem no mesmo exercício. Só a CRIAÇÃO passa por aqui — a edição
    altera só a descrição (R18, `_descricao_em_uso`).
    """
    num = (num_qualificador or "").strip()
    dsc = (dsc_qualificador or "").strip()

    if not FORMATO_CODIGO.match(num):
        raise RegraNegocioError(
            "Código do qualificador deve conter apenas números separados por pontos"
        )

    duplicado = Qualificador.query.filter_by(
        num_qualificador=num, num_ano_exercicio=num_ano_exercicio,
        ind_status='A',
    ).first()
    if duplicado:
        raise RegraNegocioError(
            "Já existe um qualificador com este código no exercício "
            f"{num_ano_exercicio}"
        )

    for existente in Qualificador.query.filter_by(
            ind_status='A', num_ano_exercicio=num_ano_exercicio):
        if (existente.dsc_qualificador or "").strip().lower() == dsc.lower():
            raise RegraNegocioError("Já existe um qualificador com esta descrição")

    if cod_qualificador_pai is not None:
        pai = Qualificador.query.get(cod_qualificador_pai)
        if pai is None or pai.ind_status != 'A':
            raise RegraNegocioError("Qualificador pai inexistente ou inativo")
        if pai.num_ano_exercicio != num_ano_exercicio:
            raise RegraNegocioError(
                "Pai e filho devem pertencer ao mesmo exercício — o pai "
                f"{pai.num_qualificador} é do exercício {pai.num_ano_exercicio}"
            )
        prefixo = f"{pai.num_qualificador}."
        if not num.startswith(prefixo):
            raise RegraNegocioError(
                f"O código do filho deve começar com o código do pai ({prefixo})"
            )
        # R3: o filho é o pai MAIS UM segmento — `1.2.3.4` direto sob `1.2`
        # criaria um nível invisível
        if "." in num[len(prefixo):]:
            raise RegraNegocioError(
                "O código do filho deve ser o do pai mais um segmento "
                f"({pai.num_qualificador}.N)")
    return num, dsc


def validar_qualificador_do_exercicio(qualificador, num_ano_exercicio) -> None:
    """Regra de transição da F10.1 (spec R25, decisão D5 do design).

    Invariante-alvo: registro aponta para o qualificador do seu exercício.
    Enquanto não existir plano no exercício do registro (instalação que nunca
    abriu exercício — o estado de TODA instalação até a F10.3), a escrita segue
    como sempre foi. Quando o plano do ano existir, a validação morde.

    Origem única para as três portas (lançamento manual, importação e ajuste
    de cenário) — três cópias divergiriam.
    """
    if qualificador is None or num_ano_exercicio is None:
        return
    if qualificador.num_ano_exercicio == num_ano_exercicio:
        return
    existe_plano = Qualificador.query.filter_by(
        num_ano_exercicio=num_ano_exercicio, ind_status='A'
    ).first() is not None
    if existe_plano:
        raise RegraNegocioError(
            f"O qualificador {qualificador.num_qualificador} é do exercício "
            f"{qualificador.num_ano_exercicio}, mas o registro é do exercício "
            f"{num_ano_exercicio} — use o plano de {num_ano_exercicio}"
        )





def _confirmar_folha_vira_pai(cod_qualificador_pai, confirmado: bool):
    """Aviso ao transformar folha COM LANÇAMENTOS em pai (spec R13).

    Porta única: criar filho sob ela (a edição não muda o pai — R18; a
    reativação de filho sob folha com vínculos segue o R39).

    O gatilho são os LANÇAMENTOS do futuro pai, não "ele é folha": nó que já é
    pai ganhar mais um filho não muda nada e não pede confirmação.

    ⚠️ O aviso avisa e deixa passar — é o que o plano pede. Depois do "sim" o
    lançamento continua num nó que virou pai, e o DFC segue mostrando
    `próprio + filhos` no realizado contra `só filhos` no projetado para essa
    célula (`dfc_service._recompor_pais`). Limitação conhecida, card próprio.
    """
    if cod_qualificador_pai is None or confirmado:
        return
    pai = Qualificador.query.get(cod_qualificador_pai)
    if pai is None:
        return
    filhos_ativos = [
        f for f in pai.filhos
        if f.ind_status == 'A'
    ]
    if filhos_ativos:
        return  # já era pai — nada muda
    # R13: o gatilho são os VÍNCULOS DO EXERCÍCIO (lançamentos e itens de
    # mapeamento), pelo mesmo critério da inativação (plano resolvido)
    itens, lancamentos, anos = _vinculos_do_exercicio(pai)
    if lancamentos or itens:
        # os vínculos vão ao filho: cada ano tocado tem de estar aberto — a
        # recusa vem ANTES do pedido de confirmação
        from .exercicio_service import exigir_aberto

        for ano in anos:
            exigir_aberto(ano, "mover vínculos para o novo filho")
        raise ConfirmacaoNecessariaError(
            f"O qualificador {pai.num_qualificador} tem {len(lancamentos)} "
            f"lançamento(s) e {len(itens)} item(ns) de mapeamento e deixará de ser "
            "folha, saindo das listas de seleção — confirme para continuar",
            operacao="folha_vira_pai",
            impacto={"lancamentos": len(lancamentos), "itens_mapeamento": len(itens)})


def exercicios_com_plano() -> list[int]:
    """Exercícios com pelo menos um qualificador ativo, mais recente primeiro
    (F10.4, R28)."""
    from ..models import db

    linhas = (
        db.session.query(Qualificador.num_ano_exercicio)
        .filter(Qualificador.ind_status == 'A')
        .distinct()
        .all()
    )
    return sorted((ano for (ano,) in linhas), reverse=True)


def resolver_exercicio_do_plano(ano: int) -> int | None:
    """ORIGEM ÚNICA de "qual plano vale para o ano X" (F10.4, R28/D1).

    Plano do próprio ano quando existir; senão o mais recente ANTERIOR; senão
    o mais antigo posterior. Racional: registros de ano sem plano próprio
    apontam para o plano base (decisão D1 da F10.1) — um relatório de 2024
    numa base cujo único plano é 2026 tem de usar o plano de 2026, que é onde
    os lançamentos de 2024 apontam. `None` só quando não há plano algum.
    """
    return _resolver_entre(exercicios_com_plano(), ano)


def _resolver_entre(anos, ano: int) -> int | None:
    """Regra de `resolver_exercicio_do_plano` sobre um conjunto de anos dado
    — a prévia da abertura a aplica com o ano novo incluído (R37)."""
    anos = set(anos)
    if not anos:
        return None
    if ano in anos:
        return ano
    anteriores = [a for a in anos if a < ano]
    if anteriores:
        return max(anteriores)
    return min(a for a in anos if a > ano)


def exercicio_corrente() -> int | None:
    """Exercício resolvido para o ano do relógio — o default de toda tela sem
    contexto de ano próprio (F10.4, R28)."""

    return resolver_exercicio_do_plano(relogio.hoje().year)


def list_all_qualificadores(num_ano_exercicio: int | None = None):
    return qualificador_repository.get_all_qualificadores(num_ano_exercicio)

def list_active_qualificadores(num_ano_exercicio: int | None = None):
    # R40: ordem numérica por segmento (o SQL ordena texto: 1.10 antes de 1.2)
    return sorted(qualificador_repository.get_active_qualificadores(num_ano_exercicio),
                  key=lambda q: chave_codigo(q.num_qualificador))

def list_root_qualificadores(num_ano_exercicio: int | None = None):
    return sorted(qualificador_repository.get_root_qualificadores(num_ano_exercicio),
                  key=lambda q: chave_codigo(q.num_qualificador))


SITUACOES_LISTAGEM = ('ativo', 'inativo', 'todos')


def listar_qualificadores(num_ano_exercicio: int, busca: str | None = None,
                          situacao: str = 'ativo') -> list[dict]:
    """Lista plana da tela (R40): busca por trecho da descrição (sem
    maiúsculas), filtro de situação, ordem numérica e, por linha, se há
    lançamento ATIVO e item de mapeamento ATIVO (em mapeamento ativo) —
    dois conjuntos por página, nunca consulta por linha."""
    if situacao not in SITUACOES_LISTAGEM:
        raise RegraNegocioError("Situação inválida: use ativo, inativo ou todos")
    q = Qualificador.query.filter(Qualificador.num_ano_exercicio == num_ano_exercicio)
    if situacao != 'todos':
        q = q.filter(Qualificador.ind_status == ('A' if situacao == 'ativo' else 'I'))
    # busca em Python: o lower() do SQLite só trata ASCII ("TRIBUTÁRIA" não
    # casaria "tributária") e o termo não vira curinga (% e _ são literais)
    termo = (busca or "").strip().lower()
    linhas = sorted((x for x in q.all()
                     if not termo or termo in (x.dsc_qualificador or "").lower()),
                    key=lambda x: chave_codigo(x.num_qualificador))
    com_lancamento, com_item = indicadores_de_vinculo([x.seq_qualificador for x in linhas])
    return [{"qualificador": x, "tem_lancamento": x.seq_qualificador in com_lancamento,
             "tem_item": x.seq_qualificador in com_item} for x in linhas]


def indicadores_de_vinculo(seqs) -> tuple[set, set]:
    """(com lançamento ativo, com item ativo em mapeamento ativo) — dois
    conjuntos por página, nunca consulta por linha (R40)."""
    from ..models import RegraClassificacao, Classificacao, db

    seqs = list(seqs)
    com_lancamento, com_item = set(), set()
    if seqs:
        com_lancamento = {s for (s,) in db.session.query(Movimento.seq_qualificador).filter(
            Movimento.seq_qualificador.in_(seqs), Movimento.ind_status == 'A').distinct()}
        com_item = {s for (s,) in db.session.query(RegraClassificacao.seq_qualificador)
                    .join(Classificacao, Classificacao.seq_mapeamento == RegraClassificacao.seq_mapeamento)
                    .filter(RegraClassificacao.seq_qualificador.in_(seqs),
                            RegraClassificacao.ind_status == 'A', Classificacao.ind_status == 'A')
                    .distinct()}
    return com_lancamento, com_item

def get_qualificador(qualificador_id: int):
    return qualificador_repository.get_qualificador_by_id(qualificador_id)

def get_qualificador_by_name(name: str):
    return qualificador_repository.get_qualificador_by_name(name)

def list_receita_qualificadores(num_ano_exercicio: int | None = None):
    return qualificador_repository.get_receita_qualificadores(num_ano_exercicio)

def list_despesa_qualificadores(num_ano_exercicio: int | None = None):
    return qualificador_repository.get_despesa_qualificadores(num_ano_exercicio)

def list_receita_qualificadores_folha(num_ano_exercicio: int | None = None):
    """Retorna apenas qualificadores de receita que não têm filhos."""
    return qualificador_repository.get_receita_qualificadores_folha(num_ano_exercicio)

def list_despesa_qualificadores_folha(num_ano_exercicio: int | None = None):
    """Retorna apenas qualificadores de despesa que não têm filhos."""
    return qualificador_repository.get_despesa_qualificadores_folha(num_ano_exercicio)

def create_qualificador(num_qualificador: str, dsc_qualificador: str,
                        cod_qualificador_pai: int = None,
                        confirmado: bool = False,
                        cod_categoria_fiscal: int = None,
                        num_ano_exercicio: int = None,
                        cod_rubrica_raiz: int = None):

    # F10.1 (R25): sem ano informado (telas até a F10.4), o plano corrente.
    if num_ano_exercicio is None:
        num_ano_exercicio = relogio.hoje().year
    from .exercicio_service import exigir_aberto

    # cadastros-nucleo R31: o plano de exercício fechado é só leitura
    exigir_aberto(num_ano_exercicio, "criar qualificador no plano")
    num_qualificador, dsc_qualificador = _validar_qualificador(
        num_qualificador, dsc_qualificador, cod_qualificador_pai,
        num_ano_exercicio,
    )
    # F10.5 (R30): raiz herdada é decisão humana validada — existir e não
    # estar em uso por ativo do mesmo exercício.
    if cod_rubrica_raiz is not None:
        _validar_raiz_herdada(cod_rubrica_raiz, num_ano_exercicio)
        _validar_natureza_da_raiz(
            cod_rubrica_raiz, _natureza_nova(num_qualificador, cod_qualificador_pai),
            num_qualificador)
    _confirmar_folha_vira_pai(cod_qualificador_pai, confirmado)
    qualificador = Qualificador(
        num_qualificador=num_qualificador,
        dsc_qualificador=dsc_qualificador,
        cod_qualificador_pai=cod_qualificador_pai,
        # ⚠️ Marcação NÃO exige folha, ao contrário de lançamento/ajuste/
        # mapeamento (R12–R14): marcar o BLOCO e as folhas herdarem é o
        # propósito da regra (R15). Exceção deliberada, não descuido.
        cod_categoria_fiscal=cod_categoria_fiscal,
        num_ano_exercicio=num_ano_exercicio,
        # R26: nula ⇒ o evento after_insert grava o próprio seq; a cópia de
        # exercício (F10.3) e a herança (F10.5) passam a raiz explicitamente.
        cod_rubrica_raiz=cod_rubrica_raiz,
        cod_pessoa_inclusao=_autor(),
    )
    pai = Qualificador.query.get(cod_qualificador_pai) if cod_qualificador_pai else None
    vira_pai = pai is not None and not any(f.ind_status == 'A' for f in pai.filhos)
    if not vira_pai:
        return qualificador_repository.create_qualificador(qualificador)
    # R13: folha que vira pai LEVA os vínculos do exercício ao filho criado,
    # na MESMA transação (o DFC não fica com lançamento em nó-pai)
    from ..models import db

    try:
        db.session.add(qualificador)
        db.session.flush()
        itens, lancamentos, anos = _vinculos_do_exercicio(pai)
        from .exercicio_service import exigir_aberto

        for ano in anos:  # ano de transição fechado não recebe mudança
            exigir_aberto(ano, "mover vínculos para o novo filho")
        _mover_vinculos(itens, lancamentos, qualificador)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return qualificador


def _autor() -> int:
    from ..auth.contexto import cod_pessoa_atual

    return cod_pessoa_atual()


def _natureza_nova(num_qualificador: str, cod_qualificador_pai: int | None) -> str:
    """Natureza (receita/despesa) que o nó TERÁ: a da árvore do pai, ou a do
    próprio código quando for raiz de árvore — a mesma regra de
    `Qualificador.tipo_fluxo` (prefixo `1`/`2` da raiz da árvore)."""
    if cod_qualificador_pai is not None:
        pai = qualificador_repository.get_qualificador_by_id(cod_qualificador_pai)
        if pai is not None:
            return pai.tipo_fluxo
    if num_qualificador.startswith('1'):
        return 'receita'
    if num_qualificador.startswith('2'):
        return 'despesa'
    return 'indefinido'


def _validar_natureza_da_raiz(cod_rubrica_raiz: int, natureza: str, rotulo: str,
                              excluir: set[int] | None = None) -> None:
    """A identidade estável não atravessa naturezas (R30, auditoria A9).

    A série por raiz soma TODAS as linhas da raiz: uma despesa herdando a raiz
    de uma receita unia as duas naturezas na mesma série — e a conversão para
    magnitude escondia o erro. Mudança de natureza pede raiz nova.
    """
    if natureza == 'indefinido':
        return
    for linha in Qualificador.query.filter_by(cod_rubrica_raiz=cod_rubrica_raiz).all():
        if excluir and linha.seq_qualificador in excluir:
            continue
        outra = linha.tipo_fluxo
        if outra != 'indefinido' and outra != natureza:
            raise RegraNegocioError(
                f"Natureza incompatível: {rotulo} seria de {natureza}, mas a "
                f"rubrica de mesma raiz {linha.num_qualificador} "
                f"({linha.num_ano_exercicio}) é de {outra} — a série histórica "
                "misturaria receita e despesa; use uma raiz nova"
            )



def _validar_raiz_herdada(cod_rubrica_raiz: int, num_ano_exercicio: int) -> None:
    """Herança da identidade estável (spec R30 — C3/C4/C7 da concepção).

    A raiz herdada tem de EXISTIR (apontar série de alguém) e NÃO pode estar
    em uso por qualificador ATIVO do mesmo exercício — duas rubricas ativas do
    mesmo ano com a mesma raiz somariam a série em dobro. Inativa do mesmo ano
    não bloqueia: herdar dela é exatamente a reativação (C7).
    """
    existe = Qualificador.query.filter_by(
        cod_rubrica_raiz=cod_rubrica_raiz).first()
    if existe is None:
        raise RegraNegocioError(
            "A raiz de rubrica informada para herança não existe"
        )
    em_uso = Qualificador.query.filter_by(
        cod_rubrica_raiz=cod_rubrica_raiz,
        num_ano_exercicio=num_ano_exercicio,
        ind_status='A',
    ).first()
    if em_uso is not None:
        raise RegraNegocioError(
            f"A raiz de rubrica já está em uso por "
            f"{em_uso.num_qualificador} — {em_uso.dsc_qualificador} no "
            f"exercício {num_ano_exercicio}; duas rubricas ativas com a mesma "
            "raiz somariam a série histórica em dobro"
        )


def candidatas_para_heranca(ano_tela: int) -> list[Qualificador]:
    """Rubricas cuja raiz pode ser herdada por uma criação em `ano_tela`
    (spec R30): QUALQUER exercício anterior (inclusive extintas) + inativas do
    próprio exercício (reativação C7), excluindo raízes já em uso por ativos
    de `ano_tela`."""
    from sqlalchemy import and_, or_

    raizes_em_uso = {
        q.cod_rubrica_raiz
        for q in Qualificador.query.filter_by(
            num_ano_exercicio=ano_tela, ind_status='A').all()
    }
    # R30: QUALQUER exercício anterior (inclusive extintas) + inativas do
    # próprio ano; UMA por identidade — a mais recente
    todas = Qualificador.query.filter(or_(
        Qualificador.num_ano_exercicio < ano_tela,
        and_(Qualificador.num_ano_exercicio == ano_tela, Qualificador.ind_status == 'I'),
    )).all()
    por_raiz: dict = {}
    for c in todas:
        if c.cod_rubrica_raiz is None or c.cod_rubrica_raiz in raizes_em_uso:
            continue
        atual = por_raiz.get(c.cod_rubrica_raiz)
        # R30: maior exercício; no mesmo exercício a ATIVA vence (referência);
        # depois o último cadastrado (desempate determinístico)
        if atual is None or (c.num_ano_exercicio, c.ind_status == 'A', c.seq_qualificador) > (
                atual.num_ano_exercicio, atual.ind_status == 'A', atual.seq_qualificador):
            por_raiz[c.cod_rubrica_raiz] = c
    return sorted(por_raiz.values(),
                  key=lambda c: (chave_codigo(c.num_qualificador), -c.num_ano_exercicio))


def abrir_exercicio(ano_origem: int, ano_novo: int,
                    confirmado: bool = False) -> int:
    """Abre o exercício `ano_novo` como CÓPIA por valor do plano de
    `ano_origem` (spec cadastros-nucleo R29 — decisão D-A da concepção).

    Só ATIVOS entram (A.2); a cópia carrega hierarquia (pai remapeado para o
    espelho), marcação PRÓPRIA de categoria fiscal e `cod_rubrica_raiz` (A.3
    — a cópia é o veículo da identidade estável; NUNCA a categoria resolvida,
    que congelaria a herança). LOA/dotação/programação ficam onde estão —
    estrutura, nunca saldo (A.4). Abrir para ano que já tem plano ativo é
    recusado (A.5 — abertura, não sincronização: uma "segunda cópia"
    sobrescreveria meses de edição do ciclo do PLOA).

    ⚠️ O que a PREVISÃO prende ao `seq` acompanha a cópia (R29 + previsao
    R21): setor PRÓPRIO (como a categoria), fórmula ativa da biblioteca por
    valor, e a configuração dos cenários cujo plano resolvido passa a ser o
    ano aberto é re-apontada pela raiz. Sem isso a abertura desligava a
    previsão em silêncio — fórmula virava lacuna, setor sumia, marcações
    ficavam no plano antigo e o cenário perdia o método por qualificador.

    Transação ÚNICA: falha no meio não deixa exercício pela metade (padrão
    `confirmar_lote` da F7.2). Devolve o número de qualificadores criados.
    """
    from ..models import db
    from .metodo_qualificador_service import (
        planos_dos_cenarios,
        reapontar_cenarios_para_exercicio,
    )

    from .exercicio_service import travar

    # R36: trava EXCLUSIVA do ano novo ANTES de olhar o plano dele — duas
    # aberturas simultâneas se serializam e a segunda vê o plano da primeira
    travar(ano_novo, exclusiva=True)
    try:
        origem = _validar_abertura(ano_origem, ano_novo)
    except RegraNegocioError:
        db.session.rollback()  # solta a trava exclusiva (D5)
        raise
    if not confirmado:
        db.session.rollback()
        raise ConfirmacaoNecessariaError(
            f"A abertura copia {len(origem)} qualificador(es) de "
            f"{ano_origem} para {ano_novo} — confirme para continuar",
            operacao="abrir_exercicio", impacto={"qualificadores": len(origem)})

    autor = _autor()
    # Fotografia ANTES da cópia: depois dela o plano resolvido já é o novo e
    # não haveria como saber quais cenários mudaram de plano
    planos_antes = planos_dos_cenarios()
    try:
        # Passada 1: cria as linhas SEM pai, montando o mapa origem → espelho.
        # O remapeamento por mapa (e não por código) resiste a dado legado cujo
        # código não deriva do pai — caso real da F6.4.
        espelhos: dict[int, Qualificador] = {}
        for q in origem:
            espelho = Qualificador(
                num_qualificador=q.num_qualificador,
                dsc_qualificador=q.dsc_qualificador,
                cod_categoria_fiscal=q.cod_categoria_fiscal,
                num_ano_exercicio=ano_novo,
                cod_rubrica_raiz=q.cod_rubrica_raiz,
                # setor PRÓPRIO, nunca o resolvido (mesma regra da categoria)
                seq_setor_previsao=q.seq_setor_previsao,
                cod_pessoa_inclusao=autor,
                ind_status='A',
            )
            db.session.add(espelho)
            espelhos[q.seq_qualificador] = espelho
        db.session.flush()

        # Passada 2: pais remapeados pelo mapa. Pai inativo (não copiado —
        # A.2) deixa o filho como raiz no ano novo, visível em tela.
        for q in origem:
            if q.cod_qualificador_pai is not None:
                espelho_pai = espelhos.get(q.cod_qualificador_pai)
                if espelho_pai is not None:
                    espelhos[q.seq_qualificador].cod_qualificador_pai = (
                        espelho_pai.seq_qualificador)

        # R37: o relatório gravado é o MESMO da prévia — planejado antes de
        # copiar, pela mesma função
        relatorio = planejar_abertura(ano_origem, ano_novo, _origem=origem,
                                      _planos_antes=planos_antes)
        _copiar_formulas_da_biblioteca(espelhos)
        db.session.flush()
        # cadastros-nucleo R32: o mapeamento do ano novo nasce pronto
        _copiar_mapeamentos(relatorio, espelhos, autor)
        reapontar_cenarios_para_exercicio(ano_novo, planos_antes)
        from .exercicio_service import registrar_abertura

        registrar_abertura(ano_novo, resumo_da_abertura(relatorio), autor,
                           relatorio=relatorio)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return len(espelhos)


def _validar_abertura(ano_origem: int, ano_novo: int) -> list:
    """As recusas da abertura — as MESMAS na prévia (R37). Devolve o plano
    ativo da origem, ordenado."""
    from .exercicio_service import exigir_aberto

    origem = Qualificador.query.filter_by(
        num_ano_exercicio=ano_origem, ind_status='A'
    ).order_by(Qualificador.num_qualificador).all()
    if not origem:
        raise RegraNegocioError(
            f"O exercício {ano_origem} não tem plano ativo — não há o que copiar"
        )
    existente = Qualificador.query.filter_by(
        num_ano_exercicio=ano_novo, ind_status='A').first()
    if existente is not None:
        raise RegraNegocioError(
            f"O exercício {ano_novo} já possui plano — a abertura é uma "
            "cópia única, não uma sincronização"
        )
    exigir_aberto(ano_novo, "abrir o exercício")
    return origem


MOTIVO_RUBRICA_INATIVA = "rubrica inativa na origem"
MOTIVO_SISTEMA_COM_MAPEAMENTO = "sistema já tem mapeamento no ano novo"


def descricao_no_ano(descricao: str | None, ano_origem: int, ano_novo: int) -> str | None:
    """Troca o ano de origem pelo novo na descrição, só como palavra inteira
    (`21750` não vira `21760`) — R37."""
    if not descricao:
        return descricao
    return re.sub(rf"\b{ano_origem}\b", str(ano_novo), descricao)


def planejar_abertura(ano_origem: int, ano_novo: int, _origem=None,
                      _planos_antes=None) -> dict:
    """Relatório ESTRUTURADO da abertura, sem gravar (cadastros-nucleo R37):
    a prévia o devolve e a abertura o grava no evento — uma função, duas
    portas, sem divergência. Faz as MESMAS validações da abertura."""
    from ..models import Classificacao, RubricaCalculo, SistemaExterno
    from .metodo_qualificador_service import planos_dos_cenarios
    from ..models import SimuladorCenario

    origem = _origem if _origem is not None else _validar_abertura(ano_origem, ano_novo)
    ativos = {q.seq_qualificador for q in origem}
    formulas = RubricaCalculo.query.filter(
        RubricaCalculo.seq_qualificador.in_(list(ativos)),
        RubricaCalculo.ind_status == 'A').count()

    planos_antes = _planos_antes if _planos_antes is not None else planos_dos_cenarios()
    anos_depois = set(exercicios_com_plano()) | {ano_novo}
    cenarios = 0
    for cenario in SimuladorCenario.query.filter(
            SimuladorCenario.seq_simulador_cenario.in_(list(planos_antes))).all():
        if planos_antes[cenario.seq_simulador_cenario] != ano_novo \
                and _resolver_entre(anos_depois, cenario.ano_base) == ano_novo:
            cenarios += 1

    siglas = {s.seq_sistema_origem: s.txt_sigla for s in SistemaExterno.query.all()}
    mapeamentos, sistemas_nao_copiados, itens_nao_copiados = [], [], []
    for m in Classificacao.query.filter_by(num_ano_exercicio=ano_origem, ind_status='A') \
            .order_by(Classificacao.seq_mapeamento).all():
        sigla = siglas.get(m.seq_sistema_origem, str(m.seq_sistema_origem))
        existe = Classificacao.query.filter_by(
            num_ano_exercicio=ano_novo, seq_sistema_origem=m.seq_sistema_origem,
            ind_status='A').first()
        if existe is not None:
            sistemas_nao_copiados.append({"sistema": sigla,
                                          "motivo": MOTIVO_SISTEMA_COM_MAPEAMENTO})
            continue
        itens = []
        # ordem determinística: prévia e abertura (outra requisição) listam igual
        for item in sorted(m.itens, key=lambda i: i.seq_item_mapeamento):
            if item.ind_status != 'A':
                continue
            if item.seq_qualificador not in ativos:
                itens_nao_copiados.append({
                    "mapeamento": m.dsc_mapeamento or sigla, "regra": item.txt_regra,
                    "motivo": MOTIVO_RUBRICA_INATIVA})
                continue
            itens.append(item.seq_item_mapeamento)
        if itens:
            mapeamentos.append({
                "seq_mapeamento": m.seq_mapeamento, "sistema": sigla,
                "descricao": descricao_no_ano(m.dsc_mapeamento, ano_origem, ano_novo),
                "itens": len(itens), "seq_itens": itens})
    return {
        "origem": ano_origem, "novo": ano_novo,
        "qualificadores": len(origem), "formulas": formulas,
        "cenarios_reapontados": cenarios,
        "mapeamentos": mapeamentos,
        "sistemas_nao_copiados": sistemas_nao_copiados,
        "itens_nao_copiados": itens_nao_copiados,
    }


def resumo_da_abertura(relatorio: dict) -> str:
    """Texto curto para o histórico; o detalhe fica no JSON do evento."""
    partes = [f"Aberto a partir de {relatorio['origem']}: "
              f"{relatorio['qualificadores']} qualificador(es)",
              f"{len(relatorio['mapeamentos'])} mapeamento(s) copiado(s)"]
    if relatorio["sistemas_nao_copiados"]:
        partes.append(f"{len(relatorio['sistemas_nao_copiados'])} sistema(s) não copiado(s)")
    if relatorio["itens_nao_copiados"]:
        partes.append(f"{len(relatorio['itens_nao_copiados'])} item(ns) não copiado(s)")
    return ". ".join(partes) + "."


def _copiar_mapeamentos(relatorio: dict, espelhos: dict, autor) -> None:
    """Executa a cópia PLANEJADA (cadastros-nucleo R32/R37), sem commit:
    cabeçalho com a descrição do ano novo e itens planejados com o
    qualificador re-apontado pelo mapa origem → espelho, mesma regra e
    inversão, SEM marco de execução (o item é novo — roda inteiro na primeira
    vez)."""
    from ..models import RegraClassificacao, Classificacao, db

    for plano in relatorio["mapeamentos"]:
        origem = db.session.get(Classificacao, plano["seq_mapeamento"])
        novo = Classificacao(num_ano_exercicio=relatorio["novo"],
                          seq_sistema_origem=origem.seq_sistema_origem,
                          dsc_mapeamento=plano["descricao"], ind_status='A',
                          cod_pessoa_inclusao=autor)
        planejados = set(plano["seq_itens"])
        for item in origem.itens:
            if item.seq_item_mapeamento not in planejados:
                continue
            novo.itens.append(RegraClassificacao(
                seq_qualificador=espelhos[item.seq_qualificador].seq_qualificador,
                txt_regra=item.txt_regra,
                ind_inversao_sinal=item.ind_inversao_sinal, ind_status='A',
                cod_pessoa_inclusao=autor))
        db.session.add(novo)
    db.session.flush()


def _copiar_formulas_da_biblioteca(espelhos: dict) -> None:
    """Fórmula ATIVA da biblioteca de cada qualificador copiado vai por VALOR
    para o espelho (R29). Por valor, não por raiz na leitura: editar a fórmula
    do ano novo no ciclo do PLOA não pode alterar o que o ano antigo projeta.
    Sem commit — roda dentro da transação da abertura."""
    from ..models import RubricaCalculo, db

    formulas = RubricaCalculo.query.filter(
        RubricaCalculo.seq_qualificador.in_(list(espelhos)),
        RubricaCalculo.ind_status == 'A',
    ).all()
    for formula in formulas:
        db.session.add(RubricaCalculo(
            seq_qualificador=espelhos[formula.seq_qualificador].seq_qualificador,
            nom_formula=formula.nom_formula,
            dsc_formula_expressao=formula.dsc_formula_expressao,
            # a fórmula não tem base própria (previsao R35, como a referência)
            cod_metodo_base='MEDIA_SIMPLES',
            json_config_base='{}',
            ind_status='A',
        ))


MENSAGEM_CODIGO_IMUTAVEL = "O código do qualificador não pode ser alterado."
MENSAGEM_PAI_IMUTAVEL = "O qualificador pai não pode ser alterado."


def _descricao_em_uso(dsc: str, ano: int, seq_excluido: int | None = None) -> bool:
    alvo = (dsc or "").strip().lower()
    return any(
        (q.dsc_qualificador or "").strip().lower() == alvo
        for q in Qualificador.query.filter_by(ind_status='A', num_ano_exercicio=ano)
        if q.seq_qualificador != seq_excluido)


def mensagem_descricao_em_uso(ano: int) -> str:
    return f"Já existe qualificador ativo com esta descrição no exercício {ano}."


def update_qualificador(seq_qualificador: int, num_qualificador: str | None,
                        dsc_qualificador: str | None, cod_qualificador_pai: int = None,
                        confirmado: bool = False,
                        cod_categoria_fiscal: int = None):
    """Edição (cadastros-nucleo R18, como a referência): altera SÓ a descrição
    e a categoria fiscal (extensão do público). Código e pai são imutáveis —
    valor informado diferente do gravado é recusado; em branco conta como não
    informado. Renumerar ou mover = inativar/transferir e criar herdando a
    identidade (R30/R38). `confirmado` fica na assinatura por compatibilidade:
    a edição não pede confirmação."""
    qualificador = qualificador_repository.get_qualificador_by_id(seq_qualificador)
    if not qualificador:
        return None

    from .exercicio_service import exigir_aberto

    exigir_aberto(qualificador.num_ano_exercicio, "alterar o plano")
    num = (num_qualificador or "").strip()
    if num and num != qualificador.num_qualificador:
        raise RegraNegocioError(MENSAGEM_CODIGO_IMUTAVEL)
    if cod_qualificador_pai is not None and cod_qualificador_pai != qualificador.cod_qualificador_pai:
        raise RegraNegocioError(MENSAGEM_PAI_IMUTAVEL)
    dsc = (dsc_qualificador or "").strip()
    if dsc and dsc.lower() != (qualificador.dsc_qualificador or "").strip().lower():
        if _descricao_em_uso(dsc, qualificador.num_ano_exercicio, seq_qualificador):
            raise RegraNegocioError(mensagem_descricao_em_uso(qualificador.num_ano_exercicio))
    if dsc:
        qualificador.dsc_qualificador = dsc
    qualificador.cod_categoria_fiscal = cod_categoria_fiscal
    return qualificador_repository.update_qualificador(qualificador)


ORIGENS_DO_IMPACTO = ("Automático", "Manual", "Importado")


def _anos_do_plano(qualificador, anos) -> set[int]:
    """Anos cujo plano RESOLVIDO é o do qualificador (R4, design D1). Ano com
    plano próprio (outro exercício) é histórico; ano sem plano que cai no
    plano do qualificador (regra de transição — instalação que segue lançando
    no plano base) é vínculo vivo dele."""
    planos = exercicios_com_plano()
    return {a for a in anos if _resolver_entre(planos, a) == qualificador.num_ano_exercicio}


def _vinculos_do_exercicio(qualificador):
    """Itens ATIVOS de mapeamentos ATIVOS e lançamentos ATIVOS dos anos cujo
    plano resolvido é o do qualificador (R4, design D1). Devolve também os
    anos tocados (a cascata exige cada um deles aberto)."""
    from datetime import date

    from sqlalchemy import extract, or_

    from ..models import RegraClassificacao, Classificacao, db

    seq = qualificador.seq_qualificador
    itens = [
        item for item, ano in db.session.query(RegraClassificacao, Classificacao.num_ano_exercicio)
        .join(Classificacao, Classificacao.seq_mapeamento == RegraClassificacao.seq_mapeamento)
        .filter(RegraClassificacao.seq_qualificador == seq, RegraClassificacao.ind_status == 'A',
                Classificacao.ind_status == 'A')
        .order_by(RegraClassificacao.seq_item_mapeamento).all()
        if ano in _anos_do_plano(qualificador, [ano])
    ]
    anos_lancados = {int(a) for (a,) in db.session.query(
        extract('year', Movimento.dat_lancamento)).filter(
        Movimento.seq_qualificador == seq, Movimento.ind_status == 'A').distinct().all()}
    anos = sorted(_anos_do_plano(qualificador, anos_lancados))
    lancamentos = []
    if anos:
        lancamentos = Movimento.query.filter(
            Movimento.seq_qualificador == seq, Movimento.ind_status == 'A',
            or_(*[Movimento.dat_lancamento.between(date(a, 1, 1), date(a, 12, 31))
                  for a in anos]),
        ).order_by(Movimento.seq_lancamento).all()
    anos_mapeamentos = {i.mapeamento.num_ano_exercicio for i in itens}
    return itens, lancamentos, sorted(set(anos) | anos_mapeamentos)


def _impacto(itens, lancamentos) -> dict:
    from decimal import Decimal

    from ..models import OrigemLancamento

    nomes = {o.cod_origem_lancamento: o.dsc_origem_lancamento
             for o in OrigemLancamento.query.all()}
    por_origem = {origem: {"quantidade": 0, "valor": Decimal("0.00")}
                  for origem in ORIGENS_DO_IMPACTO}
    for lanc in lancamentos:
        origem = nomes.get(lanc.cod_origem_lancamento, "Outra")
        grupo = por_origem.setdefault(origem, {"quantidade": 0, "valor": Decimal("0.00")})
        grupo["quantidade"] += 1
        grupo["valor"] += Decimal(str(lanc.val_lancamento))
    # `lancamentos` é o TOTAL (contrato da API de erros estruturados,
    # infraestrutura-banco R20); o detalhe vai em `por_origem`
    def _br(valor):
        return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    return {
        "lancamentos": len(lancamentos),
        "por_origem": {o: {"quantidade": g["quantidade"], "valor": f"{g['valor']:.2f}",
                           "valor_br": _br(g["valor"])}
                       for o, g in por_origem.items()},
        "itens_mapeamento": len(itens),
    }


def _qualificador_inativavel(seq_qualificador: int):
    qualificador = qualificador_repository.get_qualificador_by_id(seq_qualificador)
    if qualificador is None:
        raise RegraNegocioError("Qualificador inexistente")
    if qualificador.ind_status != 'A':
        raise RegraNegocioError("O qualificador já está inativo.")
    return qualificador


def impacto_da_inativacao(seq_qualificador: int) -> dict:
    """O que a inativação desligaria, sem gravar (R4): lançamentos ativos do
    exercício por origem (quantidade e valor) e itens de mapeamento ativos."""
    qualificador = _qualificador_inativavel(seq_qualificador)
    itens, lancamentos, anos = _vinculos_do_exercicio(qualificador)
    return {"ano": qualificador.num_ano_exercicio, "anos": anos,
            **_impacto(itens, lancamentos)}


def _mover_vinculos(itens, lancamentos, destino) -> None:
    """Re-aponta itens e lançamentos para `destino`, sem commit. O marco de
    execução dos itens fica (regra e destino coerentes — sem resync)."""
    autor = _autor()
    hoje = relogio.hoje()
    for obj in list(itens) + list(lancamentos):
        obj.seq_qualificador = destino.seq_qualificador
        obj.dat_alteracao = hoje
        obj.cod_pessoa_alteracao = autor


def _natureza(qualificador) -> str:
    """Receita/despesa pela raiz; fora delas (raiz 3, 4, 9…), a própria
    raiz — árvores diferentes nunca são a mesma natureza."""
    natureza = qualificador.tipo_fluxo
    if natureza != 'indefinido':
        return natureza
    return "raiz:" + qualificador.get_root.num_qualificador.split(".")[0]


def _validar_destino(origem, destino) -> None:
    """As recusas do destino da transferência (R38), cada uma com mensagem
    própria."""
    from ..models import RegraClassificacao, Classificacao, db

    if destino is None or destino.seq_qualificador == origem.seq_qualificador:
        raise RegraNegocioError("O destino tem de ser outro qualificador.")
    if destino.ind_status != 'A':
        raise RegraNegocioError("O qualificador de destino está inativo.")
    if not destino.is_folha():
        raise RegraNegocioError("O qualificador de destino tem de ser folha.")
    if destino.num_ano_exercicio != origem.num_ano_exercicio:
        raise RegraNegocioError("O qualificador de destino tem de ser do mesmo exercício.")
    if _natureza(destino) != _natureza(origem):
        raise RegraNegocioError(
            "O qualificador de destino tem de ser da mesma natureza (receita ou despesa).")
    tem_item = (db.session.query(RegraClassificacao.seq_item_mapeamento)
                .join(Classificacao, Classificacao.seq_mapeamento == RegraClassificacao.seq_mapeamento)
                .filter(RegraClassificacao.seq_qualificador == destino.seq_qualificador,
                        RegraClassificacao.ind_status == 'A', Classificacao.ind_status == 'A')
                .first())
    if tem_item is not None:
        raise RegraNegocioError("O qualificador de destino já tem item de mapeamento ativo.")


def _so_automaticos_sem_item(origem) -> bool:
    from ..models import OrigemLancamento
    from .dominio_lancamento import ORIGEM_AUTOMATICO

    itens, lancamentos, _ = _vinculos_do_exercicio(origem)
    if itens:
        return False
    auto = OrigemLancamento.query.filter_by(dsc_origem_lancamento=ORIGEM_AUTOMATICO).first()
    return any(lanc.cod_origem_lancamento == getattr(auto, 'cod_origem_lancamento', None)
               for lanc in lancamentos)


def destinos_para_transferencia(seq_qualificador: int) -> list:
    """Destinos válidos para a tela (R38) — a mesma validação do serviço."""
    origem = _qualificador_inativavel(seq_qualificador)
    if _so_automaticos_sem_item(origem):
        return []  # a transferência seria recusada: a tela nem oferece
    candidatos = sorted(Qualificador.query.filter(
        Qualificador.num_ano_exercicio == origem.num_ano_exercicio,
        Qualificador.ind_status == 'A',
        Qualificador.seq_qualificador != origem.seq_qualificador,
    ).all(), key=lambda c: chave_codigo(c.num_qualificador))
    validos = []
    for candidato in candidatos:
        try:
            _validar_destino(origem, candidato)
        except RegraNegocioError:
            continue
        validos.append(candidato)
    return validos


def transferir_e_inativar(seq_origem: int, seq_destino: int, confirmado: bool = False,
                          previsto: dict | None = None):
    """Inativa `seq_origem` TRANSFERINDO os vínculos do exercício para
    `seq_destino` (spec cadastros-nucleo R38), numa transação só: itens,
    lançamentos manuais e importados e — só se a origem tem item ativo — os
    automáticos. Sem confirmação devolve o impacto e não grava."""
    from ..models import InativacaoQualificador, OrigemLancamento, db
    from .dominio_lancamento import ORIGEM_AUTOMATICO
    from .exercicio_service import exigir_aberto

    origem = _qualificador_inativavel(seq_origem)
    exigir_aberto(origem.num_ano_exercicio, "inativar qualificador do plano")
    db.session.refresh(origem)
    if origem.ind_status != 'A':
        raise RegraNegocioError("O qualificador já está inativo.")
    if Qualificador.query.filter_by(cod_qualificador_pai=seq_origem, ind_status='A').count():
        raise RegraNegocioError("Qualificador possui filhos ativos")
    destino = Qualificador.query.get(seq_destino) if seq_destino else None
    _validar_destino(origem, destino)

    itens, lancamentos, anos = _vinculos_do_exercicio(origem)
    for ano in anos:
        exigir_aberto(ano, "transferir vínculos do qualificador")
    automatico = OrigemLancamento.query.filter_by(
        dsc_origem_lancamento=ORIGEM_AUTOMATICO).first()
    cod_auto = automatico.cod_origem_lancamento if automatico else None
    automaticos = [l for l in lancamentos if l.cod_origem_lancamento == cod_auto]
    if automaticos and not itens:
        raise RegraNegocioError(
            f"O qualificador {origem.num_qualificador} tem {len(automaticos)} lançamento(s) "
            "automático(s) e nenhum item de mapeamento que os gere: o destino ficaria com "
            "lançamentos que nada regera. Inative sem transferir")
    impacto = {**_impacto(itens, lancamentos),
               "destino": {"seq": destino.seq_qualificador,
                           "codigo": destino.num_qualificador},
               "transferencia": True}
    mudou = previsto is not None and (
        previsto.get("lancamentos") != impacto["lancamentos"]
        or previsto.get("itens_mapeamento") != impacto["itens_mapeamento"])
    if not confirmado or mudou:
        raise ConfirmacaoNecessariaError(
            f"Transferir para {destino.num_qualificador} {impacto['lancamentos']} "
            f"lançamento(s) e {impacto['itens_mapeamento']} item(ns) de mapeamento e "
            f"inativar {origem.num_qualificador} — confirme"
            + (" de novo: os vínculos mudaram desde a confirmação" if mudou else ""),
            operacao="transferir_qualificador",
            impacto={"ano": origem.num_ano_exercicio, "anos": anos, **impacto})
    try:
        _mover_vinculos(itens, lancamentos, destino)
        origem.ind_status = 'I'
        db.session.add(InativacaoQualificador(
            seq_qualificador=origem.seq_qualificador,
            num_ano_exercicio=origem.num_ano_exercicio,
            json_impacto=impacto,
            json_itens=[i.seq_item_mapeamento for i in itens],
            json_lancamentos=[lanc.seq_lancamento for lanc in lancamentos],
            cod_pessoa_inativacao=_autor()))
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return destino


MOTIVO_TRANSFERIDO = "item transferido ou removido"
MOTIVO_MAPEAMENTO = "mapeamento inativo ou de outro exercício"
MOTIVO_NAO_FOLHA = "o qualificador deixou de ser folha"
MOTIVO_ITEM_DUPLICADO = "já há item ativo do qualificador no mapeamento"
MOTIVO_REGRA = "regra inválida"
MOTIVO_JA_ATIVO = "item já está ativo"
MOTIVO_ANO_FECHADO = "exercício do mapeamento fechado"
MOTIVO_ITEM_DO_PAI = "o qualificador recebeu o item do pai"


def _ultima_inativacao(qualificador):
    from ..models import InativacaoQualificador

    return (InativacaoQualificador.query
            .filter_by(seq_qualificador=qualificador.seq_qualificador)
            .filter(InativacaoQualificador.dat_reativacao.is_(None))
            .order_by(InativacaoQualificador.seq_inativacao_qualificador.desc()).first())


def _validar_reativacao(qualificador) -> None:
    """Recusas da reativação (R39)."""
    from ..models import db
    from .exercicio_service import exigir_aberto

    exigir_aberto(qualificador.num_ano_exercicio, "reativar qualificador do plano")
    # relê DEPOIS da trava: outra reativação simultânea pode ter acontecido
    db.session.refresh(qualificador)
    if qualificador.ind_status == 'A':
        raise RegraNegocioError("O qualificador já está ativo.")
    if qualificador.cod_qualificador_pai is not None:
        pai = Qualificador.query.get(qualificador.cod_qualificador_pai)
        if pai is None or pai.ind_status != 'A':
            raise RegraNegocioError(
                "Não é possível reativar um qualificador cujo pai está inativo.")
    mesmo_ano = Qualificador.query.filter(
        Qualificador.num_ano_exercicio == qualificador.num_ano_exercicio,
        Qualificador.ind_status == 'A',
        Qualificador.seq_qualificador != qualificador.seq_qualificador)
    if mesmo_ano.filter(Qualificador.num_qualificador == qualificador.num_qualificador).first():
        raise RegraNegocioError(
            f"Já existe qualificador ativo com o código {qualificador.num_qualificador} "
            f"no exercício {qualificador.num_ano_exercicio}.")
    # R3: descrição única entre os ativos do exercício — desvio deliberado da
    # referência, onde a regra está "em aberto" (design D4)
    if _descricao_em_uso(qualificador.dsc_qualificador, qualificador.num_ano_exercicio,
                         qualificador.seq_qualificador):
        raise RegraNegocioError(mensagem_descricao_em_uso(qualificador.num_ano_exercicio))
    if qualificador.cod_rubrica_raiz is not None and mesmo_ano.filter(
            Qualificador.cod_rubrica_raiz == qualificador.cod_rubrica_raiz).first():
        raise RegraNegocioError(
            f"Outro qualificador ativo do exercício {qualificador.num_ano_exercicio} "
            "já usa a identidade desta rubrica.")


def _vinculos_do_pai(qualificador):
    """Regra da referência: pai ATIVO e FOLHA (sem filho ativo) com itens
    ou lançamentos ativos do exercício (critério da inativação, D3) passa
    esses vínculos ao filho reativado. Devolve (pai, itens, lançamentos, anos)
    ou None."""
    if qualificador.cod_qualificador_pai is None:
        return None
    pai = Qualificador.query.get(qualificador.cod_qualificador_pai)
    if pai is None or pai.ind_status != 'A' or Qualificador.query.filter_by(
            cod_qualificador_pai=pai.seq_qualificador, ind_status='A').count():
        return None
    itens, lancamentos, anos = _vinculos_do_exercicio(pai)
    if not itens and not lancamentos:
        return None
    return pai, itens, lancamentos, anos


def _plano_de_religacao(qualificador, registro, recebe_item_do_pai: bool = False) -> dict:
    """Itens da última inativação: os que voltam e os que ficam de fora, com
    o motivo (R39, design D3). Avaliado como se o qualificador já estivesse
    ativo — "continua folha" olha os filhos ATIVOS de agora."""
    from ..models import RegraClassificacao
    from .regra import validar_regra

    religar, fora = [], []
    if registro is None:
        return {"religar": religar, "fora": fora, "sem_registro": True}
    folha = not Qualificador.query.filter_by(
        cod_qualificador_pai=qualificador.seq_qualificador, ind_status='A').count()
    planos = set(exercicios_com_plano())
    for seq in registro.json_itens or []:
        item = RegraClassificacao.query.get(seq)
        if item is None or item.seq_qualificador != qualificador.seq_qualificador:
            fora.append({"item": seq, "motivo": MOTIVO_TRANSFERIDO})
            continue
        if item.ind_status == 'A':
            fora.append({"item": seq, "regra": item.txt_regra, "motivo": MOTIVO_JA_ATIVO})
            continue
        if recebe_item_do_pai:
            # o item do pai prevalece; a regra própria nem é conferida
            fora.append({"item": seq, "regra": item.txt_regra, "motivo": MOTIVO_ITEM_DO_PAI})
            continue
        mapeamento = item.mapeamento
        # plano resolvido como se o qualificador JÁ estivesse ativo: se ele é
        # o único do ano, o plano dele não conta entre os "com plano" agora
        resolvido = _resolver_entre(planos | {qualificador.num_ano_exercicio},
                                    mapeamento.num_ano_exercicio)
        if mapeamento.ind_status != 'A' or resolvido != qualificador.num_ano_exercicio:
            fora.append({"item": seq, "regra": item.txt_regra, "motivo": MOTIVO_MAPEAMENTO})
            continue
        if not folha:
            fora.append({"item": seq, "regra": item.txt_regra, "motivo": MOTIVO_NAO_FOLHA})
            continue
        ja_ativo = any(i.ind_status == 'A' and i.seq_qualificador == qualificador.seq_qualificador
                       for i in mapeamento.itens) or any(
            r["mapeamento"] == mapeamento.seq_mapeamento for r in religar)
        if ja_ativo:
            fora.append({"item": seq, "regra": item.txt_regra, "motivo": MOTIVO_ITEM_DUPLICADO})
            continue
        ok, erro = validar_regra(item.txt_regra or "")
        if not ok:
            fora.append({"item": seq, "regra": item.txt_regra,
                         "motivo": f"{MOTIVO_REGRA}: {erro}"})
            continue
        from .exercicio_service import fechado

        if fechado(mapeamento.num_ano_exercicio, fresca=True):
            # já na prévia: o item fica de fora em vez de a confirmação recusar tudo
            fora.append({"item": seq, "regra": item.txt_regra, "motivo": MOTIVO_ANO_FECHADO})
            continue
        religar.append({"item": seq, "regra": item.txt_regra,
                        "mapeamento": mapeamento.seq_mapeamento,
                        "ano": mapeamento.num_ano_exercicio,
                        "sistema": mapeamento.seq_sistema_origem})
    return {"religar": religar, "fora": fora, "sem_registro": False}


def _lancamentos_que_ficam(qualificador, registro, religar: list) -> dict:
    """Do registro (design D1): manuais/importados que continuam inativos;
    automáticos que VOLTAM pelo processamento — inativos, ainda do
    qualificador e no escopo (ano + sistema) de um item religado — e os que
    ficam inativos sem item que os refaça."""
    from ..models import EtlStaging, FonteExtracao, OrigemLancamento
    from .dominio_lancamento import ORIGEM_AUTOMATICO

    vazio = {"inativos": 0, "automaticos": 0, "automaticos_sem_item": 0}
    if registro is None or not registro.json_lancamentos:
        return vazio
    auto = OrigemLancamento.query.filter_by(dsc_origem_lancamento=ORIGEM_AUTOMATICO).first()
    cod_auto = getattr(auto, "cod_origem_lancamento", None)
    existentes = Movimento.query.filter(
        Movimento.seq_lancamento.in_(registro.json_lancamentos),
        Movimento.seq_qualificador == qualificador.seq_qualificador,
        Movimento.ind_status != 'A').all()
    escopos = {(r["ano"], r["sistema"]) for r in religar}
    resultado = dict(vazio)
    for lanc in existentes:
        if lanc.cod_origem_lancamento != cod_auto:
            resultado["inativos"] += 1
            continue
        linha = EtlStaging.query.get(lanc.seq_etl_staging) if lanc.seq_etl_staging else None
        fonte = FonteExtracao.query.get(linha.seq_fonte_extracao) if linha else None
        escopo = (linha.num_ano_exercicio, fonte.seq_sistema_origem) if fonte else None
        chave = "automaticos" if escopo in escopos else "automaticos_sem_item"
        resultado[chave] += 1
    return resultado


def impacto_da_reativacao(seq_qualificador: int) -> dict:
    """Prévia da reativação, sem gravar (R39)."""
    qualificador = Qualificador.query.get(seq_qualificador)
    if qualificador is None:
        raise RegraNegocioError("Qualificador inexistente")
    _validar_reativacao(qualificador)
    registro = _ultima_inativacao(qualificador)
    do_pai = _vinculos_do_pai(qualificador)
    if do_pai:
        # cada ano tocado pela transferência do pai tem de estar aberto — já
        # na prévia, para ela não oferecer o que a confirmação recusaria
        from .exercicio_service import exigir_aberto

        for ano in do_pai[3]:
            exigir_aberto(ano, "mover vínculos do pai para o filho reativado")
    plano = _plano_de_religacao(qualificador, registro,
                                recebe_item_do_pai=bool(do_pai and do_pai[1]))
    pai = None
    if do_pai:
        pai = {"pai_deixa_de_ser_folha": True, "codigo_pai": do_pai[0].num_qualificador,
               "itens_pai": len(do_pai[1]), "lancamentos_pai": len(do_pai[2]),
               "anos": do_pai[3]}
    return {"ano": qualificador.num_ano_exercicio, **plano, "pai": pai,
            "lancamentos": _lancamentos_que_ficam(qualificador, registro, plano["religar"])}


def reativar_qualificador(seq_qualificador: int, religar_itens: bool = True,
                          confirmado: bool = False) -> dict:
    """Reativa o qualificador (spec cadastros-nucleo R39). Religa os itens
    elegíveis da última inativação (sem marco: o processamento refaz os
    automáticos); manuais e importados continuam inativos. Sem confirmação
    devolve a prévia. Devolve o resultado (religados e de fora)."""
    from ..models import RegraClassificacao, db
    from .exercicio_service import exigir_aberto

    impacto = impacto_da_reativacao(seq_qualificador)
    qualificador = Qualificador.query.get(seq_qualificador)
    if not confirmado:
        aviso_pai = ""
        if impacto["pai"]:
            p = impacto["pai"]
            aviso_pai = (f"O qualificador pai {p['codigo_pai']} deixará de ser folha: "
                         f"{p['itens_pai']} item(ns) de mapeamento e {p['lancamentos_pai']} "
                         f"lançamento(s) passam para {qualificador.num_qualificador}. ")
        raise ConfirmacaoNecessariaError(
            aviso_pai +
            f"Reativar {qualificador.num_qualificador}: {len(impacto['religar'])} item(ns) de "
            f"mapeamento a religar, {len(impacto['fora'])} de fora; "
            f"{impacto['lancamentos']['inativos']} lançamento(s) manual(is)/importado(s) "
            "continuam inativos — confirme",
            operacao="reativar_qualificador", impacto=impacto)
    religados = impacto["religar"] if religar_itens else []
    do_pai = _vinculos_do_pai(qualificador)
    anos_pai = do_pai[3] if do_pai else []
    for ano in sorted({r["ano"] for r in religados} | set(anos_pai)):
        exigir_aberto(ano, "religar itens de mapeamento")
    autor = _autor()
    hoje = relogio.hoje()
    try:
        qualificador.ind_status = 'A'
        if do_pai:
            # os vínculos do pai folha passam ao filho reativado,
            # na mesma transação (marco de execução preservado)
            _mover_vinculos(do_pai[1], do_pai[2], qualificador)
        for r in religados:
            item = RegraClassificacao.query.get(r["item"])
            item.ind_status = 'A'
            item.dat_ultima_execucao = None  # sujo: o processamento refaz os automáticos
            item.dat_alteracao = hoje
            item.cod_pessoa_alteracao = autor
        registro = _ultima_inativacao(qualificador)
        resultado = {"religados": [r["item"] for r in religados],
                     "fora": impacto["fora"] if religar_itens else [
                         {"item": r["item"], "motivo": "religar itens desligado"}
                         for r in impacto["religar"]] + impacto["fora"],
                     "religar_itens": religar_itens,
                     "pai": impacto["pai"]}
        if registro is not None:
            registro.dat_reativacao = relogio.agora()
            registro.cod_pessoa_reativacao = autor
            registro.json_reativacao = resultado
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return resultado


def delete_qualificador(seq_qualificador: int, confirmado: bool = False,
                        previsto: dict | None = None):
    """Inativação com impacto e cascata (spec cadastros-nucleo R4).

    Sem vínculos: inativa direto. Com vínculos e sem confirmação: devolve o
    impacto (`ConfirmacaoNecessariaError`) e não grava. Confirmada: na MESMA
    transação inativa o nó, os itens de mapeamento ativos e os lançamentos
    ativos do exercício, e grava o registro (o que a reativação desfaz)."""
    from ..models import InativacaoQualificador, db
    from .exercicio_service import exigir_aberto

    qualificador = _qualificador_inativavel(seq_qualificador)
    exigir_aberto(qualificador.num_ano_exercicio, "inativar qualificador do plano")
    # relê DEPOIS da trava: outra confirmação simultânea pode ter inativado
    db.session.refresh(qualificador)
    if qualificador.ind_status != 'A':
        raise RegraNegocioError("O qualificador já está inativo.")

    filhos_ativos = Qualificador.query.filter_by(
        cod_qualificador_pai=seq_qualificador, ind_status='A'
    ).count()
    if filhos_ativos:
        raise RegraNegocioError("Qualificador possui filhos ativos")

    itens, lancamentos, anos = _vinculos_do_exercicio(qualificador)
    # a cascata grava em cada ano tocado: todos têm de estar abertos
    for ano in anos:
        exigir_aberto(ano, "inativar qualificador do plano")
    impacto = _impacto(itens, lancamentos)
    # confirmou um número e o banco mudou desde a prévia: pergunta de novo
    mudou = previsto is not None and (
        previsto.get("lancamentos") != impacto["lancamentos"]
        or previsto.get("itens_mapeamento") != impacto["itens_mapeamento"])
    if mudou and (itens or lancamentos):
        raise ConfirmacaoNecessariaError(
            "Os vínculos do qualificador mudaram desde a confirmação — confira o "
            "impacto e confirme de novo",
            operacao="inativar_qualificador",
            impacto={"ano": qualificador.num_ano_exercicio, "anos": anos, **impacto})
    if (itens or lancamentos) and not confirmado:
        motivo = ("Qualificador possui lançamentos vinculados" if lancamentos
                  else "Qualificador possui itens de mapeamento ativos")
        raise ConfirmacaoNecessariaError(
            f"{motivo} — confirme a exclusão",
            operacao="inativar_qualificador",
            impacto={"ano": qualificador.num_ano_exercicio, "anos": anos, **impacto})

    autor = _autor()
    hoje = relogio.hoje()
    try:
        for item in itens:
            item.ind_status = 'I'
            item.dat_alteracao = hoje
            item.cod_pessoa_alteracao = autor
        for lanc in lancamentos:
            lanc.ind_status = 'I'
            lanc.dat_alteracao = hoje
            lanc.cod_pessoa_alteracao = autor
        qualificador.ind_status = 'I'
        db.session.add(InativacaoQualificador(
            seq_qualificador=qualificador.seq_qualificador,
            num_ano_exercicio=qualificador.num_ano_exercicio,
            json_impacto=impacto,
            json_itens=[i.seq_item_mapeamento for i in itens],
            json_lancamentos=[lanc.seq_lancamento for lanc in lancamentos],
            cod_pessoa_inativacao=autor))
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return qualificador
