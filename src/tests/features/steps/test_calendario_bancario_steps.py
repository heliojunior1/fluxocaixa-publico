"""Steps BDD — calendário bancário (cadastros-nucleo R33).

Change: criar-calendario-bancario. Ilhas 2163/2164, descrições "BDD63".
O cenário da carga mexe no Natal do ano corrente e o restaura ao fim.
"""
from datetime import date

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from tests import tempo

scenarios("../cadastros-nucleo/calendario_bancario.feature")

ANOS = (2163, 2164)


@pytest.fixture()
def contexto():
    return {"sessao": {}}


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    d, m, a = (int(x) for x in texto.split("/"))
    return date(a, m, d)


def _limpar():
    from sqlalchemy import extract

    from fluxocaixa.models import Feriado

    _db().session.rollback()
    Feriado.query.filter(extract("year", Feriado.dat_feriado).in_(ANOS)).delete(
        synchronize_session=False)
    _db().session.commit()


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Feriado

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()
    natal = Feriado.query.filter_by(dat_feriado=date(tempo.hoje().year, 12, 25),
                                    cod_abrangencia="N").first()
    if natal is not None and natal.ind_status != "A":
        natal.ind_status = "A"
        _db().session.commit()


def _cal():
    from fluxocaixa.services import calendario_bancario_service

    return calendario_bancario_service


# ------------------------------------------------------------------ Dado


@given(parsers.re(r'o feriado "(?P<dsc>[^"]+)" de (?P<dia>[\d/]+), abrangência "(?P<abr>\w)", '
                  r'(?P<bancario>bancário|não bancário)'))
def feriado(dsc, dia, abr, bancario):
    _cal().criar_feriado(_data(dia), dsc, abr, bancario == "bancário")


@given(parsers.re(r"o feriado de (?P<dia>\d{2}/\d{2}/\d{4}) inativado"))
def feriado_inativado(dia):
    from fluxocaixa.models import Feriado

    f = Feriado.query.filter_by(dat_feriado=_data(dia), ind_status="A").first()
    _cal().inativar_feriado(f.seq_feriado)


@given("a carga de feriados nacionais feita")
def carga_feita():
    _cal().garantir_feriados_nacionais()


@given("o feriado de Natal do ano corrente inativado")
def natal_inativado():
    from fluxocaixa.models import Feriado

    natal = Feriado.query.filter_by(dat_feriado=date(tempo.hoje().year, 12, 25),
                                    cod_abrangencia="N").first()
    _cal().inativar_feriado(natal.seq_feriado)


# ---------------------------------------------------------------- Quando


@when("a carga de feriados nacionais roda de novo")
def carga_de_novo():
    _cal().garantir_feriados_nacionais()


@when(parsers.re(r'cadastro o feriado "(?P<dsc>[^"]+)" de (?P<dia>[\d/]+), abrangência '
                 r'"(?P<abr>\w)", (?P<bancario>bancário|não bancário)'))
def cadastra(contexto, dsc, dia, abr, bancario):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        _cal().criar_feriado(_data(dia), dsc, abr, bancario == "bancário")
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc.mensagem


@when(parsers.re(r"reativo o feriado (?:inativo )?de (?P<dia>\d{2}/\d{2}/\d{4})"))
def reativa(contexto, dia):
    from fluxocaixa.models import Feriado
    from fluxocaixa.services.validacao import RegraNegocioError

    f = Feriado.query.filter_by(dat_feriado=_data(dia), ind_status="I").first()
    try:
        _cal().reativar_feriado(f.seq_feriado)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc.mensagem


@when("gero a prévia de feriados com as linhas:")
def previa(contexto, datatable):
    from fluxocaixa.services.preprocessamento import criar_preview

    linhas = ["data;descricao;abrangencia;bancario", *(l[0] for l in datatable[1:])]
    token, preview = criar_preview("feriados", "\n".join(linhas).encode("utf-8"),
                                   "feriados.csv", contexto["sessao"])
    contexto["token"], contexto["preview"] = token, preview


