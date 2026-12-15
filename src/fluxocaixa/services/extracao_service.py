"""Fontes de extração: CRUD, execução e teste de conexão (spec extracao-configuravel).

Pipeline de execução (design D5): valida a fonte, resolve credenciais numa
cópia do config, extrai pelo conector, entrega ao `importar_lote` (F2.3) e
persiste `fluxo_execucao_extracao` com o status derivado do resultado.
Pré-condições de chamada (fonte inativa, janela inválida) levantam
`RegraNegocioError` SEM registrar execução; falhas de runtime (config,
credencial, conexão, extração) viram execução com status ERRO.
"""
import logging
import json
import time
from datetime import date, timedelta

from pydantic import ValidationError

from ..auth.contexto import cod_pessoa_atual
from ..extracao import registry
from ..extracao.conector import ErroLinha, Janela, LinhaExtraida, ResultadoTeste
from ..extracao.credenciais import resolver_config
from ..models import ExecucaoExtracao, FonteExtracao, SistemaExterno
from ..models.base import db
from ..models.extracao import (
    DESTINO_ANULACAO,
    DESTINO_LANCAMENTO,
    DESTINO_DOCUMENTO_PAGAR,
    DESTINO_PAGAMENTO,
    DESTINO_DEVOLUCAO,
    DESTINO_LIBERACAO_ORIGEM,
    DESTINO_REPASSE,
    DESTINO_POSICAO_CONTABIL,
    DESTINO_SALDO_FUNDO,
    DISPARO_AGENDADO,
    DISPARO_MANUAL,
    DISPARO_REPESCAGEM,
    STATUS_ERRO,
    STATUS_PARCIAL,
    STATUS_SEM_DADOS,
    STATUS_SUCESSO,
)
from . import staging_service
from .importacao_lote_service import LinhaLote, importar_lote
from .validacao import RegraNegocioError
from ..utils import relogio

JANELA_MAXIMA_DIAS = 90
_LIMITE_DETALHE_ERROS = 4000

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Validações de cadastro (R1)
# --------------------------------------------------------------------------

def _validar_tipo_conector(cod_tipo_conector: str):
    conector = registry.obter(cod_tipo_conector)
    if conector is None:
        raise RegraNegocioError(
            f"Tipo de conector '{cod_tipo_conector}' não está disponível "
            f"(disponíveis: {', '.join(registry.tipos_disponiveis()) or 'nenhum'})"
        )
    return conector


def _validar_destino(cod_destino: str) -> None:
    if cod_destino in (DESTINO_SALDO_FUNDO, DESTINO_LANCAMENTO, DESTINO_ANULACAO,
                       DESTINO_POSICAO_CONTABIL, DESTINO_DOCUMENTO_PAGAR, DESTINO_PAGAMENTO,
                       DESTINO_DEVOLUCAO, DESTINO_LIBERACAO_ORIGEM, DESTINO_REPASSE):
        return
    raise RegraNegocioError(f"Destino '{cod_destino}' não é suportado")


def _validar_dias_retroativos(dias) -> int:
    """Janela padrão da carga (extracao R24): hoje − N .. hoje, N entre 0 e
    o limite do backfill."""
    try:
        dias = int(dias or 0)
    except (TypeError, ValueError):
        raise RegraNegocioError("Dias retroativos inválido") from None
    if not 0 <= dias < JANELA_MAXIMA_DIAS:
        raise RegraNegocioError(
            f"Dias retroativos deve ficar entre 0 e {JANELA_MAXIMA_DIAS - 1}")
    return dias


def _carregar_posicao(fonte, linhas):
    """Agrupa as linhas pela data da posição e carrega cada dia (saldo-por-fundo
    R28) com a fonte como origem. Devolve (gravadas, erros, itens do detalhe)."""
    from collections import defaultdict

    from .posicao_contabil_service import (
        MSG_ANO_DIFERENTE,
        MSG_DATA_OBRIGATORIA,
        LinhaPosicao,
        importar_dia,
    )

    por_dia, erros, itens, gravadas = defaultdict(list), [], [], 0
    for numero, linha in enumerate(linhas, start=1):
        try:
            dia = staging_service._como_data(linha.dat_saldo)
        except (TypeError, ValueError):
            dia = None
        if dia is None:
            erros.append(ErroLinha(numero=numero, arquivo="linha extraída", mensagem=MSG_DATA_OBRIGATORIA))
            continue
        posicao = LinhaPosicao(
            cod_banco=linha.cod_banco, num_agencia=linha.num_agencia, num_conta=linha.num_conta,
            cod_fonte=linha.cod_fonte, cod_unidade_gestora=linha.cod_unidade_gestora,
            sgl_unidade_gestora=linha.sgl_unidade_gestora, nom_conta=linha.nom_conta,
            nom_fonte=linha.nom_fonte, val_conta_corrente=linha.val_conta_corrente,
            val_aplicacao=linha.val_aplicacao, val_total=linha.val_total, numero=numero)
        ano = str(linha.num_ano_exercicio).strip() if linha.num_ano_exercicio is not None else ""
        if getattr(linha, "erro_previo", None):
            posicao.erro_previo = linha.erro_previo
        elif ano and ano != str(dia.year):
            posicao.erro_previo = MSG_ANO_DIFERENTE
        por_dia[dia].append(posicao)
    for dia in sorted(por_dia):
        resultado = importar_dia(dia, dia.year, por_dia[dia],
                                 seq_fonte_extracao=fonte.seq_fonte_extracao, commit=False)
        gravadas += resultado.gravados
        erros += [ErroLinha(numero=e["linha"] or 0, arquivo=f"posição de {dia:%d/%m/%Y}",
                            mensagem=f"{e['chave']}: {e['mensagem']}")
                  for e in resultado.detalhe_erros]
        if resultado.inativados:
            itens.append({"mensagem": f"{dia:%d/%m/%Y}: {resultado.inativados} posição(ões) "
                                      "ausente(s) da resposta inativada(s)"})
    return gravadas, erros, itens


def _validar_layout_anulacao(json_layout: dict | None) -> None:
    """Fonte de ANULAÇÕES (extracao R31) mapeia documento, documento de
    anulação e data de cancelamento."""
    destinos = {c.get("destino") for c in (json_layout or {}).get("campos", [])
                if isinstance(c, dict)}
    # o exercício é OBRIGATÓRIO (o da data de cancelamento erra na virada do
    # ano: anulação de janeiro de um documento de dezembro)
    faltando = {"cod_documento", "cod_documento_anulacao", "dat_cancelamento",
                "num_ano_exercicio"} - destinos
    if faltando:
        raise RegraNegocioError(
            "Fonte de anulações exige o layout mapeando "
            f"{', '.join(sorted(faltando))} (documento, anulação, data de cancelamento e "
            "exercício do documento)")


MSG_POSICAO_EXIGE_MAPEAMENTO = ("Fonte de posição contábil exige conector com mapeamento de "
                                "campos (API ou banco SQL).")


MSG_PERIODO_SO_POSICAO = "A consulta do período aberto vale só para fonte de posição contábil."
MAX_DATAS_SEM_AVISO = 60
MAX_DIAS_PERIODO_ABERTO = 366


def _validar_periodo_aberto(json_config, cod_destino) -> None:
    if (((json_config or {}).get("query_periodo_aberto") or "").strip()
            and cod_destino != DESTINO_POSICAO_CONTABIL):
        raise RegraNegocioError(MSG_PERIODO_SO_POSICAO)


def _janela_do_periodo_aberto(conector, config, janela):
    """extracao R37: a janela padrão da posição recua até o início do período
    contábil aberto mais antigo (lançamento retroativo invalida as posições
    acumuladas). Sem teto que corte: acima de 60 datas, só avisa."""
    obter = getattr(conector, "inicio_periodo_aberto", None)
    if obter is None:
        return janela, None
    hoje = relogio.hoje()
    inicio = obter(config, hoje)
    if inicio is None:
        return janela, None
    if inicio > hoje:
        raise ValueError(f"A consulta do período aberto devolveu data futura: {inicio:%d/%m/%Y}.")
    if (hoje - inicio).days > MAX_DIAS_PERIODO_ABERTO:
        raise ValueError(f"A consulta do período aberto devolveu {inicio:%d/%m/%Y}, mais de "
                         f"{MAX_DIAS_PERIODO_ABERTO} dias atrás.")
    novo_inicio = min(janela.data_inicio, inicio)
    origem = "período contábil aberto" if inicio <= janela.data_inicio else "dias retroativos"
    janela = Janela(data_inicio=novo_inicio, data_fim=janela.data_fim)
    dias = (janela.data_fim - novo_inicio).days + 1
    aviso = None
    if dias > MAX_DATAS_SEM_AVISO:
        aviso = ErroLinha(numero=0, arquivo="período aberto", aviso=True,
                          mensagem=f"Reprocessamento de {dias} datas desde {novo_inicio:%d/%m/%Y} "
                                   f"({origem}).")
    return janela, aviso


MSG_POSICAO_SEM_ANO = ("Fonte de posição contábil não usa :ano na consulta: a data da posição "
                       "define o exercício.")


def _validar_conector_posicao(conector, json_config) -> None:
    if getattr(conector, "layout_kind", None) != "MAPEAMENTO":
        raise RegraNegocioError(MSG_POSICAO_EXIGE_MAPEAMENTO)
    usa_exercicio = getattr(conector, "usa_exercicio", None)
    if usa_exercicio is not None and usa_exercicio(json_config or {}):
        raise RegraNegocioError(MSG_POSICAO_SEM_ANO)


