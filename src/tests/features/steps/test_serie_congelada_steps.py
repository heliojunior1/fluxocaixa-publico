"""Steps BDD — série de entrada congelada na versão (previsao R39).

Change congelar-serie-na-versao. Ilha: plano de 2141 ("1.939"/"2.939"),
cenários "SER36 ...", lançamentos de 2136–2140.
"""
import json
from contextlib import ExitStack
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/serie_congelada.feature")

PLANO = 2141
JUSTIFICATIVA = "Rubrica sem método no teste da série congelada."
MESES = {"janeiro": 1, "fevereiro": 2, "junho": 6, "dezembro": 12}


@pytest.fixture()
def _relogio():
    """Relógio fixado por cenário (R40: o fim do período carregado é o
    último mês encerrado) — solto no fim do cenário."""
    with ExitStack() as pilha:
        yield pilha


@given(parsers.parse("o último mês encerrado é {mes} de {ano:d}"))
def ultimo_mes(_relogio, mes, ano):
    from fluxocaixa.utils import relogio

    numero = MESES[mes] + 1
    ano_hoje, mes_hoje = (ano + 1, 1) if numero == 13 else (ano, numero)
    _relogio.enter_context(relogio.fixar(datetime(ano_hoje, mes_hoje, 15, 12, tzinfo=timezone.utc)))


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (Movimento, ProjecaoSerie, ProjecaoValor, ProjecaoVersao, Qualificador,
                                   SimuladorCenario, SimuladorCenarioHistorico)

    db = _db()
    db.session.rollback()
    seqs = [c.seq_simulador_cenario for c in SimuladorCenario.query.filter(
        SimuladorCenario.nom_cenario.like("SER36%"))]
    if seqs:
        versoes = [v.seq_projecao_versao for v in ProjecaoVersao.query.filter(
            ProjecaoVersao.seq_simulador_cenario.in_(seqs))]
        if versoes:
            for modelo in (ProjecaoValor, ProjecaoSerie):
                modelo.query.filter(modelo.seq_projecao_versao.in_(versoes)).delete(synchronize_session=False)
            ProjecaoVersao.query.filter(ProjecaoVersao.seq_projecao_versao.in_(versoes)).delete(
                synchronize_session=False)
        SimuladorCenarioHistorico.query.filter(
            SimuladorCenarioHistorico.seq_simulador_cenario.in_(seqs)).delete(synchronize_session=False)
    db.session.commit()
    for seq in seqs:
        c = SimuladorCenario.query.get(seq)
        if c is not None:
            db.session.delete(c)
    db.session.commit()
    quals = [q.seq_qualificador for q in Qualificador.query.filter_by(num_ano_exercicio=PLANO)]
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(quals)).delete(synchronize_session=False)
        db.session.commit()
        for q in Qualificador.query.filter_by(num_ano_exercicio=PLANO).all():
            db.session.delete(q)
        db.session.commit()
    db.session.expunge_all()


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


@pytest.fixture()
def contexto():
    return {"rubricas": {}, "cenarios": {}}


def _versao(nome):
    from fluxocaixa.models import ProjecaoVersao

    _db().session.expire_all()
    return (ProjecaoVersao.query.filter_by(nom_versao=nome)
            .order_by(ProjecaoVersao.seq_projecao_versao.desc()).first())


@given(parsers.parse('a receita "{receita}" e a despesa "{despesa}" do plano de {ano:d}'))
def rubricas(contexto, receita, despesa, ano):
    from fluxocaixa.services import qualificador_service

    for num in (receita, despesa):
        contexto["rubricas"][num] = qualificador_service.create_qualificador(
            num, f"Série congelada {num}", num_ano_exercicio=ano)


