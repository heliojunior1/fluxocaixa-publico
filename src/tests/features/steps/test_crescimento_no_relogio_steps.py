"""Steps BDD — crescimento ancorado no relógio (previsao R41).

Change: ancorar-crescimento-no-relogio (CH-55b). Ilhas 2233–2235, ramo
1.984, cenários "Cenário CR55 …". O relógio é fixado pelo cenário.
"""
from contextlib import ExitStack
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/crescimento_no_relogio.feature")

ANO_PLANO = 2235
MESES = {"janeiro": 1, "fevereiro": 2, "março": 3, "abril": 4, "maio": 5, "junho": 6,
         "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11,
         "dezembro": 12}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, Movimento, Qualificador, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(
            SimuladorCenario.nom_cenario.like("Cenário CR55 %")).all():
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
    with ExitStack() as pilha:
        yield {"pilha": pilha}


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
        pai = Qualificador(num_qualificador=ramo, dsc_qualificador=f"CR55 {ramo}",
                           num_ano_exercicio=ANO_PLANO, ind_status='A')
        _db().session.add(pai)
        _db().session.flush()
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"CR55 {codigo}",
                     num_ano_exercicio=ANO_PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('a folha "{codigo}" com {valor} por mês de {de} a {ate} de {ano:d}'))
def lancamentos(codigo, valor, de, ate, ano):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    q = _folha(codigo)
    for mes in range(MESES[de], MESES[ate] + 1):
        _db().session.add(Movimento(
            dat_lancamento=date(ano, mes, 10), seq_qualificador=q.seq_qualificador,
            val_lancamento=Decimal(valor), cod_tipo_lancamento=TIPO_CREDITO,
            cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
            cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


@given(parsers.parse("o último mês encerrado é {mes} de {ano:d}"))
def ultimo_mes(contexto, mes, ano):
    from fluxocaixa.utils import relogio

    numero = MESES[mes] + 1
    ano_hoje, mes_hoje = (ano + 1, 1) if numero == 13 else (ano, numero)
    contexto["pilha"].enter_context(
        relogio.fixar(datetime(ano_hoje, mes_hoje, 15, 12, tzinfo=timezone.utc)))


def _cenario(contexto, nome, receita='', config_receita=None):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="cr55", ano_base=ANO_PLANO, num_periodos=12,
        tipo_cenario_receita=receita, config_receita=config_receita or {},
        tipo_cenario_despesa='', config_despesa={}, user_id=1)
    contexto["cenario"] = c.seq_simulador_cenario
    return c


def _marcar(contexto, codigo, config):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(contexto["cenario"], _folha(codigo).seq_qualificador, 'MODELO', config,
                     user_id=1)
    _db().session.commit()


@given(parsers.parse('um cenário "{nome}" com a folha "{codigo}" marcada com o crescimento '
                     'do ano no mês {mes:d}'))
def cenario_mes(contexto, nome, codigo, mes):
    _cenario(contexto, nome)
    _marcar(contexto, codigo, {'modelo': 'CRESCIMENTO_ANO', 'mes_referencia': mes})


@given(parsers.parse('um cenário "{nome}" com a folha "{codigo}" marcada com o crescimento '
                     'do ano sem mês'))
def cenario_sem_mes(contexto, nome, codigo):
    _cenario(contexto, nome)
    _marcar(contexto, codigo, {'modelo': 'CRESCIMENTO_ANO'})


@given(parsers.parse('um cenário "{nome}" com crescimento do ano na receita para "{codigo}"'))
def cenario_perna(contexto, nome, codigo):
    _cenario(contexto, nome, 'CRESCIMENTO_ANO',
             {'seq_qualificadores': [_folha(codigo).seq_qualificador]})


@given(parsers.parse('um cenário "{nome}" sem marcação'))
def cenario_vazio(contexto, nome):
    _cenario(contexto, nome)


def _tentar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = str(exc)


@when(parsers.parse('marco a folha "{codigo}" com a média de crescimento sem anos'))
def marca_media_sem_anos(contexto, codigo):
    _tentar(contexto, _marcar, contexto, codigo, {'modelo': 'MEDIA_CRESCIMENTO'})


@when(parsers.parse('marco a folha "{codigo}" com a média de crescimento dos anos {a:d} e {b:d}'))
def marca_media_anos(contexto, codigo, a, b):
    _tentar(contexto, _marcar, contexto, codigo,
            {'modelo': 'MEDIA_CRESCIMENTO', 'anos_referencia': [a, b]})


@when(parsers.parse('crio o cenário "{nome}" com ARIMA na receita e p {p:d}'))
def cria_arima(contexto, nome, p):
    _tentar(contexto, _cenario, contexto, nome, 'ARIMA', {'p': p})


@when(parsers.parse('executo o cenário "{nome}"'))
def executo(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    contexto["resultado"] = executar_simulacao(contexto["cenario"])


def _linhas(contexto, codigo):
    seq = _folha(codigo).seq_qualificador
    df = contexto["resultado"].get("projecao_receita_detalhada")
    return df[df["seq_qualificador"] == seq].to_dict("records") if df is not None and len(df) else []


@then(parsers.parse('a folha "{codigo}" é projetada em {valor} em {mes}'))
def projetada(contexto, codigo, valor, mes):
    do_mes = [r for r in _linhas(contexto, codigo) if r["data"].month == MESES[mes]]
    assert do_mes, contexto["resultado"].get("execucao_marcacoes")
    assert round(sum(float(r["valor_projetado"]) for r in do_mes), 2) == float(valor)


@then(parsers.parse('a execução avisa "{aviso}"'))
def avisa(contexto, aviso):
    avisos = (contexto["resultado"].get("execucao_marcacoes") or {}).get("avisos", [])
    assert aviso in avisos, avisos


@then(parsers.parse('a folha "{codigo}" fica em lacuna "{nota}"'))
def lacuna(contexto, codigo, nota):
    info = contexto["resultado"]["execucao_marcacoes"]["status"][_folha(codigo).seq_qualificador]
    assert (info["status"], info["nota"]) == ("LACUNA", nota)


@then(parsers.parse('a receita não é projetada e a degradação diz "{texto}"'))
def perna_vazia(contexto, texto):
    resultado = contexto["resultado"]
    assert len(resultado["projecao_receita"]) == 0
    assert {"perna": "receita", "mensagem": texto} in resultado["degradacoes"]


@then(parsers.parse('a marcação é recusada com "{mensagem}"'))
@then(parsers.parse('a criação é recusada com "{mensagem}"'))
def recusada(contexto, mensagem):
    assert contexto["erro"] == mensagem