def _validar_layout_posicao(json_layout: dict | None) -> None:
    """Fonte de POSIÇÃO CONTÁBIL (extracao R36) mapeia a data da posição, a
    fonte e os valores de conta corrente e aplicação (banco, agência e conta
    vêm do mapeamento ou da configuração do conector)."""
    destinos = {c.get("destino") for c in (json_layout or {}).get("campos", [])
                if isinstance(c, dict)}
    faltando = {"dat_saldo", "cod_fonte", "val_conta_corrente", "val_aplicacao"} - destinos
    if faltando:
        raise RegraNegocioError(
            "Fonte de posição contábil exige o layout mapeando "
            f"{', '.join(sorted(faltando))} (data da posição, fonte, conta corrente e aplicação)")


MSG_DOCUMENTO_EXIGE_MAPEAMENTO = ("Fonte de documentos a pagar exige conector com mapeamento de campos "
                                  "(API ou banco SQL).")
MSG_DOCUMENTO_SEM_ANO = ("Fonte de documentos a pagar não usa :ano na consulta: a posição é a data da "
                         "execução.")
CAMPOS_DOCUMENTO_OBRIGATORIOS = {"cod_documento": "documento", "cod_orgao": "órgão", "dat_emissao": "emissão",
                                 "dat_programacao": "programação", "val_documento": "valor"}


def _validar_conector_documento(conector, json_config) -> None:
    if getattr(conector, "layout_kind", None) != "MAPEAMENTO":
        raise RegraNegocioError(MSG_DOCUMENTO_EXIGE_MAPEAMENTO)
    usa_exercicio = getattr(conector, "usa_exercicio", None)
    if usa_exercicio is not None and usa_exercicio(json_config or {}):
        raise RegraNegocioError(MSG_DOCUMENTO_SEM_ANO)


def _validar_unica_fonte_documento() -> None:
    """A posição é UMA por data (cabeçalho único): duas fontes ativas se
    anulariam — a resposta vazia de uma zeraria a fila da outra (revisão M3)."""
    outra = FonteExtracao.query.filter_by(cod_destino=DESTINO_DOCUMENTO_PAGAR, ind_status='A').first()
    if outra is not None:
        raise RegraNegocioError(
            f"Já existe uma fonte ativa de documentos a pagar: {outra.nom_fonte}. Inative-a antes.")


MSG_DOCUMENTO_DATA = ("A posição de documentos a pagar é um retrato do momento: execute sem datas ou com a "
                      "data de hoje.")


CAMPOS_PAGAMENTO_OBRIGATORIOS = {"cod_orgao": "órgão", "cod_documento": "número do pagamento",
                                 "dat_pagamento": "data", "val_pagamento": "valor"}
MSG_PAGAMENTO_EXIGE_MAPEAMENTO = "Fonte de pagamentos exige conector com mapeamento de campos (API ou banco SQL)."


def _validar_layout_pagamento(json_layout: dict | None) -> None:
    """extracao R42: a fonte de pagamentos mapeia órgão, número, data e valor."""
    destinos = {c.get("destino") for c in (json_layout or {}).get("campos", []) if isinstance(c, dict)}
    faltando = [nome for campo, nome in CAMPOS_PAGAMENTO_OBRIGATORIOS.items() if campo not in destinos]
    if faltando:
        raise RegraNegocioError("Fonte de pagamentos exige o layout mapeando " + ", ".join(faltando) + ".")


CAMPOS_DEVOLUCAO_OBRIGATORIOS = {"cod_orgao": "órgão", "cod_documento": "número da devolução",
                                 "dat_devolucao": "data", "val_devolucao": "valor"}
MSG_DEVOLUCAO_EXIGE_MAPEAMENTO = "Fonte de devoluções exige conector com mapeamento de campos (API ou banco SQL)."


def _validar_layout_devolucao(json_layout: dict | None) -> None:
    """extracao R43: a fonte de devoluções mapeia órgão, número, data e valor."""
    destinos = {c.get("destino") for c in (json_layout or {}).get("campos", []) if isinstance(c, dict)}
    faltando = [nome for campo, nome in CAMPOS_DEVOLUCAO_OBRIGATORIOS.items() if campo not in destinos]
    if faltando:
        raise RegraNegocioError("Fonte de devoluções exige o layout mapeando " + ", ".join(faltando) + ".")


CAMPOS_LIBERACAO_ORIGEM_OBRIGATORIOS = {"cod_orgao": "órgão", "cod_documento": "documento",
                                        "num_registro_liberacao": "número do registro",
                                        "dat_registro_liberacao": "data", "val_registro_liberacao": "valor"}
MSG_LIBERACAO_ORIGEM_EXIGE_MAPEAMENTO = ("Fonte de liberações da origem exige conector com mapeamento de campos "
                                         "(API ou banco SQL).")


def _validar_layout_liberacao_origem(json_layout: dict | None) -> None:
    """extracao R44: a fonte mapeia órgão, documento, registro, data e valor."""
    destinos = {c.get("destino") for c in (json_layout or {}).get("campos", []) if isinstance(c, dict)}
    faltando = [nome for campo, nome in CAMPOS_LIBERACAO_ORIGEM_OBRIGATORIOS.items() if campo not in destinos]
    if faltando:
        raise RegraNegocioError("Fonte de liberações da origem exige o layout mapeando " + ", ".join(faltando) + ".")


CAMPOS_REPASSE_OBRIGATORIOS = {"cod_orgao": "órgão", "num_ano_repasse": "exercício", "num_mes_repasse": "mês",
                               "val_repasse": "valor"}
MSG_REPASSE_EXIGE_MAPEAMENTO = "Fonte de repasses exige conector com mapeamento de campos (API ou banco SQL)."


def _validar_layout_repasse(json_layout: dict | None) -> None:
    """extracao R46: a fonte mapeia órgão, exercício, mês e valor."""
    destinos = {c.get("destino") for c in (json_layout or {}).get("campos", []) if isinstance(c, dict)}
    faltando = [nome for campo, nome in CAMPOS_REPASSE_OBRIGATORIOS.items() if campo not in destinos]
    if faltando:
        raise RegraNegocioError("Fonte de repasses exige o layout mapeando " + ", ".join(faltando) + ".")


def _validar_unica_fonte_repasse() -> None:
    """extracao R46: duas fontes ativas se anulariam na substituição do exercício."""
    outra = FonteExtracao.query.filter_by(cod_destino=DESTINO_REPASSE, ind_status='A').first()
    if outra is not None:
        raise RegraNegocioError(f"Já existe uma fonte ativa de repasses: {outra.nom_fonte}. Inative-a antes.")


def _validar_layout_documento(json_layout: dict | None) -> None:
    """Fonte de DOCUMENTOS A PAGAR (extracao R40) mapeia documento, órgão,
    emissão, programação e valor."""
    destinos = {c.get("destino") for c in (json_layout or {}).get("campos", []) if isinstance(c, dict)}
    faltando = [nome for campo, nome in CAMPOS_DOCUMENTO_OBRIGATORIOS.items() if campo not in destinos]
    if faltando:
        raise RegraNegocioError(
            "Fonte de documentos a pagar exige o layout mapeando " + ", ".join(faltando) + ".")


def _carregar_documentos(fonte, linhas, dat_posicao):
    """desembolso R27–R29: a posição da data inteira (resposta vazia zera a
    fila). Devolve (gravadas, erros, itens, erro_do_lote)."""
    from .documento_pagar_service import LinhaDocumento, importar_posicao

    # conta pagadora só quando o LAYOUT a mapeia: sem isso, o conector de API
    # preenche a conta consultada do config (revisão R1)
    mapeados = {c.get("destino") for c in (fonte.json_layout or {}).get("campos", []) if isinstance(c, dict)}
    documentos = []
    for numero, linha in enumerate(linhas, start=1):
        extra = getattr(linha, "documento", None) or {}
        conta = {c: (getattr(linha, c) or None) if c in mapeados else None
                 for c in ("cod_banco", "num_agencia", "num_conta")}
        documentos.append(LinhaDocumento(
            cod_documento=linha.cod_documento, cod_fonte=linha.cod_fonte, **conta,
            numero=numero, erro_previo=getattr(linha, "erro_previo", None),
            **{k: v for k, v in extra.items() if hasattr(LinhaDocumento, k)}))
    try:
        resultado = importar_posicao(dat_posicao, documentos, seq_fonte_extracao=fonte.seq_fonte_extracao,
                                     commit=False)
    except RegraNegocioError as exc:
        return 0, [], [], exc.mensagem
    erros = [ErroLinha(numero=e["linha"] or 0, arquivo=f"posição de {dat_posicao:%d/%m/%Y}",
                       mensagem=f"{e['chave']}: {e['mensagem']}") for e in resultado.detalhe_erros]
    itens = [{"mensagem": aviso} for aviso in resultado.avisos]
    if not linhas:
        itens.append({"mensagem": f"{dat_posicao:%d/%m/%Y}: a origem respondeu sem documentos — "
                                  "a posição da data ficou vazia"})
    if resultado.inativados:
        itens.append({"mensagem": f"{dat_posicao:%d/%m/%Y}: {resultado.inativados} documento(s) ausente(s) "
                                  "da resposta inativado(s)"})
    if resultado.sem_programacao:
        itens.append({"mensagem": f"{resultado.sem_programacao} documento(s) sem data de programação "
                                  "ficaram fora da fila"})
    if resultado.nao_classificadas:   # desembolso R31: sem regra = tratado como obrigatório
        itens.append({"mensagem": f"{resultado.nao_classificadas} documento(s) sem regra de classificação "
                                  "(tratados como obrigatórios)"})
    return resultado.gravados, erros, itens, None