# ------------------------------------------------------------------ Então


@then(parsers.re(r"(?P<dias>[\d/, e]+) são dias não úteis"))
def nao_uteis(dias):
    for dia in dias.replace(" e ", ", ").split(", "):
        assert not _cal().eh_dia_util(_data(dia)), dia


@then(parsers.re(r"(?P<dias>[\d/, e]+) são dias úteis"))
def uteis(dias):
    for dia in dias.replace(" e ", ", ").split(", "):
        assert _cal().eh_dia_util(_data(dia)), dia


@then(parsers.parse("{dia} é dia útil"))
def util(dia):
    assert _cal().eh_dia_util(_data(dia))


@then(parsers.parse("{dia} é dia não útil"))
def nao_util(dia):
    assert not _cal().eh_dia_util(_data(dia))


@then(parsers.parse("o dia útil anterior a {dia} é {anterior}"))
def anterior(dia, anterior):
    assert _cal().dia_util_anterior(_data(dia)) == _data(anterior)


@then(parsers.parse("só há dias não úteis depois de {inicio} até {fim}"))
def so_nao_uteis(inicio, fim):
    assert _cal().so_dias_nao_uteis_entre(_data(inicio), _data(fim))


@then(parsers.parse("não só há dias não úteis depois de {inicio} até {fim}"))
def nao_so_nao_uteis(inicio, fim):
    assert not _cal().so_dias_nao_uteis_entre(_data(inicio), _data(fim))


@then(parsers.parse("existem os {n:d} feriados nacionais bancários do ano corrente"))
def feriados_do_ano(n):
    from fluxocaixa.models import Feriado

    ano = tempo.hoje().year
    esperadas = {d for d, _ in _cal().feriados_nacionais(ano)}
    gravadas = {f.dat_feriado for f in Feriado.query.filter_by(cod_abrangencia="N",
                                                                ind_bancario="S").all()
                if f.dat_feriado.year == ano}
    assert len(esperadas) == n and esperadas <= gravadas


@then("o Natal do ano corrente continua inativo")
def natal_inativo():
    from fluxocaixa.models import Feriado

    natal = Feriado.query.filter_by(dat_feriado=date(tempo.hoje().year, 12, 25),
                                    cod_abrangencia="N").all()
    assert len(natal) == 1 and natal[0].ind_status == "I"


@then(parsers.parse('o cadastro é recusado com mensagem contendo "{trecho}"'))
def recusado(contexto, trecho):
    assert contexto["erro"] and trecho in contexto["erro"], contexto["erro"]


@then(parsers.parse(
    'a prévia de feriados tem {ok:d} linha válida e {erro:d} com erro contendo "{trecho}"'))
def previa_contadores(contexto, ok, erro, trecho):
    p = contexto["preview"]
    assert (p.total_ok, p.total_erro) == (ok, erro), [(l.status, l.mensagem) for l in p.linhas]
    assert any(trecho in (l.mensagem or "") for l in p.linhas if l.status == "erro")


@then(parsers.parse('a prévia de feriados também aponta "{um}" e "{outro}"'))
def previa_aponta(contexto, um, outro):
    mensagens = " | ".join(l.mensagem or "" for l in contexto["preview"].linhas)
    assert um in mensagens and outro in mensagens, mensagens


@then(parsers.parse("ao confirmar, o feriado de {dia} está gravado"))
def confirma(contexto, dia):
    from fluxocaixa.models import Feriado
    from fluxocaixa.services.preprocessamento import confirmar

    confirmar(contexto["token"], contexto["sessao"])
    _db().session.expire_all()
    f = Feriado.query.filter_by(dat_feriado=_data(dia), ind_status="A").one()
    assert (f.cod_abrangencia, f.ind_bancario) == ("M", "S")
