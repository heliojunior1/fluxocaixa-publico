"""Steps BDD — inativação de qualificador com impacto e cascata (R4).

Change: inativar-qualificador-com-impacto-e-cascata. Ilhas 2180/2181,
ramo 1.981, sistema SIS81.
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../cadastros-nucleo/inativacao_qualificador_cascata.feature")

ANO = 2181
RAMO = "1.981"
SIGLA = "SIS81"


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        InativacaoQualificador, RegraClassificacao, Movimento, Classificacao, Qualificador,
    )

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like(f"{RAMO}%"),
                                      Qualificador.num_ano_exercicio.in_((ANO, 2180))).all()
    seqs = [q.seq_qualificador for q in quals]
    for m in Classificacao.query.filter_by(num_ano_exercicio=ANO).all():
        RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        sessao.delete(m)
    sessao.flush()
    if seqs:
        InativacaoQualificador.query.filter(
            InativacaoQualificador.seq_qualificador.in_(seqs)).delete(synchronize_session=False)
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


def _rubrica(codigo):
    from fluxocaixa.models import Qualificador

    _db().session.expire_all()
    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ANO).first()
    if q is None:
        pai = _rubrica(codigo.rsplit(".", 1)[0]) if codigo.count(".") > 1 else None
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BDD81 {codigo}",
                         num_ano_exercicio=ANO, ind_status='A',
                         cod_qualificador_pai=pai.seq_qualificador if pai else None)
        _db().session.add(q)
        _db().session.flush()
        # SQLite reaproveita seq de qualificador apagado: registro órfão de
        # outro teste não pode virar "deste" qualificador
        from fluxocaixa.models import InativacaoQualificador

        InativacaoQualificador.query.filter_by(seq_qualificador=q.seq_qualificador).delete()
        _db().session.commit()
    return q


def _lancar(codigo, origem, valor, dia):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=dia, seq_qualificador=_rubrica(codigo).seq_qualificador,
        val_lancamento=Decimal(valor), cod_tipo_lancamento=TIPO_CREDITO,
        cod_origem_lancamento=resolver_origem(origem).cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


def _item(codigo):
    from fluxocaixa.models import RegraClassificacao, Classificacao
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from ..conftest_extracao import garantir_sistema_origem
    from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

    garantir_termos_padrao()
    garantir_sistema_origem(SIGLA)
    m = Classificacao.query.filter_by(num_ano_exercicio=ANO, ind_status='A').first()
    regra = f"Natureza = '{codigo}'"
    if m is None:
        criar_mapeamento(num_ano_exercicio=ANO,
                         seq_sistema_origem=sistema_por_sigla(SIGLA).seq_sistema_origem,
                         dsc_mapeamento="BDD81", itens=[{
                             "seq_qualificador": _rubrica(codigo).seq_qualificador,
                             "txt_regra": regra}])
    else:
        _db().session.add(RegraClassificacao(seq_mapeamento=m.seq_mapeamento,
                                         seq_qualificador=_rubrica(codigo).seq_qualificador,
                                         txt_regra=regra, ind_status='A'))
        _db().session.commit()


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


def _estado(codigo):
    """Situação do qualificador, dos itens e dos lançamentos ativos."""
    from fluxocaixa.models import RegraClassificacao, Movimento

    q = _rubrica(codigo)
    return (q.ind_status,
            RegraClassificacao.query.filter_by(seq_qualificador=q.seq_qualificador,
                                           ind_status='A').count(),
            Movimento.query.filter_by(seq_qualificador=q.seq_qualificador,
                                       ind_status='A').count())


# --- Dado ---------------------------------------------------------------------

@given(parsers.parse('o qualificador "{codigo}" de 2181 com 2 lançamentos manuais (100,00 e 50,00), '
                     '1 importado (30,00) e 1 automático (20,00) em 2181'))
def qualificador_com_lancamentos(contexto, codigo):
    for origem, valor, mes in (("Manual", "100.00", 3), ("Manual", "50.00", 4),
                               ("Importado", "30.00", 5), ("Automático", "20.00", 6)):
        _lancar(codigo, origem, valor, date(ANO, mes, 10))


@given(parsers.parse('1 item de mapeamento ativo no qualificador "{codigo}"'))
def item_ativo(codigo):
    _item(codigo)


@given("o exercício 2180 com plano próprio")
def plano_2180():
    from fluxocaixa.models import Qualificador

    _db().session.add(Qualificador(num_qualificador=f"{RAMO}.80", dsc_qualificador="BDD81 2180",
                                   num_ano_exercicio=2180, ind_status='A'))
    _db().session.commit()


@given(parsers.parse('mais 1 lançamento manual de 70,00 em {ano:d} no qualificador "{codigo}"'))
def lancamento_outro_ano(contexto, ano, codigo):
    _lancar(codigo, "Manual", "70.00", date(ano, 12, 20))


@then("o lançamento de 2183 fica inativo")
def lancamento_2183_inativo():
    from fluxocaixa.models import Movimento

    q = _rubrica(f"{RAMO}.1")
    lanc = Movimento.query.filter(Movimento.seq_qualificador == q.seq_qualificador,
                                   Movimento.dat_lancamento >= date(2183, 1, 1)).one()
    assert lanc.ind_status == 'I'


@given(parsers.parse('o qualificador "{codigo}" de 2181 só com 1 item de mapeamento ativo'))
def so_item(codigo):
    _item(codigo)


@given(parsers.parse('o qualificador "{codigo}" de 2181 sem vínculos'))
def sem_vinculos(codigo):
    _rubrica(codigo)


@given(parsers.parse('o qualificador "{codigo}" já inativado'))
def ja_inativado(codigo):
    from fluxocaixa.services.qualificador_service import delete_qualificador

    delete_qualificador(_rubrica(codigo).seq_qualificador)


# --- Quando -------------------------------------------------------------------

@when(parsers.parse('consulto o impacto da inativação de "{codigo}"'))
def consulto_impacto(contexto, codigo):
    from fluxocaixa.services.qualificador_service import impacto_da_inativacao

    contexto["antes"] = _estado(codigo)
    contexto["impacto"] = impacto_da_inativacao(_rubrica(codigo).seq_qualificador)


@when(parsers.parse('inativo "{codigo}" sem confirmar'))
def inativo_sem_confirmar(contexto, codigo):
    from fluxocaixa.services.qualificador_service import delete_qualificador

    contexto["antes"] = _estado(codigo)
    _capturar(contexto, delete_qualificador, _rubrica(codigo).seq_qualificador)


@when(parsers.parse('inativo "{codigo}" confirmando'))
def inativo_confirmando(contexto, codigo):
    from fluxocaixa.services.qualificador_service import delete_qualificador

    _capturar(contexto, delete_qualificador, _rubrica(codigo).seq_qualificador, confirmado=True)
    assert contexto["erro"] is None, contexto["erro"]


# --- Então --------------------------------------------------------------------

@then("o impacto mostra Manual 2 / 150.00, Importado 1 / 30.00, Automático 1 / 20.00 e 1 item de mapeamento")
def impacto_mostra(contexto):
    impacto = contexto["impacto"]
    assert impacto["por_origem"]["Manual"] == {"quantidade": 2, "valor": "150.00",
                                            "valor_br": "R$ 150,00"}
    assert impacto["por_origem"]["Importado"] == {"quantidade": 1, "valor": "30.00",
                                            "valor_br": "R$ 30,00"}
    assert impacto["por_origem"]["Automático"] == {"quantidade": 1, "valor": "20.00",
                                            "valor_br": "R$ 20,00"}
    assert impacto["lancamentos"] == 4 and impacto["itens_mapeamento"] == 1
    assert impacto["ano"] == ANO


@then(parsers.parse('nada foi alterado em "{codigo}"'))
def nada_alterado(contexto, codigo):
    from fluxocaixa.models import InativacaoQualificador

    assert _estado(codigo) == contexto["antes"] == ('A', 1, 4)
    assert InativacaoQualificador.query.filter_by(
        seq_qualificador=_rubrica(codigo).seq_qualificador).count() == 0


@then(parsers.parse('recebo a mensagem "{mensagem}"'))
def recebo_mensagem(contexto, mensagem):
    assert contexto["erro"] is not None and mensagem in str(contexto["erro"]), contexto["erro"]


@then("o pedido de confirmação traz 4 lançamentos e 1 item de mapeamento")
def pedido_com_impacto(contexto):
    from fluxocaixa.services.validacao import ConfirmacaoNecessariaError

    erro = contexto["erro"]
    assert isinstance(erro, ConfirmacaoNecessariaError)
    assert erro.operacao == "inativar_qualificador"
    assert erro.impacto["lancamentos"] == 4 and erro.impacto["itens_mapeamento"] == 1


@then(parsers.parse('o qualificador "{codigo}", o item de mapeamento e os 4 lançamentos de 2181 ficam inativos'))
def tudo_inativo(codigo):
    from fluxocaixa.models import Movimento

    status, itens, _ = _estado(codigo)
    assert status == 'I' and itens == 0
    q = _rubrica(codigo)
    de_2181 = Movimento.query.filter(Movimento.seq_qualificador == q.seq_qualificador,
                                      Movimento.dat_lancamento.between(date(ANO, 1, 1),
                                                                        date(ANO, 12, 31))).all()
    assert len(de_2181) == 4 and all(lanc.ind_status == 'I' for lanc in de_2181)


@then("o lançamento de 2180 continua ativo")
def outro_ano_ativo():
    from fluxocaixa.models import Movimento

    q = _rubrica(f"{RAMO}.1")
    antigo = Movimento.query.filter(Movimento.seq_qualificador == q.seq_qualificador,
                                     Movimento.dat_lancamento < date(ANO, 1, 1)).one()
    assert antigo.ind_status == 'A'


@then(parsers.parse('há um registro da inativação de "{codigo}" com Manual 2, Importado 1, '
                    'Automático 1, 1 item e os identificadores desligados'))
def registro_completo(codigo):
    from fluxocaixa.models import InativacaoQualificador, RegraClassificacao, Movimento

    q = _rubrica(codigo)
    r = InativacaoQualificador.query.filter_by(seq_qualificador=q.seq_qualificador).one()
    assert r.num_ano_exercicio == ANO
    assert {o: g["quantidade"] for o, g in r.json_impacto["por_origem"].items()} == {
        "Automático": 1, "Manual": 2, "Importado": 1}
    assert r.json_impacto["itens_mapeamento"] == 1
    desligados = Movimento.query.filter(Movimento.seq_lancamento.in_(r.json_lancamentos)).all()
    assert len(desligados) == 4 and all(lanc.ind_status == 'I' for lanc in desligados)
    itens = RegraClassificacao.query.filter(
        RegraClassificacao.seq_item_mapeamento.in_(r.json_itens)).all()
    assert len(itens) == 1 and itens[0].ind_status == 'I'


@then(parsers.parse('o qualificador "{codigo}" fica inativo'))
def fica_inativo(contexto, codigo):
    assert contexto["erro"] is None, contexto["erro"]
    assert _rubrica(codigo).ind_status == 'I'


@then(parsers.parse('há um registro da inativação de "{codigo}" com tudo zerado'))
def registro_zerado(codigo):
    from fluxocaixa.models import InativacaoQualificador

    r = InativacaoQualificador.query.filter_by(
        seq_qualificador=_rubrica(codigo).seq_qualificador).one()
    assert r.json_impacto["lancamentos"] == 0 and r.json_impacto["itens_mapeamento"] == 0
    assert r.json_itens == [] and r.json_lancamentos == []
