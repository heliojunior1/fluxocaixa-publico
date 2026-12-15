"""Anulação de documento (extracao-configuravel R31, automacao-lancamentos R54,
porte da referência).

Uma fonte de destino ANULACAO traz, por linha, o documento anulado, o
documento de anulação e a data de cancelamento. Cada anulação é REGISTRADA por
chave (sistema de origem da fonte, exercício, documento) — idempotente — e os
lançamentos automáticos desse documento são MARCADOS (documento de anulação e
data de cancelamento), sem apagar nem mudar o valor, só onde ainda não havia
marca. Como o registro sobrevive à reextração da staging, o lançamento refeito
depois nasce marcado (ver `processamento_service`).
"""
from ..extracao.conector import ErroLinha
from ..models.anulacao_documento import AnulacaoDocumento
from ..models.base import db
from ..models.etl_staging import EtlStaging
from ..models.extracao import FonteExtracao
from ..models.lancamento import Movimento
from ..auth.contexto import cod_pessoa_atual
from .validacao import RegraNegocioError

CAMPOS_OBRIGATORIOS = ("Cada anulação precisa do documento, do documento de anulação e da "
                       "data de cancelamento.")
LIMITE_DOCUMENTO = 60  # tamanho das colunas (o PostgreSQL recusaria o lote inteiro)


def _texto(valor) -> str | None:
    texto = str(valor).strip() if valor is not None else ""
    return None if texto in ("", "None") else texto


def _marcar(seq_sistema: int, ano: int, documento: str, anulacao: str, data) -> int:
    """Marca os automáticos do documento no escopo, só os ainda sem marca."""
    from .dominio_lancamento import ORIGEM_AUTOMATICO, resolver_origem

    linhas = (db.session.query(EtlStaging.seq_etl_staging)
              .join(FonteExtracao,
                    FonteExtracao.seq_fonte_extracao == EtlStaging.seq_fonte_extracao)
              .filter(FonteExtracao.seq_sistema_origem == seq_sistema,
                      EtlStaging.num_ano_exercicio == ano,
                      EtlStaging.cod_documento == documento))
    return (Movimento.query
            .filter(Movimento.seq_etl_staging.in_(linhas.scalar_subquery()),
                    Movimento.cod_origem_lancamento
                    == resolver_origem(ORIGEM_AUTOMATICO).cod_origem_lancamento,
                    Movimento.dat_cancelamento.is_(None))
            .update({Movimento.cod_documento_anulacao: anulacao,
                     Movimento.dat_cancelamento: data}, synchronize_session=False))


def registrar_anulacoes(fonte, linhas) -> tuple[int, int, int, list, list]:
    """`(registradas, marcados, processadas, erros, avisos)` — erros e avisos
    como `ErroLinha`; `processadas` conta as linhas válidas tratadas (inclusive
    as já registradas). Exercício fechado: linha descartada com aviso."""
    from . import exercicio_service
    from .staging_service import _como_data

    validas, erros = [], []
    for n, linha in enumerate(linhas, start=1):
        documento = _texto(getattr(linha, "cod_documento", None))
        anulacao = _texto(getattr(linha, "cod_documento_anulacao", None))
        try:
            data = _como_data(getattr(linha, "dat_cancelamento", None))
        except RegraNegocioError as exc:  # data inválida é erro DA LINHA
            erros.append(ErroLinha(numero=n, arquivo="anulação", mensagem=exc.mensagem))
            continue
        informado = getattr(linha, "num_ano_exercicio", None)
        if not (documento and anulacao and data):
            erros.append(ErroLinha(numero=n, arquivo="anulação", mensagem=CAMPOS_OBRIGATORIOS))
            continue
        if max(len(documento), len(anulacao)) > LIMITE_DOCUMENTO:
            erros.append(ErroLinha(numero=n, arquivo="anulação",
                                   mensagem=f"documento com mais de {LIMITE_DOCUMENTO} caracteres"))
            continue
        if informado in (None, ""):
            erros.append(ErroLinha(numero=n, arquivo="anulação",
                                   mensagem="Informe o exercício do documento anulado."))
            continue
        try:
            ano = int(str(informado).strip())
        except ValueError:
            erros.append(ErroLinha(numero=n, arquivo="anulação",
                                   mensagem=f"Exercício inválido: {informado!r}"))
            continue
        validas.append((n, documento, anulacao, data, ano))

    anos = sorted({ano for *_, ano in validas})
    exercicio_service.travar_anos(anos)  # fechamento concorrente espera ou é visto
    for ano in anos:  # a marcação mexe em automáticos: espera o processamento do escopo
        exercicio_service.travar_processamento(fonte.seq_sistema_origem, ano)
    fechados = exercicio_service.anos_fechados()

    registradas = marcados = processadas = 0
    avisos = []
    pessoa = cod_pessoa_atual()
    for n, documento, anulacao, data, ano in validas:
        if ano in fechados:
            avisos.append(ErroLinha(numero=n, arquivo="anulação", aviso=True,
                                    mensagem=f"exercício {ano} fechado: anulação descartada"))
            continue
        existente = AnulacaoDocumento.query.filter_by(
            seq_sistema_origem=fonte.seq_sistema_origem, num_ano_exercicio=ano,
            cod_documento=documento).first()
        if existente is None:
            db.session.add(AnulacaoDocumento(
                seq_sistema_origem=fonte.seq_sistema_origem, num_ano_exercicio=ano,
                cod_documento=documento, cod_documento_anulacao=anulacao,
                dat_cancelamento=data, seq_fonte_extracao=fonte.seq_fonte_extracao,
                cod_pessoa_inclusao=pessoa))
            db.session.flush()
            registradas += 1
        else:  # idempotente: a primeira anulação registrada é a que vale
            if (existente.cod_documento_anulacao, existente.dat_cancelamento) != (anulacao, data):
                avisos.append(ErroLinha(numero=n, arquivo="anulação", aviso=True, mensagem=(
                    f"documento {documento} já anulado por {existente.cod_documento_anulacao}: "
                    "mantida a primeira anulação")))
            anulacao, data = existente.cod_documento_anulacao, existente.dat_cancelamento
        processadas += 1
        marcados += _marcar(fonte.seq_sistema_origem, ano, documento, anulacao, data)
        # desembolso R61 (CH-46b2): o pagamento da carga com esse número também
        from .pagamento_carga_service import cancelar_pelos_anulados

        cancelar_pelos_anulados(fonte.seq_sistema_origem, ano, documento, anulacao, data)
    return registradas, marcados, processadas, erros, avisos


def anulacoes_do_escopo(seq_sistema: int, ano: int) -> dict:
    """`{documento: (documento de anulação, data)}` do escopo — o processamento
    marca o lançamento ao gerá-lo."""
    return {a.cod_documento: (a.cod_documento_anulacao, a.dat_cancelamento)
            for a in AnulacaoDocumento.query.filter_by(seq_sistema_origem=seq_sistema,
                                                       num_ano_exercicio=ano).all()}