def _validar_layout_lancamento(json_layout: dict | None) -> None:
    """Fonte de destino LANCAMENTO exige que o layout designe data e valor da
    linha (`dat_saldo`/`val_saldo`) e ligue `capturar_atributos` (para guardar
    a linha crua na staging — spec automacao-lancamentos R2)."""
    layout = json_layout or {}
    destinos = {c.get("destino") for c in layout.get("campos", []) if isinstance(c, dict)}
    faltando = {"dat_saldo", "val_saldo"} - destinos
    if faltando:
        raise RegraNegocioError(
            "Fonte de LANCAMENTO exige o layout mapeando "
            f"{', '.join(sorted(faltando))} (data e valor da linha)"
        )
    if not layout.get("capturar_atributos"):
        raise RegraNegocioError(
            "Fonte de LANCAMENTO exige 'capturar_atributos' no layout "
            "(guarda a linha crua na staging)"
        )
    # conta da linha (automacao R48): sem a agência, toda linha desceria de
    # nível em silêncio — o opt-in não teria efeito
    if "num_conta" in destinos and "num_agencia" not in destinos:
        raise RegraNegocioError(
            "O layout que traz a conta da linha (num_conta) precisa mapear também a "
            "agência (num_agencia).")


def _validar_config(conector, json_config: dict) -> None:
    from ..extracao.credenciais import validar_referencias

    # extracao R7: referência só a EXTRACAO_CRED_* (cadastro, alteração,
    # execução e teste de conexão passam todos por aqui)
    validar_referencias(json_config or {}, conector.schema_config)
    _validar_schema_config(conector, json_config)


def _validar_schema_config(conector, json_config: dict) -> None:
    """Só o schema do conector — é o que roda de novo sobre a configuração
    RESOLVIDA (R47): checar referência ali trataria o valor secreto como nome
    de variável e o poria na mensagem."""
    try:
        conector.schema_config.model_validate(json_config or {})
    except ValidationError as exc:
        detalhes = "; ".join(
            f"{'.'.join(str(p) for p in erro['loc']) or 'config'}: {erro['msg']}"
            for erro in exc.errors()
        )
        raise RegraNegocioError(
            f"Configuração inválida para o conector '{conector.tipo}': {detalhes}"
        )


def _validar_layout(conector, json_layout: dict | None) -> None:
    """Valida o json_layout contra o schema_layout do conector, se houver.

    Conectores que usam layout (ex.: FTP_ARQUIVO) declaram `schema_layout`
    (Pydantic) — cobre transformação desconhecida, destino inválido e
    traversal via validadores do próprio schema."""
    schema_layout = getattr(conector, "schema_layout", None)
    if schema_layout is None:
        return
    try:
        schema_layout.model_validate(json_layout or {})
    except ValidationError as exc:
        detalhes = "; ".join(
            f"{'.'.join(str(p) for p in erro['loc']) or 'layout'}: {erro['msg']}"
            for erro in exc.errors()
        )
        raise RegraNegocioError(
            f"Layout inválido para o conector '{conector.tipo}': {detalhes}"
        )


def _validar_cron(txt_cron: str | None) -> None:
    if not txt_cron:
        return
    from apscheduler.triggers.cron import CronTrigger

    try:
        CronTrigger.from_crontab(txt_cron)
    except ValueError as exc:
        raise RegraNegocioError(f"Agenda cron inválida ('{txt_cron}'): {exc}")


MAXIMO_HORARIOS_REPESCAGEM = 4


def _validar_horarios_repescagem(texto: str | None, txt_cron: str | None) -> str | None:
    """extracao R32: "HH:MM,HH:MM" (até 4, sem repetidos), normalizado; vazio
    = sem repescagem. Exige cron de hora e minuto FIXOS e cada horário depois
    dele no mesmo dia — "hoje" é o critério de "já carregou", e uma repescagem
    depois da meia-noite não enxergaria a execução principal."""
    import re

    partes = [p.strip() for p in (texto or "").split(",") if p.strip()]
    if not partes:
        return None
    if len(partes) > MAXIMO_HORARIOS_REPESCAGEM:
        raise RegraNegocioError(
            f"Informe no máximo {MAXIMO_HORARIOS_REPESCAGEM} horários de repescagem.")
    horarios = []
    for parte in partes:
        casado = re.fullmatch(r"(\d{1,2}):(\d{2})", parte)
        if not casado or int(casado.group(1)) > 23 or int(casado.group(2)) > 59:
            raise RegraNegocioError(f"Horário de repescagem inválido ('{parte}'): use HH:MM.")
        if int(casado.group(1)) > 22:
            # o atraso tolerado do agendador (1 h) não pode cruzar a meia-noite:
            # "hoje" já seria o dia seguinte
            raise RegraNegocioError(
                f"O horário de repescagem {parte} passa do limite (22:59).")
        horario = (int(casado.group(1)), int(casado.group(2)))
        if horario in horarios:
            raise RegraNegocioError(f"Horário de repescagem repetido ('{parte}').")
        horarios.append(horario)
    campos = (txt_cron or "").split()
    if len(campos) != 5 or not (campos[0].isdigit() and campos[1].isdigit()):
        raise RegraNegocioError(
            "A repescagem exige agenda cron com hora e minuto fixos (ex.: 0 6 * * *).")
    principal = (int(campos[1]), int(campos[0]))
    for horario in horarios:
        if horario <= principal:
            raise RegraNegocioError(
                f"O horário de repescagem {horario[0]:02d}:{horario[1]:02d} tem de ser depois "
                f"do horário da agenda ({principal[0]:02d}:{principal[1]:02d}), no mesmo dia.")
    return ",".join(f"{h:02d}:{m:02d}" for h, m in sorted(horarios))


MAX_DEFASAGEM_DIAS = 7


def _validar_recuperacao(somente: bool | None, defasagem, cod_destino: str) -> tuple[str, int]:
    """extracao R35: "só dias sem saldo" e defasagem (0 a 7 dias) — só em fonte
    de saldos."""
    try:
        defasagem = int(defasagem or 0)
    except (TypeError, ValueError):
        raise RegraNegocioError("A defasagem deve ser um número de dias.") from None
    if not 0 <= defasagem <= MAX_DEFASAGEM_DIAS:
        raise RegraNegocioError(f"A defasagem deve ficar entre 0 e {MAX_DEFASAGEM_DIAS} dias.")
    if somente and cod_destino != DESTINO_SALDO_FUNDO or (
            defasagem and cod_destino not in (DESTINO_SALDO_FUNDO, DESTINO_DOCUMENTO_PAGAR)):
        raise RegraNegocioError(
            "A carga só dos dias sem saldo vale só para fonte de saldos; a defasagem, para saldos e "
            "documentos a pagar.")
    return ('S' if somente else 'N'), defasagem


def horarios_de_repescagem(fonte) -> list[tuple[int, int]]:
    return [tuple(int(x) for x in h.split(":"))
            for h in (fonte.txt_horarios_repescagem or "").split(",") if h]


def crontab_da_repescagem(fonte, hora: int, minuto: int) -> str:
    """Crontab do horário extra: hora e minuto próprios, dia, mês e dia da
    semana COPIADOS do cron da fonte (fonte de dias úteis ou mensal não repesca
    fora dos dias dela)."""
    campos = fonte.txt_cron.split()
    return f"{minuto} {hora} {campos[2]} {campos[3]} {campos[4]}"


def _resolver_sistema(sigla_sistema: str) -> SistemaExterno:
    sistema = SistemaExterno.query.filter_by(txt_sigla=sigla_sistema, ind_status='A').first()
    if sistema is None:
        raise RegraNegocioError(
            f"Sistema de origem '{sigla_sistema}' não encontrado ou inativo"
        )
    return sistema


def _validar_nome_unico(nom_fonte: str, seq_ignorar: int | None = None) -> None:
    consulta = FonteExtracao.query.filter_by(nom_fonte=nom_fonte, ind_status='A')
    if seq_ignorar is not None:
        consulta = consulta.filter(FonteExtracao.seq_fonte_extracao != seq_ignorar)
    if consulta.first() is not None:
        raise RegraNegocioError(f"Já existe uma fonte ativa com o nome '{nom_fonte}'")


def _obter_fonte(seq_fonte: int) -> FonteExtracao:
    fonte = FonteExtracao.query.get(seq_fonte)
    if fonte is None:
        raise RegraNegocioError("Fonte de extração não encontrada")
    return fonte


def _reagendar(fonte: FonteExtracao) -> None:
    from ..extracao import scheduler

    scheduler.reagendar(fonte)


# --------------------------------------------------------------------------
# CRUD (R1)
# --------------------------------------------------------------------------

def _validar_conta_destino(seq_conta, cod_destino, atual=None):
    """Conta de destino dos automáticos (R27): só em fonte de LANÇAMENTO,
    existente e ativa — salvo a que a fonte JÁ tem (inativada depois: a carga
    retroativa ainda vale nela). Vazio = a carga usa a Conta Única."""
    if seq_conta in (None, "", 0):
        return None
    if atual is not None and int(seq_conta) == atual:
        return atual
    if cod_destino != DESTINO_LANCAMENTO:
        raise RegraNegocioError(
            "A conta de destino só se aplica a fonte de lançamentos.")
    from ..models import DomicilioBancario

    conta = db.session.get(DomicilioBancario, int(seq_conta))
    if conta is None or conta.ind_status != 'A':
        raise RegraNegocioError("A conta de destino informada não existe ou está inativa.")
    return conta.seq_conta


