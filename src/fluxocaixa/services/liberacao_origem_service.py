"""Liberações registradas na origem: confirmação e expiração da remessa
(extracao R44–R45, desembolso R74–R77 e R89–R91; CH-47c e CH-48d).

- A carga do destino `LIBERACAO_ORIGEM` grava cada registro (exercício da
  data, órgão, registro, documento) — sempre, com ou sem remessa.
- O registro fecha a primeira linha da remessa ATIVA do documento que bate
  valor, e fonte e classe quando informadas (`C`). Registro já usado só liga
  a linha que fechou. Confirmação tardia fecha a expirada.
- Ao fim da carga, linha gerada ou baixada de lote aprovado antes de
  hoje − prazo vira expirada (`E`). A expiração só marca: nada é anulado.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from ..auth.contexto import cod_pessoa_atual
from ..extracao.conector import ErroLinha
from ..models.base import db
from ..utils import relogio
from .pagamento_carga_service import _data, _numero_texto, _valor
from .validacao import RegraNegocioError

PARAMETRO_PRAZO = 'PRAZO_REMESSA_DIAS'
PRAZO_PADRAO = 3
PRAZO_MAXIMO = 60
MSG_PRAZO = "O prazo da remessa deve ser um número inteiro de dias, de 0 a 60 (0 = não expira)."
MSG_ORIENTACAO = ("Confira no sistema contábil: se a liberação não foi registrada, anule o documento no lote para "
                  "devolvê-lo à fila.")


def msg_ja_liberado(orgao, documento, registro) -> str:
    return (f"O documento {orgao}/{documento} já tem liberação registrada no sistema contábil (registro {registro}). "
            f"Retire-o do lote antes de aprovar.")


# ------------------------------------------------------------------ prazo


def _linha_prazo():
    from ..models import ParametroDesembolso as P

    return (P.query.filter_by(cod_parametro=PARAMETRO_PRAZO, ind_status='A')
            .filter(P.cod_grupo.is_(None)).order_by(P.seq_parametro_desembolso.desc()).first())


def prazo_dias() -> int:
    """R75: ausente = 3; 0 = não expira."""
    linha = _linha_prazo()
    return PRAZO_PADRAO if linha is None else int(Decimal(linha.val_parametro))


def ler_prazo(texto) -> int:
    texto = str(texto).strip() if texto is not None else ""
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 3 or int(texto) > PRAZO_MAXIMO:
        raise RegraNegocioError(MSG_PRAZO)
    return int(texto)


def definir_prazo(texto) -> int:
    """R75: inativa a linha vigente e insere outra (trilha)."""
    from ..models import ParametroDesembolso as P

    dias = ler_prazo(texto)
    linha = _linha_prazo()
    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    if linha is not None:
        linha.ind_status = 'I'
        linha.dat_alteracao, linha.cod_pessoa_alteracao = hoje, pessoa
    db.session.add(P(cod_parametro=PARAMETRO_PRAZO, cod_grupo=None, val_parametro=Decimal(dias), ind_status='A',
                     dat_inclusao=hoje, cod_pessoa_inclusao=pessoa))
    db.session.commit()
    return dias


# ------------------------------------------------------------------ carga


@dataclass
class _Registro:
    cod_orgao: int
    cod_documento: str
    cod_registro: str
    dat_registro: date
    valor: Decimal
    fonte: str | None
    classe: str | None
    numero: int


def _normalizar(numero: int, linha):
    extra = getattr(linha, 'documento', None) or {}

    def erro(mensagem):
        return ErroLinha(numero=numero, arquivo="liberação da origem", mensagem=mensagem)

    if getattr(linha, 'erro_previo', None):
        return erro(linha.erro_previo)
    orgao_txt = _numero_texto(extra.get('cod_orgao'))
    if not (orgao_txt.isascii() and orgao_txt.isdigit()) or len(orgao_txt) > 9:
        return erro(f"órgão inválido: {orgao_txt[:30] or 'vazio'}")
    documento = _numero_texto(getattr(linha, 'cod_documento', None))
    registro = _numero_texto(extra.get('num_registro_liberacao'))
    for valor, nome in ((documento, "o documento"), (registro, "o número do registro")):
        if not valor:
            return erro(f"informe {nome}")
        if len(valor) > 60:
            return erro(f"{nome[2:]} com mais de 60 caracteres")
    try:
        dia = _data(extra.get('dat_registro_liberacao'))
        valor = _valor(extra.get('val_registro_liberacao'))
    except ValueError as exc:   # revisão B1: a mensagem é do registro, não do pagamento
        return erro(str(exc).replace("do pagamento", "do registro"))
    if dia is None:
        return erro("informe a data do registro")
    fonte = _numero_texto(extra.get('cod_fonte_liberacao')) or None
    classe = _numero_texto(extra.get('cod_classe_prioridade')) or None
    if (fonte and len(fonte) > 20) or (classe and len(classe) > 20):
        return erro("fonte ou classe de prioridade com mais de 20 caracteres")
    return _Registro(int(orgao_txt), documento, registro, dia, valor, fonte, classe, numero)


def _existentes(chaves) -> dict:
    """{(ano, órgão, registro, documento): LiberacaoOrigem} em blocos de 500 (revisão M3)."""
    from sqlalchemy import tuple_

    from ..models import LiberacaoOrigem as O

    chaves = list(chaves)
    saida: dict = {}
    for inicio in range(0, len(chaves), 500):
        for o in O.query.filter(O.ind_status == 'A', tuple_(O.num_ano_exercicio, O.cod_orgao, O.cod_registro,
                                                             O.cod_documento).in_(chaves[inicio:inicio + 500])):
            saida[(o.num_ano_exercicio, o.cod_orgao, o.cod_registro, o.cod_documento)] = o
    return saida


def _registros_usados(chaves) -> set:
    """{(ano, órgão, registro)} que já fecharam linha (um registro não fecha duas)."""
    from sqlalchemy import tuple_

    from ..models import LiberacaoOrigem as O

    chaves = sorted(set(chaves))
    saida: set = set()
    for inicio in range(0, len(chaves), 500):
        saida |= set(db.session.query(O.num_ano_exercicio, O.cod_orgao, O.cod_registro)
                     .filter(O.ind_status == 'A', O.seq_remessa_lote_linha.isnot(None),
                             tuple_(O.num_ano_exercicio, O.cod_orgao, O.cod_registro).in_(chaves[inicio:inicio + 500])))
    return saida


def importar_liberacoes_origem(fonte, linhas, expirar_vencidas: bool = True) -> tuple:
    """(gravadas, erros, avisos). Sem commit: a execução confirma. Casamento e
    expiração rodam na mesma transação, sob a trava do lote. Sem expirar
    quando o conector falhou (revisão M1)."""
    from ..models import LiberacaoOrigem, Orgao
    from .pagamento_service import _trava_do_lote

    erros, avisos, por_chave = [], [], {}
    for numero, linha in enumerate(linhas, start=1):
        dados = _normalizar(numero, linha)
        if isinstance(dados, ErroLinha):
            erros.append(dados)
            continue
        chave = (dados.dat_registro.year, dados.cod_orgao, dados.cod_registro, dados.cod_documento)
        if chave in por_chave:   # extracao R44: linha repetida na carga é erro só dela
            erros.append(ErroLinha(numero=numero, arquivo="liberação da origem", mensagem=(
                f"registro {dados.cod_registro} do documento {dados.cod_orgao}/{dados.cod_documento} repetido "
                f"na carga")))
            continue
        por_chave[chave] = dados
    orgaos = {o for (o,) in db.session.query(Orgao.cod_orgao).filter(
        Orgao.cod_orgao.in_({c[1] for c in por_chave}))} if por_chave else set()
    gravadas = 0
    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    with _trava_do_lote():
        existentes = _existentes(por_chave)
        pendentes = []
        for chave, dados in por_chave.items():
            ano, orgao, registro, documento = chave
            if orgao not in orgaos:
                erros.append(ErroLinha(numero=dados.numero, arquivo="liberação da origem",
                                       mensagem=f"órgão {orgao} não cadastrado"))
                continue
            atual = existentes.get(chave)
            novo = atual is None
            mudou = novo or (Decimal(atual.val_registro), atual.cod_fonte, atual.cod_classe_prioridade,
                             atual.dat_registro) != (dados.valor, dados.fonte, dados.classe, dados.dat_registro)
            if novo:
                atual = LiberacaoOrigem(num_ano_exercicio=ano, cod_orgao=orgao, cod_registro=registro,
                                        cod_documento=documento, ind_status='A', dat_inclusao=hoje,
                                        cod_pessoa_inclusao=pessoa)
                db.session.add(atual)
            elif mudou:
                atual.dat_alteracao, atual.cod_pessoa_alteracao = hoje, pessoa
                if atual.ind_desconsiderado == 'S':   # extracao R45: a marca fica; avisa
                    avisos.append(ErroLinha(numero=dados.numero, arquivo="liberação da origem", aviso=True, mensagem=(
                        f"registro {registro} do documento {orgao}/{documento} mudou depois de desconsiderado: "
                        "confira no sistema contábil")))
                elif atual.seq_remessa_lote_linha is not None:   # revisão M4: confirmado não se desfaz sozinho
                    avisos.append(ErroLinha(numero=dados.numero, arquivo="liberação da origem", aviso=True, mensagem=(
                        f"registro {registro} do documento {orgao}/{documento} mudou depois da confirmação da "
                        "remessa: confira no sistema contábil")))
            atual.dat_registro, atual.val_registro = dados.dat_registro, dados.valor
            atual.cod_fonte, atual.cod_classe_prioridade = dados.fonte, dados.classe
            atual.seq_fonte_extracao = fonte.seq_fonte_extracao
            gravadas += 1
            # R91: o desconsiderado não confirma remessa
            if atual.seq_remessa_lote_linha is None and atual.ind_desconsiderado != 'S':
                pendentes.append((atual, dados, mudou))
        db.session.flush()
        if pendentes:
            usados = _registros_usados((o.num_ano_exercicio, o.cod_orgao, o.cod_registro) for o, _d, _m in pendentes)
            linhas_por_doc = _linhas_dos_documentos({(o.cod_orgao, o.cod_documento) for o, _d, _m in pendentes})
            for origem, dados, mudou in sorted(pendentes, key=lambda g: (g[0].cod_registro, g[0].cod_orgao,
                                                                         g[0].cod_documento)):
                linhas_doc = linhas_por_doc.get((origem.cod_orgao, origem.cod_documento), [])
                if not _casar(origem, linhas_doc, usados) and mudou:   # revisão B3: avisa só o novo ou alterado
                    avisos.append(ErroLinha(numero=dados.numero, arquivo="liberação da origem", aviso=True, mensagem=(
                        f"registro {origem.cod_registro} do documento {origem.cod_orgao}/{origem.cod_documento} sem "
                        "remessa correspondente (valor, fonte ou classe diferentes, ou liberação feita por fora)")))
            db.session.flush()
        if expirar_vencidas:
            expirar(hoje)
    return gravadas, erros, avisos


# ------------------------------------------------------------------ casamento (R74)


def _linhas_dos_documentos(chaves) -> dict:
    """{(órgão, documento): [linhas da remessa ATIVA que ligam um item vivo dele]}, pela ordem."""
    from sqlalchemy import tuple_

    from ..models import LoteDocumentoItem as I
    from ..models import RemessaLote, RemessaLoteLinha, RemessaLoteLinhaItem

    chaves = sorted(chaves)
    saida: dict = {}
    for inicio in range(0, len(chaves), 500):
        consulta = (db.session.query(I.cod_orgao, I.cod_documento, RemessaLoteLinha)
                    .join(RemessaLoteLinhaItem, RemessaLoteLinhaItem.seq_lote_documento_item == I.seq_lote_documento_item)
                    .join(RemessaLoteLinha,
                          RemessaLoteLinha.seq_remessa_lote_linha == RemessaLoteLinhaItem.seq_remessa_lote_linha)
                    .join(RemessaLote, RemessaLote.seq_remessa_lote == RemessaLoteLinha.seq_remessa_lote)
                    .filter(RemessaLote.ind_status == 'A', I.ind_vivo == 'S',
                            tuple_(I.cod_orgao, I.cod_documento).in_(chaves[inicio:inicio + 500]))
                    .order_by(RemessaLoteLinha.num_ordem))
        for orgao, documento, linha in consulta:
            saida.setdefault((orgao, documento), []).append(linha)
    return saida


def _bate(linha, origem) -> bool:
    campos = json.loads(linha.json_campos)
    if Decimal(linha.val_linha) != Decimal(origem.val_registro):
        return False
    for campo, informado in (('fonte', origem.cod_fonte), ('classe_prioridade', origem.cod_classe_prioridade)):
        if informado is not None and campo in campos and campos[campo] != informado:
            return False
    return True


def _casar(origem, linhas: list, usados: set) -> bool:
    """Fecha ou liga a linha da remessa do documento; False sem correspondente.
    `usados` = registros que já fecharam linha, atualizado aqui."""
    chave_registro = (origem.num_ano_exercicio, origem.cod_orgao, origem.cod_registro)
    # agrupado: as demais linhas do registro se ligam à que fechou (mesmo
    # número e mesmo exercício — revisão B2)
    ja_fechada = next((l for l in linhas if l.cod_registro_origem == origem.cod_registro
                       and l.dat_registro_origem is not None
                       and l.dat_registro_origem.year == origem.num_ano_exercicio), None)
    if ja_fechada is not None:
        origem.seq_remessa_lote_linha = ja_fechada.seq_remessa_lote_linha
        usados.add(chave_registro)
        return True
    if chave_registro in usados:
        return False   # um registro não fecha duas linhas
    for linha in linhas:
        if linha.cod_situacao in ('G', 'X', 'E') and linha.cod_registro_origem is None and _bate(linha, origem):
            linha.cod_situacao = 'C'
            linha.cod_registro_origem, linha.dat_registro_origem = origem.cod_registro, origem.dat_registro
            linha.dat_confirmacao = relogio.agora()
            origem.seq_remessa_lote_linha = linha.seq_remessa_lote_linha
            usados.add(chave_registro)
            return True
    return False


# ------------------------------------------------------------------ expiração (R75)


def expirar(hoje: date) -> int:
    """Linha G/X de remessa ativa de lote liberado aprovado antes de hoje − prazo → E."""
    from ..models import LoteDocumento, RemessaLote, RemessaLoteLinha
    from ..models.lote_documento import LIBERADO

    prazo = prazo_dias()
    if prazo == 0:
        return 0
    corte = datetime.combine(hoje - timedelta(days=prazo), datetime.min.time())
    linhas = (RemessaLoteLinha.query
              .join(RemessaLote, RemessaLote.seq_remessa_lote == RemessaLoteLinha.seq_remessa_lote)
              .join(LoteDocumento, LoteDocumento.seq_lote_documento == RemessaLote.seq_lote_documento)
              .filter(RemessaLote.ind_status == 'A', LoteDocumento.cod_situacao == LIBERADO,
                      LoteDocumento.ind_status == 'A', LoteDocumento.dat_aprovacao < corte,
                      RemessaLoteLinha.cod_situacao.in_(('G', 'X'))).all())
    for linha in linhas:
        linha.cod_situacao = 'E'
        linha.dat_expiracao = hoje
    return len(linhas)


# ------------------------------------------------------------------ aprovação e avisos (R76, R77)


def registros_por_fora(chaves, ano: int) -> dict:
    """{(órgão, documento): registro} sem ligação a remessa, no exercício."""
    from sqlalchemy import tuple_

    from ..models import LiberacaoOrigem as O

    chaves = list(chaves)
    saida: dict = {}
    for inicio in range(0, len(chaves), 500):
        for o in (O.query.filter(O.ind_status == 'A', O.num_ano_exercicio == ano, O.seq_remessa_lote_linha.is_(None),
                                 O.ind_desconsiderado == 'N',   # R91: o desconsiderado não barra a aprovação
                                 tuple_(O.cod_orgao, O.cod_documento).in_(chaves[inicio:inicio + 500]))
                  .order_by(O.cod_registro)):
            saida.setdefault((o.cod_orgao, o.cod_documento), o.cod_registro)
    return saida


def expirados(chaves) -> dict:
    """{(órgão, documento): lote} dos itens vivos com linha expirada na remessa ativa (R77)."""
    from sqlalchemy import tuple_

    from ..models import LoteDocumentoItem as I
    from ..models import RemessaLote, RemessaLoteLinha, RemessaLoteLinhaItem

    chaves = list(chaves)
    saida: dict = {}
    for inicio in range(0, len(chaves), 500):
        consulta = (db.session.query(I.cod_orgao, I.cod_documento, I.seq_lote_documento)
                    .join(RemessaLoteLinhaItem, RemessaLoteLinhaItem.seq_lote_documento_item == I.seq_lote_documento_item)
                    .join(RemessaLoteLinha,
                          RemessaLoteLinha.seq_remessa_lote_linha == RemessaLoteLinhaItem.seq_remessa_lote_linha)
                    .join(RemessaLote, RemessaLote.seq_remessa_lote == RemessaLoteLinha.seq_remessa_lote)
                    .filter(I.ind_vivo == 'S', RemessaLote.ind_status == 'A', RemessaLoteLinha.cod_situacao == 'E',
                            tuple_(I.cod_orgao, I.cod_documento).in_(chaves[inicio:inicio + 500])))
        for orgao, documento, lote in consulta:
            saida[(orgao, documento)] = lote
    return saida


# ------------------------------------------------------------------ duplicidades e desconsiderar (CH-48d)

MSG_NAO_ENCONTRADO = "Registro não encontrado."
MAX_JUSTIFICATIVA = 500


def msg_ligado(registro, lote) -> str:
    return f"O registro {registro} está ligado à remessa do lote {lote}: para desfazer, anule o documento no lote."


def msg_ja_desconsiderado(registro) -> str:
    return f"O registro {registro} já está desconsiderado."


def msg_nao_desconsiderado(registro) -> str:
    return f"O registro {registro} não está desconsiderado."


def msg_desconsiderado(registro, orgao, documento) -> str:
    return f"Registro {registro} desconsiderado: o documento {orgao}/{documento} pode voltar a ser aprovado."


def _compativel(a, b) -> bool:
    """Campo não informado casa com qualquer valor."""
    return a is None or b is None or a == b


def candidatos_duplicidade(registros: list) -> list:
    """R89 (pura): [(órgão, documento, [registros])] com dois ou mais registros
    de números diferentes compatíveis em fonte e classe."""
    por_documento: dict = {}
    for r in registros:
        por_documento.setdefault((r.cod_orgao, r.cod_documento), []).append(r)
    saida = []
    for chave in sorted(por_documento):
        lista = por_documento[chave]
        envolvidos = set()
        for i, a in enumerate(lista):
            for b in lista[i + 1:]:
                if (a.cod_registro != b.cod_registro and _compativel(a.cod_fonte, b.cod_fonte)
                        and _compativel(a.cod_classe_prioridade, b.cod_classe_prioridade)):
                    envolvidos.update((id(a), id(b)))
        if envolvidos:
            saida.append((chave[0], chave[1], [r for r in lista if id(r) in envolvidos]))
    return saida


def _registros_do_ano(ano: int, desconsiderados: bool = False) -> list:
    from ..models import LiberacaoOrigem as O

    return (O.query.filter(O.ind_status == 'A', O.num_ano_exercicio == ano,
                           O.ind_desconsiderado == ('S' if desconsiderados else 'N'))
            .order_by(O.cod_orgao, O.cod_documento, O.cod_registro).all())


def _com_mais_de_um_registro(ano: int) -> list:
    """Registros ativos e considerados dos documentos com dois ou mais no
    exercício — pré-filtro em SQL (revisão M3 da 48d)."""
    from sqlalchemy import func, tuple_

    from ..models import LiberacaoOrigem as O

    filtros = (O.ind_status == 'A', O.num_ano_exercicio == ano, O.ind_desconsiderado == 'N')
    chaves = (db.session.query(O.cod_orgao, O.cod_documento).filter(*filtros)
              .group_by(O.cod_orgao, O.cod_documento).having(func.count() > 1).all())
    saida = []
    for inicio in range(0, len(chaves), 500):
        saida += (O.query.filter(*filtros, tuple_(O.cod_orgao, O.cod_documento).in_(chaves[inicio:inicio + 500]))
                  .order_by(O.cod_orgao, O.cod_documento, O.cod_registro).all())
    return saida


def _lote_da_linha(seqs) -> dict:
    from ..models import RemessaLoteLinha

    seqs = sorted({s for s in seqs if s is not None})
    saida: dict = {}
    for inicio in range(0, len(seqs), 500):   # revisão M3: em blocos
        saida.update(db.session.query(RemessaLoteLinha.seq_remessa_lote_linha, RemessaLoteLinha.seq_lote_documento)
                     .filter(RemessaLoteLinha.seq_remessa_lote_linha.in_(seqs[inicio:inicio + 500])))
    return saida


def contar_duplicidades(ano: int) -> int:
    return len(candidatos_duplicidade(_com_mais_de_um_registro(ano)))


def registros(ano: int):
    """R89: candidatos a duplicidade, registros sem remessa e desconsiderados."""
    from types import SimpleNamespace

    ativos = _registros_do_ano(ano)
    candidatos = candidatos_duplicidade(_com_mais_de_um_registro(ano))
    lotes = _lote_da_linha(r.seq_remessa_lote_linha for _o, _d, lista in candidatos for r in lista)
    duplicidades = []
    for orgao, documento, lista in candidatos:
        valores = {Decimal(r.val_registro) for r in lista}
        duplicidades.append(SimpleNamespace(
            cod_orgao=orgao, cod_documento=documento, registros=lista, quantidade=len(lista),
            total=sum((Decimal(r.val_registro) for r in lista), Decimal(0)), mesmo_valor=len(valores) == 1,
            pelo_modulo=any(r.seq_remessa_lote_linha is not None for r in lista)))
    from .lote_documento_service import _nome_pessoa

    desconsiderados = _registros_do_ano(ano, desconsiderados=True)
    pessoas = {p: _nome_pessoa(p) for p in {r.cod_pessoa_desconsiderado for r in desconsiderados} if p}
    return SimpleNamespace(ano=ano, duplicidades=duplicidades, lotes=lotes, pessoas=pessoas,
                           sem_remessa=[r for r in ativos if r.seq_remessa_lote_linha is None],
                           desconsiderados=desconsiderados)


def _registro_para_mudar(seq):
    from ..models import LiberacaoOrigem

    registro = None
    if isinstance(seq, int) and 0 < seq <= 2 ** 31 - 1:
        registro = (db.session.query(LiberacaoOrigem).filter_by(seq_liberacao_origem=seq, ind_status='A')
                    .with_for_update().first())
    if registro is None:
        raise RegraNegocioError(MSG_NAO_ENCONTRADO)
    return registro


def _ligacao_viva(seq_linha: int) -> bool:
    """A linha ainda cobre documento vivo (revisão M1 da 48d): ligado a linha cujo
    documento foi anulado no lote não tem outra saída e pode ser desconsiderado."""
    from ..models import LoteDocumentoItem as I
    from ..models import RemessaLoteLinhaItem

    return (db.session.query(RemessaLoteLinhaItem.seq_remessa_lote_linha_item)
            .join(I, I.seq_lote_documento_item == RemessaLoteLinhaItem.seq_lote_documento_item)
            .filter(RemessaLoteLinhaItem.seq_remessa_lote_linha == seq_linha, I.ind_vivo == 'S').first()
            is not None)


def desconsiderar(seq: int, justificativa):
    """R90: marca o registro sem remessa como estornado, sob a trava do lote."""
    from .lote_documento_service import _gravar, _justificativa, _texto_livre

    texto = _texto_livre(justificativa)

    def operacao():
        registro = _registro_para_mudar(seq)
        if registro.seq_remessa_lote_linha is not None and _ligacao_viva(registro.seq_remessa_lote_linha):
            lote = _lote_da_linha([registro.seq_remessa_lote_linha]).get(registro.seq_remessa_lote_linha)
            raise RegraNegocioError(msg_ligado(registro.cod_registro, lote))
        if registro.ind_desconsiderado == 'S':
            raise RegraNegocioError(msg_ja_desconsiderado(registro.cod_registro))
        motivo = _justificativa(texto)
        pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
        registro.ind_desconsiderado = 'S'
        registro.dsc_justificativa_desconsiderado = motivo
        registro.dat_desconsiderado, registro.cod_pessoa_desconsiderado = hoje, pessoa
        registro.dat_alteracao, registro.cod_pessoa_alteracao = hoje, pessoa
        return registro

    return _gravar([], operacao)


def considerar(seq: int):
    """R90: desfaz a marca (a trilha fica na alteração)."""
    from .lote_documento_service import _gravar

    def operacao():
        registro = _registro_para_mudar(seq)
        if registro.ind_desconsiderado != 'S':
            raise RegraNegocioError(msg_nao_desconsiderado(registro.cod_registro))
        pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
        registro.ind_desconsiderado = 'N'
        registro.dat_alteracao, registro.cod_pessoa_alteracao = hoje, pessoa
        return registro

    return _gravar([], operacao)
