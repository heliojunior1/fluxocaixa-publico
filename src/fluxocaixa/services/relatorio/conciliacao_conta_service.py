"""Conciliação contábil × bancária por conta (change
`conciliar-posicao-contabil-e-bancaria-por-conta`, relatorios R23).

Porte do relatório de conciliação por conta bancária da referência, com as
adaptações registradas no design:

- comparação no TOTAL da conta (conta corrente + aplicação de todas as
  fontes e unidades gestoras); as fontes são detalhe do lado contábil;
- lado banco = soma dos fundos com saldo ATIVO no MESMO dia, conta visível
  (saldo de data anterior à inativação da conta);
- casamento por banco, agência e número normalizados (alfanumérico em
  maiúsculas, sem máscara e sem zeros à esquerda), pelo número atual e,
  numa segunda passada, pelo anterior; empate pelo menor id, com aviso;
- diferença = banco − contábil; conciliado com |diferença| < tolerância (ou
  diferença zero); só no contábil; só no banco;
- "somente contas em comum" ligado por padrão; período até 366 dias; uma
  linha por (data, conta); totais da data mais recente do resultado, geral e
  conciliável (a diferença só no conciliável);
- fonte e unidade gestora selecionam as contas no período inteiro e
  preservam todas as fontes delas.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, func, or_

from ...models import DomicilioBancario, PosicaoContabilConta, PosicaoFundo
from ...models.base import db
from ..saldo_listagem_service import TIPO_NAO_CLASSIFICADO, validar_bancos, validar_tipos_conta
from ...utils.tolerancia_conciliacao import tolerancia
from .saldos_service import validar_periodo

_ZERO = Decimal("0.00")
POR_PAGINA = 20

CONCILIADO, DIVERGENTE, SO_CONTABIL, SO_BANCO = "CONCILIADO", "DIVERGENTE", "SO_CONTABIL", "SO_BANCO"
ROTULOS = {CONCILIADO: "Conciliado", DIVERGENTE: "Divergente",
           SO_CONTABIL: "Só no contábil", SO_BANCO: "Só no banco"}
SITUACOES_FILTRO = ("todas", "divergentes", "conciliados", "nao_casados")
MSG_VAZIO = "Nenhuma posição encontrada no período informado."
AVISO_AMBIGUO = ("Mais de uma conta do cadastro corresponde a este número; usada a de número "
                 "atual, ativa e de menor código, nessa ordem.")


def normalizar(texto) -> str:
    """Só letras e dígitos, maiúsculas, sem zeros à esquerda (o 'X' do dígito
    verificador é preservado: `12345-X` não colide com `1234-5`)."""
    return re.sub(r"[^0-9A-Za-z]", "", str(texto or "")).upper().lstrip("0")


def chave(banco, agencia, conta):
    """Chave de casamento; número sem letra nem dígito vira a forma crua
    marcada, que nunca casa (nem se agrupa com outras assim)."""
    numero = normalizar(conta)
    if not numero:
        return ("CRU", str(banco or ""), str(agencia or ""), str(conta or ""))
    return (normalizar(banco), normalizar(agencia), numero)


def classificar(diferenca, tem_contabil: bool, tem_banco: bool, tol: Decimal) -> str:
    if not tem_banco:
        return SO_CONTABIL
    if not tem_contabil:
        return SO_BANCO
    return CONCILIADO if diferenca == 0 or abs(diferenca) < tol else DIVERGENTE


def _data(valor) -> date:
    return date.fromisoformat(str(valor)[:10]) if isinstance(valor, str) else valor


def _dec(valor) -> Decimal:
    return Decimal(str(valor if valor is not None else 0)).quantize(Decimal("0.01"))


@dataclass
class FiltroConciliacao:
    data_inicio: date | None = None
    data_fim: date | None = None
    bancos: list = field(default_factory=list)
    agencia: str | None = None
    conta: str | None = None
    fonte: str | None = None
    unidade_gestora: str | None = None
    tipos_conta: list = field(default_factory=list)
    somente_comum: bool = True
    situacao: str = "todas"
    pagina: int = 1


# --------------------------------------------------------------------------
# Índice das contas do cadastro
# --------------------------------------------------------------------------

def indice_de_contas(contas) -> tuple[dict, set]:
    """`{chave: conta}` em DOIS passos — números atuais, depois os anteriores
    só em chave livre; empate pelo menor id. Devolve também as chaves com
    mais de um candidato (ambíguas)."""
    candidatos_atuais, candidatos_anteriores = defaultdict(list), defaultdict(list)
    for conta in contas:
        candidatos_atuais[chave(conta.cod_banco, conta.num_agencia, conta.num_conta)].append(conta)
        if (conta.num_conta_anterior or "").strip():
            candidatos_anteriores[chave(conta.cod_banco, conta.num_agencia,
                                        conta.num_conta_anterior)].append(conta)
    def preferida(lista):
        # a conta ativa vence a inativa; depois o menor código
        return min(lista, key=lambda c: (c.dat_inativacao is not None, c.seq_conta))

    indice, ambiguas = {}, set()
    for k, lista in candidatos_atuais.items():
        if k[0] == "CRU":
            continue
        indice[k] = preferida(lista)
        if len(lista) > 1:
            ambiguas.add(k)
    for k, lista in candidatos_anteriores.items():
        if k[0] == "CRU":
            continue
        if k in indice:
            if any(c.seq_conta != indice[k].seq_conta for c in lista):
                ambiguas.add(k)
            continue
        indice[k] = preferida(lista)
        if len(lista) > 1:
            ambiguas.add(k)
    return indice, ambiguas


# --------------------------------------------------------------------------
# Leitura
# --------------------------------------------------------------------------

def _contabil_por_dia(f: FiltroConciliacao) -> dict:
    """{(dia, chave): {cc, apl, numeros}} — agregado no SQL por número cru."""
    p = PosicaoContabilConta
    cond = [p.ind_status == "A", p.dat_posicao >= f.data_inicio, p.dat_posicao <= f.data_fim]
    linhas = (db.session.query(
        p.dat_posicao, p.cod_banco, p.num_agencia, p.num_conta,
        func.sum(p.val_conta_corrente).label("cc"), func.sum(p.val_aplicacao).label("apl"))
        .filter(and_(*cond))
        .group_by(p.dat_posicao, p.cod_banco, p.num_agencia, p.num_conta).all())
    saida: dict = {}
    for r in linhas:
        k = chave(r.cod_banco, r.num_agencia, r.num_conta)
        item = saida.setdefault((_data(r.dat_posicao), k),
                                {"cc": _ZERO, "apl": _ZERO, "numeros": set()})
        item["cc"] += _dec(r.cc)
        item["apl"] += _dec(r.apl)
        item["numeros"].add((r.cod_banco, r.num_agencia, r.num_conta))
    return saida


def _selecao_por_fonte_e_unidade(f: FiltroConciliacao, indice: dict):
    """Contas (casadas: `seq_conta`; fora do cadastro: a chave) que têm a
    fonte E, separadamente, a unidade em QUALQUER data do período — como a
    referência, os dois conjuntos se cruzam pela CONTA, não pela entrada.
    Todas as fontes e chaves da conta continuam. None = sem esse filtro."""
    criterios = [(PosicaoContabilConta.cod_fonte, (f.fonte or "").strip()),
                 (PosicaoContabilConta.cod_unidade_gestora, (f.unidade_gestora or "").strip())]
    criterios = [(coluna, valor) for coluna, valor in criterios if valor]
    if not criterios:
        return None
    p = PosicaoContabilConta
    selecao = None
    for coluna, valor in criterios:
        chaves = {chave(b, a, c) for b, a, c in db.session.query(
            p.cod_banco, p.num_agencia, p.num_conta).filter(
                p.ind_status == "A", p.dat_posicao >= f.data_inicio,
                p.dat_posicao <= f.data_fim, coluna == valor).distinct()}
        contas = {("conta", indice[k].seq_conta) if k in indice else ("chave", k) for k in chaves}
        selecao = contas if selecao is None else selecao & contas
    return selecao


def _identidade(linha) -> set:
    if linha["conta"] is not None:
        return {("conta", linha["conta"].seq_conta)}
    return {("chave", k) for k in linha["_chaves"]}


def _banco_por_dia(inicio: date, fim: date) -> dict:
    """{(seq_conta, dia): soma dos fundos ativos} — conta visível no dia."""
    s, c = PosicaoFundo, DomicilioBancario
    linhas = (db.session.query(s.seq_conta, s.dat_saldo, func.sum(s.val_saldo).label("v"))
              .join(c, c.seq_conta == s.seq_conta)
              .filter(s.ind_status == "A", s.dat_saldo >= inicio, s.dat_saldo <= fim,
                      or_(c.dat_inativacao.is_(None), s.dat_saldo < c.dat_inativacao))
              .group_by(s.seq_conta, s.dat_saldo).all())
    return {(r.seq_conta, _data(r.dat_saldo)): _dec(r.v) for r in linhas}


# --------------------------------------------------------------------------
# Montagem
# --------------------------------------------------------------------------

def _linha(dia, conta, contabil, banco, tol, ambigua=False, numeros=None):
    total_contabil = (contabil["cc"] + contabil["apl"]) if contabil else None
    diferenca = (banco - total_contabil) if (contabil and banco is not None) else None
    situacao = classificar(diferenca, contabil is not None, banco is not None, tol)
    return {
        "data": dia, "conta": conta,
        "numeros": sorted(numeros or []),
        "contabil_cc": contabil["cc"] if contabil else None,
        "contabil_aplicacao": contabil["apl"] if contabil else None,
        "contabil_total": total_contabil,
        "banco": banco, "diferenca": diferenca,
        "situacao": situacao, "rotulo": ROTULOS[situacao],
        "ambigua": ambigua,
        # "só no contábil" mistura dois casos: diz qual
        "dica": (("Conta cadastrada sem saldo bancário no dia." if conta is not None
                  else "Conta fora do cadastro.") if situacao == SO_CONTABIL else None),
        "_chaves": set(),
    }


def _passa_filtros_de_conta(linha, f, bancos_norm, tipos) -> bool:
    conta = linha["conta"]
    numeros = linha["numeros"] or ([(conta.cod_banco, conta.num_agencia, conta.num_conta)]
                                   if conta is not None else [])
    if bancos_norm and not any(normalizar(b) in bancos_norm for b, _, _ in numeros):
        return False
    if (f.agencia or "").strip():
        agencia = normalizar(f.agencia)
        if agencia:
            if not any(normalizar(a) == agencia for _, a, _ in numeros):
                return False
        elif not any((a or "").strip() == f.agencia.strip() for _, a, _ in numeros):
            return False  # "0" ou "-": compara a forma informada
    numero = normalizar(f.conta)
    if (f.conta or "").strip() and not numero:
        if not any((c or "").strip() == f.conta.strip() for _, _, c in numeros):
            return False
    elif numero:
        alternativas = {normalizar(c) for _, _, c in numeros}
        if conta is not None:
            alternativas |= {normalizar(conta.num_conta), normalizar(conta.num_conta_anterior)}
        if numero not in alternativas:
            return False
    if tipos:
        # tipo é atributo do CADASTRO: linha sem conta cadastrada sai
        if conta is None:
            return False
        if conta.seq_tipo_conta is None:
            if TIPO_NAO_CLASSIFICADO not in tipos:
                return False
        elif str(conta.seq_tipo_conta) not in tipos:
            return False
    return True


def _totais(linhas: list) -> dict:
    if not linhas:
        return {"data": None}
    dia = max(x["data"] for x in linhas)
    do_dia = [x for x in linhas if x["data"] == dia]
    geral_contabil = sum((x["contabil_total"] or _ZERO for x in do_dia), _ZERO)
    geral_banco = sum((x["banco"] or _ZERO for x in do_dia), _ZERO)
    casadas = [x for x in do_dia if x["contabil_total"] is not None and x["banco"] is not None]
    conc_contabil = sum((x["contabil_total"] for x in casadas), _ZERO)
    conc_banco = sum((x["banco"] for x in casadas), _ZERO)
    contagem = {s: sum(1 for x in do_dia if x["situacao"] == s) for s in ROTULOS}
    return {
        "data": dia,
        "geral_contabil": geral_contabil, "geral_banco": geral_banco,
        "conciliavel_contabil": conc_contabil, "conciliavel_banco": conc_banco,
        "diferenca": conc_banco - conc_contabil,
        "contagem": contagem,
    }


def _filtrar_situacao(linhas, situacao, somente_comum):
    if situacao == "divergentes":
        return [x for x in linhas if x["situacao"] == DIVERGENTE]
    if situacao == "conciliados":
        return [x for x in linhas if x["situacao"] == CONCILIADO]
    if situacao == "nao_casados" and not somente_comum:
        return [x for x in linhas if x["situacao"] in (SO_CONTABIL, SO_BANCO)]
    return linhas


def _ordem(linha):
    conta = linha["conta"]
    numero = linha["numeros"][0] if linha["numeros"] else (
        (conta.cod_banco, conta.num_agencia, conta.num_conta) if conta is not None else ("", "", ""))
    so_banco = 1 if linha["situacao"] == SO_BANCO else 0
    return (-linha["data"].toordinal(), so_banco, normalizar(numero[0]).zfill(10),
            normalizar(numero[1]).zfill(20), normalizar(numero[2]).zfill(30))


def _detalhar(linhas: list) -> None:
    """Fontes e unidades (só da página) e o nome exibido: o da entrada de
    maior |total|; empate pela menor unidade."""
    if not linhas:
        return
    p = PosicaoContabilConta
    dias = {x["data"] for x in linhas}
    bancos = {b for x in linhas for b, _, _ in x["numeros"]}
    entradas = defaultdict(list)
    if not bancos:
        for linha in linhas:
            linha.update(fontes=[], qtd_fontes=0, qtd_unidades=0,
                         nome=linha["conta"].dsc_conta if linha["conta"] is not None else None)
        return
    for e in p.query.filter(p.ind_status == "A", p.dat_posicao.in_(dias), p.cod_banco.in_(bancos)):
        entradas[(_data(e.dat_posicao), chave(e.cod_banco, e.num_agencia, e.num_conta))].append(e)
    for linha in linhas:
        fontes = []
        for k in linha["_chaves"]:
            fontes += entradas.get((linha["data"], k), [])
        fontes.sort(key=lambda e: (e.cod_fonte, e.cod_unidade_gestora))
        linha["fontes"] = fontes
        linha["qtd_fontes"] = len({e.cod_fonte for e in fontes})
        linha["qtd_unidades"] = len({e.cod_unidade_gestora for e in fontes if e.cod_unidade_gestora})
        nomeadas = [e for e in fontes if e.nom_conta]
        if nomeadas:
            melhor = min(nomeadas, key=lambda e: (-abs(e.val_total), e.cod_unidade_gestora))
            linha["nome"] = melhor.nom_conta
        elif linha["conta"] is not None:
            linha["nome"] = linha["conta"].dsc_conta
        else:
            linha["nome"] = None


def conciliar(f: FiltroConciliacao) -> dict:
    validar_periodo(f.data_inicio, f.data_fim)
    f.bancos = validar_bancos(f.bancos)
    f.tipos_conta = validar_tipos_conta(f.tipos_conta)
    if f.situacao not in SITUACOES_FILTRO:
        f.situacao = "todas"
    tol = tolerancia()

    contas = DomicilioBancario.query.all()
    indice, ambiguas = indice_de_contas(contas)
    contabil = _contabil_por_dia(f)
    banco = _banco_por_dia(f.data_inicio, f.data_fim)

    # contábil por (dia, conta casada) — a mesma conta por duas chaves vira UMA linha
    linhas_por_id: dict = {}
    for (dia, k), item in contabil.items():
        conta = indice.get(k)
        destino = (dia, ("conta", conta.seq_conta)) if conta is not None else (dia, ("chave", k))
        linha = linhas_por_id.get(destino)
        if linha is None:
            linha = linhas_por_id[destino] = _linha(
                dia, conta, {"cc": _ZERO, "apl": _ZERO}, None, tol)
            linha["_contabil"] = {"cc": _ZERO, "apl": _ZERO, "numeros": set()}
        linha["_contabil"]["cc"] += item["cc"]
        linha["_contabil"]["apl"] += item["apl"]
        linha["_contabil"]["numeros"] |= item["numeros"]
        linha["_chaves"].add(k)
        if k in ambiguas:
            linha["_ambigua"] = True
    linhas = []
    for (dia, _), bruta in linhas_por_id.items():
        conta = bruta["conta"]
        valor_banco = banco.get((conta.seq_conta, dia)) if conta is not None else None
        linha = _linha(dia, conta, bruta["_contabil"], valor_banco, tol,
                       ambigua=bruta.get("_ambigua", False), numeros=bruta["_contabil"]["numeros"])
        linha["_chaves"] = bruta["_chaves"]
        linhas.append(linha)

    bancos_norm = {normalizar(b) for b in f.bancos}
    selecao = _selecao_por_fonte_e_unidade(f, indice)
    if selecao is not None:
        linhas = [x for x in linhas if _identidade(x) & selecao]
    # filtros de conta ANTES das datas: o modo "só banco" e as datas do
    # relatório são as do recorte pedido
    linhas = [x for x in linhas if _passa_filtros_de_conta(x, f, bancos_norm, f.tipos_conta)]

    sem_selecao = selecao is None and not f.tipos_conta
    if not f.somente_comum and sem_selecao:
        # contas com saldo que nenhuma posição do dia reivindicou
        casadas = {(x["data"], x["conta"].seq_conta) for x in linhas if x["conta"] is not None}
        dias = {x["data"] for x in linhas}
        por_id = {c.seq_conta: c for c in contas}
        so_banco = [_linha(dia, por_id[seq], None, valor, tol)
                    for (seq, dia), valor in banco.items() if (dia, seq) not in casadas]
        so_banco = [x for x in so_banco if _passa_filtros_de_conta(x, f, bancos_norm, f.tipos_conta)]
        if not dias and so_banco:
            dias = {max(x["data"] for x in so_banco)}  # só o banco: a data mais recente do recorte
        linhas += [x for x in so_banco if x["data"] in dias]
    if f.somente_comum:
        linhas = [x for x in linhas if x["situacao"] in (CONCILIADO, DIVERGENTE)]

    totais = _totais(linhas)
    visiveis = sorted(_filtrar_situacao(linhas, f.situacao, f.somente_comum), key=_ordem)
    total = len(visiveis)
    paginas = max(1, -(-total // POR_PAGINA))
    pagina = min(max(1, f.pagina or 1), paginas)
    pagina_linhas = visiveis[(pagina - 1) * POR_PAGINA:pagina * POR_PAGINA]
    _detalhar(pagina_linhas)
    return {
        "linhas": pagina_linhas, "total_linhas": total, "pagina": pagina, "paginas": paginas,
        "totais": totais, "tolerancia": tol, "somente_comum": f.somente_comum,
    }