def criar_fonte(
    nom_fonte: str,
    cod_tipo_conector: str,
    sigla_sistema: str,
    txt_cron: str | None = None,
    json_config: dict | None = None,
    json_layout: dict | None = None,
    cod_destino: str = DESTINO_SALDO_FUNDO,
    num_dias_retroativos: int = 0,
    seq_conta_destino: int | None = None,
    txt_horarios_repescagem: str | None = None,
    ind_somente_dias_sem_saldo: bool = False,
    num_defasagem_dias: int = 0,
) -> FonteExtracao:
    nom_fonte = (nom_fonte or "").strip()
    if not nom_fonte:
        raise RegraNegocioError("Informe o nome da fonte de extração")
    conector = _validar_tipo_conector(cod_tipo_conector)
    _validar_destino(cod_destino)
    if cod_destino == DESTINO_ANULACAO and getattr(conector, "layout_kind", None) == "ARQUIVO":
        raise RegraNegocioError(
            "Fonte de anulações exige conector com mapeamento de campos (API ou banco SQL).")
    if cod_destino == DESTINO_POSICAO_CONTABIL:
        _validar_conector_posicao(conector, json_config)
    if cod_destino == DESTINO_DOCUMENTO_PAGAR:
        _validar_conector_documento(conector, json_config)
        _validar_unica_fonte_documento()
    if cod_destino == DESTINO_PAGAMENTO and getattr(conector, "layout_kind", None) != "MAPEAMENTO":
        raise RegraNegocioError(MSG_PAGAMENTO_EXIGE_MAPEAMENTO)
    if cod_destino == DESTINO_DEVOLUCAO and getattr(conector, "layout_kind", None) != "MAPEAMENTO":
        raise RegraNegocioError(MSG_DEVOLUCAO_EXIGE_MAPEAMENTO)
    if cod_destino == DESTINO_LIBERACAO_ORIGEM and getattr(conector, "layout_kind", None) != "MAPEAMENTO":
        raise RegraNegocioError(MSG_LIBERACAO_ORIGEM_EXIGE_MAPEAMENTO)
    if cod_destino == DESTINO_REPASSE:
        if getattr(conector, "layout_kind", None) != "MAPEAMENTO":
            raise RegraNegocioError(MSG_REPASSE_EXIGE_MAPEAMENTO)
        _validar_unica_fonte_repasse()
    _validar_periodo_aberto(json_config, cod_destino)
    sistema = _resolver_sistema(sigla_sistema)
    _validar_nome_unico(nom_fonte)
    _validar_config(conector, json_config or {})
    _validar_layout(conector, json_layout)
    if cod_destino == DESTINO_LANCAMENTO:
        _validar_layout_lancamento(json_layout)
    if cod_destino == DESTINO_ANULACAO:
        _validar_layout_anulacao(json_layout)
    if cod_destino == DESTINO_POSICAO_CONTABIL:
        _validar_layout_posicao(json_layout)
    if cod_destino == DESTINO_DOCUMENTO_PAGAR:
        _validar_layout_documento(json_layout)
    if cod_destino == DESTINO_PAGAMENTO:
        _validar_layout_pagamento(json_layout)
    if cod_destino == DESTINO_DEVOLUCAO:
        _validar_layout_devolucao(json_layout)
    if cod_destino == DESTINO_LIBERACAO_ORIGEM:
        _validar_layout_liberacao_origem(json_layout)
    if cod_destino == DESTINO_REPASSE:
        _validar_layout_repasse(json_layout)
    _validar_cron(txt_cron)
    txt_horarios_repescagem = _validar_horarios_repescagem(txt_horarios_repescagem, txt_cron)
    somente, defasagem = _validar_recuperacao(ind_somente_dias_sem_saldo, num_defasagem_dias,
                                              cod_destino)
    num_dias_retroativos = _validar_dias_retroativos(num_dias_retroativos)
    seq_conta_destino = _validar_conta_destino(seq_conta_destino, cod_destino)

    fonte = FonteExtracao(
        nom_fonte=nom_fonte,
        cod_tipo_conector=cod_tipo_conector,
        cod_destino=cod_destino,
        seq_sistema_origem=sistema.seq_sistema_origem,
        txt_cron=txt_cron,
        json_config=json_config or {},
        json_layout=json_layout,
        num_dias_retroativos=num_dias_retroativos,
        seq_conta_destino=seq_conta_destino,
        txt_horarios_repescagem=txt_horarios_repescagem,
        ind_somente_dias_sem_saldo=somente,
        num_defasagem_dias=defasagem,
        cod_pessoa_inclusao=cod_pessoa_atual(),
    )
    db.session.add(fonte)
    db.session.commit()
    _reagendar(fonte)
    # alertas R27: a fonte nova já ganha a regra padrão de defasagem
    from .alertas.cargas import garantir_regras_padrao

    garantir_regras_padrao()
    return fonte


def alterar_fonte(
    seq_fonte: int,
    *,
    nom_fonte: str | None = None,
    txt_cron: str | None = ...,
    json_config: dict | None = None,
    json_layout: dict | None = ...,
    num_dias_retroativos: int | None = None,
    seq_conta_destino: int | None = ...,
    txt_horarios_repescagem: str | None = ...,
    ind_somente_dias_sem_saldo: bool | None = None,
    num_defasagem_dias: int | None = None,
) -> FonteExtracao:
    """Altera campos mutáveis. Tipo de conector, destino e sistema são
    imutáveis após a criação (mesma disciplina de chaves dos demais CRUDs)."""
    fonte = _obter_fonte(seq_fonte)
    conector = _validar_tipo_conector(fonte.cod_tipo_conector)

    if nom_fonte is not None:
        nom_fonte = nom_fonte.strip()
        if not nom_fonte:
            raise RegraNegocioError("Informe o nome da fonte de extração")
        _validar_nome_unico(nom_fonte, seq_ignorar=fonte.seq_fonte_extracao)
        fonte.nom_fonte = nom_fonte
    if json_config is not None:
        _validar_config(conector, json_config)
        if fonte.cod_destino == DESTINO_POSICAO_CONTABIL:
            _validar_conector_posicao(conector, json_config)
        if fonte.cod_destino == DESTINO_DOCUMENTO_PAGAR:
            _validar_conector_documento(conector, json_config)
        _validar_periodo_aberto(json_config, fonte.cod_destino)
        fonte.json_config = json_config
    if txt_cron is not ...:
        _validar_cron(txt_cron)
    if txt_horarios_repescagem is not ... or txt_cron is not ...:
        # a repescagem é revalidada também quando só o cron muda — com valores
        # LOCAIS: a recusa não deixa o objeto sujo na sessão
        cron_novo = fonte.txt_cron if txt_cron is ... else txt_cron
        horarios = _validar_horarios_repescagem(
            fonte.txt_horarios_repescagem if txt_horarios_repescagem is ...
            else txt_horarios_repescagem, cron_novo)
        fonte.txt_cron, fonte.txt_horarios_repescagem = cron_novo, horarios
    if json_layout is not ...:
        _validar_layout(conector, json_layout)
        if fonte.cod_destino == DESTINO_LANCAMENTO:
            _validar_layout_lancamento(json_layout)
        if fonte.cod_destino == DESTINO_ANULACAO:
            _validar_layout_anulacao(json_layout)
        if fonte.cod_destino == DESTINO_POSICAO_CONTABIL:
            _validar_layout_posicao(json_layout)
        if fonte.cod_destino == DESTINO_DOCUMENTO_PAGAR:
            _validar_layout_documento(json_layout)
        if fonte.cod_destino == DESTINO_PAGAMENTO:   # revisão M1 da CH-46b2
            _validar_layout_pagamento(json_layout)
        if fonte.cod_destino == DESTINO_DEVOLUCAO:
            _validar_layout_devolucao(json_layout)
        if fonte.cod_destino == DESTINO_LIBERACAO_ORIGEM:
            _validar_layout_liberacao_origem(json_layout)
        if fonte.cod_destino == DESTINO_REPASSE:
            _validar_layout_repasse(json_layout)
        fonte.json_layout = json_layout
    if num_dias_retroativos is not None:
        fonte.num_dias_retroativos = _validar_dias_retroativos(num_dias_retroativos)
    if ind_somente_dias_sem_saldo is not None or num_defasagem_dias is not None:
        fonte.ind_somente_dias_sem_saldo, fonte.num_defasagem_dias = _validar_recuperacao(
            fonte.ind_somente_dias_sem_saldo == 'S' if ind_somente_dias_sem_saldo is None
            else ind_somente_dias_sem_saldo,
            fonte.num_defasagem_dias if num_defasagem_dias is None else num_defasagem_dias,
            fonte.cod_destino)
    if seq_conta_destino is not ...:
        fonte.seq_conta_destino = _validar_conta_destino(seq_conta_destino, fonte.cod_destino,
                                                         atual=fonte.seq_conta_destino)

    fonte.dat_alteracao = relogio.hoje()
    fonte.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    _reagendar(fonte)
    return fonte


def inativar_fonte(seq_fonte: int) -> FonteExtracao:
    fonte = _obter_fonte(seq_fonte)
    fonte.ind_status = 'I'
    fonte.dat_alteracao = relogio.hoje()
    fonte.cod_pessoa_alteracao = cod_pessoa_atual()
    db.session.commit()
    _reagendar(fonte)
    return fonte


