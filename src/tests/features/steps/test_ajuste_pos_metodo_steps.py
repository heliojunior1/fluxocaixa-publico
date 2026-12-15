"""Steps BDD — ajuste depois de qualquer método (previsao R43).

Change: aplicar-ajuste-sobre-qualquer-metodo (CH-55d). Ilhas 2246–2249,
ramo 2.976, cenários "Cenário AJ55 …".
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/ajuste_pos_metodo.feature")

ANO_PLANO = 2249
MESES = {"janeiro": 1, "fevereiro": 2, "março": 3}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioCorrecao, CenarioDefinicao, CenarioTecnica, Movimento, Qualificador, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(
            SimuladorCenario.nom_cenario.like("Cenário AJ55 %")).all():
        for config in CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario):
            CenarioCorrecao.query.filter_by(seq_cenario_config=config.seq_cenario_config).delete()
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO_PLANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _folha(codigo):
    from fluxocaixa.models import Qualificador

    existente = Qualificador.query.filter_by(num_qualificador=codigo,
                                             num_ano_exercicio=ANO_PLANO).first()
    if existente is not None:
        return existente
    ramo = codigo.rsplit(".", 1)[0]
    pai = Qualificador.query.filter_by(num_qualificador=ramo, num_ano_exercicio=ANO_PLANO).first()
    if pai is None:
        pai = Qualificador(num_qualificador=ramo, dsc_qualificador=f"AJ55 {ramo}",
                           num_ano_exercicio=ANO_PLANO, ind_status='A')
        _db().session.add(pai)
        _db().session.flush()
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"AJ55 {codigo}",
                     num_ano_exercicio=ANO_PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('a folha de despesa "{codigo}" com {valor} por mês de {ano1:d} a {ano2:d}'))
def lancamentos(codigo, valor, ano1, ano2):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_DEBITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    q = _folha(codigo)
    for ano in range(ano1, ano2 + 1):
        for mes in range(1, 13):
            _db().session.add(Movimento(
                dat_lancamento=date(ano, mes, 10), seq_qualificador=q.seq_qualificador,
                val_lancamento=Decimal(valor), cod_tipo_lancamento=TIPO_DEBITO,
                cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


def _ajustes(seq, tipo, valor, mes):
    return {f'val_ajuste_desp_{mes}_{seq}': str(valor),
            f'cod_tipo_ajuste_desp_{mes}_{seq}': tipo}


def _cenario(contexto, nome, modelo, quals, ajustes, periodicidade='MENSAL', periodos=12):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="aj55", ano_base=ANO_PLANO, num_periodos=periodos,
        tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa=modelo,
        config_despesa={'seq_qualificadores': quals}, ajustes_despesa=ajustes, user_id=1,
        cod_periodicidade=periodicidade)
    contexto["cenario"] = c.seq_simulador_cenario


@given(parsers.parse('um cenário "{nome}" com média histórica na despesa para "{codigo}" e '
                     'ajuste "{tipo}" de {valor:d} em {mes}'))
def cenario_media(contexto, nome, codigo, tipo, valor, mes):
    seq = _folha(codigo).seq_qualificador
    _cenario(contexto, nome, 'MEDIA_HISTORICA', [seq], _ajustes(seq, tipo, valor, MESES[mes]))


@given(parsers.parse('um cenário quinzenal "{nome}" com média histórica na despesa para '
                     '"{codigo}" e ajuste "{tipo}" de {valor:d} em {mes}'))
def cenario_quinzenal(contexto, nome, codigo, tipo, valor, mes):
    seq = _folha(codigo).seq_qualificador
    _cenario(contexto, nome, 'MEDIA_HISTORICA', [seq], _ajustes(seq, tipo, valor, MESES[mes]),
             'QUINZENAL', 24)


@given(parsers.parse('um cenário "{nome}" com média histórica na despesa sem rubricas e ajuste '
                     '"{tipo}" de {valor:d} em {mes} para "{codigo}"'))
def cenario_sem_rubricas(contexto, nome, tipo, valor, mes, codigo):
    seq = _folha(codigo).seq_qualificador
    _cenario(contexto, nome, 'MEDIA_HISTORICA', [], _ajustes(seq, tipo, valor, MESES[mes]))


@given(parsers.parse('um cenário "{nome}" manual na despesa com ajuste "{tipo}" de {valor:d} em '
                     '{mes} para "{codigo}"'))
def cenario_manual(contexto, nome, tipo, valor, mes, codigo):
    seq = _folha(codigo).seq_qualificador
    _cenario(contexto, nome, 'MANUAL', [], _ajustes(seq, tipo, valor, MESES[mes]))


def _marcar(contexto, codigo, metodo, config):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(contexto["cenario"], _folha(codigo).seq_qualificador, metodo, config,
                     user_id=1)
    _db().session.commit()


@given(parsers.parse('a folha "{codigo}" marcada com valor fixo anual de {valor:d}'))
def marca_valor_fixo(contexto, codigo, valor):
    _marcar(contexto, codigo, 'VALOR_FIXO', {'valor_anual': valor})


@given(parsers.parse('a folha "{codigo}" marcada sem projeção'))
def marca_sem_projecao(contexto, codigo):
    _marcar(contexto, codigo, 'SEM_PROJECAO', {'motivo': 'rubrica extinta no teste'})


@when(parsers.parse('executo o cenário "{nome}"'))
def executo(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    contexto["resultado"] = executar_simulacao(contexto["cenario"])


def _do_mes(contexto, codigo, mes):
    import pandas as pd

    seq = _folha(codigo).seq_qualificador
    df = contexto["resultado"]["projecao_despesa_detalhada"]
    if df is None or not len(df):
        return []
    df = df[df["seq_qualificador"] == seq]
    return [float(v) for d, v in zip(df["data"], df["valor_projetado"])
            if pd.Timestamp(d).month == MESES[mes]]


@then(parsers.parse('a folha "{codigo}" é projetada em {valor} em {mes}'))
def projetada(contexto, codigo, valor, mes):
    assert round(sum(_do_mes(contexto, codigo, mes)), 2) == float(valor)


@then(parsers.parse('a folha "{codigo}" é projetada em {valor} em {mes}, em {n:d} períodos'))
def projetada_periodos(contexto, codigo, valor, mes, n):
    valores = _do_mes(contexto, codigo, mes)
    assert len(valores) == n and round(sum(valores), 2) == float(valor)


@then(parsers.parse("a despesa do cenário soma {valor}"))
def soma_despesa(contexto, valor):
    df = contexto["resultado"]["projecao_despesa"]
    assert round(float(df["valor_projetado"].sum()), 2) == float(valor)


@then(parsers.parse('a degradação da despesa diz "{texto}"'))
def degradacao(contexto, texto):
    assert {"perna": "despesa", "mensagem": texto} in contexto["resultado"]["degradacoes"]


@then(parsers.parse('o cenário "{nome}" tem {n:d} ajuste gravado na despesa: "{tipo}" de {valor} '
                    'em {mes} de {ano:d}'))
def ajustes_gravados(contexto, nome, n, tipo, valor, mes, ano):
    from fluxocaixa.models import CenarioCorrecao, CenarioDefinicao
    from fluxocaixa.models.lancamento import TIPO_DEBITO

    config = CenarioDefinicao.query.filter_by(seq_simulador_cenario=contexto["cenario"],
                                           cod_tipo_lancamento=TIPO_DEBITO).one()
    ajustes = CenarioCorrecao.query.filter_by(seq_cenario_config=config.seq_cenario_config).all()
    assert len(ajustes) == n
    assert (ajustes[0].cod_tipo_ajuste, float(ajustes[0].val_ajuste), ajustes[0].mes,
            ajustes[0].ano) == (tipo, float(valor), MESES[mes], ano)


@then(parsers.parse('a folha "{codigo}" tem linha declarada sem projeção em {mes}'))
def linha_sem_projecao(contexto, codigo, mes):
    import pandas as pd

    df = contexto["resultado"]["projecao_despesa_detalhada"]
    seq = _folha(codigo).seq_qualificador
    linhas = df[(df["seq_qualificador"] == seq)
                & (pd.to_datetime(df["data"]).dt.month == MESES[mes])]
    assert len(linhas) and set(linhas["cod_metodo"]) == {"SEM_PROJECAO"}


@given(parsers.parse('a folha de receita "{codigo}" no plano'))
def folha_receita(codigo):
    _folha(codigo)
    _db().session.commit()


@given(parsers.parse('um cenário "{nome}" com receita manual de {v:d} em janeiro para "{receita}" e '
                     'média histórica na despesa para "{despesa}" com ajuste "{tipo}" de {p:d} em janeiro'))
def cenario_duas_pernas(contexto, nome, v, receita, despesa, tipo, p):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    seq_r, seq_d = _folha(receita).seq_qualificador, _folha(despesa).seq_qualificador
    c = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="aj55", ano_base=ANO_PLANO, num_periodos=12,
        tipo_cenario_receita='MANUAL', config_receita={},
        ajustes_receita={f'val_ajuste_1_{seq_r}': str(v), f'cod_tipo_ajuste_1_{seq_r}': 'V'},
        tipo_cenario_despesa='MEDIA_HISTORICA', config_despesa={'seq_qualificadores': [seq_d]},
        ajustes_despesa=_ajustes(seq_d, tipo, p, 1), user_id=1)
    contexto["cenario"] = c.seq_simulador_cenario


@then(parsers.parse("o saldo do cenário em janeiro é {valor}"))
def saldo_janeiro(contexto, valor):
    import pandas as pd

    total = contexto["resultado"]["cenario_total"]
    janeiro = total[pd.to_datetime(total["data"]).dt.month == 1]
    assert round(float(janeiro["saldo"].sum()), 2) == float(valor)



@given(parsers.parse('a folha "{codigo}" marcada com percentual de {pct:d} sobre {anos:d} ano'))
def marca_percentual(contexto, codigo, pct, anos):
    _marcar(contexto, codigo, 'PERCENTUAL', {'percentual': pct, 'anos_base': anos})


@then(parsers.parse('a folha "{codigo}" está projetada com a nota "{nota}"'))
def projetada_com_nota(contexto, codigo, nota):
    info = contexto["resultado"]["execucao_marcacoes"]["status"][_folha(codigo).seq_qualificador]
    assert (info["status"], info["nota"]) == ("PROJETADA", nota)
