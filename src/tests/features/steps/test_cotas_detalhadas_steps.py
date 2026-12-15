"""Steps BDD — cotas da programação com qualificador e fonte (desembolso R21).

Change: completar-cotas-da-programacao-de-desembolso (CH-39a). Ilha: plano e
ano 2253, ramos 2.970 (despesa) e 1.970 (receita), órgão 970001, fontes
1.970 e 1.971 vigentes em 2253.
"""
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/cotas_detalhadas.feature")

ANO = 2253
ORGAO = 970001


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import FonteRecurso, ProgramacaoDesembolso, Qualificador

    sessao = _db().session
    sessao.rollback()
    ProgramacaoDesembolso.query.filter(ProgramacaoDesembolso.num_ano == ANO).delete(
        synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.num_exercicio_vigencia == ANO).delete(
        synchronize_session=False)
    sessao.flush()
    sessao.expunge_all()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio.in_((ANO, ANO + 1))).all()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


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


def _no(codigo, ano=ANO, status='A'):
    from fluxocaixa.models import Qualificador

    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ano).first()
    if q is not None:
        return q
    pai = None
    if "." in codigo:
        pai = _no(codigo.rsplit(".", 1)[0], ano)
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"CD39 {codigo}",
                     num_ano_exercicio=ano, ind_status=status,
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    _db().session.add(q)
    _db().session.flush()
    return q


def _fonte(codigo):
    from fluxocaixa.models import FonteRecurso

    ident, stn = codigo.split(".")
    return FonteRecurso.query.filter_by(cod_identificador_exercicio=ident, cod_fonte_stn=stn,
                                        num_exercicio_vigencia=ANO).one()


@given(parsers.parse('o plano de 2253 com a despesa "{despesa}" e a receita "{receita}"'))
def plano(despesa, receita):
    _no(despesa)
    _no(receita)
    _db().session.commit()


@given(parsers.parse('o órgão 970001 e as fontes "{f1}" e "{f2}" vigentes em 2253'))
def orgao_e_fontes(f1, f2):
    from fluxocaixa.models import Orgao
    from fluxocaixa.services.fonte_recurso_service import criar_fonte
    from fluxocaixa.services.orgao_service import criar_orgao

    if _db().session.get(Orgao, ORGAO) is None:
        criar_orgao(ORGAO, "Órgão CD39")
    for codigo in (f1, f2):
        ident, stn = codigo.split(".")
        criar_fonte(ident, stn, f"Fonte CD39 {codigo}", ANO)
    _db().session.commit()


def _registrar(contexto, valor, mes, qualificador=None, fonte=None, **extra):
    from fluxocaixa.services.programacao_service import registrar_cota
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        registrar_cota(num_ano=ANO, num_mes=mes, cod_orgao=ORGAO, val_cota=Decimal(valor),
                       dsc_referencia_ato="decreto-cd39",
                       seq_qualificador=_no(qualificador).seq_qualificador if qualificador else None,
                       seq_fonte_recurso=_fonte(fonte).seq_fonte_recurso if fonte else None,
                       **extra)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = str(exc)


@given(parsers.parse('uma cota de {valor} do órgão 970001 em 2253-{mes:d} para "{qualificador}" na fonte "{fonte}"'))
@when(parsers.parse('registro uma cota de {valor} do órgão 970001 em 2253-{mes:d} para "{qualificador}" na fonte "{fonte}"'))
def cota(contexto, valor, mes, qualificador, fonte):
    _registrar(contexto, valor, mes, qualificador, fonte)
    assert contexto["erro"] is None, contexto["erro"]


@given(parsers.parse('uma cota global de {valor} do órgão 970001 em 2253-{mes:d}'))
def cota_global(contexto, valor, mes):
    _registrar(contexto, valor, mes)
    assert contexto["erro"] is None, contexto["erro"]