# --------------------------------------------------------------------------
# Janela de execução (R6)
# --------------------------------------------------------------------------

def montar_janela(data_inicio: date | None, data_fim: date | None,
                  dias_retroativos: int = 0) -> Janela:
    """Sem datas → últimos `dias_retroativos` dias até hoje (extracao R24:
    documento registrado hoje com movimento retroativo é pego pela carga
    diária); com datas, valida o par (regra de backfill)."""
    if data_inicio is None and data_fim is None:
        from datetime import timedelta

        hoje = relogio.hoje()
        return Janela(data_inicio=hoje - timedelta(days=max(0, int(dias_retroativos or 0))),
                      data_fim=hoje)
    if data_inicio is None or data_fim is None:
        raise RegraNegocioError(
            "Informe data_inicio e data_fim em conjunto para o backfill"
        )
    if data_fim < data_inicio:
        raise RegraNegocioError("data_fim não pode ser anterior à data_inicio")
    dias = (data_fim - data_inicio).days + 1
    if dias > JANELA_MAXIMA_DIAS:
        raise RegraNegocioError(
            f"Janela de backfill limitada a {JANELA_MAXIMA_DIAS} dias por execução "
            f"(informada: {dias} dias)"
        )
    return Janela(data_inicio=data_inicio, data_fim=data_fim)


# --------------------------------------------------------------------------
# Execução (R3/R4) e teste de conexão (R9)
# --------------------------------------------------------------------------

def _sem_dias_ja_carregados(fonte, linhas, janela, dat_padrao):
    """extracao R35: descarta as linhas dos dias que JÁ têm saldo ativo desta
    origem (não sobrescreve o ajuste manual nem a carga anterior); devolve
    `(linhas, aviso | None)`. Filtro por DIA, não por linha."""
    from .situacao_saldo_service import dias_carregados

    dias = {l.dat_saldo or dat_padrao for l in linhas}
    carregados = dias_carregados(fonte.seq_sistema_origem, min(dias), max(dias)) & dias
    if not carregados:
        return linhas, None
    mantidas = [l for l in linhas if (l.dat_saldo or dat_padrao) not in carregados]
    lista = ", ".join(d.strftime("%d/%m/%Y") for d in sorted(carregados)[:10])
    aviso = ErroLinha(numero=0, arquivo="janela", aviso=True, mensagem=(
        f"{len(carregados)} dia(s) com saldo desta origem não regravado(s): {lista}"))
    return mantidas, aviso


def _alerta_dia_util_sem_saldo(fonte, janela) -> dict | None:
    """O dia mais antigo da janela (com pelo menos 2 dias) é útil e continua sem
    saldo desta origem — última chance antes de sair da janela."""
    from .calendario_bancario_service import eh_dia_util
    from .situacao_saldo_service import dias_carregados

    dia = janela.data_inicio
    if janela.data_fim <= dia or not eh_dia_util(dia):
        return None
    if dias_carregados(fonte.seq_sistema_origem, dia, dia):
        return None
    return {"mensagem": (f"O dia útil {dia:%d/%m/%Y} sai da janela sem saldo desta origem: "
                         "execute a fonte manualmente para esse dia."),
            "dia_util_sem_saldo": dia.isoformat()}


def _linha_lote(linha, dat_default: date) -> LinhaLote:
    return LinhaLote(
        cod_banco=linha.cod_banco,
        num_agencia=linha.num_agencia,
        num_conta=linha.num_conta,
        cod_fundo=linha.cod_fundo,
        dsc_fundo=linha.dsc_fundo,
        val_saldo=linha.val_saldo,
        val_aplicacoes=linha.val_aplicacoes,
        val_resgates=linha.val_resgates,
        dat_saldo=linha.dat_saldo or dat_default,
    )


def _serializar_detalhe(detalhe_erros: list) -> str | None:
    if not detalhe_erros:
        return None
    texto = json.dumps(detalhe_erros, ensure_ascii=False)
    return texto[:_LIMITE_DETALHE_ERROS]


def _extrair_por_exercicio(conector, config, fonte, janela: Janela):
    """Conector que filtra pelo exercício (`usa_exercicio`, ex.: consulta SQL
    com `:ano`) roda UMA VEZ POR EXERCÍCIO ABERTO alcançado pela janela, e a
    linha sem exercício informado herda o da chamada; os demais rodam uma vez
    e cada linha leva o seu (extracao R24). Devolve `(emitidos, alvos)`."""
    from dataclasses import replace

    from .exercicio_service import exercicios_alvo

    usa = getattr(conector, "usa_exercicio", None)
    if not (callable(usa) and usa(config)):
        return list(conector.extrair(config, fonte.json_layout, janela)), []
    alvos = exercicios_alvo(janela.data_inicio, janela.data_fim)
    emitidos = []
    for ano in alvos:
        for item in conector.extrair(config, fonte.json_layout,
                                     replace(janela, num_ano_exercicio=ano)):
            if isinstance(item, LinhaExtraida) and item.num_ano_exercicio in (None, ""):
                item.num_ano_exercicio = ano
            emitidos.append(item)
    return emitidos, alvos


def _sem_exercicio_fechado(linhas, janela: Janela, alvos=()):
    """Descarta as linhas de exercício FECHADO, com aviso (extracao R24 —
    fechado não recebe carga). Devolve `(linhas, avisos, anos_abertos)`:
    os anos (alvos da extração + anos das linhas) que a carga pode
    SUBSTITUIR — fechado fica de fora, inclusive o que fechou durante a
    extração (R36)."""
    from .exercicio_service import anos_fechados, travar_anos

    anos = [staging_service.ano_da_linha(linha, janela.data_fim.year) for linha in linhas]
    # R36: trava (compartilhada) TODOS os anos que a carga toca — os das
    # linhas e os alvos, que a substituição da janela apaga — ANTES de ler
    # quais estão fechados: um fechamento concorrente espera esta carga, ou
    # ela o vê
    tocados = set(alvos) | set(anos)
    travar_anos(tocados)
    fechados = anos_fechados()
    abertos = tocados - fechados
    if not fechados:
        return linhas, [], abertos
    mantidas, por_ano = [], {}
    for linha, ano in zip(linhas, anos):
        if ano in fechados:
            por_ano[ano] = por_ano.get(ano, 0) + 1
        else:
            mantidas.append(linha)
    avisos = [ErroLinha(numero=0, arquivo=f"exercício {ano}", aviso=True,
                        mensagem=f"{qtd} linha(s) descartada(s): exercício {ano} fechado")
              for ano, qtd in sorted(por_ano.items())]
    return mantidas, avisos, abertos


