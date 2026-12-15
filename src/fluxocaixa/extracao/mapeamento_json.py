"""Resolvedor de mapeamento JSON pontilhado (spec R20).

Dirige a conversão de uma resposta JSON de API em `LinhaExtraida` a partir do
`json_layout` do conector `API_REST`: `lista_path` (caminho pontilhado até o
array de itens; ausente ⇒ a resposta é 1 item) e `campos` (cada um: `caminho`
pontilhado relativo ao item → `destino` de `LinhaExtraida`, com transformação
opcional). Dep-free — navega `a.b.c` em dicts/listas. JSONPath completo fica
como evolução.
"""
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, field_validator

from .conector import ErroLinha, LinhaExtraida
from .parser_arquivo import _DESTINO_COMPOSTO, _DESTINOS_SIMPLES, TRANSFORMACOES

_MONETARIOS = {"val_saldo", "val_aplicacoes", "val_resgates"}
# extracao R31: chave do documento e anulação — só nos conectores de
# mapeamento (API/SQL); o parser de arquivo não os repassa
_DESTINOS_MAPEAMENTO = _DESTINOS_SIMPLES | {"cod_documento", "cod_documento_anulacao",
                                            "dat_cancelamento"}
# extracao R36: posição contábil por conta (valores validados pelo serviço:
# sem arredondar — 3 casas é erro da linha, não corte)
_VALORES_POSICAO = {"val_conta_corrente", "val_aplicacao", "val_total"}
_DESTINOS_POSICAO = _VALORES_POSICAO | {"cod_fonte", "cod_unidade_gestora",
                                        "sgl_unidade_gestora", "nom_conta", "nom_fonte"}
_DESTINOS_MAPEAMENTO = _DESTINOS_MAPEAMENTO | _DESTINOS_POSICAO
# extracao R40 (CH-44a): documentos a pagar — chegam CRUS num dicionário da
# linha (`LinhaExtraida.documento`); quem converte e valida é o serviço.
# Documento, fonte, banco, agência e conta reaproveitam os destinos acima.
_DESTINOS_DOCUMENTO = {"cod_orgao", "cod_natureza", "cod_credor", "cod_complemento", "nom_credor", "dsc_item",
                       "dat_emissao", "dat_programacao", "num_ano_competencia", "num_mes_competencia",
                       "cod_classe_prioridade", "cod_situacao", "ind_restos_a_pagar", "cod_tipo_documento",
                       "val_documento", "val_retencao"}
_DESTINOS_MAPEAMENTO = _DESTINOS_MAPEAMENTO | _DESTINOS_DOCUMENTO
# extracao R42 (CH-46b2): pagamentos — também crus no dicionário da linha;
# órgão vem de _DESTINOS_DOCUMENTO, número e cancelamento dos destinos simples
_DESTINOS_PAGAMENTO = {"dat_pagamento", "val_pagamento", "cod_documento_origem", "dsc_pagamento"}
_DESTINOS_MAPEAMENTO = _DESTINOS_MAPEAMENTO | _DESTINOS_PAGAMENTO
# extracao R43 (CH-46c): devoluções — também cruas
_DESTINOS_DEVOLUCAO = {"dat_devolucao", "val_devolucao", "cod_documento_pagamento", "cod_tipo_devolucao",
                       "dsc_tipo_devolucao"}
_DESTINOS_MAPEAMENTO = _DESTINOS_MAPEAMENTO | _DESTINOS_DEVOLUCAO
# extracao R44 (CH-47c): liberações registradas na origem — também cruas;
# documento, órgão e classe de prioridade reaproveitam os destinos acima; o
# resto tem nome próprio — `dat_registro` é destino simples dos lançamentos e
# `cod_fonte` liga o modo da posição contábil (revisão A1 da CH-47c)
_DESTINOS_LIBERACAO_ORIGEM = {"num_registro_liberacao", "dat_registro_liberacao", "val_registro_liberacao",
                              "cod_fonte_liberacao", "cod_classe_prioridade"}
