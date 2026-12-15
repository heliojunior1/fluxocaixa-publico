"""Devoluções de pagamento (desembolso R62/R64, extracao R43; CH-46c).

Carga pela origem (destino Devoluções) e a aba "Devoluções do mês". A
devolução reabre a parcela do documento pela apropriação pelo documento
(`pagamento_service._sincronizar`): o desejado do pagamento passa a ser o
valor menos as devoluções que o citam.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from ..auth.contexto import cod_pessoa_atual
from ..extracao.conector import ErroLinha
from ..models.base import db
from ..utils import relogio
from .pagamento_carga_service import _data, _numero_texto, _texto, _valor
from .validacao import RegraNegocioError

POR_PAGINA = 50
MSG_VAZIO = "Nenhuma devolução no mês."
NAO_IDENTIFICADA = "Não identificada"
MSG_MES = "Mês inválido: {valor}. Use AAAA-MM."


@dataclass
class _Devolucao:
    cod_orgao: int
    cod_documento: str
    dat_devolucao: date
    valor: Decimal
    pagamento: str | None
    tipo: str | None
    descricao: str | None
    numero: int


def _normalizar(numero: int, linha):
    extra = getattr(linha, 'documento', None) or {}

    def erro(mensagem):
        return ErroLinha(numero=numero, arquivo="devolução", mensagem=mensagem)

    if getattr(linha, 'erro_previo', None):
        return erro(linha.erro_previo)
    orgao_txt = _numero_texto(extra.get('cod_orgao'))
    if not (orgao_txt.isascii() and orgao_txt.isdigit()) or len(orgao_txt) > 9:
        return erro(f"órgão inválido: {orgao_txt[:30] or 'vazio'}")
    documento = _numero_texto(getattr(linha, 'cod_documento', None))
    if not documento:
        return erro("informe o número da devolução")
    if len(documento) > 60:
        return erro("número da devolução com mais de 60 caracteres")
    try:
        dia = _data(extra.get('dat_devolucao'))
        valor = _valor(extra.get('val_devolucao'))
    except ValueError as exc:
        return erro(str(exc).replace("pagamento", "devolução"))
    if dia is None:
        return erro("informe a data da devolução")
    pagamento = _numero_texto(extra.get('cod_documento_pagamento')) or None
    if pagamento is not None and len(pagamento) > 60:
        return erro("pagamento devolvido com mais de 60 caracteres")
    tipo = (_numero_texto(extra.get('cod_tipo_devolucao')) or None)
    descricao = (_texto(extra.get('dsc_tipo_devolucao')) or None)
    return _Devolucao(int(orgao_txt), documento, dia, valor, pagamento, tipo[:30] if tipo else None,
                      descricao[:200] if descricao else None, numero)


def importar_devolucoes(fonte, linhas) -> tuple:
    """(gravadas, erros, avisos). Sem commit: a execução confirma; a
    reabertura dos documentos roda na mesma transação, sob a trava do lote."""
    from ..models import DevolucaoPagamento, Orgao, Pagamento
    from .pagamento_service import _sincronizar_documento, _trava_do_lote

    erros, avisos, por_chave = [], [], {}
    for numero, linha in enumerate(linhas, start=1):
        dados = _normalizar(numero, linha)
        if isinstance(dados, ErroLinha):
            erros.append(dados)
            continue
        chave = (dados.cod_orgao, dados.cod_documento)
        if chave in por_chave:   # a devolução é um fato: a primeira linha vale
            avisos.append(ErroLinha(numero=numero, arquivo="devolução", aviso=True,
                                    mensagem=f"devolução {chave[0]}/{chave[1]} repetida: valeu a primeira linha"))
            continue
        por_chave[chave] = dados
    orgaos = {o for (o,) in db.session.query(Orgao.cod_orgao).filter(
        Orgao.cod_orgao.in_({o for o, _d in por_chave}))} if por_chave else set()
    gravadas, pagamentos_tocados = 0, set()
    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    with _trava_do_lote():
        for (orgao, documento), dados in por_chave.items():
            if orgao not in orgaos:
                erros.append(ErroLinha(numero=dados.numero, arquivo="devolução",
                                       mensagem=f"órgão {orgao} não cadastrado"))
                continue
            atual = DevolucaoPagamento.query.filter_by(cod_orgao=orgao, cod_documento=documento,
                                                       ind_status='A').first()
            if atual is None:
                atual = DevolucaoPagamento(cod_orgao=orgao, cod_documento=documento, ind_status='A',
                                           dat_inclusao=hoje, cod_pessoa_inclusao=pessoa)
                db.session.add(atual)
            else:
                if atual.cod_documento_pagamento and atual.cod_documento_pagamento != dados.pagamento:
                    pagamentos_tocados.add((orgao, atual.cod_documento_pagamento))
                atual.dat_alteracao, atual.cod_pessoa_alteracao = hoje, pessoa
            atual.cod_documento_pagamento, atual.dat_devolucao = dados.pagamento, dados.dat_devolucao
            atual.val_devolucao, atual.cod_tipo_devolucao = dados.valor, dados.tipo
            atual.dsc_tipo_devolucao, atual.seq_fonte_extracao = dados.descricao, fonte.seq_fonte_extracao
            gravadas += 1
            if dados.pagamento:
                pagamentos_tocados.add((orgao, dados.pagamento))
        db.session.flush()
        documentos, datas_fato = set(), {}
        datas_por_pagamento = {(d.cod_orgao, d.pagamento): d.dat_devolucao for d in por_chave.values() if d.pagamento}
        for orgao, numero_pagamento in sorted(pagamentos_tocados):
            for pagamento in Pagamento.query.filter_by(cod_orgao=orgao, cod_documento=numero_pagamento,
                                                       ind_status='A'):
                if pagamento.cod_documento_origem:
                    documentos.add((orgao, pagamento.cod_documento_origem))
                    datas_fato[pagamento.seq_pagamento] = datas_por_pagamento.get((orgao, numero_pagamento), hoje)
                else:   # revisão M3: a devolução não reabre apropriação feita à mão
                    avisos.append(ErroLinha(numero=0, arquivo="devolução", aviso=True, mensagem=(
                        f"pagamento {orgao}/{numero_pagamento} não é ligado a documento: a devolução não reabre a "
                        "apropriação feita à mão (estorne-a pela tela de pagamentos)")))
        for orgao, documento in sorted(documentos):
            _sincronizar_documento(orgao, documento, datas_fato)
    return gravadas, erros, avisos


def _mes(texto) -> tuple:
    texto = (texto or '').strip() if isinstance(texto, str) else ''
    if not texto:
        hoje = relogio.hoje()
        return hoje.year, hoje.month
    partes = texto.split('-')
    if (len(partes) == 2 and all(p.isascii() and p.isdigit() for p in partes) and len(partes[0]) == 4
            and len(partes[1]) == 2 and 1 <= int(partes[1]) <= 12 and 1900 <= int(partes[0]) <= 9998):
        return int(partes[0]), int(partes[1])
    raise RegraNegocioError(MSG_MES.format(valor=texto[:30]))


def listar_do_mes(mes=None, orgao=None, documento=None, tipo=None, pagina: int = 1) -> SimpleNamespace:
    """R64: devoluções do mês, filtradas, 50 por página, com o total filtrado."""
    from sqlalchemy import func

    from ..models import DevolucaoPagamento as D
    from ..models import Pagamento

    ano, numero_mes = _mes(mes)
    inicio = date(ano, numero_mes, 1)
    fim = date(ano + (numero_mes == 12), numero_mes % 12 + 1, 1)
    filtros = [D.ind_status == 'A', D.dat_devolucao >= inicio, D.dat_devolucao < fim]
    orgao_txt = _texto(orgao)
    if orgao_txt:
        if not (orgao_txt.isascii() and orgao_txt.isdigit()) or len(orgao_txt) > 9:
            raise RegraNegocioError(f"Órgão inválido: {orgao_txt[:30]}.")
        filtros.append(D.cod_orgao == int(orgao_txt))
    documento_txt = _texto(documento)
    if documento_txt:
        termo = documento_txt.upper().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        filtros.append(func.upper(D.cod_documento).like(f"%{termo}%", escape='\\'))
    tipo_txt = _texto(tipo)
    if tipo_txt:
        filtros.append(D.cod_tipo_devolucao == tipo_txt)
    quantidade, total = db.session.query(func.count(), func.coalesce(func.sum(D.val_devolucao), 0)).filter(*filtros).one()
    paginas = max(1, -(-quantidade // POR_PAGINA))
    pagina = min(max(1, pagina), paginas)
    linhas = (D.query.filter(*filtros).order_by(D.dat_devolucao.desc(), D.cod_orgao, D.cod_documento)
              .limit(POR_PAGINA).offset((pagina - 1) * POR_PAGINA).all())
    conhecidos = {(p.cod_orgao, p.cod_documento) for p in Pagamento.query.filter(
        Pagamento.ind_status == 'A', Pagamento.cod_documento.in_({d.cod_documento_pagamento for d in linhas
                                                                  if d.cod_documento_pagamento}))} if linhas else set()
    tipos = sorted({t for (t,) in db.session.query(D.cod_tipo_devolucao).filter(
        D.ind_status == 'A', D.dat_devolucao >= inicio, D.dat_devolucao < fim, D.cod_tipo_devolucao.isnot(None))
        .distinct()})
    return SimpleNamespace(
        mes=f"{ano:04d}-{numero_mes:02d}", quantidade=quantidade,
        total=Decimal(str(total)).quantize(Decimal("0.01")), pagina=pagina, paginas=paginas, tipos=tipos,
        devolucoes=[SimpleNamespace(
            orgao=d.cod_orgao, documento=d.cod_documento, data=d.dat_devolucao, valor=d.val_devolucao,
            pagamento=(d.cod_documento_pagamento if (d.cod_orgao, d.cod_documento_pagamento) in conhecidos else None),
            pagamento_citado=d.cod_documento_pagamento,
            tipo=d.dsc_tipo_devolucao or (f"{NAO_IDENTIFICADA} ({d.cod_tipo_devolucao})" if d.cod_tipo_devolucao
                                          else NAO_IDENTIFICADA)) for d in linhas])