def executar_fonte(
    seq_fonte: int,
    janela: Janela | None = None,
    disparo: str = DISPARO_AGENDADO,
) -> ExecucaoExtracao:
    """Executa a fonte e SEMPRE registra a execução (exceto pré-condições)."""
    fonte = _obter_fonte(seq_fonte)
    if fonte.ind_status != 'A':
        raise RegraNegocioError(f"Fonte '{fonte.nom_fonte}' está inativa")
    # extracao R35: "só dias sem saldo" e o alerta valem só na janela PADRÃO
    # (agendada/repescagem); a carga manual com datas sobrescreve
    janela_padrao = janela is None
    if (not janela_padrao and fonte.cod_destino == DESTINO_DOCUMENTO_PAGAR
            and (janela.data_fim != relogio.hoje() or janela.data_inicio != janela.data_fim)):
        # retrato do momento: reexecutar data antiga trocaria a posição histórica (revisão M2)
        raise RegraNegocioError(MSG_DOCUMENTO_DATA)
    if janela is None:
        janela = montar_janela(None, None, fonte.num_dias_retroativos or 0)
    # data PADRÃO da linha sem data: o dia do fechamento representado (fonte de
    # posição corrente = D-1), nunca o dia da leitura
    dat_padrao = janela.data_fim - timedelta(days=fonte.num_defasagem_dias or 0)

    # a lista COMPLETA do último detalhe serializado (o texto é truncado em
    # 4000 caracteres — o alerta não pode reabrir JSON cortado)
    ultimos_itens: list = []

    def _ser(itens):
        ultimos_itens[:] = list(itens)
        return _serializar_detalhe(itens)

    def _com_alerta(status_atual):
        """extracao R35: o dia mais antigo da janela sai dela agora; útil e ainda
        sem saldo desta origem = alerta, À FRENTE no detalhe (sobrevive ao corte)."""
        if not (somente_dias_sem_saldo and getattr(conector, "tem_historico", True)):
            return status_atual, None
        try:
            alerta = _alerta_dia_util_sem_saldo(fonte, janela)
        except Exception:
            logger.exception("Falha ao verificar o alerta da fonte %s", fonte.seq_fonte_extracao)
            return status_atual, None
        if not alerta:
            return status_atual, None
        novo = STATUS_PARCIAL if status_atual in (STATUS_SUCESSO, STATUS_SEM_DADOS) else status_atual
        return novo, _ser([alerta] + ultimos_itens)

    somente_dias_sem_saldo = (janela_padrao and fonte.cod_destino == DESTINO_SALDO_FUNDO
                              and fonte.ind_somente_dias_sem_saldo == 'S')
    conector = None
    inicio = relogio.agora()
    cronometro = time.monotonic()
    inseridas = erros = fundos_novos = 0
    detalhe: str | None = None

    # A execução é criada e persistida ANTES do trabalho: o destino LANCAMENTO
    # grava na staging referenciando seq_execucao_extracao (FK).
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao,
        dat_inicio_execucao=inicio,
        cod_disparo=disparo,
        cod_status=STATUS_ERRO,
        dat_janela_inicio=janela.data_inicio,
        dat_janela_fim=janela.data_fim,
        cod_pessoa_inclusao=cod_pessoa_atual(),
    )
    db.session.add(execucao)
    db.session.flush()  # garante seq_execucao_extracao
    status = STATUS_ERRO
    meses_conferir: dict = {}  # extracao R30: (ano → meses) que receberam linhas
    # erro do banco da APLICAÇÃO é mascarado; só as chamadas à ORIGEM (consulta
    # do período, extração) mostram o erro do driver
    gravando = True

    try:
        conector = _validar_tipo_conector(fonte.cod_tipo_conector)
        _validar_config(conector, fonte.json_config or {})
        config = resolver_config(fonte.json_config or {}, conector.schema_config)
        # extracao R47: o confinamento enxerga o valor resolvido
        _validar_schema_config(conector, config)
        sistema = SistemaExterno.query.get(fonte.seq_sistema_origem)

        aviso_periodo = None
        if janela_padrao and fonte.cod_destino == DESTINO_POSICAO_CONTABIL:
            # extracao R37: falha na consulta derruba a execução (ERRO)
            gravando = False
            janela, aviso_periodo = _janela_do_periodo_aberto(conector, config, janela)
            gravando = True
            execucao.dat_janela_inicio = janela.data_inicio
        eh_lancamento = fonte.cod_destino == DESTINO_LANCAMENTO
        # O conector emite LinhaExtraida (dado) ou ErroLinha (erro/aviso de linha).
        gravando = False
        if eh_lancamento:
            emitidos, alvos = _extrair_por_exercicio(conector, config, fonte, janela)
        else:
            emitidos, alvos = list(conector.extrair(config, fonte.json_layout, janela)), []
        gravando = True
        linhas = [e for e in emitidos if isinstance(e, LinhaExtraida)]
        avisos = [e for e in emitidos if isinstance(e, ErroLinha) and e.aviso]
        erros_linha = [e for e in emitidos if isinstance(e, ErroLinha) and not e.aviso]
        if aviso_periodo is not None:
            avisos.insert(0, aviso_periodo)
        if (fonte.cod_destino == DESTINO_SALDO_FUNDO
                and not getattr(conector, "tem_historico", True)):
            # extracao R35: posição única (API REST, demonstração) — o saldo é
            # do dia do fechamento representado: fim da janela − defasagem
            for linha in linhas:
                linha.dat_saldo = dat_padrao
        if somente_dias_sem_saldo and linhas:
            linhas, aviso_pulados = _sem_dias_ja_carregados(fonte, linhas, janela, dat_padrao)
            if aviso_pulados:
                avisos.append(aviso_pulados)
        if eh_lancamento:
            # extracao R29: uma gravação da staging por fonte (tela × agendador);
            # tomada DEPOIS da chamada à origem, ANTES das travas dos anos
            from .exercicio_service import travar_fonte

            travar_fonte(fonte.seq_fonte_extracao)
            linhas, descartes, anos_abertos = _sem_exercicio_fechado(linhas, janela, alvos)
            # a substituição da janela apaga staging e automáticos do escopo:
            # espera o processamento em curso desses anos (senão o DELETE
            # esbarra nos lançamentos que ele ainda não comitou — FK). Ordem:
            # fonte → exercício → regras → processamento (sem ciclo: o
            # processamento nunca toma a trava da fonte)
            from .exercicio_service import travar_processamento, travar_regras

            travar_regras()
            for ano_aberto in sorted(anos_abertos):
                travar_processamento(fonte.seq_sistema_origem, ano_aberto)
            avisos += descartes
            com_conta = staging_service.layout_traz_conta(fonte.json_layout)
            if linhas:
                # conta/documento maior que a coluna é erro DA LINHA, não do lote
                validas = []
                for n, linha in enumerate(linhas, start=1):
                    excesso = staging_service.conta_excedente(linha, com_conta)
                    if excesso:
                        erros_linha.append(ErroLinha(numero=n, arquivo="linha extraída",
                                                     mensagem=excesso))
                    else:
                        validas.append(linha)
                linhas = validas

        if fonte.cod_destino == DESTINO_POSICAO_CONTABIL:
            # extracao R36: posição contábil — uma carga por dia que veio na
            # resposta (dia da janela sem linhas fica intocado)
            inseridas, erros_pos, itens_pos = _carregar_posicao(fonte, linhas)
            erros_linha += erros_pos
            erros = len(erros_linha)
            # o aviso do reprocessamento vai À FRENTE (sobrevive ao corte do detalhe)
            primeiro = ([{"mensagem": aviso_periodo.mensagem}] if aviso_periodo is not None else [])
            itens = primeiro + itens_pos + [
                {"linha": e.numero, "mensagem": f"{e.arquivo}: {e.mensagem}"}
                for e in (erros_linha + [a for a in avisos if a is not aviso_periodo])]
            detalhe = _ser(itens) if itens else None
            if inseridas == 0 and erros == 0:
                status = STATUS_SEM_DADOS
            elif inseridas == 0:
                status = STATUS_ERRO
            elif erros > 0:
                status = STATUS_PARCIAL
            else:
                status = STATUS_SUCESSO
        elif fonte.cod_destino == DESTINO_DOCUMENTO_PAGAR:
            # extracao R40: a posição da data (janela fim − defasagem); resposta
            # vazia bem-sucedida zera a fila; lote recusado é ERRO sem gravar.
            # Erro do CONECTOR (coluna ausente, falha da requisição, lista
            # ausente) aborta: a linha que não chegou seria tratada como
            # ausente e a fila seria apagada (revisão A1)
            if erros_linha:
                inseridas, erros_doc, itens_doc = 0, [], []
                erro_lote = ("A posição não foi gravada: a origem devolveu linha(s) com erro e a fila "
                             "anterior foi mantida.")
            else:
                inseridas, erros_doc, itens_doc, erro_lote = _carregar_documentos(fonte, linhas, dat_padrao)
            erros_linha += erros_doc
            erros = len(erros_linha)
            itens = itens_doc + [{"linha": e.numero, "mensagem": f"{e.arquivo}: {e.mensagem}"}
                                 for e in (erros_linha + avisos)]
            if erro_lote:
                itens.insert(0, {"mensagem": erro_lote})
                status, erros = STATUS_ERRO, max(erros, 1)
            elif inseridas == 0 and erros > 0:
                status = STATUS_ERRO
            elif erros > 0:
                status = STATUS_PARCIAL
            else:
                status = STATUS_SUCESSO   # inclusive posição vazia (fila zerada)
            detalhe = _ser(itens) if itens else None
        elif fonte.cod_destino in (DESTINO_PAGAMENTO, DESTINO_DEVOLUCAO, DESTINO_LIBERACAO_ORIGEM, DESTINO_REPASSE):
            # extracao R42/R43/R44: regrava pela chave e reabre, apropria ou
            # confirma a remessa pelo documento; linha inválida é erro só dela
            from .devolucao_service import importar_devolucoes
            from .liberacao_origem_service import importar_liberacoes_origem
            from .pagamento_carga_service import importar_pagamentos
            from .repasse_carga_service import importar_repasses

            importar = {DESTINO_PAGAMENTO: importar_pagamentos, DESTINO_DEVOLUCAO: importar_devolucoes,
                        DESTINO_LIBERACAO_ORIGEM: importar_liberacoes_origem,
                        DESTINO_REPASSE: importar_repasses}[fonte.cod_destino]
            if fonte.cod_destino == DESTINO_REPASSE and erros_linha:
                # extracao R46: falha do conector aborta — nada é gravado nem removido
                inseridas, erros_pag, avisos_pag = 0, [], []
            elif fonte.cod_destino == DESTINO_LIBERACAO_ORIGEM:
                # revisão M1 da CH-47c: falha do conector não expira remessa
                inseridas, erros_pag, avisos_pag = importar(fonte, linhas, expirar_vencidas=not erros_linha)
            else:
                inseridas, erros_pag, avisos_pag = importar(fonte, linhas)
            erros_linha += erros_pag
            avisos += avisos_pag
            erros = len(erros_linha)
            itens = [{"linha": e.numero, "mensagem": f"{e.arquivo}: {e.mensagem}"}
                     for e in (erros_linha + avisos)]
            if inseridas == 0 and erros == 0:
                status = STATUS_SEM_DADOS
            elif inseridas == 0:
                status = STATUS_ERRO
            elif erros > 0:
                status = STATUS_PARCIAL
            else:
                status = STATUS_SUCESSO
            detalhe = _ser(itens) if itens else None
        elif fonte.cod_destino == DESTINO_ANULACAO:
            # extracao R31: registra as anulações por chave e marca os
            # lançamentos do documento — sem staging nem processamento
            from .anulacao_service import registrar_anulacoes

            inseridas, marcados, processadas, erros_anul, avisos_anul = \
                registrar_anulacoes(fonte, linhas)
            erros_linha += erros_anul
            avisos += avisos_anul
            erros = len(erros_linha)
            itens = [{"linha": e.numero, "mensagem": f"{e.arquivo}: {e.mensagem}"}
                     for e in (erros_linha + avisos)]
            if processadas:
                itens.insert(0, {"mensagem": f"{marcados} lançamento(s) marcado(s) como cancelado(s)"})
            detalhe = _ser(itens) if itens else None
            if processadas == 0 and erros == 0:
                status = STATUS_SEM_DADOS  # nada a anular (ou tudo de exercício fechado)
            elif processadas == 0:
                status = STATUS_ERRO
            elif erros > 0:
                status = STATUS_PARCIAL
            else:
                status = STATUS_SUCESSO
        elif not linhas and not erros_linha:
            status = STATUS_SEM_DADOS
            if eh_lancamento:
                detalhe = _ser([{
                    "mensagem": "nenhuma linha extraída para staging — carga não efetuada"
                }])
            elif avisos:
                detalhe = _ser(
                    [{"linha": a.numero, "mensagem": f"{a.arquivo}: {a.mensagem}"} for a in avisos]
                )
        else:
            detalhe_erros = [
                {"linha": e.numero, "mensagem": f"{e.arquivo}: {e.mensagem}",
                 # extracao R33: dia do arquivo recusado (lido pela repescagem)
                 **({"dia_recusado": e.dia_recusado.isoformat()}
                    if getattr(e, "dia_recusado", None) else {})}
                for e in (erros_linha + avisos)
            ]
            if eh_lancamento:
                # Reextração SUBSTITUI (extracao R25): mesma fonte, exercícios
                # e janela — só quando há linhas novas (resposta vazia
                # transitória não apaga a carga anterior)
                if linhas:
                    # só anos ABERTOS (relidos sob a trava): ano que fechou
                    # durante a extração não tem staging nem lançamento apagados
                    staging_service.substituir_janela(
                        fonte.seq_fonte_extracao, anos_abertos,
                        janela.data_inicio, janela.data_fim)
                # Destino LANCAMENTO → grava as linhas cruas na staging (F4.1)
                inseridas = staging_service.gravar_lote(
                    fonte.seq_fonte_extracao, execucao.seq_execucao_extracao,
                    janela.data_fim.year, linhas,
                    com_conta=staging_service.layout_traz_conta(fonte.json_layout),
                )
                for linha in linhas:
                    movimento = staging_service._como_data(linha.dat_saldo)
                    if movimento is not None:
                        ano_linha = staging_service.ano_da_linha(linha, janela.data_fim.year)
                        # exercício diferente do ano do movimento (ajuste do
                        # anterior): não há mês civil do exercício a conferir
                        if movimento.year == ano_linha:
                            meses_conferir.setdefault(ano_linha, set()).add(movimento.month)
                erros = len(erros_linha)
            else:
                if linhas:
                    resultado = importar_lote(
                        [_linha_lote(l, dat_padrao) for l in linhas],
                        dat_saldo_lote=dat_padrao,
                        sigla_sistema=sistema.txt_sigla,
                        arquivo_origem=fonte.nom_fonte,
                    )
                    inseridas = resultado.linhas_inseridas
                    fundos_novos = len(resultado.fundos_auto_cadastrados)
                    if resultado.saldos_com_movimentacao_mantida:
                        # saldo-por-fundo R26: sem coluna na execução — só log
                        logger.info("fonte %s: %d saldo(s) com aplicações/resgates mantidos",
                                    fonte.seq_fonte_extracao,
                                    resultado.saldos_com_movimentacao_mantida)
                    detalhe_erros = resultado.detalhe_erros + detalhe_erros
                erros = len(erros_linha) + (resultado.linhas_com_erro if linhas else 0)
            detalhe = _ser(detalhe_erros)
            if inseridas == 0 and erros > 0:
                status = STATUS_ERRO
            elif erros > 0:
                status = STATUS_PARCIAL
            else:
                status = STATUS_SUCESSO
        status, com_alerta = _com_alerta(status)
        detalhe = com_alerta or detalhe
    except Exception as exc:  # runtime: config/credencial/conexão/extração
        db.session.rollback()
        db.session.add(execucao)  # rollback descartou a execução em flush
        status = STATUS_ERRO
        inseridas = erros = fundos_novos = 0
        from sqlalchemy.exc import SQLAlchemyError

        if gravando and isinstance(exc, SQLAlchemyError):
            # erro do banco da aplicação: SQL, índice e parâmetros só no log
            logger.exception("Falha de banco na execução da fonte %s", fonte.seq_fonte_extracao)
            mensagem = "Falha ao gravar a carga no banco da aplicação (detalhe no log do servidor)."
        else:
            mensagem = getattr(exc, "mensagem", None) or str(exc)
        detalhe = _ser([{"mensagem": mensagem}])
        # o alerta vale também quando a execução falha (o dia sai da janela)
        _, com_alerta = _com_alerta(status)
        detalhe = com_alerta or detalhe

    execucao.num_duracao_segundos = round(time.monotonic() - cronometro, 3)
    execucao.cod_status = status
    execucao.qtd_linhas_inseridas = inseridas
    execucao.qtd_linhas_erro = erros
    execucao.qtd_fundos_auto_cadastrados = fundos_novos
    execucao.txt_detalhe_erros = detalhe
    db.session.commit()

    # Classificação (F4.3) — DEPOIS do commit que fecha a extração, e fora do
    # try dela de propósito: a carga já terminou e deu o que deu; falha de
    # classificação não pode reclassificá-la. Processa por SISTEMA DE ORIGEM
    # (o grão é o mapeamento; um sistema tem N fontes), e cada falha vira uma
    # execução de mapeamento ERRO, registrada lá.
    if fonte.cod_destino == DESTINO_LANCAMENTO:
        # import tardio: processamento_service importa daqui (regra/staging)
        from ..models.execucao_mapeamento import DISPARO_AUTOMATICO
        from .processamento_service import processar_sistema_origem

        processar_sistema_origem(fonte.seq_sistema_origem, disparo=DISPARO_AUTOMATICO)

    if fonte.cod_destino == DESTINO_LANCAMENTO and meses_conferir and status != STATUS_ERRO:
        # extracao R30: conferência de totais origem × staging, por mês que
        # recebeu linhas — DEPOIS do processamento (não atrasa os lançamentos)
        # e NUNCA interrompe a carga
        from .conferencia_carga_service import conferir

        try:
            conferir(fonte, conector, config, janela, meses_conferir, disparo)
        except Exception:
            db.session.rollback()
            logger.exception("Falha na conferência de totais da fonte %s", fonte.seq_fonte_extracao)

    return execucao


