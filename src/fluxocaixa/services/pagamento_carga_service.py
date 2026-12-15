"""Carga dos pagamentos da origem (extracao R42, desembolso R61; CH-46b2).

A fonte de destino Pagamentos devolve, por linha, órgão, número, data e valor
do pagamento (e, opcionais, o documento de origem que ele quita, a descrição
e o cancelamento). O grão é o pagamento: linhas da mesma chave (órgão,
número) somam. O pagamento nasce da carga (`cod_origem = 'A'`, não se altera
pela tela) e é apropriado pelo documento de origem (CH-46b1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from ..auth.contexto import cod_pessoa_atual
from ..extracao.conector import ErroLinha
from ..models.base import db
from ..utils import relogio

LIMITE_DOCUMENTO = 60
LIMITE_DESCRICAO = 255


def _texto(valor) -> str:
    return '' if valor is None else str(valor).replace('\x00', '').strip()


def _data(valor):
    """AAAA-MM-DD, dd/mm/aaaa (ano com 4 dígitos), `date` ou `datetime` —
    `datetime` vira data (revisão A1: o driver SQL devolve coluna de data
    como `datetime`, e compará-lo com `date` derrubava a carga)."""
    from datetime import datetime

    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = _texto(valor)[:10]
    try:
        return date.fromisoformat(texto)
    except ValueError:
        partes = texto.split('/')
        if len(partes) == 3 and len(partes[2]) == 4 and all(p.isascii() and p.isdigit() for p in partes):
            try:
                return date(int(partes[2]), int(partes[1]), int(partes[0]))
            except ValueError:
                pass
        raise ValueError(f"data inválida: {_texto(valor)[:30]}") from None


def _numero_texto(valor) -> str:
    """Código que o driver devolve como número (123.0) vira '123' (revisão R4)."""
    if isinstance(valor, (int, float, Decimal)) and not isinstance(valor, bool):
        numero = Decimal(str(valor))
        if numero.is_finite() and numero == numero.to_integral_value():
            return str(int(numero))
    return _texto(valor)


def _valor(bruto) -> Decimal:
    if isinstance(bruto, str) and '_' in bruto:   # '1_000' não é valor de origem (revisão R4)
        raise ValueError(f"valor inválido: {_texto(bruto)[:30]}")
    try:
        valor = Decimal(_texto(bruto).replace(',', '.')) if not isinstance(bruto, Decimal) else bruto
    except InvalidOperation:
        raise ValueError(f"valor inválido: {_texto(bruto)[:30]}") from None
    if not valor.is_finite():
        raise ValueError("o valor do pagamento deve ser positivo")
    if valor >= Decimal("1e16"):
        raise ValueError("valor do pagamento acima do permitido")
    valor = valor.quantize(Decimal("0.01"))   # arredonda ANTES de conferir o sinal (revisão M3)
    if valor <= 0:
        raise ValueError("o valor do pagamento deve ser positivo")
    return valor


@dataclass
class _Pagamento:
    cod_orgao: int
    cod_documento: str
    dat_pagamento: date
    valor: Decimal
    origem: str | None
    descricao: str | None
    cancelamento: date | None
    linhas: list = field(default_factory=list)


def _normalizar(numero: int, linha):
    """(chave, dados) ou ErroLinha."""
    extra = getattr(linha, 'documento', None) or {}
    erro_previo = getattr(linha, 'erro_previo', None)

    def erro(mensagem):
        return ErroLinha(numero=numero, arquivo="pagamento", mensagem=mensagem)

    if erro_previo:
        return erro(erro_previo)
    orgao_txt = _texto(extra.get('cod_orgao'))
    if orgao_txt.endswith('.0'):
        orgao_txt = orgao_txt[:-2]
    if not (orgao_txt.isascii() and orgao_txt.isdigit()) or len(orgao_txt) > 9:
        return erro(f"órgão inválido: {orgao_txt[:30] or 'vazio'}")
    documento = _numero_texto(getattr(linha, 'cod_documento', None))
    if not documento:
        return erro("informe o número do pagamento")
    if len(documento) > LIMITE_DOCUMENTO:
        return erro(f"número do pagamento com mais de {LIMITE_DOCUMENTO} caracteres")
    try:
        dia = _data(extra.get('dat_pagamento'))
        valor = _valor(extra.get('val_pagamento'))
        cancelamento = _data(extra.get('dat_cancelamento', getattr(linha, 'dat_cancelamento', None)))
    except ValueError as exc:
        return erro(str(exc))
    if dia is None:
        return erro("informe a data do pagamento")
    origem = _numero_texto(extra.get('cod_documento_origem')) or None
    if origem is not None and len(origem) > LIMITE_DOCUMENTO:
        return erro(f"documento de origem com mais de {LIMITE_DOCUMENTO} caracteres")
    descricao = (_texto(extra.get('dsc_pagamento')) or None)
    if descricao is not None:
        descricao = descricao[:LIMITE_DESCRICAO]
    return (int(orgao_txt), documento), _Pagamento(int(orgao_txt), documento, dia, valor, origem, descricao,
                                                   cancelamento, [numero])


def importar_pagamentos(fonte, linhas) -> tuple:
    """(gravados, erros, avisos) — erros e avisos como `ErroLinha`. Não comita:
    a execução da fonte confirma tudo junto; a apropriação pelo documento roda
    na mesma transação, sob a trava do lote."""
    from ..models import AnulacaoDocumento, Orgao, Pagamento
    from .pagamento_service import _sincronizar_documento, _trava_do_lote

    erros, avisos = [], []
    por_chave: dict = {}
    for numero, linha in enumerate(linhas, start=1):
        resultado = _normalizar(numero, linha)
        if isinstance(resultado, ErroLinha):
            erros.append(resultado)
            continue
        chave, dados = resultado
        existente = por_chave.get(chave)
        if existente is None:
            por_chave[chave] = dados
        else:   # grão = pagamento: linhas da mesma chave somam
            if (existente.dat_pagamento, existente.origem) != (dados.dat_pagamento, dados.origem):
                avisos.append(ErroLinha(numero=numero, arquivo="pagamento", aviso=True, mensagem=(
                    f"pagamento {chave[0]}/{chave[1]} com data ou documento de origem diferente da primeira linha: "
                    "valeu a primeira (revisão R2)")))
            existente.valor += dados.valor
            existente.cancelamento = existente.cancelamento or dados.cancelamento
            existente.linhas += dados.linhas
    orgaos = {o for (o,) in db.session.query(Orgao.cod_orgao).filter(
        Orgao.cod_orgao.in_({o for o, _d in por_chave}))} if por_chave else set()
    gravados, tocados, trocados = 0, set(), set()
    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    with _trava_do_lote():
        for (orgao, documento), dados in por_chave.items():
            if orgao not in orgaos:
                erros.append(ErroLinha(numero=dados.linhas[0], arquivo="pagamento",
                                       mensagem=f"órgão {orgao} não cadastrado"))
                continue
            if dados.valor >= Decimal("1e16"):
                erros.append(ErroLinha(numero=dados.linhas[0], arquivo="pagamento",
                                       mensagem="valor do pagamento acima do permitido"))
                continue
            atual = Pagamento.query.filter_by(cod_orgao=orgao, cod_documento=documento, ind_status='A').first()
            if atual is not None and atual.cod_origem != 'A':
                avisos.append(ErroLinha(numero=dados.linhas[0], arquivo="pagamento", aviso=True, mensagem=(
                    f"pagamento {orgao}/{documento} já registrado pela tela: mantido")))
                continue
            anulacao = AnulacaoDocumento.query.filter_by(
                seq_sistema_origem=fonte.seq_sistema_origem, num_ano_exercicio=dados.dat_pagamento.year,
                cod_documento=documento).first()
            cancelamento = dados.cancelamento or (anulacao.dat_cancelamento if anulacao else None)
            if atual is None:
                atual = Pagamento(cod_orgao=orgao, cod_documento=documento, cod_origem='A', ind_status='A',
                                  dat_inclusao=hoje, cod_pessoa_inclusao=pessoa,
                                  seq_fonte_extracao=fonte.seq_fonte_extracao)
                db.session.add(atual)
            else:
                atual.dat_alteracao, atual.cod_pessoa_alteracao = hoje, pessoa
                atual.seq_fonte_extracao = fonte.seq_fonte_extracao   # a fonte que carregou por último (revisão R6)
                if atual.cod_documento_origem and atual.cod_documento_origem != dados.origem:
                    trocados.add(atual)   # o documento antigo reabre (e seus outros pagamentos)
                    tocados.add((orgao, atual.cod_documento_origem))
            atual.dat_pagamento, atual.val_pagamento = dados.dat_pagamento, dados.valor
            atual.cod_documento_origem, atual.dsc_pagamento = dados.origem, dados.descricao
            if atual.dat_cancelamento is None and cancelamento is not None:
                atual.dat_cancelamento = cancelamento
                atual.cod_documento_anulacao = anulacao.cod_documento_anulacao if anulacao else None
            gravados += 1
            if dados.origem:
                tocados.add((orgao, dados.origem))
        db.session.flush()
        from .pagamento_service import _sincronizar

        for pagamento in trocados:   # primeiro devolve o que ficou no documento antigo
            _sincronizar(pagamento)
        db.session.flush()
        for orgao, documento in sorted(tocados):
            _sincronizar_documento(orgao, documento)
        db.session.flush()
        # revisão R3: o que não coube no documento fica à vista
        from .pagamento_service import consumo_do_pagamento, liberacoes_do_documento
        from ..utils.formatters import reais

        for (orgao, documento), dados in por_chave.items():
            if not dados.origem or dados.cancelamento or orgao not in orgaos:
                continue
            pagamento = Pagamento.query.filter_by(cod_orgao=orgao, cod_documento=documento, ind_status='A',
                                                  cod_origem='A').first()
            if pagamento is None or pagamento.dat_cancelamento is not None:
                continue
            if not liberacoes_do_documento(orgao, dados.origem):
                continue
            sobra = Decimal(pagamento.val_pagamento) - consumo_do_pagamento(pagamento.seq_pagamento)
            if sobra > 0:
                avisos.append(ErroLinha(numero=dados.linhas[0], arquivo="pagamento", aviso=True, mensagem=(
                    f"pagamento {orgao}/{documento}: {reais(sobra)} sem apropriar (o documento "
                    f"{orgao}/{dados.origem} não tem saldo liberado para tudo)")))
    return gravados, erros, avisos


def cancelar_pelos_anulados(seq_sistema: int, ano: int, documento: str, anulacao: str, data) -> int:
    """desembolso R61: a anulação da origem cancela o pagamento da carga com o
    mesmo número (sistema e exercício) e reabre o documento. Sem commit."""
    from sqlalchemy import extract

    from ..models import FonteExtracao, Pagamento
    from .pagamento_service import _sincronizar_documento, _trava_do_lote

    pagamentos = (Pagamento.query.join(FonteExtracao,
                                       FonteExtracao.seq_fonte_extracao == Pagamento.seq_fonte_extracao)
                  .filter(FonteExtracao.seq_sistema_origem == seq_sistema, Pagamento.cod_documento == documento,
                          Pagamento.cod_origem == 'A', Pagamento.ind_status == 'A',
                          Pagamento.dat_cancelamento.is_(None),
                          extract('year', Pagamento.dat_pagamento) == ano).all())
    if not pagamentos:
        return 0
    with _trava_do_lote():
        for pagamento in pagamentos:
            pagamento.dat_cancelamento, pagamento.cod_documento_anulacao = data, anulacao
        db.session.flush()
        for pagamento in pagamentos:
            if pagamento.cod_documento_origem:
                _sincronizar_documento(pagamento.cod_orgao, pagamento.cod_documento_origem)
    return len(pagamentos)