def _lancar(contexto, num, valor, dia, tipo):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import resolver_origem, resolver_tipo

    _db().session.add(Movimento(
        dat_lancamento=date.fromisoformat(dia), seq_qualificador=contexto["rubricas"][num].seq_qualificador,
        val_lancamento=Decimal(valor), cod_tipo_lancamento=resolver_tipo(tipo).cod_tipo_lancamento,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


@given(parsers.re(r'lançamentos de receita em "(?P<num>[^"]+)": (?P<lista>.+)$'))
def lancamentos_receita(contexto, num, lista):
    import re

    from fluxocaixa.services.dominio_lancamento import TIPO_ENTRADA

    for valor, dia in re.findall(r'"([\d.]+)" em "([\d-]+)"', lista):
        _lancar(contexto, num, valor, dia, TIPO_ENTRADA)


@given(parsers.parse('um lançamento de despesa de "{valor}" em "{num}" em "{dia}"'))
def lancamento_despesa(contexto, valor, num, dia):
    from fluxocaixa.services.dominio_lancamento import TIPO_SAIDA

    _lancar(contexto, num, valor, dia, TIPO_SAIDA)


@when(parsers.parse('lanço "{valor}" de receita em "{num}" em "{dia}"'))
def lanco(contexto, valor, num, dia):
    from fluxocaixa.services.dominio_lancamento import TIPO_ENTRADA

    _lancar(contexto, num, valor, dia, TIPO_ENTRADA)


@given(parsers.parse('o cenário "{nome}" ANUAL de {ano:d}'))
def cenario(contexto, nome, ano):
    from fluxocaixa.models import ProjecaoSerie, ProjecaoValor, ProjecaoVersao
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(nom_cenario=nome, dsc_cenario="R39", ano_base=ano, num_periodos=1,
                                tipo_cenario_receita="MANUAL", config_receita={},
                                tipo_cenario_despesa="MANUAL", config_despesa={},
                                cod_periodicidade="ANUAL", user_id=1)
    orfas = [v.seq_projecao_versao for v in ProjecaoVersao.query.filter_by(
        seq_simulador_cenario=c.seq_simulador_cenario)]
    if orfas:  # SQLite reaproveita o id do cenário apagado
        for modelo in (ProjecaoValor, ProjecaoSerie):
            modelo.query.filter(modelo.seq_projecao_versao.in_(orfas)).delete(synchronize_session=False)
        ProjecaoVersao.query.filter(ProjecaoVersao.seq_projecao_versao.in_(orfas)).delete(synchronize_session=False)
        _db().session.commit()
    contexto["cenarios"][nome] = c.seq_simulador_cenario


def _salvar(contexto, nome, cen):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    return salvar_projecao_como_versao(contexto["cenarios"][cen], nom_versao=nome, user_id=1)


@when(parsers.parse('salvo a versão "{nome}" do cenário "{cen}"'))
def salvo(contexto, nome, cen):
    _salvar(contexto, nome, cen)


@given(parsers.parse('a versão "{nome}" salva no cenário "{cen}" projetando "{valor}" no ano para "{num}" e publicada'))
def salva_projetando(contexto, nome, cen, valor, num):
    from fluxocaixa.models import ProjecaoValor
    from fluxocaixa.services.projecao_versao_service import publicar_versao

    versao = _salvar(contexto, nome, cen)
    _db().session.add(ProjecaoValor(seq_projecao_versao=versao.seq_projecao_versao,
                                    seq_qualificador=contexto["rubricas"][num].seq_qualificador,
                                    cod_tipo="C", ano=PLANO, num_periodo=1, val_projetado=Decimal(valor)))
    _db().session.commit()
    publicar_versao(versao.seq_projecao_versao, seq_simulador_cenario=contexto["cenarios"][cen], user_id=1,
                    justificativa=JUSTIFICATIVA)


@when(parsers.parse('publico a versão "{nome}" do cenário "{cen}"'))
def publico(contexto, nome, cen):
    from fluxocaixa.services.projecao_versao_service import publicar_versao

    publicar_versao(_versao(nome).seq_projecao_versao, seq_simulador_cenario=contexto["cenarios"][cen], user_id=1,
                    justificativa=JUSTIFICATIVA)


@when(parsers.parse('apago a versão "{nome}" do cenário "{cen}"'))
def apago(contexto, nome, cen):
    from fluxocaixa.services.projecao_versao_service import deletar_versao

    contexto["apagada"] = _versao(nome).seq_projecao_versao
    deletar_versao(contexto["apagada"], seq_simulador_cenario=contexto["cenarios"][cen])


@then("não sobra série da versão apagada")
def sem_sobra(contexto):
    from fluxocaixa.models import ProjecaoSerie

    assert ProjecaoSerie.query.filter_by(seq_projecao_versao=contexto["apagada"]).count() == 0


def _linhas_da_serie(contexto, nome, num):
    from fluxocaixa.models import ProjecaoSerie

    q = contexto["rubricas"][num]
    return ProjecaoSerie.query.filter_by(seq_projecao_versao=_versao(nome).seq_projecao_versao,
                                         cod_rubrica_raiz=q.cod_rubrica_raiz).order_by(
        ProjecaoSerie.ano, ProjecaoSerie.mes).all()


@then(parsers.parse('a série da versão "{nome}" para "{num}" é "{esperado}"'))
def serie_e(contexto, nome, num, esperado):
    """Os meses citados, na ordem; os demais meses gravados são zero (R40:
    dentro do período carregado da perna, mês sem movimento vale zero)."""
    q = contexto["rubricas"][num]
    linhas = _linhas_da_serie(contexto, nome, num)
    chaves = [item.split("=")[0] for item in esperado.split(", ")]
    citadas = [l for l in linhas if f"{l.ano}-{l.mes:02d}" in chaves]
    obtido = ", ".join(f"{l.ano}-{l.mes:02d}={Decimal(l.val_serie):.2f}" for l in citadas)
    assert obtido == esperado, obtido
    assert all(Decimal(l.val_serie) == 0 for l in linhas if l not in citadas)
    assert {l.cod_tipo for l in linhas} == {"C" if num.startswith("1") else "D"}
    assert {l.ind_estimado for l in linhas} == {"N"}
    assert {l.seq_qualificador for l in linhas} == {q.seq_qualificador}


@then(parsers.parse('a série da versão "{nome}" para "{num}" cobre de "{inicio}" a "{fim}"'))
def serie_cobre(contexto, nome, num, inicio, fim):
    meses = [f"{l.ano}-{l.mes:02d}" for l in _linhas_da_serie(contexto, nome, num)]
    assert (meses[0], meses[-1], len(meses)) == (inicio, fim, len(set(meses))), meses
    ano_i, mes_i = map(int, inicio.split("-"))
    ano_f, mes_f = map(int, fim.split("-"))
    assert len(meses) == (ano_f - ano_i) * 12 + mes_f - mes_i + 1


@then(parsers.parse('o resumo da versão "{nome}" marca a série de {inicial:d} a {final:d}'))
def marcador(nome, inicial, final):
    serie = json.loads(_versao(nome).json_resumo)["serie"]
    assert (serie["ano_inicial"], serie["ano_final"]) == (inicial, final)
    assert serie["pontos"] >= 4 and serie["corte"] >= "2139-05"


@when(parsers.parse('a versão "{nome}" perde o marcador de série'))
@when(parsers.parse('a versão "{nome}" não tem série gravada'))
def sem_marcador(nome):
    from fluxocaixa.models import ProjecaoSerie

    v = _versao(nome)
    resumo = json.loads(v.json_resumo)
    resumo.pop("serie")
    v.json_resumo = json.dumps(resumo)
    if "S5" == nome:
        ProjecaoSerie.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete(synchronize_session=False)
    _db().session.commit()


@then(parsers.parse('o DFC de {ano:d} do cenário "{cen}" projeta para "{num}" "{jan}" em janeiro, '
                    '"{fev}" em fevereiro e "{dez}" em dezembro'))
def dfc_projeta(contexto, ano, cen, num, jan, fev, dez):
    from fluxocaixa.services.relatorio.dfc_projecao import resolver_projecao

    _db().session.expire_all()
    mapa, _origem = resolver_projecao(contexto["cenarios"][cen], ano)
    seq = contexto["rubricas"][num].seq_qualificador
    obtido = [mapa.get((seq, "C", m), Decimal("0.00")) for m in (1, 2, 12)]
    assert obtido == [Decimal(jan), Decimal(fev), Decimal(dez)], obtido
    assert sum((v for (s, t, _m), v in mapa.items() if s == seq), Decimal(0)) == Decimal("1200.00")


@when(parsers.parse('abro o detalhe da versão "{nome}" na rubrica "{num}"'))
def abro_detalhe(contexto, client, nome, num):
    v = _versao(nome)
    raiz = contexto["rubricas"][num].cod_rubrica_raiz
    resp = client.get(f"/simulador/{v.seq_simulador_cenario}/historico/{v.seq_projecao_versao}",
                      params={"rubrica": f"{'C' if num.startswith('1') else 'D'}-{raiz}"})
    assert resp.status_code == 200
    contexto["html"] = resp.text


@then(parsers.parse('a série de entrada mostra "{jan}" em janeiro de {ano:d}, "{fev}" em fevereiro e '
                    '"{dez}" em dezembro de {ano2:d}'))
def tela_serie(contexto, jan, ano, fev, dez, ano2):
    import re

    html = contexto["html"]

    def celula(mes):
        achado = re.search(rf'data-testid="serie-{ano}-{mes}">(.*?)</td>', html, re.S)
        assert achado, f"célula {ano}-{mes} ausente"
        return re.sub(r"<[^>]+>", "", achado.group(1)).strip()

    assert (celula(1), celula(2), celula(12)) == (jan, fev, dez)
    assert "Série de entrada" in html


@then(parsers.parse('a tela mostra "{texto}"'))
def tela_mostra(contexto, texto):
    assert texto in contexto["html"]


def test_salvar_monta_a_serie_com_a_versao_do_de_para_do_calculo(app, _admin_pronto, monkeypatch):
    """A série é montada com a versão do De/Para que a simulação usou."""
    from fluxocaixa.services import serie_congelada_service, simulador_cenario_service

    contexto = {"rubricas": {}, "cenarios": {}}
    _limpar()
    try:
        rubricas(contexto, "1.939", "2.939", PLANO)
        cenario(contexto, "SER36 V", PLANO)
        original = simulador_cenario_service.executar_simulacao
        recebidas = []

        def simulacao(seq):
            resultado = original(seq)
            resultado["versao_de_para"] = 4242
            return resultado

        def montar(simulador, versao_de_para):
            recebidas.append(versao_de_para)
            return [], None

        monkeypatch.setattr(simulador_cenario_service, "executar_simulacao", simulacao)
        monkeypatch.setattr(serie_congelada_service, "montar_serie", montar)
        _salvar(contexto, "SV", "SER36 V")
        assert recebidas == [4242]
    finally:
        monkeypatch.undo()
        _limpar()


@when(parsers.parse('o mês {mes:d} de {ano:d} da série de "{num}" na versão "{nome}" é estimado'))
def marca_estimado(contexto, mes, ano, num, nome):
    from fluxocaixa.models import ProjecaoSerie

    linha = ProjecaoSerie.query.filter_by(seq_projecao_versao=_versao(nome).seq_projecao_versao,
                                          cod_rubrica_raiz=contexto["rubricas"][num].cod_rubrica_raiz,
                                          ano=ano, mes=mes).one()
    linha.ind_estimado = "S"
    _db().session.commit()


@then(parsers.parse('o mês {mes:d} de {ano:d} aparece como "{texto}" com a marca de estimado'))
def mostra_estimado(contexto, mes, ano, texto):
    import re

    celula = re.search(rf'data-testid="serie-{ano}-{mes}">(.*?)</td>', contexto["html"], re.S).group(1)
    assert re.sub(r"<[^>]+>", "", celula).strip() == texto
    assert 'title="Estimado pelo rateio do De/Para"' in celula