def testar_conexao_fonte(seq_fonte: int) -> ResultadoTeste:
    """Resolve credenciais como a execução; NÃO registra execução (R9)."""
    fonte = _obter_fonte(seq_fonte)
    conector = _validar_tipo_conector(fonte.cod_tipo_conector)
    _validar_config(conector, fonte.json_config or {})
    config = resolver_config(fonte.json_config or {}, conector.schema_config)
    # extracao R47: o confinamento enxerga o valor resolvido
    _validar_schema_config(conector, config)
    return conector.testar_conexao(config)


# --------------------------------------------------------------------------
# Leitura para telas (R10/R11/R12)
# --------------------------------------------------------------------------

_MASCARA_SECRETO = ""  # input secreto nunca traz valor; vazio = preserva atual


def _ultima_execucao(seq_fonte: int) -> ExecucaoExtracao | None:
    return (
        ExecucaoExtracao.query
        .filter_by(seq_fonte_extracao=seq_fonte)
        .order_by(ExecucaoExtracao.seq_execucao_extracao.desc())
        .first()
    )


def listar_fontes(nome: str | None = None, tipo: str | None = None,
                  status: str | None = None) -> list[dict]:
    """Fontes para a listagem, com o status da última execução (R10)."""
    consulta = FonteExtracao.query
    if nome:
        consulta = consulta.filter(FonteExtracao.nom_fonte.ilike(f"%{nome}%"))
    if tipo:
        consulta = consulta.filter_by(cod_tipo_conector=tipo)
    if status == "ativo":
        consulta = consulta.filter_by(ind_status="A")
    elif status == "inativo":
        consulta = consulta.filter_by(ind_status="I")

    sistemas = {s.seq_sistema_origem: s.txt_sigla for s in SistemaExterno.query.all()}
    fontes = []
    for f in consulta.order_by(FonteExtracao.nom_fonte).all():
        ultima = _ultima_execucao(f.seq_fonte_extracao)
        fontes.append({
            "seq_fonte_extracao": f.seq_fonte_extracao,
            "nom_fonte": f.nom_fonte,
            "cod_tipo_conector": f.cod_tipo_conector,
            "sistema_origem": sistemas.get(f.seq_sistema_origem, ""),
            "txt_cron": f.txt_cron or "",
            "txt_horarios_repescagem": f.txt_horarios_repescagem or "",
            "ativo": f.ind_status == "A",
            "ultima_status": ultima.cod_status if ultima else None,
            "ultima_em": ultima.dat_inicio_execucao if ultima else None,
        })
    return fontes


def obter_fonte_para_edicao(seq_fonte: int) -> dict:
    """Config com campos secretos mascarados — a tela nunca vê o valor (R12/D2)."""
    fonte = _obter_fonte(seq_fonte)
    conector = _validar_tipo_conector(fonte.cod_tipo_conector)
    secretos = set()
    try:
        from ..extracao.credenciais import campos_secretos
        secretos = campos_secretos(conector.schema_config)
    except Exception:
        pass
    config = dict(fonte.json_config or {})
    for campo in secretos:
        if campo in config:
            config[campo] = _MASCARA_SECRETO
    sistemas = {s.seq_sistema_origem: s.txt_sigla for s in SistemaExterno.query.all()}
    return {
        "seq_fonte_extracao": fonte.seq_fonte_extracao,
        "nom_fonte": fonte.nom_fonte,
        "cod_tipo_conector": fonte.cod_tipo_conector,
        "cod_destino": fonte.cod_destino,
        "sistema_origem": sistemas.get(fonte.seq_sistema_origem, ""),
        "txt_cron": fonte.txt_cron or "",
        "txt_horarios_repescagem": fonte.txt_horarios_repescagem or "",
        "ind_somente_dias_sem_saldo": fonte.ind_somente_dias_sem_saldo == 'S',
        "num_defasagem_dias": fonte.num_defasagem_dias or 0,
        "num_dias_retroativos": fonte.num_dias_retroativos or 0,
        # sem esta chave o select da tela nunca vinha marcado e salvar apagava a conta
        "seq_conta_destino": fonte.seq_conta_destino,
        "json_config": config,
        "json_layout": fonte.json_layout,  # pré-carga do editor de layout (R17)
    }


