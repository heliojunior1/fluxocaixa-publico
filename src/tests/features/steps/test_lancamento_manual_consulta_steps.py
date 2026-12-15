"""Steps BDD — lançamento manual endurecido e consulta (cadastros-nucleo R2/R41).

Change: endurecer-lancamento-manual-e-consulta. Ilha 2157, ramo 1.957.
"""
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_permissoes import criar_usuario_com_perfil

scenarios("../cadastros-nucleo/lancamento_manual_consulta.feature")

ANO = 2157
CONTA = ("957", "0957", "957001")


def _db():
    from fluxocaixa.models.base import db

    return db


def _conta():
    from fluxocaixa.models import DomicilioBancario

    conta = DomicilioBancario.query.filter_by(cod_banco=CONTA[0], num_agencia=CONTA[1],
                                          num_conta=CONTA[2]).first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=CONTA[0], num_agencia=CONTA[1], num_conta=CONTA[2],
                              dsc_conta="Conta BDD57", ind_status='A')
        _db().session.add(conta)
        _db().session.commit()
    return conta.seq_conta


def _limpar():
    from fluxocaixa.models import InativacaoQualificador, Movimento, Qualificador

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
        InativacaoQualificador.query.filter(
            InativacaoQualificador.seq_qualificador.in_(seqs)).delete(synchronize_session=False)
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


def _q(codigo):
    from fluxocaixa.models import Qualificador

    return Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ANO).one()


def _data(texto):
    d, m, a = (int(x) for x in texto.split("/"))
    return date(a, m, d)


def _origem(dsc):
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    return resolver_origem(dsc).cod_origem_lancamento


def _dados(codigo, dia, origem="Manual", com_conta=True):
    from fluxocaixa.domain import LancamentoCreate

    return LancamentoCreate(dat_lancamento=dia, seq_qualificador=_q(codigo).seq_qualificador,
                            val_lancamento=Decimal("10.00"), cod_tipo_lancamento='C',
                            cod_origem_lancamento=_origem(origem),
                            seq_conta=_conta() if com_conta else None)


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


def _lanc(contexto):
    from fluxocaixa.models import Movimento

    _db().session.expire_all()
    return Movimento.query.get(contexto["seq"])


@given(parsers.parse('o plano de 2157 com o agrupador "{pai}", as folhas "{a}" e "{b}" e a folha inativa "{c}"'))
def plano(pai, a, b, c):
    from fluxocaixa.models import Qualificador

    p = Qualificador(num_qualificador=pai, dsc_qualificador="BDD57 bloco", num_ano_exercicio=ANO,
                     ind_status='A')
    _db().session.add(p)
    _db().session.flush()
    for codigo, status in ((a, 'A'), (b, 'A'), (c, 'I')):
        _db().session.add(Qualificador(num_qualificador=codigo, dsc_qualificador=f"BDD57 {codigo}",
                                       num_ano_exercicio=ANO, ind_status=status,
                                       cod_qualificador_pai=p.seq_qualificador))
    _db().session.commit()


@when(parsers.parse('incluo um lançamento manual em "{codigo}" enviando a origem "{origem}"'))
def incluo_com_origem(contexto, codigo, origem):
    from fluxocaixa.services.lancamento_service import create_lancamento

    contexto["seq"] = create_lancamento(_dados(codigo, date(ANO, 7, 10), origem)).seq_lancamento


@then(parsers.parse('o lançamento é gravado com a origem "{origem}"'))
@then(parsers.parse('o lançamento continua com a origem "{origem}"'))
def origem_gravada(contexto, origem):
    assert _lanc(contexto).cod_origem_lancamento == _origem(origem)


@when(parsers.parse('edito esse lançamento enviando a origem "{origem}"'))
def edito_origem(contexto, origem):
    from fluxocaixa.services.lancamento_service import update_lancamento

    _capturar(contexto, update_lancamento, contexto["seq"],
              _dados("1.957.1", date(ANO, 7, 10), origem))
    assert contexto["erro"] is None, contexto["erro"]


@given(parsers.re(r'um lançamento manual em "(?P<codigo>[^"]+)" em (?P<dia>[\d/]+)$'))
def lancamento_manual(contexto, codigo, dia):
    from fluxocaixa.services.lancamento_service import create_lancamento

    contexto["seq"] = create_lancamento(_dados(codigo, _data(dia))).seq_lancamento