@when(parsers.parse('registro uma cota com o qualificador {tipo}'))
def cota_com_qualificador(contexto, tipo):
    from fluxocaixa.services.programacao_service import registrar_cota
    from fluxocaixa.services.validacao import RegraNegocioError

    if tipo == 'receita':
        seq = _no("1.970.1").seq_qualificador
    elif tipo == 'inativo':
        seq = _no("2.970.2", status='I').seq_qualificador
    elif tipo == 'outro plano':
        seq = _no("2.970.1", ano=ANO + 1).seq_qualificador
    else:
        seq = 99999999
    _db().session.commit()
    try:
        registrar_cota(num_ano=ANO, num_mes=1, cod_orgao=ORGAO, val_cota=Decimal("10"),
                       dsc_referencia_ato="decreto-cd39", seq_qualificador=seq)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = str(exc)


@when("registro uma cota com uma fonte inativa")
def cota_fonte_inativa(contexto):
    from fluxocaixa.services.programacao_service import registrar_cota
    from fluxocaixa.services.validacao import RegraNegocioError

    fonte = _fonte("1.971")
    fonte.ind_status = 'I'
    _db().session.commit()
    try:
        registrar_cota(num_ano=ANO, num_mes=1, cod_orgao=ORGAO, val_cota=Decimal("10"),
                       dsc_referencia_ato="decreto-cd39", seq_fonte_recurso=fonte.seq_fonte_recurso)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = str(exc)


@then(parsers.parse('a recusa diz "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto["erro"] == mensagem


def _linha_da_grade(mes, qualificador, fonte, orgao, valor):
    from fluxocaixa.services.programacao_service import grade

    linhas = grade(ANO)['linhas']
    assert (mes, qualificador, fonte, orgao, Decimal(valor)) in linhas, linhas


_LINHA = r'(?P<mes>\d+), "(?P<qualificador>[^"]*)", "(?P<fonte>[^"]*)", "(?P<orgao>[^"]*)", (?P<valor>[\d.]+)$'


@then(parsers.re(r'a grade de 2253 tem a linha ' + _LINHA))
def grade_tem(mes, qualificador, fonte, orgao, valor):
    _linha_da_grade(int(mes), qualificador, fonte, orgao, valor)


@then(parsers.parse('há {n:d} cotas ativas do órgão 970001 em 2253-{mes:d}'))
def cotas_ativas(n, mes):
    from fluxocaixa.models import ProgramacaoDesembolso

    assert ProgramacaoDesembolso.query.filter_by(num_ano=ANO, num_mes=mes, cod_orgao=ORGAO,
                                                 ind_status='A').count() == n


@when(parsers.parse('importo a planilha de programação de 2253 com as linhas'))
def importa(contexto, datatable):
    from fluxocaixa.services.preprocessamento import _adapter

    csv = "\n".join(";".join(c for c in linha) for linha in datatable).encode()
    adapter = _adapter("programacao")
    contexto["preview"] = adapter.parse_validar(csv, "programacao.csv", {"ano": ANO})
    contexto["adapter"] = adapter


@then(parsers.parse('a linha {n:d} da prévia é recusada com "{mensagem}"'))
def linha_recusada(contexto, n, mensagem):
    linha = contexto["preview"].linhas[n - 1]
    assert (linha.status, linha.mensagem) == ('erro', mensagem)


@then(parsers.re(r'ao confirmar, a grade de 2253 tem a linha ' + _LINHA))
def confirma(contexto, mes, qualificador, fonte, orgao, valor):
    ok = [linha for linha in contexto["preview"].linhas if linha.status == 'ok']
    contexto["adapter"].gravar(ok, {"ano": ANO})
    _linha_da_grade(int(mes), qualificador, fonte, orgao, valor)


@then(parsers.parse('a programação de 2253 avisa "{mensagem}"'))
def avisa(mensagem):
    from fluxocaixa.services.programacao_service import avisos_de_coexistencia

    assert avisos_de_coexistencia(ANO) == [mensagem]


@then(parsers.parse('o previsto mensal de 2253-{mes:d} é {valor}'))
def previsto(mes, valor):
    from fluxocaixa.services.previsto_loa_service import previsto_mensal

    assert previsto_mensal(ANO)[mes] == Decimal(valor)


@then(parsers.parse('as opções de 2253 são qualificadores "{q}", fontes "{f}" e órgãos "{o}"'))
def opcoes(q, f, o):
    from fluxocaixa.services.programacao_service import opcoes

    assert opcoes(ANO) == {'qualificadores': [q], 'fontes': [f], 'orgaos': [o]}
