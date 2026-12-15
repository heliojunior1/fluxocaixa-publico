"""Posição diária de documentos a pagar (desembolso R27–R29, CH-44a).

Porte da implementação de referência, no molde de `posicao_contabil_service.importar_dia`, com três
diferenças deliberadas (design D2):

- posição VAZIA é válida: grava o cabeçalho zerado e inativa os ativos da
  data (a fila é um retrato; não reaproveita a posição anterior);
- órgão inexistente ou chave repetida recusa o LOTE inteiro (nada grava);
- documento sem data de programação fica FORA e é contado no cabeçalho.

Fonte, natureza, credor e conta pagadora ficam em texto; a fonte é resolvida
para o cadastro na CH-45. A classificação é gravada na linha pela
primeira regra vigente (44b, `classificacao_obrigacao_service`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..utils import relogio
from .posicao_contabil_service import (
    DIGITOS_INTEIROS, MSG_ANO_DIFERENTE, MSG_ANO_OBRIGATORIO, MSG_DATA_FUTURA, MSG_DATA_OBRIGATORIA,
    msg_duplicada, msg_tamanho,
)
from .validacao import RegraNegocioError

CHAVE_TRAVA_DOCUMENTO = 0x464C44  # "FLD"

MSG_DOCUMENTO = "O código do documento é obrigatório."
MSG_ORGAO = "O código do órgão é obrigatório."
MSG_EMISSAO = "A data de emissão do documento é obrigatória."
MSG_VALOR = "O valor do documento é obrigatório."
MSG_SITUACAO = "A situação do documento deve ser D (disponível) ou E (erro)."
MSG_EMISSAO_POSTERIOR = "A data de emissão do documento não pode ser posterior à data da posição."
MSG_COMPETENCIA = "A competência do documento deve ter ano e mês (1 a 12)."
MSG_NATUREZA = "O código da natureza deve ter dígitos."
MSG_RESTOS = "O indicador de restos a pagar deve ser S ou N."
AVISO_SEM_CONTA_UNICA = ("Nenhuma conta ativa do tipo Conta Única: nenhum documento foi marcado como "
                         "de outra conta pagadora.")

# campo → (rótulo, tamanho)
TAMANHOS = {
    "cod_documento": ("O código do documento", 60), "cod_fonte": ("O código da fonte", 20),
    "cod_natureza": ("O código da natureza", 20), "cod_credor": ("O código do credor", 20),
    "cod_complemento": ("O complemento do item", 60), "nom_credor": ("O nome do credor", 150),
    "dsc_item": ("A descrição do item", 255), "cod_classe_prioridade": ("A classe de prioridade", 20),
    "cod_tipo_documento": ("O tipo do documento", 10), "cod_banco": ("O código do banco", 10),
    "num_agencia": ("O código da agência", 20), "num_conta": ("O número da conta", 30),
}
CHAVE = ("cod_orgao", "cod_documento", "cod_fonte", "cod_natureza", "cod_credor", "cod_complemento")


def msg_orgao_inexistente(codigo, chave: str) -> str:
    return f"O órgão {codigo} não existe no cadastro (linha {chave})."


@dataclass
class LinhaDocumento:
    """Valores crus da origem; o serviço converte e valida."""
    cod_orgao: object = None
    cod_documento: object = None
    cod_fonte: object = None
    cod_natureza: object = None
    cod_credor: object = None
    cod_complemento: object = None
    nom_credor: object = None
    dsc_item: object = None
    dat_emissao: object = None
    dat_programacao: object = None
    num_ano_competencia: object = None
    num_mes_competencia: object = None
    cod_classe_prioridade: object = None
    cod_situacao: object = None
    ind_restos_a_pagar: object = None
    cod_tipo_documento: object = None
    val_documento: object = None
    val_retencao: object = None
    cod_banco: object = None
    num_agencia: object = None
    num_conta: object = None
    numero: int | None = None
    erro_previo: str | None = None


@dataclass
class ResultadoDocumentos:
    incluidos: int = 0
    atualizados: int = 0
    reativados: int = 0
    inativados: int = 0
    com_erro: int = 0
    sem_programacao: int = 0
    outra_conta: int = 0
    nao_classificadas: int = 0
    detalhe_erros: list = field(default_factory=list)   # [{linha, chave, mensagem}]
    avisos: list = field(default_factory=list)

    @property
    def gravados(self) -> int:
        return self.incluidos + self.atualizados + self.reativados


# ------------------------------------------------------------------ conversões

def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _orgao(valor):
    """Código do órgão como inteiro: aceita '00974402', 974401.0, Decimal com
    escala ('974401.00', '974401,0'); o que não for inteiro fica em texto
    (inexistente → recusa o lote)."""
    texto = _texto(valor).replace(",", ".")
    try:
        numero = Decimal(texto)
    except (InvalidOperation, ValueError):
        return texto
    if numero.is_finite() and numero == numero.to_integral_value() and 0 <= numero < 10 ** 9:
        return int(numero)
    return texto


def _data(valor):
    from .staging_service import _como_data

    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    try:
        return _como_data(valor)
    except (TypeError, ValueError, RegraNegocioError):
        return "invalida"


def _decimal(valor):
    if valor is None or str(valor).strip() == "":
        return None
    try:
        numero = Decimal(str(valor).strip())
    except (InvalidOperation, ValueError):
        return "invalido"
    return numero if numero.is_finite() else "invalido"


def _erro_valor(valor: Decimal, rotulo: str) -> str | None:
    """16 dígitos inteiros e 2 casas (a mesma regra da posição contábil)."""
    from .posicao_contabil_service import _validar_valor

    return _validar_valor(valor, rotulo)


def _so_digitos(texto: str) -> str:
    return "".join(ch for ch in texto if ch.isascii() and ch.isdigit())


def _norm_conta(valor) -> str:
    from .processamento_service import _norm

    return _norm(valor)


@dataclass
class _Normal:
    """Linha convertida e validada (`erro` preenchido quando inválida)."""
    chave: tuple
    valores: dict
    erro: str | None = None
    numero: int | None = None


def _normalizar(linha: LinhaDocumento, dat_posicao: date) -> _Normal:
    textos = {c: _texto(getattr(linha, c)) for c in TAMANHOS}
    natureza_crua = textos["cod_natureza"]
    textos["cod_natureza"] = _so_digitos(natureza_crua)
    orgao_txt = _texto(linha.cod_orgao)
    orgao = _orgao(linha.cod_orgao)
    chave = (orgao, textos["cod_documento"], textos["cod_fonte"], textos["cod_natureza"],
             textos["cod_credor"], textos["cod_complemento"])
    normal = _Normal(chave, {})

    def erro(mensagem):
        normal.erro = normal.erro or mensagem
        return normal

    if linha.erro_previo:
        return erro(linha.erro_previo)
    if not orgao_txt:
        return erro(MSG_ORGAO)
    if not textos["cod_documento"]:
        return erro(MSG_DOCUMENTO)
    for campo, (rotulo, maximo) in TAMANHOS.items():
        if len(textos[campo]) > maximo:
            return erro(msg_tamanho(rotulo, maximo))
    if natureza_crua and not textos["cod_natureza"]:
        return erro(MSG_NATUREZA)   # sem dígitos: duas linhas distintas colidiriam na chave
    emissao, programacao = _data(linha.dat_emissao), _data(linha.dat_programacao)
    if emissao is None:
        return erro(MSG_EMISSAO)
    if emissao == "invalida":
        return erro(f"Data de emissão inválida: {_texto(linha.dat_emissao)}.")
    if programacao == "invalida":
        return erro(f"Data de programação inválida: {_texto(linha.dat_programacao)}.")
    if emissao > dat_posicao:
        return erro(MSG_EMISSAO_POSTERIOR)
    valor, retencao = _decimal(linha.val_documento), _decimal(linha.val_retencao)
    if valor is None:
        return erro(MSG_VALOR)
    for numero, rotulo in ((valor, "O valor do documento"), (retencao, "O valor da retenção")):
        if numero == "invalido":
            return erro(f"{rotulo} é inválido.")
        if numero is not None:
            problema = _erro_valor(numero, rotulo)
            if problema:
                return erro(problema)
    situacao = _texto(linha.cod_situacao).upper() or "D"
    if situacao not in ("D", "E"):
        return erro(MSG_SITUACAO)
    ano_txt, mes_txt = _texto(linha.num_ano_competencia), _texto(linha.num_mes_competencia)
    ano, mes = _orgao(ano_txt), _orgao(mes_txt)   # mesma conversão de inteiro com escala (revisão R4)
    ano = ano if isinstance(ano, int) else None
    mes = mes if isinstance(mes, int) else None
    if (ano_txt or mes_txt) and not (ano and mes and 1 <= mes <= 12 and 1900 <= ano <= 9999):
        return erro(MSG_COMPETENCIA)
    restos = _texto(linha.ind_restos_a_pagar).upper()
    if restos not in ("", "S", "N", "SIM", "NAO", "NÃO", "1", "2", "TRUE", "FALSE"):
        return erro(MSG_RESTOS)
    normal.valores = {
        **{c: textos[c] for c in ("cod_documento", "cod_fonte", "cod_natureza", "cod_credor", "cod_complemento")},
        "nom_credor": textos["nom_credor"] or None, "dsc_item": textos["dsc_item"] or None,
        "cod_classe_prioridade": textos["cod_classe_prioridade"] or None,
        "cod_tipo_documento": textos["cod_tipo_documento"] or None,
        "cod_banco": textos["cod_banco"] or None, "num_agencia": textos["num_agencia"] or None,
        "num_conta": textos["num_conta"] or None,
        "dat_emissao": emissao, "dat_programacao": programacao,
        "num_ano_competencia": ano if ano_txt else None, "num_mes_competencia": mes if mes_txt else None,
        # restos a pagar: S/N, ou o identificador de exercício da fonte (1 exercício, 2 restos)
        "cod_situacao": situacao, "ind_restos_a_pagar": 'S' if restos in ('S', 'SIM', '2', 'TRUE') else 'N',
        "val_documento": valor.quantize(Decimal("0.01")),
        "val_retencao": (retencao if retencao is not None else Decimal(0)).quantize(Decimal("0.01")),
    }
    return normal


def chave_legivel(chave: tuple) -> str:
    return "/".join(str(parte) for parte in chave if parte != "") or "?"


def validar_cabecalho(dat_posicao, num_ano_exercicio) -> None:
    if dat_posicao is None:
        raise RegraNegocioError(MSG_DATA_OBRIGATORIA)
    if num_ano_exercicio is None:
        raise RegraNegocioError(MSG_ANO_OBRIGATORIO)
    if num_ano_exercicio != dat_posicao.year:
        raise RegraNegocioError(MSG_ANO_DIFERENTE)
    if dat_posicao > relogio.hoje():
        raise RegraNegocioError(MSG_DATA_FUTURA)


def travar_dia(dat_posicao: date) -> None:
    from sqlalchemy import text

    from .exercicio_service import _usa_trava

    if _usa_trava():
        db.session.execute(text("SELECT pg_advisory_xact_lock(:chave, :dia)"),
                           {"chave": CHAVE_TRAVA_DOCUMENTO, "dia": dat_posicao.toordinal()})


def _conta_unica():
    """Chave (agência, conta) normalizada da única Conta Única ativa; None sem
    (ou com mais de uma — ambígua: ninguém é marcado)."""
    from .classificacao_conta_service import contas_ativas_do_tipo

    contas = contas_ativas_do_tipo("CONTA_UNICA")
    if len(contas) != 1:
        return None
    return _norm_conta(contas[0].num_agencia), _norm_conta(contas[0].num_conta)


def importar_posicao(dat_posicao: date, linhas: list, seq_fonte_extracao: int | None = None,
                     commit: bool = True) -> ResultadoDocumentos:
    """Carga idempotente da posição de UMA data (design D2). Recusa do lote →
    `RegraNegocioError` sem nada gravado."""
    from ..models import Orgao
    from ..models.documento_pagar import DocumentoPagar, PosicaoDocumento

    validar_cabecalho(dat_posicao, dat_posicao.year if dat_posicao else None)
    resultado = ResultadoDocumentos()
    normais, importadas, soma_importada = [], 0, Decimal(0)
    for linha in linhas:
        if linha.erro_previo is None and _data(linha.dat_programacao) is None:
            resultado.sem_programacao += 1   # fora da fila: não protege nem conta como importada
            continue
        normal = _normalizar(linha, dat_posicao)
        normal.numero = linha.numero
        normais.append(normal)
        importadas += 1
        valor = _decimal(linha.val_documento)
        if isinstance(valor, Decimal) and abs(valor).adjusted() < DIGITOS_INTEIROS:
            soma_importada += valor
    # --- validações de LOTE: nada grava se falhar
    contagem: dict = {}
    for normal in normais:
        contagem[normal.chave] = contagem.get(normal.chave, 0) + 1
    for normal in normais:
        if contagem[normal.chave] > 1:
            raise RegraNegocioError(msg_duplicada(chave_legivel(normal.chave)))
    orgaos = {c for (c,) in db.session.query(Orgao.cod_orgao)}
    for normal in normais:
        codigo = normal.chave[0]
        if codigo != "" and (not isinstance(codigo, int) or codigo not in orgaos):
            raise RegraNegocioError(msg_orgao_inexistente(codigo, chave_legivel(normal.chave)))
    # --- gravação
    travar_dia(dat_posicao)
    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    from .classificacao_obrigacao_service import classificar, regras_em_ordem

    regras = regras_em_ordem()   # uma leitura por importação (desembolso R31)
    conta_unica = _conta_unica()
    if conta_unica is None:
        resultado.avisos.append(AVISO_SEM_CONTA_UNICA)
    existentes = {tuple(getattr(d, c) for c in CHAVE): d
                  for d in DocumentoPagar.query.filter(DocumentoPagar.dat_posicao == dat_posicao)}
    chaves_do_lote = {n.chave for n in normais}
    for normal in normais:
        if normal.erro:
            resultado.com_erro += 1
            resultado.detalhe_erros.append({"linha": normal.numero, "chave": chave_legivel(normal.chave),
                                            "mensagem": normal.erro})
            continue
        valores = dict(normal.valores)
        # agência comparada só quando informada; o banco não entra (design D2)
        outra = bool(conta_unica and valores["num_conta"] and (
            _norm_conta(valores["num_conta"]) != conta_unica[1]
            or (valores["num_agencia"] and _norm_conta(valores["num_agencia"]) != conta_unica[0])))
        valores["ind_outra_conta"] = 'S' if outra else 'N'
        # classificação gravada na linha: reimportar a data reclassifica; outras datas não mudam
        classe = classificar(valores["cod_natureza"], valores["cod_classe_prioridade"], dat_posicao, regras)
        valores.update(seq_regra_classificacao=classe.seq_regra, cod_tipo_obrigacao=classe.tipo,
                       dsc_classe_obrigacao=classe.classe)
        resultado.nao_classificadas += classe.seq_regra is None
        resultado.outra_conta += outra
        valores["seq_fonte_extracao"] = seq_fonte_extracao
        atual = existentes.get(normal.chave)
        if atual is None:
            db.session.add(DocumentoPagar(dat_posicao=dat_posicao, num_ano_exercicio=dat_posicao.year,
                                          cod_orgao=normal.chave[0], **valores, ind_status='A',
                                          dat_inclusao=hoje, cod_pessoa_inclusao=pessoa))
            resultado.incluidos += 1
            continue
        if atual.ind_status == 'A':
            resultado.atualizados += 1
        else:
            resultado.reativados += 1
        mudou = atual.ind_status != 'A' or any(getattr(atual, c) != v for c, v in valores.items())
        for campo, valor in valores.items():
            setattr(atual, campo, valor)
        if mudou:
            atual.ind_status = 'A'
            atual.dat_alteracao, atual.cod_pessoa_alteracao = hoje, pessoa
    for chave, documento in existentes.items():
        if documento.ind_status == 'A' and chave not in chaves_do_lote:
            documento.ind_status = 'I'
            documento.dat_alteracao, documento.cod_pessoa_alteracao = hoje, pessoa
            resultado.inativados += 1
    db.session.flush()
    from sqlalchemy import func

    qtd_ativa, val_ativa = (db.session.query(func.count(DocumentoPagar.seq_documento_pagar),
                                             func.coalesce(func.sum(DocumentoPagar.val_documento), 0))
                            .filter(DocumentoPagar.dat_posicao == dat_posicao, DocumentoPagar.ind_status == 'A')
                            .one())
    cabecalho = PosicaoDocumento.query.filter_by(dat_posicao=dat_posicao).first()
    numeros = {"num_ano_exercicio": dat_posicao.year, "qtd_importada": importadas,
               "val_importada": soma_importada.quantize(Decimal("0.01")), "qtd_ativa": qtd_ativa,
               "val_ativa": Decimal(str(val_ativa)).quantize(Decimal("0.01")),
               "qtd_sem_programacao": resultado.sem_programacao, "seq_fonte_extracao": seq_fonte_extracao}
    if cabecalho is None:
        db.session.add(PosicaoDocumento(dat_posicao=dat_posicao, **numeros, ind_status='A', dat_inclusao=hoje,
                                        cod_pessoa_inclusao=pessoa))
    else:
        for campo, valor in numeros.items():
            setattr(cabecalho, campo, valor)
        cabecalho.ind_status = 'A'
        cabecalho.dat_alteracao, cabecalho.cod_pessoa_alteracao = hoje, pessoa
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return resultado


def ultima_posicao(ate: date | None = None, seq_fonte_extracao: int | None = None) -> date | None:
    """Data do último cabeçalho (posição vazia conta) até a data."""
    from sqlalchemy import func

    from ..models.documento_pagar import PosicaoDocumento

    consulta = db.session.query(func.max(PosicaoDocumento.dat_posicao)).filter(PosicaoDocumento.ind_status == 'A')
    if ate is not None:
        consulta = consulta.filter(PosicaoDocumento.dat_posicao <= ate)
    if seq_fonte_extracao is not None:
        consulta = consulta.filter(PosicaoDocumento.seq_fonte_extracao == seq_fonte_extracao)
    valor = consulta.scalar()
    if isinstance(valor, str):
        valor = date.fromisoformat(valor[:10])
    return valor