@given(parsers.parse('um lançamento manual em "{codigo}" em {dia} inativado'))
def lancamento_inativado(contexto, codigo, dia):
    from fluxocaixa.services.lancamento_service import create_lancamento, delete_lancamento

    seq = create_lancamento(_dados(codigo, _data(dia))).seq_lancamento
    delete_lancamento(seq)


@given(parsers.parse('um lançamento importado em "{codigo}" em {dia}'))
def lancamento_importado(contexto, codigo, dia):
    from fluxocaixa.models import Movimento

    lanc = Movimento(dat_lancamento=_data(dia), seq_qualificador=_q(codigo).seq_qualificador,
                      val_lancamento=Decimal("20.00"), cod_tipo_lancamento='C',
                      cod_origem_lancamento=_origem("Importado"), cod_pessoa_inclusao=1,
                      ind_status='A')
    _db().session.add(lanc)
    _db().session.commit()
    contexto["seq_importado"] = lanc.seq_lancamento


@given("o lançamento inativado")
def inativado(contexto):
    from fluxocaixa.services.lancamento_service import delete_lancamento

    delete_lancamento(contexto["seq"])


@when(parsers.parse("edito o lançamento para {dia}"))
def edito_data(contexto, dia):
    from fluxocaixa.services.lancamento_service import update_lancamento

    _capturar(contexto, update_lancamento, contexto["seq"], _dados("1.957.1", _data(dia)))


@when("inativo o lançamento de novo")
def inativo_de_novo(contexto):
    from fluxocaixa.services.lancamento_service import delete_lancamento

    _capturar(contexto, delete_lancamento, contexto["seq"])


@then("a inativação é aceita e o lançamento segue inativo")
def reinativacao_aceita(contexto):
    assert contexto["erro"] is None, contexto["erro"]
    assert _lanc(contexto).ind_status == 'I'


@when(parsers.parse('incluo um lançamento manual em "{codigo}" sem conta'))
def incluo_sem_conta(contexto, codigo):
    from fluxocaixa.services.lancamento_service import create_lancamento

    _capturar(contexto, create_lancamento, _dados(codigo, date(ANO, 7, 10), com_conta=False))


@then(parsers.parse("o lançamento passa a ter a data {dia}"))
def data_nova(contexto, dia):
    assert contexto["erro"] is None, contexto["erro"]
    assert _lanc(contexto).dat_lancamento == _data(dia)


@then(parsers.parse('recebo a mensagem "{mensagem}"'))
def mensagem(contexto, mensagem):
    assert contexto["erro"] is not None and mensagem in str(contexto["erro"]), contexto["erro"]


def _consultar(contexto, situacao="ativo", qualificador=None):
    from fluxocaixa.services.lancamento_service import list_lancamentos

    lista, total = list_lancamentos(start_date=date(ANO, 1, 1), end_date=date(ANO, 12, 31),
                                    qualificador_folha=qualificador, situacao=situacao,
                                    per_page=100)
    contexto["total"] = total


@when(parsers.parse('consulto 2157 com situação "{situacao}"'))
def consulto_situacao(contexto, situacao):
    _consultar(contexto, situacao=situacao)


@when(parsers.parse('consulto 2157 filtrando pelo qualificador "{codigo}"'))
def consulto_qualificador(contexto, codigo):
    _consultar(contexto, qualificador=_q(codigo).seq_qualificador)


@then(parsers.re(r"a consulta traz (?P<n>\d+) lançamentos?"), converters={"n": int})
def consulta_traz(contexto, n):
    assert contexto["total"] == n


def _consultar_pela_tela(cliente, contexto):
    resp = cliente.post("/saldos", data={"start_date": f"{ANO}-01-01", "end_date": f"{ANO}-12-31"},
                        headers={"Referer": "http://testserver/saldos", "Accept": "text/html"})
    assert resp.status_code == 200
    contexto["html"] = resp.text


def _admin(app, senha):
    cliente = TestClient(app, follow_redirects=False, headers={"Accept": "text/html"})
    cliente.post("/login", data={"usuario": "admin", "senha": senha})
    return cliente


@when("abro a consulta pela tela no período de 2157")
def abro_tela(contexto, app, _admin_pronto):
    _consultar_pela_tela(_admin(app, _admin_pronto), contexto)


