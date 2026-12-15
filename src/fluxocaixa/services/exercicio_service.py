"""Exercício aberto e fechado (cadastros-nucleo R31).

⚠️ Ano sem linha em `fluxo_exercicio` é ABERTO — instalação que nunca fechou
nada, e massa de teste que cria qualificador direto, se comportam como sempre.
Só uma linha 'F' fecha.

⚠️ `exigir_aberto` é a ORIGEM ÚNICA da guarda: plano, mapeamento, lançamento
(manual, edição, inativação, importação), extração e processamento passam por
ela — cópias divergiriam (lição da F6.4/F10.1).

Fechar é OPERACIONAL: trava escrita e automação do ano. Previsão (cenários,
versões, De/Para) não é travada.

⚠️ Serialização (cadastros-nucleo R36): em PostgreSQL, `exigir_aberto` segura
uma trava COMPARTILHADA do ano até o fim da transação de quem grava, e
fechar/reabrir/abrir seguram a EXCLUSIVA — fechar espera as gravações em
andamento e quem grava depois lê a situação nova. Advisory lock de transação,
não `FOR UPDATE`: ano sem linha é aberto, então muitas vezes não há linha a
travar. SQLite dispensa (o banco já serializa escrita).
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import text

from ..models.base import db
from ..models.exercicio import (
    EVENTO_ABERTURA,
    EVENTO_FECHAMENTO,
    EVENTO_REABERTURA,
    SITUACAO_ABERTO,
    SITUACAO_FECHADO,
    Exercicio,
    ExercicioHistorico,
)
from .validacao import ConfirmacaoNecessariaError, RegraNegocioError
from ..utils import relogio


# ---------------------------------------------------------------- trava

# Espaço de chaves dos advisory locks deste sistema (primeiro inteiro do par)
CHAVE_TRAVA_EXERCICIO = 0x464C43  # "FLC"


def _usa_trava() -> bool:
    return db.session.get_bind().dialect.name == 'postgresql'


def travar(ano: int, exclusiva: bool = False) -> None:
    """Trava do exercício até o fim da transação corrente (R36).

    Compartilhada: quem grava no ano (não bloqueia outros que gravam).
    Exclusiva: quem muda a situação ou o plano do ano. Em SQLite, nada."""
    if not _usa_trava():
        return
    funcao = 'pg_advisory_xact_lock' if exclusiva else 'pg_advisory_xact_lock_shared'
    db.session.execute(text(f"SELECT {funcao}(:chave, :ano)"),
                       {'chave': CHAVE_TRAVA_EXERCICIO, 'ano': int(ano)})


CHAVE_TRAVA_IMPORTACAO_LANCAMENTO = 0x464C49  # "FLI"
CHAVE_TRAVA_REGRAS = 0x464C52  # "FLR"


def travar_regras(exclusiva: bool = False) -> None:
    """Trava das REGRAS de classificação (automacao-lancamentos R27):
    compartilhada no processamento de um mapeamento, exclusiva na alteração
    de filtro. Sem ela, o processamento em curso carimbaria o marco
    `dat_ultima_execucao` de um item que a alteração do filtro acabou de
    sujar, e o item não seria refeito. Em SQLite, nada."""
    if not _usa_trava():
        return
    funcao = 'pg_advisory_xact_lock' if exclusiva else 'pg_advisory_xact_lock_shared'
    db.session.execute(text(f"SELECT {funcao}(:chave)"), {'chave': CHAVE_TRAVA_REGRAS})


CHAVE_TRAVA_PROCESSAMENTO = 0x464C50  # "FLP"
CHAVE_TRAVA_FONTE = 0x464C46  # "FLF"


def travar_processamento(seq_sistema_origem: int, ano: int) -> None:
    """Trava EXCLUSIVA do escopo do processamento (sistema de origem +
    exercício — o grão do mapeamento), até o fim da transação (automacao
    R49). Sem ela, dois processamentos do mesmo mapeamento (manual × após a
    extração) liam as MESMAS linhas pendentes — o `NOT EXISTS` não enxerga o
    que o outro ainda não comitou — e duplicavam os lançamentos. Ordem fixa:
    exercício, regras, processamento. Chave única de 64 bits. Em SQLite, nada."""
    if not _usa_trava():
        return
    # sem colisão enquanto 0 <= ano < 16384 e sistema < 2^26 (colunas Integer)
    assert 0 <= int(ano) < 1 << 14 and 0 <= int(seq_sistema_origem) < 1 << 26
    chave = (CHAVE_TRAVA_PROCESSAMENTO << 40) | (int(seq_sistema_origem) << 14) | int(ano)
    db.session.execute(text("SELECT pg_advisory_xact_lock(:chave)"), {'chave': chave})


def travar_fonte(seq_fonte: int) -> None:
    """Trava EXCLUSIVA da gravação da staging de uma fonte (extracao R29):
    duas execuções da mesma fonte (tela × agendador) não substituem e
    regravam a janela ao mesmo tempo. Tomada DEPOIS da chamada à origem (não
    segura a trava durante a rede). Em SQLite, nada."""
    if not _usa_trava():
        return
    db.session.execute(text("SELECT pg_advisory_xact_lock(:chave, :fonte)"),
                       {'chave': CHAVE_TRAVA_FONTE, 'fonte': int(seq_fonte)})


def travar_importacao_lancamentos(anos) -> None:
    """Trava EXCLUSIVA da confirmação de importação de lançamentos, por ano
    e em chave própria (importacao-arquivos R15): duas confirmações do mesmo
    período se serializam — a segunda reanalisa e enxerga (e substitui) o que
    a primeira gravou —, sem bloquear as outras gravações do ano, que usam a
    trava compartilhada do exercício. Ordem fixa: esta, depois a do exercício
    (o fechamento só pega a do exercício: sem espera em ciclo)."""
    if not _usa_trava():
        return
    for ano in sorted({int(a) for a in anos if a is not None}):
        db.session.execute(text("SELECT pg_advisory_xact_lock(:chave, :ano)"),
                           {'chave': CHAVE_TRAVA_IMPORTACAO_LANCAMENTO, 'ano': ano})


def travar_anos(anos, exclusiva: bool = False) -> None:
    """Vários anos em ordem CRESCENTE — dois processos que travam conjuntos
    sobrepostos nunca se esperam em ciclo."""
    for ano in sorted({int(a) for a in anos if a is not None}):
        travar(ano, exclusiva=exclusiva)


# ---------------------------------------------------------------- leitura

def situacao(ano: int, fresca: bool = False) -> str:
    """`fresca` relê do banco em vez do mapa de identidade da sessão — o que
    se quer depois de esperar uma trava: a linha em memória é de antes."""
    opcoes = {'populate_existing': True} if fresca else {}
    linha = db.session.get(Exercicio, int(ano), **opcoes)
    return linha.cod_situacao if linha is not None else SITUACAO_ABERTO


def fechado(ano: int | None, fresca: bool = False) -> bool:
    if ano is None:
        return False
    return situacao(ano, fresca=fresca) == SITUACAO_FECHADO


def anos_fechados() -> set[int]:
    # consulta direta ao banco: `.all()` já devolve a situação gravada
    return {a for (a,) in db.session.query(Exercicio.num_ano_exercicio)
            .filter(Exercicio.cod_situacao == SITUACAO_FECHADO).all()}


def exigir_aberto(ano: int | None, o_que: str) -> None:
    """Recusa a escrita `o_que` num exercício fechado. Em PostgreSQL, trava
    o ano (compartilhada) ANTES de ler: o fechamento espera esta transação, e
    esta lê a situação que um fechamento concluído deixou (R36)."""
    if ano is None:
        return
    travar(ano)
    if fechado(ano, fresca=True):
        raise RegraNegocioError(
            f"O exercício {ano} está fechado — {o_que} não é permitido. "
            "Reabra o exercício (com motivo) para alterar")


def anos_conhecidos() -> list[int]:
    """Anos com plano de qualificadores ou com situação registrada."""
    from ..models import Qualificador

    anos = {a for (a,) in db.session.query(Qualificador.num_ano_exercicio).distinct().all()
            if a is not None}
    anos |= {e.num_ano_exercicio for e in Exercicio.query.all()}
    return sorted(anos, reverse=True)


def exercicios_alvo(data_inicio: date, data_fim: date) -> list[int]:
    """Exercícios que uma extração da janela alcança (extracao R24): os
    ABERTOS entre o ano anterior ao início e o ano do fim. Documento
    registrado na janela só pode ser do ano dela ou ajuste do anterior; ano
    antigo esquecido aberto não é varrido todo dia. Sem nenhum conhecido no
    intervalo (instalação sem plano), o ano do fim."""
    fechados = anos_fechados()
    alvo = [a for a in anos_conhecidos()
            if data_inicio.year - 1 <= a <= data_fim.year and a not in fechados]
    if not alvo and data_fim.year not in fechados:
        alvo = [data_fim.year]
    return sorted(alvo)


def historico(ano: int) -> list[ExercicioHistorico]:
    return (ExercicioHistorico.query.filter_by(num_ano_exercicio=int(ano))
            .order_by(ExercicioHistorico.seq_exercicio_evento).all())


def pendencias_do_ano(ano: int) -> dict:
    """Linhas da staging do exercício que não viraram lançamento."""
    from ..models import EtlStaging
    from ..models.etl_staging import STATUS_ERRO, STATUS_PENDENTE

    base = EtlStaging.query.filter(EtlStaging.num_ano_exercicio == int(ano))
    return {
        'pendentes': base.filter(EtlStaging.ind_status_processamento == STATUS_PENDENTE).count(),
        'erros': base.filter(EtlStaging.ind_status_processamento == STATUS_ERRO).count(),
    }


def ultima_movimentacao(ano: int) -> dict:
    """Último lançamento ATIVO do ano (data do movimento) e última carga
    recebida na staging do ano (data de inclusão) — R37."""
    from sqlalchemy import func

    from ..models import EtlStaging, Movimento

    inicio, fim = date(int(ano), 1, 1), date(int(ano), 12, 31)
    return {
        'ultimo_lancamento': db.session.query(func.max(Movimento.dat_lancamento)).filter(
            Movimento.ind_status == 'A',
            Movimento.dat_lancamento.between(inicio, fim)).scalar(),
        'ultima_carga': db.session.query(func.max(EtlStaging.dat_inclusao)).filter(
            EtlStaging.num_ano_exercicio == int(ano)).scalar(),
    }


def previa_fechamento(ano: int) -> dict:
    """O que fechar o ano deixa para trás, sem gravar (R37)."""
    ano = int(ano)
    if fechado(ano, fresca=True):
        raise RegraNegocioError(f"O exercício {ano} já está fechado")
    return {'ano': ano, **pendencias_do_ano(ano), **ultima_movimentacao(ano)}


def termos_da_regra(txt_regra: str, nomes, inativos=()) -> set[str]:
    """Termos (em minúsculas) que aparecem na regra (R37). `nomes` são os
    termos ATIVOS, casados com a precedência do motor (mais longo vence;
    literal entre aspas não conta: "Natureza" não aparece em
    "Natureza BDD75 = 'x'"). `inativos` só disputam o texto que sobrou — o
    motor não os conhece, mas a prévia quer saber quem a regra ainda cita."""
    import re

    texto = re.sub(r"'[^']*'", lambda m: " " * len(m.group(0)), txt_regra or "").lower()
    ocupado = [False] * len(texto)
    achados = set()
    ativos = sorted({n.lower() for n in nomes if n}, key=len, reverse=True)
    resto = sorted({n.lower() for n in inativos if n} - set(ativos), key=len, reverse=True)
    for nome in ativos + resto:
        for m in re.finditer(rf"(?<!\w){re.escape(nome)}(?!\w)", texto):
            if not any(ocupado[m.start():m.end()]):
                achados.add(nome)
                for k in range(m.start(), m.end()):
                    ocupado[k] = True
    return achados


def previa_reabertura(ano: int) -> dict:
    """O que mudou enquanto o ano esteve fechado, sem gravar (R37): termos do
    dicionário alterados/incluídos a partir da data do fechamento que
    aparecem nas regras dos mapeamentos ativos do ano, e itens com regra que
    não é mais válida (o termo pode ter sido inativado, por exemplo)."""
    from ..models import RegraClassificacao, Classificacao, TermoRegra
    from .regra import validar_regra

    ano = int(ano)
    linha = db.session.get(Exercicio, ano, populate_existing=True)
    if linha is None or linha.cod_situacao != SITUACAO_FECHADO:
        raise RegraNegocioError(f"O exercício {ano} não está fechado")
    desde = linha.dat_fechamento
    itens = (RegraClassificacao.query.join(Classificacao,
                                       Classificacao.seq_mapeamento == RegraClassificacao.seq_mapeamento)
             .filter(Classificacao.num_ano_exercicio == ano, Classificacao.ind_status == 'A',
                     RegraClassificacao.ind_status == 'A')
             .order_by(RegraClassificacao.seq_item_mapeamento).all())
    alterados = []
    filtros_alterados = []
    # automacao-lancamentos R27: a regra do item inclui o texto dos filtros
    # que ela alcança (termos dentro de filtro contam)
    from ..models import FiltroRegra
    from .regra.filtros import alcancados, carregar_filtros

    catalogo = carregar_filtros()
    alcance = {i.seq_item_mapeamento: alcancados(i.txt_regra or '', catalogo) for i in itens}

    def _texto(item):
        return " ".join([item.txt_regra or ''] + [catalogo[s] for s in sorted(alcance[item.seq_item_mapeamento])])

    if desde is not None:
        termos = TermoRegra.query.order_by(TermoRegra.nom_termo).all()
        ativos = [t.nom_termo for t in termos if t.ind_status == 'A']
        inativos = [t.nom_termo for t in termos if t.ind_status != 'A']
        usados = [termos_da_regra(_texto(i), ativos, inativos) for i in itens]
        for termo in termos:
            mudou = max(d for d in (termo.dat_inclusao, termo.dat_alteracao) if d)
            if mudou < desde:
                continue
            usam = sum(1 for nomes in usados if termo.nom_termo.lower() in nomes)
            if usam:
                alterados.append({'termo': termo.nom_termo, 'itens': usam,
                                  'situacao': termo.ind_status})
        # filtros alterados depois do fechamento que os itens usam
        for f in FiltroRegra.query.filter(FiltroRegra.dat_alteracao_regra >= desde).order_by(
                FiltroRegra.seq_filtro_regra).all():
            usam = sum(1 for alcancados_item in alcance.values() if f.seq_filtro_regra in alcancados_item)
            if usam:
                filtros_alterados.append({'filtro': f.dsc_filtro, 'seq': f.seq_filtro_regra,
                                          'itens': usam})
    invalidos = []
    for item in itens:
        ok, erro = validar_regra(item.txt_regra or '')
        if not ok:
            invalidos.append({'seq_item': item.seq_item_mapeamento,
                              'regra': item.txt_regra, 'erro': erro})
    return {'ano': ano, 'dat_fechamento': desde, 'termos_alterados': alterados,
            'filtros_alterados': filtros_alterados, 'itens_invalidos': invalidos}


def listar_para_tela() -> list[dict]:
    return [{'ano': ano, 'situacao': situacao(ano), 'pendencias': pendencias_do_ano(ano),
             'dat_fechamento': getattr(db.session.get(Exercicio, ano), 'dat_fechamento', None),
             'historico': historico(ano)} for ano in anos_conhecidos()]


# ---------------------------------------------------------------- escrita

def _autor(user_id):
    if user_id is not None:
        return user_id
    from ..auth.contexto import cod_pessoa_atual

    return cod_pessoa_atual()


def _motivo(motivo: str) -> str:
    texto = (motivo or '').strip()
    if not texto:
        raise RegraNegocioError("Informe o motivo")
    return texto[:1000]


def _registrar(ano: int, tipo_evento: str, situacao_nova: str, motivo: str, autor,
               relatorio: dict | None = None) -> ExercicioHistorico:
    """Evento + situação atual, SEM commit (o chamador é dono da transação).
    Fechar grava a data do fechamento (R37); reabrir a preserva — é o início
    da recuperação."""
    linha = db.session.get(Exercicio, int(ano))
    if linha is None:
        linha = Exercicio(num_ano_exercicio=int(ano), cod_situacao=situacao_nova,
                          cod_pessoa_inclusao=autor)
        db.session.add(linha)
    else:
        linha.cod_situacao = situacao_nova
        linha.dat_alteracao = relogio.hoje()
        linha.cod_pessoa_alteracao = autor
    if tipo_evento == EVENTO_FECHAMENTO:
        linha.dat_fechamento = relogio.hoje()
    evento = ExercicioHistorico(num_ano_exercicio=int(ano), cod_tipo_evento=tipo_evento,
                             dsc_motivo=motivo, cod_pessoa_evento=autor,
                             json_relatorio=relatorio)
    db.session.add(evento)
    db.session.flush()
    return evento


def registrar_abertura(ano: int, resumo: str, autor, relatorio: dict | None = None) -> None:
    """Chamado DENTRO da transação de `abrir_exercicio`; `relatorio` é o
    mesmo que a prévia devolve (R37)."""
    _registrar(ano, EVENTO_ABERTURA, SITUACAO_ABERTO, resumo[:1000], autor,
               relatorio=relatorio)


def fechar_exercicio(ano: int, motivo: str, confirmado: bool = False,
                     user_id: int | None = None) -> None:
    """Fecha o exercício. Sem `confirmado`, recusa citando as pendências da
    staging do ano — fechar com linha parada é decisão consciente."""
    motivo = _motivo(motivo)
    ano = int(ano)
    # exclusiva ANTES de ler: espera as gravações do ano em andamento (R36);
    # qualquer recusa desfaz a transação e solta a trava
    travar(ano, exclusiva=True)
    if fechado(ano, fresca=True):
        db.session.rollback()
        raise RegraNegocioError(f"O exercício {ano} já está fechado")
    if not confirmado:
        db.session.rollback()
        pend = pendencias_do_ano(ano)
        resumo = ''
        if pend['pendentes'] or pend['erros']:
            resumo = (f" Há {pend['pendentes']} linha(s) pendente(s) e {pend['erros']} "
                      f"linha(s) em erro na automação de {ano}, que não viraram "
                      "lançamento e deixarão de ser processadas.")
        raise ConfirmacaoNecessariaError(
            f"Fechar {ano} trava o plano, os mapeamentos, os lançamentos e a "
            f"automação do ano.{resumo} Para continuar, confirme o fechamento",
            operacao="fechar_exercicio",
            impacto={"pendentes": pend['pendentes'], "erros": pend['erros']})
    try:
        _registrar(ano, EVENTO_FECHAMENTO, SITUACAO_FECHADO, motivo, _autor(user_id))
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def reabrir_exercicio(ano: int, motivo: str, user_id: int | None = None) -> None:
    motivo = _motivo(motivo)
    ano = int(ano)
    travar(ano, exclusiva=True)
    if not fechado(ano, fresca=True):
        db.session.rollback()
        raise RegraNegocioError(f"O exercício {ano} não está fechado")
    try:
        autor = _autor(user_id)
        linha = db.session.get(Exercicio, ano)
        evento = _registrar(ano, EVENTO_REABERTURA, SITUACAO_ABERTO, motivo, autor)
        # R37: a recuperação nasce na MESMA transação da reabertura — o
        # período fechado teve as linhas do ano descartadas pela extração
        from ..models.exercicio import RECUPERACAO_PENDENTE, RecuperacaoExercicio

        from .recuperacao_exercicio_service import AVISO_SEM_DATA

        db.session.add(RecuperacaoExercicio(
            num_ano_exercicio=ano, dat_inicio=linha.dat_fechamento or relogio.hoje(),
            # design D5: sem a data do fechamento, a recuperação não cobre o
            # período fechado — a tela tem de dizer isso
            dsc_resultado=None if linha.dat_fechamento else AVISO_SEM_DATA,
            cod_situacao=RECUPERACAO_PENDENTE,
            seq_exercicio_evento=evento.seq_exercicio_evento, cod_pessoa_inclusao=autor))
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
