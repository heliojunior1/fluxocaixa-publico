"""Steps BDD — beneficiários de repasse (desembolso R92–R93; CH-49a).
Ilha: ano 2110, órgão 975611, rubricas "AL49B …" (2.945.x). Dados fictícios."""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/beneficiarios_repasse.feature")

ANO = 2110


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import BeneficiarioRepasse, Orgao, Pagamento, Qualificador, RepasseMensal

    sessao = _db().session
    sessao.rollback()
    Pagamento.query.filter_by(cod_orgao=975611).delete(synchronize_session=False)
    bens = [b for (b,) in sessao.query(BeneficiarioRepasse.seq_beneficiario_repasse).filter_by(cod_orgao=975611)]
    if bens:
        RepasseMensal.query.filter(RepasseMensal.seq_beneficiario_repasse.in_(bens)).delete(synchronize_session=False)
    BeneficiarioRepasse.query.filter(BeneficiarioRepasse.cod_orgao == 975611).delete(synchronize_session=False)
    Orgao.query.filter_by(cod_orgao=975611).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO,
                                      Qualificador.dsc_qualificador.like("AL49B%")).all()
    for q in quals:
        q.cod_qualificador_pai = None
    sessao.flush()
    for q in quals:
        sessao.delete(q)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto(app, _admin_pronto, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import qualificador_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    yield {'monkeypatch': monkeypatch}
    _limpar()


@given(parsers.parse('o plano de {ano:d} com a rubrica de repasse "{rubrica}" e o órgão {orgao:d}'))
def plano(contexto, ano, rubrica, orgao):
    from fluxocaixa.models import Orgao, Qualificador

    sessao = _db().session
    raiz = Qualificador(num_qualificador=rubrica.rsplit(".", 1)[0], dsc_qualificador="AL49B despesa",
                        num_ano_exercicio=ano, ind_status='A')
    sessao.add(raiz)
    sessao.flush()
    sessao.add_all([Qualificador(num_qualificador=rubrica, dsc_qualificador="AL49B repasse", num_ano_exercicio=ano,
                                 ind_status='A', cod_qualificador_pai=raiz.seq_qualificador),
                    Orgao(cod_orgao=orgao, nom_orgao="Órgão BDD repasse", ind_status='A')])
    sessao.commit()
    contexto['rubrica'] = rubrica


def _dados(contexto, orgao):
    return {'nom_beneficiario': "Beneficiário BDD", 'cod_orgao': str(orgao), 'num_rubrica': contexto['rubrica'],
            'cod_grupo': "P", 'ind_referencia': "S"}


@given(parsers.parse('um beneficiário ativo do órgão {orgao:d}'))
def beneficiario(contexto, orgao):
    from fluxocaixa.services import beneficiario_repasse_service as s

    s.criar(_dados(contexto, orgao))


@when(parsers.parse('cadastro outro beneficiário para o órgão {orgao:d}'))
def outro(contexto, orgao):
    from fluxocaixa.services import beneficiario_repasse_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        s.criar(_dados(contexto, orgao))
    except RegraNegocioError as exc:
        contexto['erro'] = exc.mensagem


@then(parsers.parse('vejo a recusa "{mensagem}"'))
def recusa(contexto, mensagem):
    assert contexto.get('erro') == mensagem


@given(parsers.parse('a esfera do ente {esfera}'))
def esfera(contexto, esfera):
    contexto['monkeypatch'].setenv('ESFERA_ENTE', esfera)


@when('abro o formulário de beneficiário')
def abrir(contexto, client):
    contexto['pagina'] = client.get('/programacao-financeira/repasses/beneficiarios').text


@then(parsers.parse('o grupo vem "{nome}"'))
def grupo(contexto, nome):
    assert f'selected>{nome}</option>' in contexto['pagina']



def _importar(contexto, ano, texto):
    from fluxocaixa.services.preprocessamento_adapters import _AdapterRepasse

    adapter = _AdapterRepasse()
    preview = adapter.parse_validar(texto.encode("utf-8"), "repasses.csv")
    contexto['preview'] = preview
    return adapter.gravar([l for l in preview.linhas if l.status in ("ok", "aviso")], {"ano": ano})


@when(parsers.parse('importo a planilha de {ano:d} com {v1} e {v2} no mês {mes:d} para o órgão {orgao:d}'))
def importar(contexto, ano, v1, v2, mes, orgao):
    contexto['planilha'] = (ano, f"mes;orgao;valor\n{mes};{orgao};{v1}\n{mes};{orgao};{v2}\n")
    contexto['primeira'] = _importar(contexto, *contexto['planilha'])


@when('importo a mesma planilha de novo')
def de_novo(contexto):
    contexto['segunda'] = _importar(contexto, *contexto['planilha'])


@then(parsers.parse('o repasse de março do órgão {orgao:d} é {valor}'))
def repasse_marco(contexto, orgao, valor):
    from decimal import Decimal

    from fluxocaixa.models import BeneficiarioRepasse, RepasseMensal

    b = BeneficiarioRepasse.query.filter_by(cod_orgao=orgao, ind_status='A').one()
    r = RepasseMensal.query.filter_by(seq_beneficiario_repasse=b.seq_beneficiario_repasse, num_mes=3,
                                      ind_status='A').one()
    assert r.val_repasse == Decimal(valor.replace(".", "").replace(",", "."))


@then('a segunda importação não alterou nenhuma linha')
def nada_alterado(contexto):
    assert contexto['segunda'] == {"sucesso": 0, "erros": []}


@when(parsers.parse('vejo a prévia de uma planilha com a linha do mês {mes:d} para o órgão {orgao:d}'))
def previa(contexto, mes, orgao):
    from fluxocaixa.services.preprocessamento_adapters import _AdapterRepasse

    contexto['preview'] = _AdapterRepasse().parse_validar(f"mes;orgao;valor\n{mes};{orgao};1\n".encode(), "r.csv")


@then(parsers.parse('a linha aparece como aviso "{mensagem}"'))
def aviso(contexto, mensagem):
    assert [(l.status, l.mensagem) for l in contexto['preview'].linhas] == [("aviso", mensagem)]


@given(parsers.parse('o repasse de março de {ano:d} do órgão {orgao:d} informado por planilha com {valor}'))
def planilha_marco(contexto, ano, orgao, valor):
    _importar(contexto, ano, f"mes;orgao;valor\n3;{orgao};{valor}\n")


@when(parsers.parse('a carga da origem traz {valor} para março de {ano:d} do órgão {orgao:d}'))
def carga_marco(contexto, valor, ano, orgao):
    from types import SimpleNamespace

    from fluxocaixa.extracao.conector import LinhaExtraida
    from fluxocaixa.services.repasse_carga_service import importar_repasses

    linha = LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=0,
                          documento={'cod_orgao': str(orgao), 'num_ano_repasse': str(ano), 'num_mes_repasse': "3",
                                     'val_repasse': valor.replace(".", "").replace(",", ".")})
    contexto['carga'] = importar_repasses(SimpleNamespace(seq_fonte_extracao=None), [linha])
    _db().session.commit()


