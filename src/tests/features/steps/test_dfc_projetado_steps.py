"""Steps BDD — DFC com estratégia Projetado (spec relatorios R9–R13).

Ataque na camada de serviço (`get_dfc_data`/`get_dfc_eventos`); a página é
coberta pelo Playwright. Isolamento: anos 2034+ para projeção (2031–2033 são
das ilhas dos KPIs; o seed demo vive em 2022–2026); versões/valores são
semeados direto em `fluxo_projecao_versao`/`fluxo_projecao_valor` (sem ML).
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from tests import tempo

scenarios("../relatorios/dfc_projetado.feature")
scenarios("../relatorios/dfc_liquidez.feature")

ROTULO_SINTETICA = "Projeção do cenário (não detalhada)"


@pytest.fixture()
def contexto():
    return {}


def _db():
    from fluxocaixa.models.base import db

    return db


# --------------------------------------------------------------------------
# Helpers de massa
# --------------------------------------------------------------------------

def _qualificador(num: str):
    from fluxocaixa.models import Qualificador

    db = _db()
    db.session.rollback()
    existente = Qualificador.query.filter_by(num_qualificador=num).first()
    if existente:
        return existente
    partes = num.split(".")
    pai = _qualificador(".".join(partes[:-1])) if len(partes) > 1 else None
    q = Qualificador(
        num_qualificador=num,
        dsc_qualificador=f"Qualificador DFC {num}",
        cod_qualificador_pai=pai.seq_qualificador if pai else None,
    )
    db.session.add(q)
    db.session.commit()
    return q


def _lancamento_receita(qual_num: str, valor: str, dat: date):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import (
        TIPO_ENTRADA,
        resolver_origem,
        resolver_tipo,
    )

    db = _db()
    db.session.add(Movimento(
        dat_lancamento=dat,
        seq_qualificador=_qualificador(qual_num).seq_qualificador,
        val_lancamento=Decimal(valor),
        cod_tipo_lancamento=resolver_tipo(TIPO_ENTRADA).cod_tipo_lancamento,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1,
        ind_status='A',
    ))
    db.session.commit()


def _cenario(nome: str, periodicidade: str = 'MENSAL', ano_base: int = 2034):
    # ano_base = PRIMEIRO ano projetado (relatorios R27)
    from fluxocaixa.models import SimuladorCenario

    db = _db()
    cenario = SimuladorCenario.query.filter_by(nom_cenario=nome).first()
    if cenario is None:
        cenario = SimuladorCenario(
            nom_cenario=nome,
            dsc_cenario=f"Cenário DFC {nome}",
            ano_base=ano_base,
            num_periodos=12,
            cod_periodicidade=periodicidade,
            ind_status='A',
        )
        db.session.add(cenario)
        db.session.commit()
    return cenario


def _versao(cenario, publicada: bool = True):
    from datetime import datetime

    from fluxocaixa.models import ProjecaoVersao

    db = _db()
    ordem = contador = ProjecaoVersao.query.filter_by(
        seq_simulador_cenario=cenario.seq_simulador_cenario
    ).count()
    versao = ProjecaoVersao(
        seq_simulador_cenario=cenario.seq_simulador_cenario,
        nom_versao=f"v{contador + 1} {cenario.nom_cenario}",
        dat_versao=datetime(2026, 1, 1, 12, 0, 0) + timedelta(days=ordem),
        ind_publicado='S' if publicada else 'N',
        num_ano_base=cenario.ano_base, cod_periodicidade=cenario.cod_periodicidade or 'MENSAL',
        dat_publicacao=(datetime(2026, 1, 1, 12, 0, 0) + timedelta(days=ordem)) if publicada else None,
    )
    db.session.add(versao)
    db.session.commit()
    return versao


def _ultima_publicada(cenario):
    from fluxocaixa.models import ProjecaoVersao

    return (
        ProjecaoVersao.query.filter_by(
            seq_simulador_cenario=cenario.seq_simulador_cenario,
            ind_publicado='S',
        )
        .order_by(ProjecaoVersao.dat_versao.desc(),
                  ProjecaoVersao.seq_projecao_versao.desc())
        .first()
    )


def _valores(versao, seq_qualificador, cod_tipo: str, ano: int,
             valores_por_periodo: dict[int, str]):
    """Grava por PERÍODO (F6.3). Nos cenários MENSAL destes testes o período
    é o próprio mês; no ANUAL é sempre 1."""
    from fluxocaixa.models import ProjecaoValor

    db = _db()
    for num_periodo, valor in valores_por_periodo.items():
        db.session.add(ProjecaoValor(
            seq_projecao_versao=versao.seq_projecao_versao,
            seq_qualificador=seq_qualificador,
            cod_tipo=cod_tipo,
            ano=ano,
            num_periodo=num_periodo,
            val_projetado=Decimal(valor),
        ))
    db.session.commit()


def _publicada_com_mensal(nome_cenario, qual_num, valor, ano,
                          nova_versao=False, cod_tipo='C'):
    cenario = _cenario(nome_cenario, ano_base=ano)
    versao = _versao(cenario) if nova_versao or _ultima_publicada(cenario) is None \
        else _ultima_publicada(cenario)
    seq_qual = _qualificador(qual_num).seq_qualificador if qual_num else None
    _valores(versao, seq_qual, cod_tipo, ano, {m: valor for m in range(1, 13)})
    return cenario


def _get_dfc(contexto, periodo, ano, mes=None, estrategia='projetado',
             cenario=None):
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_data
    from fluxocaixa.services.validacao import RegraNegocioError

    cenario_id = cenario.seq_simulador_cenario if cenario is not None else None
    try:
        contexto["dfc"] = get_dfc_data(
            periodo, ano, mes, list(range(1, 13)), estrategia, cenario_id
        )
    except RegraNegocioError as erro:
        contexto["erro"] = erro
    return contexto.get("dfc")


def _find_node(nodes, num: str):
    for node in nodes:
        if str(node["number"]) == num:
            return node
        achado = _find_node(node["children"], num)
        if achado:
            return achado
    return None


def _no(contexto, num: str) -> dict:
    node = _find_node(contexto["dfc"]["dre_data"], num)
    assert node is not None, f"qualificador {num} ausente da árvore do DFC"
    return node


def _sintetica(contexto, raiz_num: str) -> dict:
    raiz = _no(contexto, raiz_num)
    filhos = [f for f in raiz["children"] if f["name"] == ROTULO_SINTETICA]
    assert filhos, f"linha sintética ausente sob a raiz {raiz_num}"
    return filhos[0]


def _dec(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"))


# --------------------------------------------------------------------------
# Dado
# --------------------------------------------------------------------------

@given(parsers.parse('um qualificador folha de receita "{num}" com lançamento de "{valor}" em "{dat}"'))
def qual_com_lancamento(app, num, valor, dat):
    _lancamento_receita(num, valor, date.fromisoformat(dat))


@given(parsers.parse('o qualificador "{num}" com lançamento de "{valor}" em "{dat}"'))
def qual_lancamento_extra(app, num, valor, dat):
    _lancamento_receita(num, valor, date.fromisoformat(dat))


@given(parsers.parse('um qualificador folha de receita "{num}" ativo'))
def qual_ativo(app, num):
    _qualificador(num)


@given(parsers.parse('um qualificador folha de receita "{num}" inativado com lançamento de "{valor}" em "{dat}"'))
def qual_inativo_com_lancamento(app, num, valor, dat):
    _lancamento_receita(num, valor, date.fromisoformat(dat))
    db = _db()
    q = _qualificador(num)
    q.ind_status = 'I'
    db.session.commit()


@given(parsers.parse('um qualificador folha de receita "{num}" com lançamento de "{valor}" no mês anterior ao corrente'))
def qual_lancamento_mes_anterior(app, contexto, num, valor):
    hoje = tempo.hoje()
    if hoje.month == 1:
        pytest.skip("sem mês fechado no ano corrente em janeiro")
    anterior = hoje.replace(day=1) - timedelta(days=1)
    contexto["mes_anterior"] = anterior.month
    _lancamento_receita(num, valor, anterior.replace(day=10))


@given(parsers.parse('um cenário "{nome}" com versão publicada projetando "{valor}" por mês para "{qual}" em "{ano}"'))
def cenario_publicado_mensal(app, nome, valor, qual, ano):
    _publicada_com_mensal(nome, qual, valor, int(ano))


@given(parsers.parse('um cenário "{nome}" com versão publicada projetando "{valor}" por mês para "{qual}" no ano corrente'))
def cenario_publicado_ano_corrente(app, nome, valor, qual):
    _publicada_com_mensal(nome, qual, valor, tempo.hoje().year)


@given(parsers.parse('a versão publicada do cenário "{nome}" também projeta "{valor}" por mês para "{qual}" em "{ano}"'))
def versao_projeta_tambem(app, nome, valor, qual, ano):
    cenario = _cenario(nome)
    versao = _ultima_publicada(cenario)
    _valores(versao, _qualificador(qual).seq_qualificador, 'C', int(ano),
             {m: valor for m in range(1, 13)})


@given(parsers.parse('o cenário "{nome}" ganha nova versão publicada projetando "{valor}" por mês para "{qual}" em "{ano}"'))
def nova_versao_publicada(app, nome, valor, qual, ano):
    _publicada_com_mensal(nome, qual, valor, int(ano), nova_versao=True)


@given(parsers.parse('um cenário manual "{nome}" com ano-base "{ano}" e apenas versão rascunho'))
def cenario_com_rascunho(app, monkeypatch, nome, ano):
    cenario = _cenario(nome, ano_base=int(ano))
    _versao(cenario, publicada=False)

    # O fallback ao vivo chama executar_simulacao, que importa libs de ML
    # opcionais (XGBoost etc.) — a suíte não pode depender delas. Stub
    # determinístico no mesmo padrão dos testes de projeção
    # (test_projecao_historico.py): o que se testa aqui é o CAMINHO do
    # fallback (flag ao_vivo + normalização), não os modelos.
    import pandas as pd

    from fluxocaixa.services import simulador_cenario_service

    def _simulacao_stub(seq):
        df = pd.DataFrame({
            "data": [date(2034, m, 1) for m in range(1, 13)],
            "valor_projetado": [100.0] * 12,
        })
        return {
            "projecao_receita": df,
            "projecao_despesa": pd.DataFrame({"data": [], "valor_projetado": []}),
            "projecao_receita_detalhada": None,
            "projecao_despesa_detalhada": None,
        }

    monkeypatch.setattr(simulador_cenario_service, "executar_simulacao",
                        _simulacao_stub)


@given(parsers.parse('um cenário ANUAL "{nome}" com ano-base "{ano}" e versão publicada projetando o total anual "{valor}" para "{qual}" em "{ano_proj}"'))
def cenario_anual_publicado(app, nome, ano, valor, qual, ano_proj):
    cenario = _cenario(nome, periodicidade='ANUAL', ano_base=int(ano))
    versao = _ultima_publicada(cenario) or _versao(cenario)
    _valores(versao, _qualificador(qual).seq_qualificador, 'C', int(ano_proj),
             {1: valor})


@given(parsers.parse('um cenário ANUAL "{nome}" com ano-base "{ano}" e versão publicada projetando o total anual agregado "{valor}" de receita em "{ano_proj}"'))
def cenario_anual_agregado(app, nome, ano, valor, ano_proj):
    cenario = _cenario(nome, periodicidade='ANUAL', ano_base=int(ano))
    versao = _ultima_publicada(cenario) or _versao(cenario)
    _valores(versao, None, 'C', int(ano_proj), {1: valor})


@given(parsers.parse('um cenário "{nome}" com versão publicada projetando "{valor}" por mês agregado de receita em "{ano}"'))
def cenario_agregado_receita(app, nome, valor, ano):
    _publicada_com_mensal(nome, None, valor, int(ano), cod_tipo='C')


@given(parsers.parse('a versão publicada do cenário "{nome}" também projeta "{valor}" por mês agregado de despesa em "{ano}"'))
def versao_agregada_despesa(app, nome, valor, ano):
    cenario = _cenario(nome)
    versao = _ultima_publicada(cenario)
    _valores(versao, None, 'D', int(ano), {m: valor for m in range(1, 13)})


# --------------------------------------------------------------------------
# Quando
# --------------------------------------------------------------------------

@when(parsers.parse('consulto o DFC de "{ano}" na visão anual com estratégia "{estrategia}"'))
def consulta_anual_estrategia(app, contexto, ano, estrategia):
    _get_dfc(contexto, 'ano', int(ano), estrategia=estrategia)


@when(parsers.parse('consulto o DFC projetado de "{ano}" sem cenário'))
def consulta_sem_cenario(app, contexto, ano):
    _get_dfc(contexto, 'ano', int(ano))


@when(parsers.parse('consulto o DFC projetado do mês "{ano_mes}" com o cenário "{nome}"'))
def consulta_mensal(app, contexto, ano_mes, nome):
    ano, mes = [int(x) for x in ano_mes.split("-")]
    _get_dfc(contexto, 'mes', ano, mes=mes, cenario=_cenario(nome))


@when(parsers.parse('consulto o DFC projetado de "{ano}" na visão anual com o cenário "{nome}"'))
def consulta_anual(app, contexto, ano, nome):
    _get_dfc(contexto, 'ano', int(ano), cenario=_cenario(nome))


@when(parsers.parse('consulto o DFC projetado do ano corrente na visão anual com o cenário "{nome}"'))
def consulta_anual_corrente(app, contexto, nome):
    _get_dfc(contexto, 'ano', tempo.hoje().year, cenario=_cenario(nome))


@when(parsers.parse('abro os eventos projetados da folha "{qual}" no mês "{mes}" de "{ano}" com o cenário "{nome}"'))
def abre_eventos_projetados(app, contexto, qual, mes, ano, nome):
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_eventos

    cenario = _cenario(nome)
    seq = _qualificador(qual).seq_qualificador
    contexto["eventos"] = get_dfc_eventos(
        seq, mes=f"{ano}-{int(mes):02d}", estrategia='projetado',
        cenario_id=cenario.seq_simulador_cenario,
    )


# --------------------------------------------------------------------------
# Então
# --------------------------------------------------------------------------

def _todas_flags(nodes):
    for node in nodes:
        yield from node["proj"]
        yield from _todas_flags(node["children"])


@then("nenhuma célula do DFC está marcada como projetada")
def nenhuma_projetada(contexto):
    assert not any(_todas_flags(contexto["dfc"]["dre_data"]))


@then("o DFC não informa origem de projeção")
def sem_origem(contexto):
    assert contexto["dfc"].get("projecao_origem") is None


@then(parsers.parse('recebo erro de negócio do DFC mencionando "{trecho}"'))
def erro_negocio(contexto, trecho):
    assert "erro" in contexto, "esperava RegraNegocioError, mas a consulta passou"
    assert trecho.lower() in str(contexto["erro"]).lower()


@then(parsers.parse('a folha "{num}" soma "{valor}" nas colunas do mês'))
def folha_soma_mes(contexto, num, valor):
    node = _no(contexto, num)
    assert _dec(sum(node["values"][:-1])) == Decimal(valor)
    assert _dec(node["values"][-1]) == Decimal(valor)  # coluna TOTAIS


@then(parsers.parse('a folha "{num}" exibe "{valor}" na coluna do mês "{mes}" marcada como projetada'))
@then(parsers.parse('o nó pai "{num}" exibe "{valor}" na coluna do mês "{mes}"'))
def no_exibe_na_coluna(contexto, num, valor, mes):
    node = _no(contexto, num)
    idx = int(mes) - 1
    assert _dec(node["values"][idx]) == Decimal(valor), f"values={node['values']}"


@then(parsers.parse('a folha "{num}" exibe "{valor}" na coluna do mês anterior sem marcação'))
def folha_mes_anterior(contexto, num, valor):
    node = _no(contexto, num)
    idx = contexto["mes_anterior"] - 1
    assert _dec(node["values"][idx]) == Decimal(valor)
    assert node["proj"][idx] is False


@then(parsers.parse('a folha "{num}" exibe "{valor}" na coluna do mês corrente marcada como projetada'))
def folha_mes_corrente(contexto, num, valor):
    node = _no(contexto, num)
    idx = tempo.hoje().month - 1
    assert _dec(node["values"][idx]) == Decimal(valor)
    assert node["proj"][idx] is True


@then(parsers.parse('a origem da projeção é a versão publicada, sem cálculo ao vivo'))
def origem_publicada(contexto):
    origem = contexto["dfc"]["projecao_origem"]
    assert origem is not None and origem["ao_vivo"] is False
    assert origem["nom_versao"]


@then("a origem da projeção é cálculo ao vivo")
def origem_ao_vivo(contexto):
    origem = contexto["dfc"]["projecao_origem"]
    assert origem is not None and origem["ao_vivo"] is True


@then(parsers.parse('as colunas de dia da folha "{num}" estão zeradas'))
def dias_zerados(contexto, num):
    node = _no(contexto, num)
    assert all(_dec(v) == Decimal("0.00") for v in node["values"][:-1]), node["values"]


@then(parsers.parse('a coluna TOTAIS da folha "{num}" exibe "{valor}" marcada como projetada'))
def totais_projetado(contexto, num, valor):
    assert contexto["dfc"]["headers"][-1] == "TOTAIS"
    node = _no(contexto, num)
    assert _dec(node["values"][-1]) == Decimal(valor)
    assert node["proj"][-1] is True


@then(parsers.parse('o total do DFC na coluna do mês "{mes}" é "{valor}"'))
@then(parsers.parse('o total do DFC na coluna do mês "{mes}" inclui os "{valor}"'))
def total_coluna(contexto, mes, valor):
    idx = int(mes) - 1
    assert _dec(contexto["dfc"]["totals"][idx]) == Decimal(valor)


@then(parsers.parse('o saldo final do DFC na coluna do mês "{mes}" reflete o projetado'))
def saldo_final_reflete(contexto, mes):
    idx = int(mes) - 1
    dfc = contexto["dfc"]
    # relatorios R24: sem posição (véspera futura) o inicial é ausente e o
    # final também; com posição, final = inicial + total da coluna
    anterior = dfc["saldos_banco_anterior"][idx]
    if anterior is None:
        assert dfc["saldos_banco_final"][idx] is None
        return
    esperado = _dec(anterior) + _dec(dfc["totals"][idx])
    assert _dec(dfc["saldos_banco_final"][idx]) == esperado


@then("os eventos informam a origem da projeção citando a versão publicada")
def eventos_origem(contexto):
    eventos = contexto["eventos"]["eventos"]
    assert len(eventos) == 1, f"esperava 1 item informativo, veio {eventos}"
    assert eventos[0]["tipo"] == "Projetado"
    assert "versão" in eventos[0]["descricao"].lower()


@then("nenhum lançamento é listado")
def sem_lancamentos(contexto):
    eventos = contexto["eventos"]["eventos"]
    assert all(e["tipo"] == "Projetado" for e in eventos)


@then(parsers.parse('a raiz Receita tem a linha sintética "{rotulo}"'))
def raiz_receita_sintetica(contexto, rotulo):
    assert _sintetica(contexto, "1")["name"] == rotulo


@then(parsers.parse('a raiz Despesa tem a linha sintética "{rotulo}"'))
def raiz_despesa_sintetica(contexto, rotulo):
    assert _sintetica(contexto, "2")["name"] == rotulo


@then(parsers.parse('a linha sintética de receita exibe "{valor}" na coluna do mês "{mes}" marcada como projetada'))
def sintetica_receita_projetada(contexto, valor, mes):
    node = _sintetica(contexto, "1")
    idx = int(mes) - 1
    assert _dec(node["values"][idx]) == Decimal(valor)
    assert node["proj"][idx] is True


@then(parsers.parse('a linha sintética de receita exibe "{valor}" na coluna do mês "{mes}"'))
def sintetica_receita_valor(contexto, valor, mes):
    node = _sintetica(contexto, "1")
    assert _dec(node["values"][int(mes) - 1]) == Decimal(valor)


@then(parsers.parse('a linha sintética de despesa exibe "{valor}" na coluna do mês "{mes}" marcada como projetada'))
def sintetica_despesa_projetada(contexto, valor, mes):
    node = _sintetica(contexto, "2")
    idx = int(mes) - 1
    assert _dec(node["values"][idx]) == Decimal(valor)
    assert node["proj"][idx] is True


# --- saldo inicial por conta: encadeamento provisório (relatorios R24) -------

@given(parsers.parse('a conta "{ident}" com posição de "{valor}" em {dia}'))
def conta_com_posicao(app, request, contexto, ident, valor, dia):
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento, PosicaoFundo
    from fluxocaixa.models.base import db
    from fluxocaixa.services.fundo_service import criar_fundo
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    banco, agencia, num = ident.split("/")
    conta = DomicilioBancario.query.filter_by(cod_banco=banco, num_agencia=agencia, num_conta=num).first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=banco, num_agencia=agencia, num_conta=num,
                              dsc_conta="Conta encadeamento", ind_status="A")
        db.session.add(conta)
        db.session.commit()
    PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta).delete()
    db.session.commit()
    fundo = FundoInvestimento.query.filter_by(cod_fundo="9971").first() or criar_fundo("9971", "Fundo encadeamento")
    d, m, a = dia.split("/")
    gravar_saldo(seq_conta=conta.seq_conta, seq_fundo=fundo.seq_fundo, dat_saldo=date(int(a), int(m), int(d)),
                 val_saldo=Decimal(valor), val_aplicacoes=Decimal(0), val_resgates=Decimal(0))
    contexto["conta_saldo"] = conta.seq_conta
    seq = conta.seq_conta

    def _remover():  # fora do universo dos outros testes
        db.session.rollback()
        PosicaoFundo.query.filter_by(seq_conta=seq).delete()
        DomicilioBancario.query.filter_by(seq_conta=seq).delete()
        db.session.commit()

    request.addfinalizer(_remover)


@given(parsers.parse('a conta "{ident}" também tem posição de "{valor}" em {dia}'))
def conta_tambem_posicao(app, contexto, ident, valor, dia):
    from fluxocaixa.models import FundoInvestimento
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    d, m, a = dia.split("/")
    gravar_saldo(seq_conta=contexto["conta_saldo"], seq_fundo=FundoInvestimento.query.filter_by(cod_fundo="9971").one().seq_fundo,
                 dat_saldo=date(int(a), int(m), int(d)), val_saldo=Decimal(valor),
                 val_aplicacoes=Decimal(0), val_resgates=Decimal(0))


@given(parsers.parse('a conta "{ident}" sem posição'))
def conta_sem_posicao(app, request, contexto, ident):
    from fluxocaixa.models import DomicilioBancario, PosicaoFundo
    from fluxocaixa.models.base import db

    conta_com_posicao(app, request, contexto, ident, "0.00", "01/01/2000")
    PosicaoFundo.query.filter_by(seq_conta=contexto["conta_saldo"]).delete()
    db.session.commit()
    assert DomicilioBancario.query.get(contexto["conta_saldo"]) is not None


@then(parsers.re(r'a coluna (?P<n>\d+) tem saldo inicial "(?P<valor>[^"]+)" do tipo "(?P<tipo>[^"]+)" '
                 r'com referência (?P<ref>\S+)$'))
def coluna_tipo_ref(contexto, n, valor, tipo, ref):
    dfc, i = contexto["dfc"], int(n) - 1
    esperado = None
    if ref != "nula":
        d, m, a = ref.split("/")
        esperado = f"{a}-{m}-{d}"
    obtido = (dfc["saldos_banco_anterior"][i], dfc["saldo_inicial_tipos"][i], dfc["saldo_inicial_referencias"][i])
    assert obtido == (Decimal(valor), tipo, esperado), obtido


@then(parsers.parse("a coluna {n:d} tem saldo inicial ausente"))
def coluna_ausente(contexto, n):
    assert contexto["dfc"]["saldos_banco_anterior"][n - 1] is None


@then(parsers.parse('o DFC avisa "{texto}"'))
def avisa(contexto, texto):
    assert texto in contexto["dfc"]["avisos"], contexto["dfc"]["avisos"]


@given(parsers.parse('um cenário "{nome}" de {n:d} meses a partir de "{ano_base:d}" com versão publicada '
                      'projetando "{valor}" por mês para "{qual}" em "{ano:d}"'))
def cenario_horizonte(app, nome, n, ano_base, valor, qual, ano):
    cenario = _cenario(nome, ano_base=ano_base)
    cenario.num_periodos = n
    _db().session.commit()
    _publicada_com_mensal(nome, qual, valor, ano)


@then("o DFC não avisa o ano do cenário")
def sem_aviso_do_ano(contexto):
    assert not [a for a in contexto["dfc"]["avisos"] if a.startswith("O cenário projeta")]


@then("o primeiro aviso do DFC é o do ano do cenário")
def primeiro_aviso(contexto):
    avisos = contexto["dfc"]["avisos"]
    assert avisos[0].startswith("O cenário projeta"), avisos
    assert sum(a.startswith("O cenário projeta") for a in avisos) == 1, avisos


@then(parsers.parse("a coluna {n:d} encadeada não traz referência nem contas sem posição"))
def encadeada_limpa(contexto, n):
    dfc = contexto["dfc"]
    assert (dfc["saldo_inicial_referencias"][n - 1], dfc["saldo_inicial_contas_sem_posicao"][n - 1]) == (None, [])


@then("a coluna TOTAIS mensal parte do saldo inicial do dia 1 e soma o previsto do mês")
def totais_mensal(contexto):
    dfc = contexto["dfc"]
    inicial = dfc["saldos_banco_anterior"][0]
    assert inicial == Decimal("300.00")
    assert dfc["saldos_banco_anterior"][-1] == inicial
    assert dfc["saldos_banco_final"][-1] == inicial + dfc["totals"][-1]
    assert dfc["saldos_banco_final"][-1] != dfc["saldos_banco_final"][-2]


@then("o DFC não tem avisos")
def sem_avisos(contexto):
    assert contexto["dfc"]["avisos"] == []


@then("a coluna TOTAIS do saldo fica em branco")
def totais_em_branco(contexto):
    dfc = contexto["dfc"]
    assert (dfc["saldos_banco_anterior"][-1], dfc["saldos_banco_final"][-1]) == (None, None)
    # o período fechado tem saldo real no início e no fim
    assert dfc["saldos_banco_anterior"][0] is not None and dfc["saldos_banco_final"][11] is not None
    assert dfc["tem_coluna_projetada"] is False


@given(parsers.parse("hoje é {dia}"))
def hoje_fixo(relogio_fixo, dia):
    from datetime import datetime, timezone

    d, m, a = dia.split("/")
    relogio_fixo(datetime(int(a), int(m), int(d), 15, 0, tzinfo=timezone.utc))


@when(parsers.parse('consulto o DFC projetado de "{ano}" só da conta "{ident}" com o cenário "{nome}"'))
def consulta_so_conta(app, contexto, ano, ident, nome):
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_data

    contexto["cenario_nome"] = nome

    contexto["dfc"] = get_dfc_data("ano", int(ano), None, list(range(1, 13)), "projetado",
                                   _cenario(nome).seq_simulador_cenario,
                                   contas_do_saldo={contexto["conta_saldo"]})


@then(parsers.parse("a coluna do mês 1 tem saldo inicial {valor} da posição própria"))
def mes1(contexto, valor):
    dfc = contexto["dfc"]
    assert dfc["saldos_banco_anterior"][0] == Decimal(valor)
    assert dfc["saldo_inicial_tipos"][0] == "POSICAO_PROPRIA"


@then("a coluna do mês 2 encadeia o saldo final do mês 1")
def mes2(contexto):
    dfc = contexto["dfc"]
    assert dfc["saldo_inicial_tipos"][1] == "PROJETADO_ENCADEADO"
    assert dfc["saldos_banco_anterior"][1] == dfc["saldos_banco_final"][0]


@then("a coluna TOTAIS parte do saldo inicial do mês 1 e termina no saldo final de dezembro")
def totais_col(contexto):
    dfc = contexto["dfc"]
    assert dfc["saldos_banco_anterior"][-1] == dfc["saldos_banco_anterior"][0]
    assert dfc["saldos_banco_final"][-1] == dfc["saldos_banco_final"][11]


@when(parsers.parse('consulto o DFC projetado do mês "{ano_mes}" só da conta "{ident}" com o cenário "{nome}"'))
def consulta_mes_so_conta(app, contexto, ano_mes, ident, nome):
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_data

    ano, mes = [int(x) for x in ano_mes.split("-")]
    contexto["dfc"] = get_dfc_data("mes", ano, mes, list(range(1, 13)), "projetado",
                                   _cenario(nome).seq_simulador_cenario,
                                   contas_do_saldo={contexto["conta_saldo"]})


@then(parsers.parse("a coluna {n:d} tem saldo inicial {valor} da posição própria"))
def coluna_n(contexto, n, valor):
    dfc = contexto["dfc"]
    assert dfc["saldo_inicial_tipos"][n - 1] == "POSICAO_PROPRIA"
    assert dfc["saldos_banco_anterior"][n - 1] == Decimal(valor)


@then(parsers.parse("a coluna {n:d} encadeia o saldo final da coluna {m:d}"))
def coluna_encadeia(contexto, n, m):
    dfc = contexto["dfc"]
    assert dfc["saldo_inicial_tipos"][n - 1] == "PROJETADO_ENCADEADO"
    assert dfc["saldos_banco_anterior"][n - 1] == dfc["saldos_banco_final"][m - 1]



@then("a coluna TOTAIS termina no saldo final de dezembro")
def totais_dezembro(contexto):
    dfc = contexto["dfc"]
    assert dfc["saldos_banco_final"][11] is not None
    assert dfc["saldos_banco_final"][-1] == dfc["saldos_banco_final"][11]



@then("o extrato da coluna 3 é o saldo do extrato de 19/03/2034 e a coluna TOTAIS do extrato fica em branco")
def extrato_projetado(contexto):
    dfc = contexto["dfc"]
    # hoje 20/03/2034: março é o mês corrente → extrato de ontem (19/03)
    assert dfc["saldo_final_bancario_datas"][2] == "2034-03-19"
    assert dfc["saldo_final_bancario_tipos"][3] == "SEM_POSICAO"
    assert (dfc["saldo_final_bancario"][-1], dfc["saldo_final_bancario_tipos"][-1]) == (None, None)
    assert len(dfc["saldo_final_bancario"]) == 13


@then("a linha do extrato é igual à do DFC realizado com a mesma conta")
def extrato_igual_realizado(contexto):
    # relatorios R25: a projeção NÃO altera a linha do extrato
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_data

    proj = contexto["dfc"]
    real = get_dfc_data("ano", 2034, None, list(range(1, 13)), "realizado", None,
                        contas_do_saldo={contexto["conta_saldo"]})
    for chave in ("saldo_final_bancario", "saldo_final_bancario_tipos",
                  "saldo_final_bancario_datas", "saldo_final_bancario_contas_sem_posicao"):
        assert proj[chave][:12] == real[chave][:12], chave
    assert any(v is not None for v in real["saldo_final_bancario"][:12])


# --- bloco de liquidez e colchão (relatorios R28) -----------------------------

_MES = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]


def _cols(texto):
    return [_MES.index(m.strip()) for m in texto.split(",")]


def _data_br(texto):
    d, m, a = texto.split("/")
    return date(int(a), int(m), int(d))


@pytest.fixture(autouse=True)
def _sem_colchao_de_liquidez(app):
    """O colchão é global: nenhum cenário herda o de outro (banco compartilhado)."""
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.models.simulacao_desembolso import PARAM_COLCHAO_LIQUIDEZ

    def _limpar():
        _db().session.rollback()
        ParametroDesembolso.query.filter_by(cod_parametro=PARAM_COLCHAO_LIQUIDEZ).delete()
        _db().session.commit()

    _limpar()
    yield
    _limpar()


@given(parsers.parse('o colchão de liquidez "{valor}" informado com referência {dia}'))
def colchao_informado(valor, dia):
    from fluxocaixa.services.colchao_liquidez_service import informar_colchao_liquidez

    informar_colchao_liquidez(valor, _data_br(dia))


@given(parsers.parse('um colchão de liquidez "{valor}" gravado com referência futura {dia}'))
def colchao_futuro(valor, dia):
    from fluxocaixa.models import ParametroDesembolso
    from fluxocaixa.models.simulacao_desembolso import PARAM_COLCHAO_LIQUIDEZ

    _db().session.add(ParametroDesembolso(cod_parametro=PARAM_COLCHAO_LIQUIDEZ, cod_grupo=None,
                                          val_parametro=Decimal(valor), dat_referencia=_data_br(dia),
                                          ind_status="A"))
    _db().session.commit()


@when(parsers.parse('consulto o DFC realizado de "{ano}" só da conta "{ident}"'))
def consulta_realizado_conta(app, contexto, ano, ident):
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_data

    contexto["dfc"] = get_dfc_data("ano", int(ano), None, list(range(1, 13)), "realizado", None,
                                   contas_do_saldo={contexto["conta_saldo"]})


def _liq(contexto):
    bloco = contexto["dfc"]["projecao_liquidez"]
    assert bloco is not None
    return bloco


@then(parsers.re(r'o bloco de liquidez mostra a posição real (?:"(?P<valor>[^"]+)"|ausente) do tipo '
                 r'"(?P<tipo>[^"]+)" em (?P<dia>\S+)$'))
def posicao_real(contexto, valor, tipo, dia):
    b = _liq(contexto)
    assert (b["posicao_real_valor"], b["posicao_real_tipo"], b["posicao_real_data"]) == (
        Decimal(valor) if valor else None, tipo, _data_br(dia).isoformat()), b


@then(parsers.parse('o bloco de liquidez tem menor saldo "{menor}" em "{mes}" e saldo em 31/12 "{fim}"'))
def menor_saldo(contexto, menor, mes, fim):
    b = _liq(contexto)
    assert (b["menor_saldo_projetado"], b["mes_menor_saldo"], b["saldo_final_ano"]) == (
        Decimal(menor), mes, Decimal(fim)), b


@then(parsers.parse('o bloco de liquidez tem colunas negativas "{meses}"'))
def negativas(contexto, meses):
    assert _liq(contexto)["colunas_negativas"] == _cols(meses)


@then(parsers.parse('o bloco de liquidez considera projetadas as colunas "{meses}"'))
def projetadas(contexto, meses):
    assert _liq(contexto)["colunas_projetadas"] == _cols(meses)


@then(parsers.re(r'o bloco de liquidez tem colchão "(?P<valor>[^"]+)" de (?P<dia>\S+)'
                 r'(?:, folga "(?P<folga>[^"]+)" e colunas abaixo "(?P<meses>[^"]+)")?$'))
def colchao_do_bloco(contexto, valor, dia, folga, meses):
    b = _liq(contexto)
    assert (b["colchao_minimo"], b["colchao_data_referencia"]) == (Decimal(valor), _data_br(dia).isoformat()), b
    if folga:
        assert b["folga_sobre_colchao"] == Decimal(folga)
        assert b["colunas_abaixo_colchao"] == _cols(meses)


@then("o bloco de liquidez não tem colchão nem folga")
def sem_colchao(contexto):
    b = _liq(contexto)
    assert (b["colchao_minimo"], b["folga_sobre_colchao"], b["colunas_abaixo_colchao"]) == (None, None, [])


@then("o DFC não avisa colchão não informado")
def nao_avisa_colchao(contexto):
    assert not [a for a in contexto["dfc"]["avisos"] if a.startswith("Colchão mínimo de liquidez não informado")]


@then("o DFC não avisa a revisão de saldo sem posição")
def nao_avisa_sem_posicao(contexto):
    assert not [a for a in contexto["dfc"]["avisos"] if a.startswith("Revisão de saldo: nenhuma conta")]


@then("o DFC não tem bloco de liquidez")
def sem_bloco(contexto):
    assert contexto["dfc"]["projecao_liquidez"] is None


@then("o DFC não avisa a revisão da base com conta sem extrato")
def nao_avisa_incompleta(contexto):
    assert not [a for a in contexto["dfc"]["avisos"] if "tem conta sem extrato" in a]


@then(parsers.parse('o aviso de saldo negativo cita "{frase}"'))
def negativo_cita(contexto, frase):
    negativos = [a for a in contexto["dfc"]["avisos"] if a.startswith("Saldo projetado negativo")]
    assert len(negativos) == 1 and frase in negativos[0], contexto["dfc"]["avisos"]



# --- planilha do DFC (relatorios R29) -----------------------------------------

def _textos_da_planilha(contexto, meses=None):
    from io import BytesIO

    from openpyxl import load_workbook

    from fluxocaixa.services.relatorio.dfc_planilha import planilha_dfc

    _nome, conteudo = planilha_dfc("ano", 2034, None, meses or list(range(1, 13)), "projetado",
                                   _cenario(contexto["cenario_nome"]).seq_simulador_cenario,
                                   "todas-as-contas", [contexto["conta_saldo"]])
    return [c.value for c in next(load_workbook(BytesIO(conteudo))["DFC"].iter_cols(1, 1))]


@then(parsers.parse('a planilha do mesmo DFC traz as linhas "{a}" e "{b}"'))
def planilha_linhas(contexto, a, b):
    textos = _textos_da_planilha(contexto)
    assert a in textos and b in textos, textos[:12]


@then(parsers.parse('a planilha do mesmo DFC só com os meses "{meses}" traz a linha "{linha}"'))
def planilha_meses(contexto, meses, linha):
    assert linha in _textos_da_planilha(contexto, [int(m) for m in meses.split(",")])
    assert not [t for t in _textos_da_planilha(contexto) if str(t).startswith("Meses para análise")]



# --- TOTAIS no realizado (CH-34b) ---------------------------------------------

@then(parsers.parse('a folha "{num}" tem TOTAIS "{valor}" igual à soma dos meses'))
def totais_realizado(contexto, num, valor):
    dfc = contexto["dfc"]
    assert dfc["headers"][-1] == "TOTAIS" and len(dfc["headers"]) == 14
    node = _no(contexto, num)
    assert _dec(node["values"][-1]) == Decimal(valor) == sum(_dec(v) for v in node["values"][:-1])
    assert node["proj"][-1] is False
    assert _dec(dfc["totals"][-1]) == sum(_dec(v) for v in dfc["totals"][:-1])


@then("a coluna TOTAIS dos saldos fica em branco no realizado, com janeiro e dezembro preenchidos")
def totais_saldos_realizado(contexto):
    dfc = contexto["dfc"]
    # com posição real nos dois extremos, só o TOTAIS fica em branco
    assert dfc["saldos_banco_anterior"][0] is not None and dfc["saldos_banco_final"][11] is not None
    assert dfc["saldo_final_bancario"][11] is not None
    assert (dfc["saldos_banco_anterior"][-1], dfc["saldos_banco_final"][-1],
            dfc["saldo_final_bancario"][-1], dfc["saldo_final_bancario_tipos"][-1]) == (None, None, None, None)
    assert dfc["tem_coluna_projetada"] is False
