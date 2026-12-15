"""Carga dos repasses da origem (extracao R46, desembolso R101; CH-49d).

Destino `REPASSE`: as linhas (órgão, exercício, mês, valor) são somadas por
(exercício, mês, beneficiário) e gravadas pela porta única
(`repasse_service.gravar_repasses`) com origem CARGA, substituindo cada
exercício que a carga traz. Mês fora de 1 a 12 (encerramento) e órgão sem
beneficiário são ignorados com aviso único; a linha de planilha é mantida;
erro de linha suspende a remoção dos ausentes.
"""
from __future__ import annotations

import re
from decimal import Decimal

from ..extracao.conector import ErroLinha
from ..models.base import db
from .pagamento_carga_service import _numero_texto

_ARQUIVO = "repasse"


def _erro(numero, mensagem) -> ErroLinha:
    return ErroLinha(numero=numero, arquivo=_ARQUIVO, mensagem=mensagem)


def _aviso(mensagem) -> ErroLinha:
    return ErroLinha(numero=0, arquivo=_ARQUIVO, aviso=True, mensagem=mensagem)


_VALOR = re.compile(r"^-?\d{1,14}([.,]\d{1,2})?$", re.ASCII)


def _valor(bruto) -> Decimal:
    """Valor com sinal, até 14 dígitos inteiros e 2 casas (revisões M2/B1:
    nada de expoente, sublinhado ou dígito de largura cheia)."""
    texto = _numero_texto(bruto)
    if not texto:
        raise ValueError("informe o valor do repasse")
    if not _VALOR.match(texto):
        raise ValueError(f"valor inválido: {texto[:30]}")
    return Decimal(texto.replace(",", "."))


def importar_repasses(fonte, linhas) -> tuple:
    """(gravadas, erros, avisos). Sem commit: a execução confirma."""
    from ..models import RepasseMensal as R
    from ..models.repasse import ORIGEM_CARGA, ORIGEM_PLANILHA
    from .repasse_service import beneficiarios_por_orgao, gravar_repasses

    beneficiarios = beneficiarios_por_orgao()
    erros, avisos = [], []
    somas: dict = {}   # ano → {(mês, beneficiário): valor}
    encerramento, sem_beneficiario = 0, set()
    chaves_com_erro: set = set()   # revisão M1: (ano, mês, órgão) com linha inválida
    sem_chave = False   # erro em que nem a chave se identifica: nada é gravado
    for numero, linha in enumerate(linhas, start=1):
        if getattr(linha, 'erro_previo', None):
            erros.append(_erro(numero, linha.erro_previo))
            continue
        extra = getattr(linha, 'documento', None) or {}
        orgao_txt = _numero_texto(extra.get('cod_orgao'))
        ano_txt = _numero_texto(extra.get('num_ano_repasse'))
        mes_txt = _numero_texto(extra.get('num_mes_repasse'))
        if not (ano_txt.isascii() and ano_txt.isdigit() and len(ano_txt) == 4 and 2000 <= int(ano_txt) <= 9998):
            erros.append(_erro(numero, f"exercício inválido: {ano_txt[:10] or 'vazio'}"))
            sem_chave = True
            continue
        if not (mes_txt.isascii() and mes_txt.isdigit()) or len(mes_txt) > 2:
            erros.append(_erro(numero, f"mês inválido: {mes_txt[:10] or 'vazio'}"))
            sem_chave = True
            continue
        if not 1 <= int(mes_txt) <= 12:
            encerramento += 1
            continue
        if not (orgao_txt.isascii() and orgao_txt.isdigit()) or len(orgao_txt) > 9:
            erros.append(_erro(numero, f"órgão inválido: {orgao_txt[:30] or 'vazio'}"))
            sem_chave = True
            continue
        try:
            valor = _valor(extra.get('val_repasse'))
        except ValueError as exc:
            erros.append(_erro(numero, str(exc)))
            chaves_com_erro.add((int(ano_txt), int(mes_txt), int(orgao_txt)))
            continue
        beneficiario = beneficiarios.get(int(orgao_txt))
        if beneficiario is None:
            sem_beneficiario.add(int(orgao_txt))
            continue
        do_ano = somas.setdefault(int(ano_txt), {})
        chave = (int(mes_txt), beneficiario.seq_beneficiario_repasse)
        do_ano[chave] = do_ano.get(chave, Decimal(0)) + valor
    if encerramento:
        avisos.append(_aviso(f"{encerramento} linha(s) de mês de encerramento (fora de 1 a 12) ignorada(s)"))
    if sem_beneficiario:
        avisos.append(_aviso("órgão(s) sem beneficiário de repasse ativo ignorado(s): "
                             + ", ".join(str(o) for o in sorted(sem_beneficiario))))
    if sem_chave:   # revisão M1: linha sem chave identificável — nada é gravado nesta execução
        avisos.append(_aviso("houve linha sem exercício, mês ou órgão válido: nenhum repasse foi gravado"))
        return 0, erros, avisos
    seq_do_orgao = {o: b.seq_beneficiario_repasse for o, b in beneficiarios.items()}
    for ano, mes, orgao in chaves_com_erro:   # revisão M1: a chave com linha inválida não grava parte da soma
        seq = seq_do_orgao.get(orgao)
        if seq is not None:
            somas.get(ano, {}).pop((mes, seq), None)
    if erros:
        avisos.append(_aviso("houve erro de linha: os repasses ausentes da carga não foram removidos, e o mês e "
                             "órgão da linha com erro ficaram como estavam"))
    nomes = {b.seq_beneficiario_repasse: b.nom_beneficiario for b in beneficiarios.values()}
    ativos_seq = set(seq_do_orgao.values())
    gravadas = 0
    for ano, do_ano in sorted(somas.items()):
        ativos = {(r.num_mes, r.seq_beneficiario_repasse): r for r in
                  R.query.filter(R.num_ano == ano, R.ind_status == 'A')}
        if not erros:   # R101: a linha de carga ausente sai (soma zero na porta única) —
            for chave, r in ativos.items():   # só de beneficiário ATIVO (revisão M3)
                if r.cod_origem == ORIGEM_CARGA and chave not in do_ano and chave[1] in ativos_seq:
                    do_ano[chave] = Decimal(0)
        mantidas_planilha = []
        for chave in sorted(do_ano):
            r = ativos.get(chave)
            if r is not None and r.cod_origem == ORIGEM_PLANILHA:   # a planilha manda na chave
                del do_ano[chave]
                mantidas_planilha.append(f"{chave[0]:02d} {nomes.get(chave[1], chave[1])}")
        if mantidas_planilha:   # revisão B3: um aviso por exercício
            avisos.append(_aviso(f"repasses de {ano} informados por planilha mantidos ({len(mantidas_planilha)}): "
                                 + "; ".join(mantidas_planilha[:10]) + (" …" if len(mantidas_planilha) > 10 else "")))
        resultado = gravar_repasses(ano, do_ano, ORIGEM_CARGA, getattr(fonte, 'seq_fonte_extracao', None))
        gravadas += resultado.incluidas + resultado.alteradas + resultado.removidas + resultado.mantidas
    db.session.flush()
    return gravadas, erros, avisos