@when("um usuário de consulta abre a consulta pela tela no período de 2157")
def abro_tela_consulta(contexto, app):
    login, senha, _ = criar_usuario_com_perfil("CONSULTA")
    cliente = TestClient(app, follow_redirects=False, headers={"Accept": "text/html"})
    cliente.post("/login", data={"usuario": login, "senha": senha})
    _consultar_pela_tela(cliente, contexto)


@when("inativo o lançamento pela tela vindo da consulta de 2157")
def inativo_pela_tela(contexto, app, _admin_pronto):
    cliente = _admin(app, _admin_pronto)
    retorno = f"start_date={ANO}-01-01&end_date={ANO}-12-31&situacao=todos&sort_by=dat_lancamento"
    resp = cliente.post(f"/saldos/delete/{contexto['seq']}", data={"retorno": retorno})
    assert resp.status_code == 303
    contexto["destino"] = resp.headers["location"]
    contexto["html"] = cliente.get(contexto["destino"]).text


@then(parsers.parse('volto à consulta de 2157 com o aviso "{aviso}"'))
def volta_com_aviso(contexto, aviso):
    assert contexto["destino"].startswith("/saldos?"), contexto["destino"]
    assert f"start_date={ANO}-01-01" in contexto["destino"]
    assert 'data-testid="flash-sucesso"' in contexto["html"] and aviso in contexto["html"]
    assert f'value="{ANO}-01-01"' in contexto["html"]


@then("o lançamento manual tem só visualizar")
def manual_so_visualiza(contexto):
    html, seq = contexto["html"], contexto["seq"]
    assert f'data-testid="visualizar-lancamento-{seq}"' in html
    assert f'data-testid="editar-lancamento-{seq}"' not in html


@then(parsers.parse('o filtro de qualificador oferece "{a}" e "{b}"'))
def oferece(contexto, a, b):
    assert a in contexto["html"] and b in contexto["html"]


@then("o lançamento manual tem editar e inativar")
def manual_editavel(contexto):
    html, seq = contexto["html"], contexto["seq"]
    assert f'data-testid="editar-lancamento-{seq}"' in html
    assert f'data-testid="inativar-lancamento-{seq}"' in html
    assert f'data-testid="visualizar-lancamento-{seq}"' not in html


@then("o lançamento importado tem só visualizar")
def importado_so_visualiza(contexto):
    html, seq = contexto["html"], contexto["seq_importado"]
    assert f'data-testid="visualizar-lancamento-{seq}"' in html
    assert f'data-testid="editar-lancamento-{seq}"' not in html
    assert f'inativar-lancamento-{seq}"' not in html and f'inativar-sem-permissao-{seq}"' not in html


@given("que só 2157 tem plano")
def so_2157_tem_plano(monkeypatch):
    from fluxocaixa.services import qualificador_service

    monkeypatch.setattr(qualificador_service, "exercicios_com_plano", lambda: [ANO])


@when("abro a consulta pela tela no período de 2158")
def abro_tela_2158(contexto, app, _admin_pronto):
    resp = _admin(app, _admin_pronto).post(
        "/saldos", data={"start_date": "2158-01-01", "end_date": "2158-12-31"})
    assert resp.status_code == 200
    contexto["html"] = resp.text


@when(parsers.parse('consulto 2157 ordenando por "{coluna}" crescente'))
def consulto_ordenando(contexto, coluna):
    from fluxocaixa.services.lancamento_service import list_lancamentos

    lista, _ = list_lancamentos(start_date=date(ANO, 1, 1), end_date=date(ANO, 12, 31),
                                sort_by=coluna, sort_order='asc', situacao='todos')
    contexto["lista"] = lista


@then(parsers.parse('o primeiro é o de "{codigo}"'))
def primeiro_e(contexto, codigo):
    assert contexto["lista"][0].qualificador.num_qualificador == codigo


@given("o lançamento importado inativado")
def importado_inativado(contexto):
    from fluxocaixa.models import Movimento

    Movimento.query.get(contexto["seq_importado"]).ind_status = 'I'
    _db().session.commit()


@when("edito o lançamento importado")
def edito_importado(contexto):
    from fluxocaixa.services.lancamento_service import update_lancamento

    _capturar(contexto, update_lancamento, contexto["seq_importado"],
              _dados("1.957.2", date(ANO, 7, 11)))