@then('a carga avisa que a planilha foi mantida')
def avisou(contexto):
    _gravadas, _erros, avisos = contexto['carga']
    assert any("informados por planilha mantidos" in a.mensagem for a in avisos)


@given(parsers.parse('um pagamento de {v1} na rubrica de repasse e outro de {v2} sem rubrica, do órgão {orgao:d} em '
                     'março de {ano:d}'))
def pagamentos(contexto, v1, v2, orgao, ano):
    from datetime import date
    from decimal import Decimal

    from fluxocaixa.models import BeneficiarioRepasse, Pagamento, Qualificador

    b = BeneficiarioRepasse.query.filter_by(cod_orgao=orgao, ind_status='A').one()
    rubrica = Qualificador.query.filter_by(seq_qualificador=b.cod_rubrica_raiz).one()
    for numero, valor, qual in (("BDDP1", v1, rubrica.seq_qualificador), ("BDDP2", v2, None)):
        _db().session.add(Pagamento(dat_pagamento=date(ano, 3, 5), cod_orgao=orgao, cod_documento=numero,
                                    val_pagamento=Decimal(valor.replace(",", ".")), seq_qualificador=qual,
                                    cod_origem='M', ind_status='A'))
    _db().session.commit()
    contexto['orgao'] = orgao


@when(parsers.parse('calculo o pago de março de {ano:d} sem os repasses'))
def calcular_pago(contexto, ano):
    from datetime import date

    from fluxocaixa.services.beneficiario_repasse_service import raizes_de_repasse
    from fluxocaixa.services.painel_programacao_service import pago_por_orgao_fonte

    contexto['pago'] = pago_por_orgao_fonte(date(ano, 3, 1), date(ano, 3, 31), raizes_de_repasse())


@then(parsers.parse('o pago do órgão {orgao:d} é {valor}'))
def pago_orgao(contexto, orgao, valor):
    from decimal import Decimal

    total = sum(v for (o, _f), v in contexto['pago'].items() if o == orgao)
    assert total == Decimal(valor.replace(",", "."))