_DESTINOS_MAPEAMENTO = _DESTINOS_MAPEAMENTO | _DESTINOS_LIBERACAO_ORIGEM
# extracao R46 (CH-49d): repasses — nomes próprios (`num_ano_exercicio` é destino
# simples da posição contábil); órgão reaproveita o destino cru do documento
_DESTINOS_REPASSE = {"num_ano_repasse", "num_mes_repasse", "val_repasse"}
_DESTINOS_MAPEAMENTO = _DESTINOS_MAPEAMENTO | _DESTINOS_REPASSE
#: destinos que vão crus para `LinhaExtraida.documento` (o serviço valida)
_DESTINOS_CRUS = (_DESTINOS_DOCUMENTO | _DESTINOS_PAGAMENTO | _DESTINOS_DEVOLUCAO | _DESTINOS_LIBERACAO_ORIGEM
                  | _DESTINOS_REPASSE)
# extracao R41 (CH-44c): o editor oferece só os campos do destino da fonte
_CHAVE_CONTA = {"cod_banco", "num_agencia", "num_conta"}
_CAMPOS_SALDO = sorted(_DESTINOS_SIMPLES | {"cod_documento", "cod_documento_anulacao",
                                             "dat_cancelamento"}) + [_DESTINO_COMPOSTO]
CAMPOS_POR_DESTINO = {
    "SALDO_FUNDO": _CAMPOS_SALDO,
    "LANCAMENTO": _CAMPOS_SALDO,
    "ANULACAO": _CAMPOS_SALDO,
    "POSICAO_CONTABIL": sorted(_DESTINOS_POSICAO | _CHAVE_CONTA | {"dat_saldo", "num_ano_exercicio"}),
    "DOCUMENTO_PAGAR": sorted(_DESTINOS_DOCUMENTO | _CHAVE_CONTA | {"cod_documento", "cod_fonte"}),
    "PAGAMENTO": sorted(_DESTINOS_PAGAMENTO | {"cod_orgao", "cod_documento", "dat_cancelamento"}),
    "DEVOLUCAO": sorted(_DESTINOS_DEVOLUCAO | {"cod_orgao", "cod_documento"}),
    "LIBERACAO_ORIGEM": sorted(_DESTINOS_LIBERACAO_ORIGEM | {"cod_orgao", "cod_documento"}),
    "REPASSE": sorted(_DESTINOS_REPASSE | {"cod_orgao"}),
}
# opcionais do documento: ausente na resposta = não informado (revisão R2);
# chave e obrigatórios ausentes continuam erro da linha
_DOCUMENTO_OPCIONAIS = {"cod_documento_origem", "dsc_pagamento", "cod_documento_pagamento", "cod_tipo_devolucao",
                        "dsc_tipo_devolucao", "nom_credor", "dsc_item", "num_ano_competencia", "num_mes_competencia",
                        "cod_classe_prioridade", "cod_situacao", "ind_restos_a_pagar", "cod_tipo_documento",
                        "val_retencao", "cod_fonte_liberacao"}
# Transformações aplicáveis a valor de API (as que não dependem de layout de arquivo)
_TRANSF_API = {"somente_digitos", "codigo_antes_hifen"}


class _CaminhoAusente(Exception):
    pass


