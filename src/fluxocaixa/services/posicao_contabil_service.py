"""Posição contábil por conta (change `registrar-posicao-contabil-por-conta`).

Porte da carga de posição contábil por domicílio bancário da referência, com
as adaptações registradas no design:

- um lote = UMA data; cabeçalho inválido recusa o lote inteiro;
- linha inválida é erro isolado (as demais gravam) e NÃO provoca inativação:
  a chave entra no conjunto do lote ANTES da validação;
- idempotente: chave nova inclui, ativa atualiza no lugar, inativa reativa;
  chave ATIVA da mesma data e da MESMA ORIGEM (fonte de extração; planilha =
  nula) ausente do lote é inativada; lote vazio não tem efeito;
- chave natural (data, banco, agência, conta, fonte, unidade gestora); UG
  opcional ('' na chave); a mesma chave vinda de outra origem atualiza no
  lugar e troca de dono (a conciliação nunca soma em dobro);
- conta e fonte em texto, sem cadastro (a contabilidade tem contas fora do
  cadastro do fluxo; o casamento é feito na leitura).
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import and_, func

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..models.posicao_contabil import PosicaoContabilConta
from ..utils import relogio
from .validacao import RegraNegocioError

POR_PAGINA = 20
CHAVE_TRAVA_POSICAO = 0x464C51  # "FLQ"

MSG_DATA_OBRIGATORIA = "A data da posição é obrigatória."
MSG_ANO_OBRIGATORIO = "O ano de exercício é obrigatório."
MSG_ANO_DIFERENTE = "O ano de exercício deve ser o ano da data da posição."
MSG_DATA_FUTURA = "A data da posição não pode ser futura."
MSG_TOTAL_DIFERENTE = "O valor total difere da soma de conta corrente e aplicação."
MSG_CC_OBRIGATORIO = "O valor de conta corrente é obrigatório."
MSG_APLICACAO_OBRIGATORIA = "O valor de aplicação é obrigatório."

# campo → (rótulo, tamanho máximo, mensagem de obrigatoriedade ou None)
CAMPOS_TEXTO = {
    "cod_banco": ("O código do banco", 10, "O código do banco é obrigatório."),
    "num_agencia": ("O código da agência", 20, "O código da agência é obrigatório."),
    "num_conta": ("O número da conta", 30, "O número da conta é obrigatório."),
    "cod_fonte": ("O código da fonte", 20, "O código da fonte é obrigatório."),
    "cod_unidade_gestora": ("O código da unidade gestora", 20, None),
    "sgl_unidade_gestora": ("A sigla da unidade gestora", 60, None),
    "nom_conta": ("O nome da conta", 300, None),
    "nom_fonte": ("O nome da fonte", 300, None),
}
CHAVE = ("cod_banco", "num_agencia", "num_conta", "cod_fonte", "cod_unidade_gestora")
DIGITOS_INTEIROS = 16


def msg_tamanho(rotulo: str, maximo: int) -> str:
    return f"{rotulo} excede o tamanho máximo de {maximo} caracteres."


def msg_duplicada(chave: str) -> str:
    return f"Linha duplicada no lote: {chave}."


@dataclass
class LinhaPosicao:
    cod_banco: str | None = None
    num_agencia: str | None = None
    num_conta: str | None = None
    cod_fonte: str | None = None
    cod_unidade_gestora: str | None = None
    sgl_unidade_gestora: str | None = None
    nom_conta: str | None = None
    nom_fonte: str | None = None
    val_conta_corrente: Decimal | None = None
    val_aplicacao: Decimal | None = None
    val_total: Decimal | None = None
    numero: int | None = None          # linha do arquivo/lote, para a mensagem
    erro_previo: str | None = None     # erro de leitura (ex.: número inválido)


@dataclass
class ResultadoPosicao:
    incluidos: int = 0
    atualizados: int = 0
    reativados: int = 0
    inativados: int = 0
    com_erro: int = 0
    detalhe_erros: list = field(default_factory=list)  # [{linha, chave, mensagem}]
    chaves_a_inativar: list = field(default_factory=list)
    acoes_por_linha: dict = field(default_factory=dict)  # numero → Incluir/Atualizar/Reativar

    @property
    def gravados(self) -> int:
        return self.incluidos + self.atualizados + self.reativados


def _texto(valor) -> str:
    return (valor or "").strip() if isinstance(valor, str) or valor is None else str(valor).strip()


def _normalizar(linha: LinhaPosicao) -> None:
    for campo in CAMPOS_TEXTO:
        setattr(linha, campo, _texto(getattr(linha, campo)))


def chave_legivel(chave: tuple) -> str:
    return "/".join(chave)


def _validar_valor(valor, rotulo: str) -> str | None:
    try:
        valor = Decimal(valor)
    except (InvalidOperation, TypeError, ValueError):
        return f"{rotulo} é inválido."
    if not valor.is_finite():
        return f"{rotulo} é inválido."
    # só pela representação (sem aritmética: valor enorme estouraria o contexto)
    if valor != 0 and abs(valor).adjusted() + 1 > DIGITOS_INTEIROS:
        return f"{rotulo} excede o limite de {DIGITOS_INTEIROS} dígitos inteiros."
    sinal, digitos, expoente = valor.as_tuple()
    casas = -expoente if expoente < 0 else 0
    zeros = len(digitos) - len("".join(map(str, digitos)).rstrip("0") or "0")
    if casas - min(zeros, casas) > 2:
        return f"{rotulo} deve ter no máximo 2 casas decimais."
    return None


def validar_linha(linha: LinhaPosicao) -> str | None:
    """Primeiro erro da linha (mensagens da referência) ou None."""
    if linha.erro_previo:
        return linha.erro_previo
    for campo, (rotulo, maximo, obrigatoria) in CAMPOS_TEXTO.items():
        valor = getattr(linha, campo)
        if obrigatoria and not valor:
            return obrigatoria
        if len(valor) > maximo:
            return msg_tamanho(rotulo, maximo)
    if linha.val_conta_corrente is None:
        return MSG_CC_OBRIGATORIO
    if linha.val_aplicacao is None:
        return MSG_APLICACAO_OBRIGATORIA
    for valor, rotulo in ((linha.val_conta_corrente, "O valor de conta corrente"),
                          (linha.val_aplicacao, "O valor de aplicação"),
                          (linha.val_total, "O valor total")):
        if valor is not None:
            erro = _validar_valor(valor, rotulo)
            if erro:
                return erro
    soma = Decimal(linha.val_conta_corrente) + Decimal(linha.val_aplicacao)
    if linha.val_total is not None and Decimal(linha.val_total) != soma:
        return MSG_TOTAL_DIFERENTE
    if linha.val_total is None:
        # o total calculado também cabe na coluna (16 dígitos inteiros)
        return _validar_valor(soma, "O valor total")
    return None


def validar_cabecalho(dat_posicao: date | None, num_ano_exercicio: int | None) -> None:
    if dat_posicao is None:
        raise RegraNegocioError(MSG_DATA_OBRIGATORIA)
    if num_ano_exercicio is None:
        raise RegraNegocioError(MSG_ANO_OBRIGATORIO)
    if num_ano_exercicio != dat_posicao.year:
        raise RegraNegocioError(MSG_ANO_DIFERENTE)


def _mesma_origem(seq_fonte_extracao):
    coluna = PosicaoContabilConta.seq_fonte_extracao
    return coluna.is_(None) if seq_fonte_extracao is None else coluna == seq_fonte_extracao


def _planejar(dat_posicao, linhas, seq_fonte_extracao):
    """Valida e casa as linhas com o gravado do dia, sem gravar."""
    resultado = ResultadoPosicao()
    for linha in linhas:
        _normalizar(linha)
    contagem: dict = {}
    for linha in linhas:
        chave = tuple(getattr(linha, c) for c in CHAVE)
        contagem[chave] = contagem.get(chave, 0) + 1
    # TODA chave do lote protege o gravado da inativação, inclusive a com erro
    chaves_do_lote = set(contagem)
    existentes = {
        tuple(getattr(p, c) for c in CHAVE): p
        for p in PosicaoContabilConta.query.filter(
            PosicaoContabilConta.dat_posicao == dat_posicao)
    }
    acoes = []
    for linha in linhas:
        chave = tuple(getattr(linha, c) for c in CHAVE)
        erro = validar_linha(linha)
        if erro is None and contagem[chave] > 1:
            erro = msg_duplicada(chave_legivel(chave))
        if erro:
            resultado.com_erro += 1
            resultado.detalhe_erros.append(
                {"linha": linha.numero, "chave": chave_legivel(chave), "mensagem": erro})
            continue
        atual = existentes.get(chave)
        if atual is None:
            resultado.incluidos += 1
            acao = "Incluir"
        elif atual.ind_status == "A":
            resultado.atualizados += 1
            acao = "Atualizar"
        else:
            resultado.reativados += 1
            acao = "Reativar"
        resultado.acoes_por_linha[linha.numero] = acao
        acoes.append((linha, atual))
    a_inativar = [] if not linhas else [
        p for chave, p in existentes.items()
        if p.ind_status == "A" and chave not in chaves_do_lote
        and p.seq_fonte_extracao == seq_fonte_extracao
    ]
    resultado.inativados = len(a_inativar)
    resultado.chaves_a_inativar = sorted(chave_legivel(tuple(getattr(p, c) for c in CHAVE))
                                         for p in a_inativar)
    return resultado, acoes, a_inativar


def travar_dia(dat_posicao: date) -> None:
    """Trava EXCLUSIVA da carga de um dia (PostgreSQL): planilha e extração do
    mesmo dia se serializam e a segunda enxerga o que a primeira gravou. Em
    SQLite, nada (um worker; o banco serializa a escrita)."""
    from sqlalchemy import text

    from .exercicio_service import _usa_trava

    if _usa_trava():
        db.session.execute(text("SELECT pg_advisory_xact_lock(:chave, :dia)"),
                           {"chave": CHAVE_TRAVA_POSICAO, "dia": dat_posicao.toordinal()})


def previa_dia(dat_posicao: date, num_ano_exercicio: int, linhas: list,
               seq_fonte_extracao: int | None = None) -> ResultadoPosicao:
    """O que a carga faria, sem gravar."""
    validar_cabecalho(dat_posicao, num_ano_exercicio)
    resultado, _, _ = _planejar(dat_posicao, linhas, seq_fonte_extracao)
    return resultado


def importar_dia(dat_posicao: date, num_ano_exercicio: int, linhas: list,
                 seq_fonte_extracao: int | None = None, commit: bool = True) -> ResultadoPosicao:
    """Carga idempotente das posições de UM dia de uma origem."""
    validar_cabecalho(dat_posicao, num_ano_exercicio)
    if not linhas:
        return ResultadoPosicao()  # lote vazio: sem efeito (nada é inativado)
    travar_dia(dat_posicao)
    resultado, acoes, a_inativar = _planejar(dat_posicao, linhas, seq_fonte_extracao)
    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    for linha, atual in acoes:
        total = (Decimal(linha.val_total) if linha.val_total is not None
                 else Decimal(linha.val_conta_corrente) + Decimal(linha.val_aplicacao))
        valores = {
            "sgl_unidade_gestora": linha.sgl_unidade_gestora or None,
            "nom_conta": linha.nom_conta or None,
            "nom_fonte": linha.nom_fonte or None,
            "val_conta_corrente": Decimal(linha.val_conta_corrente).quantize(Decimal("0.01")),
            "val_aplicacao": Decimal(linha.val_aplicacao).quantize(Decimal("0.01")),
            "val_total": total.quantize(Decimal("0.01")),
            "seq_fonte_extracao": seq_fonte_extracao,
        }
        if atual is None:
            db.session.add(PosicaoContabilConta(
                dat_posicao=dat_posicao, **{c: getattr(linha, c) for c in CHAVE}, **valores,
                ind_status="A", dat_inclusao=hoje, cod_pessoa_inclusao=pessoa))
            continue
        mudou = atual.ind_status != "A" or any(
            getattr(atual, campo) != valor for campo, valor in valores.items())
        for campo, valor in valores.items():
            setattr(atual, campo, valor)
        if mudou:  # regravar o mesmo valor não carimba "alterado"
            atual.ind_status = "A"
            atual.dat_alteracao, atual.cod_pessoa_alteracao = hoje, pessoa
    for posicao in a_inativar:
        posicao.ind_status = "I"
        posicao.dat_alteracao, posicao.cod_pessoa_alteracao = hoje, pessoa
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return resultado


# --------------------------------------------------------------------------
# Consulta
# --------------------------------------------------------------------------

@dataclass
class PaginaPosicao:
    linhas: list
    total: int
    pagina: int
    paginas: int
    totais: dict


def listar(dat_posicao: date, banco: str | None = None, conta: str | None = None,
           situacao: str = "ativo", pagina: int = 1) -> PaginaPosicao:
    p = PosicaoContabilConta
    cond = [p.dat_posicao == dat_posicao]
    if situacao == "ativo":
        cond.append(p.ind_status == "A")
    elif situacao == "inativo":
        cond.append(p.ind_status == "I")
    if banco and banco.strip():
        cond.append(p.cod_banco == banco.strip())
    if conta and conta.strip():
        cond.append(p.num_conta == conta.strip())
    consulta = p.query.filter(and_(*cond))
    agregado = db.session.query(
        func.count(p.seq_posicao_contabil), func.sum(p.val_conta_corrente),
        func.sum(p.val_aplicacao), func.sum(p.val_total)).filter(and_(*cond)).one()
    total = agregado[0] or 0
    totais = {chave: Decimal(str(v or 0)).quantize(Decimal("0.01"))
              for chave, v in zip(("conta_corrente", "aplicacao", "total"), agregado[1:])}
    paginas = max(1, -(-total // POR_PAGINA))
    pagina = min(max(1, pagina or 1), paginas)
    linhas = (consulta.order_by(p.cod_banco, p.num_agencia, p.num_conta, p.cod_fonte,
                                p.cod_unidade_gestora, p.ind_status)
              .offset((pagina - 1) * POR_PAGINA).limit(POR_PAGINA).all())
    return PaginaPosicao(linhas, total, pagina, paginas, totais)