@when("incluo pela tela sem a data")
def incluo_tela_sem_data(contexto, app, _admin_pronto):
    cliente = _admin(app, _admin_pronto)
    resp = cliente.post("/saldos/add", data={"seq_qualificador": str(_q("1.957.1").seq_qualificador),
                                              "val_lancamento": "1", "cod_tipo_lancamento": "C",
                                              "seq_conta": str(_conta())})
    contexto["html"] = cliente.get(resp.headers["location"]).text


@then(parsers.parse('a tela mostra o erro "{mensagem}"'))
def tela_erro(contexto, mensagem):
    assert 'data-testid="flash-erro"' in contexto["html"] and mensagem in contexto["html"]


@when(parsers.parse('incluo um lançamento manual em "{codigo}" com conta inexistente'))
def incluo_conta_inexistente(contexto, codigo):
    from fluxocaixa.services.lancamento_service import create_lancamento

    dados = _dados(codigo, date(ANO, 7, 10)).model_copy(update={"seq_conta": 99999999})
    _capturar(contexto, create_lancamento, dados)


@when(parsers.parse('edito o lançamento pela tela para o valor "{valor}"'))
def edito_pela_tela(contexto, app, _admin_pronto, valor):
    cliente = _admin(app, _admin_pronto)
    lanc = _lanc(contexto)
    resp = cliente.post(f"/saldos/edit/{lanc.seq_lancamento}", data={
        "dat_lancamento": lanc.dat_lancamento.isoformat(), "seq_qualificador": str(lanc.seq_qualificador),
        "val_lancamento": valor, "cod_tipo_lancamento": lanc.cod_tipo_lancamento,
        "seq_conta": str(lanc.seq_conta), "retorno": f"start_date={ANO}-01-01&end_date={ANO}-12-31"})
    assert resp.status_code == 303
    contexto["html"] = cliente.get(resp.headers["location"]).text
    contexto["cliente"] = cliente


@then(parsers.parse('a tela mostra o aviso "{aviso}"'))
def tela_aviso(contexto, aviso):
    assert 'data-testid="flash-sucesso"' in contexto["html"] and aviso in contexto["html"]


@when("o lançamento é inativado e abro o detalhe")
def inativo_e_abro_detalhe(contexto):
    from fluxocaixa.services.lancamento_service import delete_lancamento

    delete_lancamento(contexto["seq"])
    contexto["html"] = contexto["cliente"].get(f"/saldos/{contexto['seq']}/visualizar").text


@then(parsers.parse('o título é "{titulo}"'))
def titulo_e(contexto, titulo):
    assert f'data-testid="titulo-visualizar">{titulo}<' in contexto["html"]


@then("a lixeira aparece esmaecida")
def lixeira_esmaecida(contexto):
    seq = contexto["seq"]
    assert f'data-testid="inativar-sem-permissao-{seq}"' in contexto["html"]
    assert f'data-testid="inativar-lancamento-{seq}"' not in contexto["html"]


@then("a confirmação de inativação avisa que não há reativação")
def confirmacao_texto(contexto):
    assert "Atenção: o lançamento inativado não pode ser reativado." in contexto["html"]
    assert "Tem certeza que deseja inativar este lançamento?" in contexto["html"]


@given(parsers.parse('21 lançamentos manuais em "{codigo}" em 2157'))
def vinte_e_um(contexto, codigo):
    from fluxocaixa.services.lancamento_service import create_lancamento

    contexto["seqs"] = [create_lancamento(_dados(codigo, date(ANO, 1, 1 + i))).seq_lancamento
                        for i in range(21)]


@when("inativo pela tela o último da página 2 de 2157")
def inativo_ultimo_pag2(contexto, app, _admin_pronto):
    cliente = _admin(app, _admin_pronto)
    # ordem padrão: data decrescente → o da página 2 é o mais antigo
    retorno = f"start_date={ANO}-01-01&end_date={ANO}-12-31&situacao=ativo&page=2"
    resp = cliente.post(f"/saldos/delete/{contexto['seqs'][0]}", data={"retorno": retorno})
    contexto["html"] = cliente.get(resp.headers["location"]).text


@then("a consulta mostra a página 1 com 20 lançamentos")
def pagina_1_com_20(contexto):
    html = contexto["html"]
    assert 'id="page_input" value="1"' in html
    import re

    assert len(re.findall(r'<tr data-testid="lancamento-[0-9]+"', html)) == 20