class CampoMapa(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caminho: str
    destino: str
    transformacao: str | None = None

    @field_validator("destino")
    @classmethod
    def _destino_valido(cls, v: str) -> str:
        if v != _DESTINO_COMPOSTO and v not in _DESTINOS_MAPEAMENTO:
            raise ValueError(f"destino inválido: '{v}'")
        return v

    @field_validator("transformacao")
    @classmethod
    def _transf_valida(cls, v):
        if v is not None and v not in _TRANSF_API:
            raise ValueError(
                f"transformação '{v}' não aplicável ao mapeamento de API "
                f"(disponíveis: {', '.join(sorted(_TRANSF_API))})"
            )
        return v


class LayoutApiRest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lista_path: str | None = None
    campos: list[CampoMapa]
    # Destino LANCAMENTO (F4.1): guarda a linha crua em LinhaExtraida.json_atributos
    capturar_atributos: bool = False


def navegar(obj, caminho: str):
    """Segue `a.b.c` em dicts/listas (segmento numérico = índice de lista)."""
    atual = obj
    for seg in caminho.split("."):
        if isinstance(atual, dict):
            if seg not in atual:
                raise _CaminhoAusente(caminho)
            atual = atual[seg]
        elif isinstance(atual, list) and seg.isdigit():
            idx = int(seg)
            if idx >= len(atual):
                raise _CaminhoAusente(caminho)
            atual = atual[idx]
        else:
            raise _CaminhoAusente(caminho)
    return atual


def tem_lista(resposta, lista_path: str | None) -> bool:
    """A resposta traz o caminho da lista? (documentos a pagar: ausente é
    erro, não fila vazia — extracao R40.)"""
    if lista_path is None:
        return True
    try:
        navegar(resposta, lista_path)
    except _CaminhoAusente:
        return False
    return True


def itens(resposta, lista_path: str | None):
    """Array em `lista_path`, ou `[resposta]` se `lista_path` é None."""
    if lista_path is None:
        return [resposta]
    try:
        arr = navegar(resposta, lista_path)
    except _CaminhoAusente:
        return []
    return arr if isinstance(arr, list) else [arr]


def _coagir(destino: str, valor):
    if destino in _VALORES_POSICAO:
        if valor is None or str(valor).strip() == "":
            return None  # o serviço diz qual é obrigatório
        try:
            return Decimal(str(valor).strip())
        except (InvalidOperation, ValueError):
            raise ValueError(f"valor monetário inválido para {destino}: {valor!r}")
    if destino in _DESTINOS_POSICAO:
        return None if valor is None else str(valor)
    if destino in ("val_aplicacoes", "val_resgates") and (
            valor is None or str(valor).strip() == ""):
        return None  # saldo-por-fundo R26: não informado
    if destino in _MONETARIOS:
        try:
            return Decimal(str(valor)).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            raise ValueError(f"valor monetário inválido para {destino}: {valor!r}")
    if destino == "num_ano_exercicio":
        try:
            return int(str(valor).strip())
        except ValueError:
            raise ValueError(f"exercício inválido: {valor!r}")
    if destino in ("dat_saldo", "dat_registro", "dat_cancelamento"):
        from datetime import date, datetime

        if isinstance(valor, date) and not isinstance(valor, datetime):
            return valor
        if isinstance(valor, datetime):
            return valor.date()
        try:
            return date.fromisoformat(str(valor)[:10])
        except ValueError:
            raise ValueError(f"data inválida para {destino}: {valor!r}")
    return str(valor)


_DESTINOS_DE_CONTA = {"cod_banco", "num_agencia", "num_conta"}


def _inteiro_decimal(destino, valor):
    """Exercício vindo como número decimal inteiro (2169.0) vira 2169."""
    if destino == "num_ano_exercicio" and valor is not None:
        texto = str(valor).strip()
        try:
            numero = Decimal(texto)
        except (InvalidOperation, ValueError):
            return valor
        if numero.is_finite() and numero == numero.to_integral_value():
            return str(int(numero))
    return valor


def mapear_item(item, layout, *, cod_banco: str, agencia: str, conta: str):
    """Um item da resposta → `LinhaExtraida` ou `ErroLinha` (pontual).

    `cod_banco` vem do config; `num_agencia`/`num_conta` vêm da conta
    consultada (não da resposta).
    """
    cfg = layout if isinstance(layout, LayoutApiRest) else LayoutApiRest.model_validate(layout)
    destino_vals: dict = {}
    documento: dict = {}
    posicao = any(c.destino == "cod_fonte" for c in cfg.campos)
    # layout de pagamentos (CH-46b2): o cancelamento é opcional e vai cru ao
    # serviço, que o lê como a data do pagamento (revisão M2)
    pagamento = any(c.destino in _DESTINOS_PAGAMENTO for c in cfg.campos)
    erro_previo = None
    try:
        for campo in cfg.campos:
            try:
                bruto = navegar(item, campo.caminho)
            except _CaminhoAusente:
                if (campo.destino in ("val_aplicacoes", "val_resgates") or campo.destino in _DOCUMENTO_OPCIONAIS
                        or (pagamento and campo.destino == "dat_cancelamento")):
                    continue  # ausente na resposta = não informado (saldo-por-fundo R26; extracao R40)
                raise
            if campo.transformacao:
                resultado = TRANSFORMACOES[campo.transformacao](str(bruto), None)
            else:
                resultado = bruto
            if campo.destino in _DESTINOS_CRUS or (pagamento and campo.destino == "dat_cancelamento"):
                documento[campo.destino] = resultado   # cru: o serviço valida
            elif campo.destino == "cod_documento" and resultado is None:
                continue   # nulo na origem = não trouxe (str(None) viraria o documento "None")
            elif campo.destino == "dat_cancelamento" and resultado in (None, ""):
                continue   # cancelamento nulo = não cancelado (pagamentos, CH-46b2); a anulação exige o seu
            elif campo.destino == _DESTINO_COMPOSTO:
                destino_vals["cod_fundo"], destino_vals["dsc_fundo"] = resultado
            elif resultado is None and campo.destino in _DESTINOS_DE_CONTA:
                continue  # nulo na origem = não trouxe (str(None) viraria 'None')
            elif posicao and campo.destino == "num_ano_exercicio" and (
                    resultado is None or str(resultado).strip() == ""):
                continue  # posição: exercício nulo = não informado
            elif posicao and campo.destino != "dat_saldo":
                try:
                    destino_vals[campo.destino] = _coagir(campo.destino, _inteiro_decimal(
                        campo.destino, resultado))
                except (ValueError, TypeError) as exc:
                    erro_previo = erro_previo or str(exc)  # a linha segue com a chave
            else:
                destino_vals[campo.destino] = _coagir(campo.destino, resultado)
    except _CaminhoAusente as exc:
        return ErroLinha(numero=0, arquivo=f"conta {conta}",
                         mensagem=f"campo ausente na resposta: {exc}")
    except (ValueError, TypeError) as exc:
        return ErroLinha(numero=0, arquivo=f"conta {conta}", mensagem=str(exc))

    return LinhaExtraida(
        # o banco mapeado tem prioridade sobre o do config, como agência/conta
        cod_banco=destino_vals.get("cod_banco", cod_banco),
        # agência/conta podem vir de colunas mapeadas (SQL) ou do parâmetro
        # (API, onde a conta consultada é conhecida) — o mapeado tem prioridade
        num_agencia=destino_vals.get("num_agencia", agencia),
        num_conta=destino_vals.get("num_conta", conta),
        cod_fundo=destino_vals.get("cod_fundo", ""),
        dsc_fundo=destino_vals.get("dsc_fundo", ""),
        val_saldo=destino_vals.get("val_saldo", Decimal(0)),
        val_aplicacoes=destino_vals.get("val_aplicacoes"),
        val_resgates=destino_vals.get("val_resgates"),
        dat_saldo=destino_vals.get("dat_saldo"),
        num_ano_exercicio=destino_vals.get("num_ano_exercicio"),
        dat_registro=destino_vals.get("dat_registro"),
        cod_documento=destino_vals.get("cod_documento"),
        cod_documento_anulacao=destino_vals.get("cod_documento_anulacao"),
        dat_cancelamento=destino_vals.get("dat_cancelamento"),
        **{d: destino_vals.get(d) for d in _DESTINOS_POSICAO},
        erro_previo=erro_previo,
        documento=documento or None,
        # Linha crua para a staging (F4.1) — só quando o layout pede
        json_atributos=dict(item) if getattr(cfg, "capturar_atributos", False)
        and isinstance(item, dict) else None,
    )
