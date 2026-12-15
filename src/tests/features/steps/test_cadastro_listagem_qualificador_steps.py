"""Steps BDD — cadastro e listagem de qualificador (R3/R30/R40).

Change: ajustar-cadastro-e-listagem-de-qualificador. Ilhas 2189–2192,
ramos 1.990 e 1.991, sistema SIS90.
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../cadastros-nucleo/cadastro_listagem_qualificador.feature")

ANOS = (2189, 2190, 2191, 2192)
SIGLA = "SIS90"


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        InativacaoQualificador, RegraClassificacao, Movimento, Classificacao, Qualificador,
    )

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio.in_(ANOS)).all()
    seqs = [q.seq_qualificador for q in quals]
    for m in Classificacao.query.filter(Classificacao.num_ano_exercicio.in_(ANOS)).all():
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


def _rubrica(codigo, ano, dsc=None, status='A', raiz=None, pai_codigo=None):
    from fluxocaixa.models import InativacaoQualificador, Qualificador

    _db().session.expire_all()
    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ano).first()
    if q is None:
        pai = None
        if pai_codigo:
            pai = _rubrica(pai_codigo, ano)
        elif codigo.count(".") > 1:
            pai = _rubrica(codigo.rsplit(".", 1)[0], ano)
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=dsc or f"BDD90 {codigo} {ano}",
                         num_ano_exercicio=ano, ind_status=status, cod_rubrica_raiz=raiz,
                         cod_qualificador_pai=pai.seq_qualificador if pai else None)
        _db().session.add(q)
        _db().session.flush()
        InativacaoQualificador.query.filter_by(seq_qualificador=q.seq_qualificador).delete()
        _db().session.commit()
    return q


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


# --- R3 -----------------------------------------------------------------------

@given(parsers.parse('o qualificador "{codigo}" de {ano:d}'))
def qualificador(codigo, ano):
    _rubrica(codigo, ano)


@when(parsers.parse('cadastro o filho "{filho}" sob "{pai}" em {ano:d}'))
def cadastro_filho(contexto, filho, pai, ano):
    from fluxocaixa.services.qualificador_service import create_qualificador

    _capturar(contexto, create_qualificador, filho, f"BDD90 {filho}",
              cod_qualificador_pai=_rubrica(pai, ano).seq_qualificador, num_ano_exercicio=ano)


@given(parsers.parse('o nó legado "{codigo}" sob "{pai}" em {ano:d}'))
def no_legado(codigo, pai, ano):
    _rubrica(codigo, ano, pai_codigo=pai)  # gravado direto: legado anterior à regra


@when(parsers.parse('altero só a descrição de "{codigo}" para "{dsc}"'))
def altero_descricao(contexto, codigo, dsc):
    from fluxocaixa.services.qualificador_service import update_qualificador

    q = _rubrica(codigo, 2190)
    _capturar(contexto, update_qualificador, q.seq_qualificador, q.num_qualificador, dsc,
              cod_qualificador_pai=q.cod_qualificador_pai)


@then(parsers.parse('recebo a mensagem "{mensagem}"'))
def mensagem(contexto, mensagem):
    assert contexto["erro"] is not None and mensagem in str(contexto["erro"]), contexto["erro"]


@then("a alteração é aceita")
def aceita(contexto):
    assert contexto["erro"] is None, contexto["erro"]
    assert _rubrica("1.991.3.4", 2190).dsc_qualificador == "Legado BDD90 corrigido"


# --- R30 ----------------------------------------------------------------------

@given(parsers.parse('a rubrica "{codigo}" em 2190 e a mesma identidade como "{codigo2}" em 2191'))
def mesma_identidade(contexto, codigo, codigo2):
    antiga = _rubrica(codigo, 2190)
    contexto["raiz"] = antiga.cod_rubrica_raiz
    _rubrica(codigo2, 2191, raiz=antiga.cod_rubrica_raiz)


@given(parsers.parse('a rubrica extinta "{codigo}" só em 2189'))
def extinta(codigo):
    _rubrica(codigo, 2189, status='I')


@when(parsers.parse("listo as candidatas à herança para {ano:d}"))
def candidatas(contexto, ano):
    from fluxocaixa.services.qualificador_service import candidatas_para_heranca

    contexto["candidatas"] = [(c.num_qualificador, c.num_ano_exercicio)
                              for c in candidatas_para_heranca(ano)
                              if c.num_qualificador.startswith("1.990")]


@then(parsers.parse('as candidatas trazem "{codigo}" de 2191 e não a de 2190'))
def candidata_recente(contexto, codigo):
    assert (codigo, 2191) in contexto["candidatas"]
    assert (codigo, 2190) not in contexto["candidatas"]


@then(parsers.parse('as candidatas trazem a extinta "{codigo}" de 2189'))
def candidata_extinta(contexto, codigo):
    assert (codigo, 2189) in contexto["candidatas"]


# --- R40 ----------------------------------------------------------------------

@given(parsers.parse('em 2190 os qualificadores "{a}", "{b}" e o inativo "{c}"'))
def tres_qualificadores(a, b, c):
    _rubrica("1.990", 2190)
    for texto, status in ((a, 'A'), (b, 'A'), (c, 'I')):
        codigo, dsc = texto.split(" ", 1)
        _rubrica(codigo, 2190, dsc=dsc, status=status)


@given(parsers.parse('"{com_lanc}" com lançamento ativo e "{com_item}" com item de mapeamento ativo'))
def vinculos(com_lanc, com_item):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from ..conftest_extracao import garantir_sistema_origem
    from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

    _db().session.add(Movimento(
        dat_lancamento=date(2190, 3, 1), seq_qualificador=_rubrica(com_lanc, 2190).seq_qualificador,
        val_lancamento=Decimal("1.00"), cod_tipo_lancamento=TIPO_CREDITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()
    garantir_termos_padrao()
    garantir_sistema_origem(SIGLA)
    criar_mapeamento(num_ano_exercicio=2190,
                     seq_sistema_origem=sistema_por_sigla(SIGLA).seq_sistema_origem,
                     dsc_mapeamento="BDD90", itens=[{
                         "seq_qualificador": _rubrica(com_item, 2190).seq_qualificador,
                         "txt_regra": "Natureza = '90'"}])


@when(parsers.re(r'busco "(?P<busca>[^"]*)" com situação "(?P<situacao>[^"]+)" em (?P<ano>\d+)'),
      converters={"ano": int})
def busco(contexto, busca, situacao, ano):
    from fluxocaixa.services.qualificador_service import listar_qualificadores

    contexto["lista"] = {l["qualificador"].num_qualificador: l
                         for l in listar_qualificadores(ano, busca=busca, situacao=situacao)}


@then(parsers.parse('a lista traz "{a}" e "{b}"'))
def lista_traz(contexto, a, b):
    # a ORDEM da lista também é afirmada (numérica por segmento)
    assert list(contexto["lista"]) == [a, b]


@then("a lista vem vazia")
def lista_vazia(contexto):
    assert list(contexto["lista"]) == []


@then(parsers.parse('a lista traz só "{a}"'))
def lista_so(contexto, a):
    assert list(contexto["lista"]) == [a]


@then(parsers.parse('"{codigo}" indica lançamento e não indica item'))
def indica_lancamento(contexto, codigo):
    linha = contexto["lista"][codigo]
    assert linha["tem_lancamento"] and not linha["tem_item"]


@then(parsers.parse('"{codigo}" indica item e não indica lançamento'))
def indica_item(contexto, codigo):
    linha = contexto["lista"][codigo]
    assert linha["tem_item"] and not linha["tem_lancamento"]


@given(parsers.parse('os filhos "{a}", "{b}" e "{c}" de "{pai}" em 2190'))
def filhos(a, b, c, pai):
    for codigo in (a, b, c):
        _rubrica(codigo, 2190, pai_codigo=pai)


@then(parsers.parse('os filhos de "{pai}" vêm na ordem "{a}", "{b}", "{c}"'))
def ordem(pai, a, b, c):
    q = _rubrica(pai, 2190)
    assert [f.num_qualificador for f in q.filhos_ativos_ordenados] == [a, b, c]