def montar_layout_do_form(valores: dict) -> dict | None:
    """Layout do editor (R17): o cliente serializa escalares + colunas em
    `json_layout_raw`. Aqui só desserializa; a validação de conteúdo
    (transformação/destino/estrutura) fica no `_validar_layout` do cadastro,
    para não duplicar regra. Conector sem layout não envia o campo → None."""
    raw = (valores.get("json_layout_raw") or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        raise RegraNegocioError("Layout inválido: JSON malformado")


def montar_config_do_form(seq_fonte: int | None, cod_tipo_conector: str,
                          valores: dict) -> dict:
    """Monta o json_config a partir do form: campo secreto enviado vazio
    preserva o valor atual da fonte (na edição); ausente/vazio na criação
    simplesmente não entra (R12/D2)."""
    conector = _validar_tipo_conector(cod_tipo_conector)
    from ..extracao.credenciais import campos_secretos
    secretos = campos_secretos(conector.schema_config)
    atual = {}
    if seq_fonte is not None:
        fonte = _obter_fonte(seq_fonte)
        atual = dict(fonte.json_config or {})

    config = {}
    descricao_campos = set(conector.schema_config.model_fields)
    for campo in descricao_campos:
        valor = valores.get(campo)
        if campo in secretos and (valor is None or valor == ""):
            if campo in atual:
                config[campo] = atual[campo]  # preserva o segredo existente
            continue
        if valor is not None and valor != "":
            if (conector.schema_config.model_json_schema().get("properties", {})
                    .get(campo, {}).get("type") == "array" and isinstance(valor, str)):
                # extracao R34: lista vinda do textarea JSON
                texto = valor.strip()
                if not texto:
                    continue
                erro = RegraNegocioError(f"Configuração inválida: '{campo}' deve ser uma lista em JSON.")
                if len(texto) > 20_000:
                    raise erro
                try:
                    valor = json.loads(texto)
                except (ValueError, RecursionError):
                    raise erro from None
                if not isinstance(valor, list):
                    raise erro
                if not valor:
                    continue
            config[campo] = valor
    return config


def listar_execucoes(seq_fonte: int | None = None, status: str | None = None,
                     limite: int = 200) -> list[dict]:
    """Histórico de execuções, mais recentes primeiro, com detalhe de erros (R11)."""
    consulta = ExecucaoExtracao.query
    if seq_fonte is not None:
        consulta = consulta.filter_by(seq_fonte_extracao=seq_fonte)
    if status:
        consulta = consulta.filter_by(cod_status=status)

    nomes = {f.seq_fonte_extracao: f.nom_fonte for f in FonteExtracao.query.all()}
    execucoes = []
    for e in (consulta.order_by(ExecucaoExtracao.seq_execucao_extracao.desc())
              .limit(limite).all()):
        try:
            detalhe = json.loads(e.txt_detalhe_erros) if e.txt_detalhe_erros else []
        except (ValueError, TypeError):
            detalhe = [{"mensagem": e.txt_detalhe_erros}]
        execucoes.append({
            "seq_execucao_extracao": e.seq_execucao_extracao,
            "nom_fonte": nomes.get(e.seq_fonte_extracao, ""),
            "cod_status": e.cod_status,
            "cod_disparo": e.cod_disparo,
            "dat_inicio_execucao": e.dat_inicio_execucao,
            "num_duracao_segundos": e.num_duracao_segundos,
            "dat_janela_inicio": e.dat_janela_inicio,
            "dat_janela_fim": e.dat_janela_fim,
            "qtd_linhas_inseridas": e.qtd_linhas_inseridas,
            "qtd_linhas_erro": e.qtd_linhas_erro,
            "qtd_fundos_auto_cadastrados": e.qtd_fundos_auto_cadastrados,
            "detalhe_erros": detalhe,
        })
    return execucoes


__all__ = [
    'DISPARO_AGENDADO',
    'DISPARO_MANUAL',
    'JANELA_MAXIMA_DIAS',
    'alterar_fonte',
    'criar_fonte',
    'executar_fonte',
    'inativar_fonte',
    'listar_execucoes',
    'listar_fontes',
    'montar_config_do_form',
    'montar_janela',
    'montar_layout_do_form',
    'obter_fonte_para_edicao',
    'testar_conexao_fonte',
]



# --------------------------------------------------------------------------
# Repescagem (extracao R32)
# --------------------------------------------------------------------------

def _recusou_o_dia(execucao, dia) -> bool:
    """O arquivo DESTE dia foi recusado inteiro (extracao R33) — a execução
    PARCIAL por outros dias da janela não conta como carga do dia."""
    if not execucao.txt_detalhe_erros:
        return False
    try:
        itens = json.loads(execucao.txt_detalhe_erros)
    except ValueError:
        return False
    return any(isinstance(i, dict) and i.get("dia_recusado") == dia.isoformat() for i in itens)


def _dia_alvo_carregado(fonte, hoje) -> bool:
    if fonte.ind_somente_dias_sem_saldo != 'S' or fonte.cod_destino != DESTINO_SALDO_FUNDO:
        return False
    from .situacao_saldo_service import dias_carregados

    alvo = hoje - timedelta(days=fonte.num_defasagem_dias or 0)
    return bool(dias_carregados(fonte.seq_sistema_origem, alvo, alvo))


def _gravou_o_dia(fonte, execucao, hoje) -> bool:
    """extracao R35: com "só dias sem saldo", a execução pode terminar SUCESSO
    sem gravar nada — a carga do dia só conta se gravou algo ou se o dia-alvo
    (hoje − defasagem) tem saldo desta origem."""
    if fonte.ind_somente_dias_sem_saldo != 'S' or fonte.cod_destino != DESTINO_SALDO_FUNDO:
        return True
    if execucao.qtd_linhas_inseridas:
        return True
    from .situacao_saldo_service import dias_carregados

    alvo = hoje - timedelta(days=fonte.num_defasagem_dias or 0)
    return bool(dias_carregados(fonte.seq_sistema_origem, alvo, alvo))


def motivo_para_nao_repescar(fonte) -> str | None:
    """`None` = repescar; senão o motivo de dispensar (só vai ao log — a linha
    de execução esconderia o resultado da manhã na lista de fontes).

    Já carregou = execução de HOJE em SUCESSO/PARCIAL cuja janela chega a hoje
    (backfill antigo não conta). A última de hoje em ERRO repesca sempre;
    SEM_DADOS ou nenhuma, só se a janela padrão tem dia útil."""
    from datetime import datetime, time as hora

    from .calendario_bancario_service import dias_uteis, feriados_bancarios

    if fonte.ind_status != 'A':
        return "fonte inativa"
    hoje = relogio.hoje()
    de_hoje = (ExecucaoExtracao.query
               .filter(ExecucaoExtracao.seq_fonte_extracao == fonte.seq_fonte_extracao,
                       ExecucaoExtracao.dat_inicio_execucao >= datetime.combine(hoje, hora.min))
               .order_by(ExecucaoExtracao.dat_inicio_execucao.desc(),
                         ExecucaoExtracao.seq_execucao_extracao.desc()).all())
    if any(e.cod_status in (STATUS_SUCESSO, STATUS_PARCIAL) and e.dat_janela_fim >= hoje
           and not _recusou_o_dia(e, hoje) and _gravou_o_dia(fonte, e, hoje) for e in de_hoje):
        return "a carga de hoje já foi feita"
    if _dia_alvo_carregado(fonte, hoje):
        # extracao R35: com "só dias sem saldo", o dia-alvo já tem saldo desta
        # origem (a execução pode ter terminado SEM_DADOS por isso)
        return "a carga de hoje já foi feita"
    if de_hoje and de_hoje[0].cod_status == STATUS_ERRO:
        return None
    if (fonte.cod_destino == DESTINO_POSICAO_CONTABIL
            and ((fonte.json_config or {}).get("query_periodo_aberto") or "").strip()):
        return None  # extracao R37: a janela efetiva vem da consulta (recua)
    janela = montar_janela(None, None, fonte.num_dias_retroativos or 0)
    if not dias_uteis(janela.data_inicio, janela.data_fim,
                      feriados_bancarios(janela.data_inicio, janela.data_fim)):
        return "a janela não tem dia útil"
    return None


def repescar_fonte(seq_fonte: int) -> ExecucaoExtracao | None:
    """Horário extra da fonte (extracao R32): executa com disparo REPESCAGEM
    só se o dia ficou sem carga; senão devolve None e registra no log."""
    fonte = _obter_fonte(seq_fonte)
    motivo = motivo_para_nao_repescar(fonte)
    if motivo:
        logger.info("repescagem-dispensada fonte=%s: %s", seq_fonte, motivo)
        return None
    return executar_fonte(seq_fonte, disparo=DISPARO_REPESCAGEM)
