"""Steps BDD — transferência de vínculos de qualificador (R13/R38).

Change: transferir-vinculos-de-qualificador. Ilha 2183 (e 2184 para o
destino de outro exercício), ramos 1.983/2.983, sistema SIS83.
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../cadastros-nucleo/transferencia_vinculos_qualificador.feature")

ANO = 2183
SIGLA = "SIS83"


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        InativacaoQualificador, RegraClassificacao, Movimento, Classificacao, Qualificador,
    )

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio.in_((ANO, 2184))).all()
    seqs = [q.seq_qualificador for q in quals]
    for m in Classificacao.query.filter(Classificacao.num_ano_exercicio.in_((ANO, 2184))).all():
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


def _rubrica(codigo, ano=ANO, status='A'):
    from fluxocaixa.models import Qualificador

    _db().session.expire_all()
    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ano).first()
    if q is None:
        pai = _rubrica(codigo.rsplit(".", 1)[0], ano) if codigo.count(".") > 1 else None
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BDD83 {codigo}",
                         num_ano_exercicio=ano, ind_status=status,
                         cod_qualificador_pai=pai.seq_qualificador if pai else None)
        _db().session.add(q)
        _db().session.flush()
        # SQLite reaproveita seq de qualificador apagado: registro órfão de
        # outro teste não pode virar "deste" qualificador
        from fluxocaixa.models import InativacaoQualificador

        InativacaoQualificador.query.filter_by(seq_qualificador=q.seq_qualificador).delete()
        _db().session.commit()
    return q


def _lancar(codigo, origem, mes):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=date(ANO, mes, 10), seq_qualificador=_rubrica(codigo).seq_qualificador,
        val_lancamento=Decimal("10.00"), cod_tipo_lancamento=TIPO_CREDITO,
        cod_origem_lancamento=resolver_origem(origem).cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


def _item(codigo, ano=ANO):
    from fluxocaixa.models import RegraClassificacao, Classificacao
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from ..conftest_extracao import garantir_sistema_origem
    from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

    garantir_termos_padrao()
    garantir_sistema_origem(SIGLA)
    m = Classificacao.query.filter_by(num_ano_exercicio=ano, ind_status='A').first()
    regra = f"Natureza = '{codigo}'"
    if m is None:
        criar_mapeamento(num_ano_exercicio=ano,
                         seq_sistema_origem=sistema_por_sigla(SIGLA).seq_sistema_origem,
                         dsc_mapeamento="BDD83", itens=[{
                             "seq_qualificador": _rubrica(codigo, ano).seq_qualificador,
                             "txt_regra": regra}])
    else:
        _db().session.add(RegraClassificacao(seq_mapeamento=m.seq_mapeamento,
                                         seq_qualificador=_rubrica(codigo, ano).seq_qualificador,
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


def _vinculos(codigo):
    from fluxocaixa.models import RegraClassificacao, Movimento

    q = _rubrica(codigo)
    return (Movimento.query.filter_by(seq_qualificador=q.seq_qualificador, ind_status='A').count(),
            RegraClassificacao.query.filter_by(seq_qualificador=q.seq_qualificador,
                                           ind_status='A').count())


# --- Dado ---------------------------------------------------------------------

@given(parsers.parse('a folha "{codigo}" com 1 lançamento manual, 1 importado e 1 automático em 2183'))
def folha_tres_origens(codigo):
    for origem, mes in (("Manual", 2), ("Importado", 3), ("Automático", 4)):
        _lancar(codigo, origem, mes)


@given(parsers.parse('a folha "{codigo}" com 1 lançamento manual em 2183'))
def folha_manual(codigo):
    _lancar(codigo, "Manual", 2)


@given(parsers.parse('a folha "{codigo}" só com 1 lançamento automático em 2183'))
def folha_automatico(codigo):
    _lancar(codigo, "Automático", 2)


@given(parsers.parse('1 item de mapeamento ativo em "{codigo}"'))
def item_em(codigo):
    _item(codigo)


@given(parsers.parse('a folha "{codigo}"'))
def folha(codigo):
    _rubrica(codigo)


@given(parsers.parse("o destino {caso}"))
def destino_invalido(caso):
    if caso == "inativo":
        _rubrica("1.983.5", status='I')
    elif caso == "que não é folha":
        _rubrica("1.983.6.1")
    elif caso == "de outro exercício":
        _rubrica("1.983.7", ano=2184)
    elif caso == "de outra natureza":
        _rubrica("2.983.1")
    elif caso == "com item de mapeamento":
        _item("1.983.8")


# --- Quando -------------------------------------------------------------------

def _seq_destino(codigo):
    from fluxocaixa.models import Qualificador

    _db().session.expire_all()
    q = (Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ANO).first()
         or Qualificador.query.filter_by(num_qualificador=codigo).first())
    return q.seq_qualificador


@when(parsers.parse('transfiro "{origem}" para "{destino}" confirmando'))
def transfiro_confirmando(contexto, origem, destino):
    from fluxocaixa.services.qualificador_service import transferir_e_inativar

    _capturar(contexto, transferir_e_inativar, _rubrica(origem).seq_qualificador,
              _seq_destino(destino), confirmado=True)


@when(parsers.parse('transfiro "{origem}" para "{destino}" sem confirmar'))
def transfiro_sem_confirmar(contexto, origem, destino):
    from fluxocaixa.services.qualificador_service import transferir_e_inativar

    _capturar(contexto, transferir_e_inativar, _rubrica(origem).seq_qualificador,
              _seq_destino(destino))


@when(parsers.parse('cadastro o filho "{filho}" sob "{pai}" confirmando'))
def cadastro_filho(contexto, filho, pai):
    from fluxocaixa.services.qualificador_service import create_qualificador

    _capturar(contexto, create_qualificador, filho, f"BDD83 {filho}",
              cod_qualificador_pai=_rubrica(pai).seq_qualificador, confirmado=True,
              num_ano_exercicio=ANO)
    assert contexto["erro"] is None, contexto["erro"]


@when(parsers.parse('cadastro o filho "{filho}" sob "{pai}" sem confirmar'))
def cadastro_filho_sem_confirmar(contexto, filho, pai):
    from fluxocaixa.services.qualificador_service import create_qualificador

    _capturar(contexto, create_qualificador, filho, f"BDD83 {filho}",
              cod_qualificador_pai=_rubrica(pai).seq_qualificador, num_ano_exercicio=ANO)


# --- Então --------------------------------------------------------------------


@then(parsers.parse('"{codigo}" continua folha'))
def continua_folha(codigo):
    assert _rubrica(codigo).is_folha()


@then(parsers.parse('a tela não oferece destino para transferir "{codigo}"'))
def sem_destino(codigo):
    from fluxocaixa.services.qualificador_service import destinos_para_transferencia

    assert destinos_para_transferencia(_rubrica(codigo).seq_qualificador) == []

@then(parsers.parse('os 3 lançamentos e o item passam a "{destino}"'))
def passam_ao_destino(destino):
    assert _vinculos(destino) == (3, 1)


@then(parsers.parse('"{origem}" fica inativo com registro apontando o destino "{destino}"'))
def origem_inativa(origem, destino):
    from fluxocaixa.models import InativacaoQualificador

    q = _rubrica(origem)
    assert q.ind_status == 'I' and _vinculos(origem) == (0, 0)
    r = InativacaoQualificador.query.filter_by(seq_qualificador=q.seq_qualificador).one()
    assert r.json_impacto["transferencia"] is True
    assert r.json_impacto["destino"]["codigo"] == destino
    assert len(r.json_lancamentos) == 3 and len(r.json_itens) == 1


@then(parsers.parse('recebo um pedido de confirmação com 1 lançamento e destino "{destino}"'))
def pedido(contexto, destino):
    from fluxocaixa.services.validacao import ConfirmacaoNecessariaError

    erro = contexto["erro"]
    assert isinstance(erro, ConfirmacaoNecessariaError), erro
    assert erro.operacao == "transferir_qualificador"
    assert erro.impacto["lancamentos"] == 1 and erro.impacto["destino"]["codigo"] == destino


@then(parsers.parse('"{origem}" continua ativo com o lançamento'))
def continua(origem):
    assert _rubrica(origem).ind_status == 'A' and _vinculos(origem) == (1, 0)


@then(parsers.parse('recebo a mensagem "{mensagem}"'))
def mensagem(contexto, mensagem):
    assert contexto["erro"] is not None and mensagem in str(contexto["erro"]), contexto["erro"]


@then(parsers.parse('"{pai}" vira pai sem vínculos próprios em 2183'))
def pai_sem_vinculos(pai):
    q = _rubrica(pai)
    assert not q.is_folha() and _vinculos(pai) == (0, 0)
