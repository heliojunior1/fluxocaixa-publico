"""Repasses mensais consolidados (desembolso R94–R96; CH-49b).

`gravar_repasses` é a ÚNICA porta de escrita de `fluxo_repasse_mensal`, usada
pela planilha (origem M) e pela carga (origem A, CH-49d): soma por chave
(ano, mês, beneficiário); valor igual não toca em nada; diferente inativa a
linha ativa e inclui a nova; soma zero só inativa. A tela lê só esta tabela.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace

from ..auth.contexto import cod_pessoa_atual
from ..models.base import db
from ..models.repasse import ORIGENS
from ..utils import relogio
from .validacao import RegraNegocioError

MSG_ANO = "Exercício inválido: informe um ano de 2000 a 9998."
LIMITE = Decimal("1e16")   # Numeric(18, 2)


def msg_casas(mes, ano) -> str:
    return f"O repasse de {mes:02d}/{ano} tem mais de duas casas decimais."


def msg_limite(mes, ano) -> str:
    return f"A soma do repasse de {mes:02d}/{ano} passa do limite."
MESES = range(1, 13)


@dataclass
class Resultado:
    incluidas: int = 0
    alteradas: int = 0
    mantidas: int = 0
    removidas: int = 0


def validar_ano(texto) -> int:
    texto = str(texto).strip() if texto is not None else ""
    if not (texto.isascii() and texto.isdigit() and len(texto) == 4 and 2000 <= int(texto) <= 9998):
        raise RegraNegocioError(MSG_ANO)
    return int(texto)


def somar(linhas) -> dict:
    """{(mês, beneficiário): Σ valor} das linhas (mês, beneficiário, valor) — pura."""
    somas: dict = {}
    for mes, beneficiario, valor in linhas:
        chave = (int(mes), int(beneficiario))
        somas[chave] = somas.get(chave, Decimal(0)) + Decimal(valor)
    return somas


def gravar_repasses(ano: int, somas: dict, origem: str, seq_fonte_extracao: int | None = None) -> Resultado:
    """R94: aplica as somas por chave. Sem commit (quem chama confirma).
    A origem acompanha o valor: valor igual com outra origem é regravado com
    a nova (planilha sobre carga e vice-versa). Proteger a linha da planilha
    contra a carga é do chamador da carga (CH-49d)."""
    from ..models import RepasseMensal as R

    resultado = Resultado()
    if not somas:
        return resultado
    pessoa, hoje = cod_pessoa_atual(), relogio.hoje()
    atuais = {(r.num_mes, r.seq_beneficiario_repasse): r for r in
              R.query.filter(R.num_ano == ano, R.ind_status == 'A',
                             R.seq_beneficiario_repasse.in_({b for _m, b in somas}))}
    for (mes, beneficiario), valor in sorted(somas.items()):
        valor = Decimal(valor)
        # revisão B3/M4: a porta única recusa, não arredonda nem estoura o banco
        if valor != valor.quantize(Decimal("0.01")):
            raise RegraNegocioError(msg_casas(mes, ano))
        if abs(valor) >= LIMITE:
            raise RegraNegocioError(msg_limite(mes, ano))
        valor = valor.quantize(Decimal("0.01"))
        atual = atuais.get((mes, beneficiario))
        if atual is not None and Decimal(atual.val_repasse) == valor and atual.cod_origem == origem:
            resultado.mantidas += 1
            continue
        if atual is not None:
            atual.ind_status = 'I'
            atual.dat_alteracao, atual.cod_pessoa_alteracao = hoje, pessoa
            db.session.flush()   # o índice único parcial só aceita a nova depois
        if valor == 0:
            if atual is not None:
                resultado.removidas += 1
            continue
        db.session.add(R(num_ano=ano, num_mes=mes, seq_beneficiario_repasse=beneficiario, val_repasse=valor,
                         cod_origem=origem, seq_fonte_extracao=seq_fonte_extracao, ind_status='A',
                         dat_inclusao=hoje, cod_pessoa_inclusao=pessoa))
        if atual is not None:
            resultado.alteradas += 1
        else:
            resultado.incluidas += 1
    db.session.flush()
    return resultado


def beneficiarios_por_orgao() -> dict:
    from ..models import BeneficiarioRepasse as B

    return {b.cod_orgao: b for b in B.query.filter_by(ind_status='A')}


def repasses_do_ano(ano: int) -> dict:
    """{(beneficiário, mês): RepasseMensal ativo}."""
    from ..models import RepasseMensal as R

    return {(r.seq_beneficiario_repasse, r.num_mes): r for r in
            R.query.filter(R.num_ano == ano, R.ind_status == 'A')}


def grade(ano: int, beneficiarios: list | None = None) -> SimpleNamespace:
    """R96: beneficiário ativo × 12 meses, com valor, origem e total do ano."""
    from .beneficiario_repasse_service import listar

    repasses = repasses_do_ano(ano)
    linhas = []
    for l in (listar('ativo') if beneficiarios is None else beneficiarios):
        b = l.b
        meses = []
        for mes in MESES:
            r = repasses.get((b.seq_beneficiario_repasse, mes))
            meses.append(SimpleNamespace(mes=mes, valor=Decimal(r.val_repasse) if r else None,
                                         origem=ORIGENS[r.cod_origem] if r else None))
        linhas.append(SimpleNamespace(linha=l, meses=meses,
                                      total=sum((m.valor for m in meses if m.valor is not None), Decimal(0))))
    return SimpleNamespace(ano=ano, linhas=linhas)


# ------------------------------------------------------------------ painel do mês (CH-49c)

MSG_VAZIO = "Nenhum beneficiário de repasse cadastrado."


def painel(ano: int, mes: int, beneficiarios: list | None = None) -> SimpleNamespace:
    """R97–R100: beneficiários ativos por grupo, com o duodécimo do mês."""
    from sqlalchemy import func

    from ..models import RepasseMensal as R
    from ..models.repasse import GRUPOS
    from .beneficiario_repasse_service import listar
    from .dotacao_service import atualizada_por_raiz
    from .duodecimo import calcular

    beneficiarios = listar('ativo') if beneficiarios is None else beneficiarios   # revisão B3: uma leitura
    seqs = [l.b.seq_beneficiario_repasse for l in beneficiarios]
    do_mes, acumulado = {}, {}
    if seqs:
        for seq, valor in (db.session.query(R.seq_beneficiario_repasse, R.val_repasse)
                           .filter(R.num_ano == ano, R.num_mes == mes, R.ind_status == 'A',
                                   R.seq_beneficiario_repasse.in_(seqs))):
            do_mes[seq] = Decimal(valor)
        for seq, soma in (db.session.query(R.seq_beneficiario_repasse, func.sum(R.val_repasse))
                          .filter(R.num_ano == ano, R.num_mes <= mes, R.ind_status == 'A',
                                  R.seq_beneficiario_repasse.in_(seqs))
                          .group_by(R.seq_beneficiario_repasse)):
            acumulado[seq] = Decimal(str(soma or 0))
    referencias = atualizada_por_raiz(ano, {l.b.cod_rubrica_raiz for l in beneficiarios
                                           if l.b.ind_referencia == 'S'})
    grupos: dict = {}
    for l in beneficiarios:
        b = l.b
        ref = referencias.get(b.cod_rubrica_raiz)
        d = calcular(ref.atualizada if ref else None, mes, do_mes.get(b.seq_beneficiario_repasse, Decimal(0)),
                     acumulado.get(b.seq_beneficiario_repasse, Decimal(0)), com_referencia=b.ind_referencia == 'S')
        grupos.setdefault(b.cod_grupo, []).append(SimpleNamespace(linha=l, d=d, composicao=ref))
    blocos = []
    for codigo in GRUPOS:
        if codigo not in grupos:
            continue
        linhas = grupos[codigo]
        blocos.append(SimpleNamespace(codigo=codigo, nome=GRUPOS[codigo], linhas=linhas,
                                      repasse_mes=sum((x.d.repasse_mes for x in linhas), Decimal(0)),
                                      acumulado=sum((x.d.acumulado for x in linhas), Decimal(0))))
    return SimpleNamespace(ano=ano, mes=mes, grupos=blocos, msg_vazio=MSG_VAZIO,
                           repasse_mes=sum((g.repasse_mes for g in blocos), Decimal(0)),
                           acumulado=sum((g.acumulado for g in blocos), Decimal(0)))
