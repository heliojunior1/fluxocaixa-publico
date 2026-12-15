"""Steps BDD — Previsão × Realizado (spec relatorios R32, change reescrever-previsao-x-realizado).

Ataque pela rota `/relatorios/previsao-realizado/data` com o relógio fixado.
Exercícios 2161–2163 e cenários "PR35 …" são reservados a esta feature: a
limpeza ao fim de cada cenário apaga tudo deles.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../relatorios/previsao_realizado.feature")

EXERCICIOS = (2161, 2162, 2163)
HOJE = datetime(2163, 5, 15, 12, 0, tzinfo=timezone.utc)
URL = "/relatorios/previsao-realizado/data"
PERFIL_SEM_PREVISAO = "PR35_REL_SEM_PREVISAO"
MESES = {"janeiro": 1, "fevereiro": 2, "março": 3, "abril": 4, "maio": 5, "junho": 6}


@pytest.fixture()
def contexto():
    return {"cenarios": {}, "versoes": {}}


def _db():
    from fluxocaixa.models.base import db

    return db


@pytest.fixture(autouse=True)
def _limpar():
    yield
    from fluxocaixa.models import (Movimento, Perfil, PerfilPermissao, ProjecaoSerie, ProjecaoValor,
                                   ProjecaoVersao, Qualificador, SimuladorCenario, SimuladorCenarioHistorico,
                                   Usuario, UsuarioPerfil)

    db = _db()
    db.session.rollback()
    seqs = [c.seq_simulador_cenario for c in SimuladorCenario.query.filter(
        SimuladorCenario.nom_cenario.like("PR35 %"))]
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
        SimuladorCenario.query.filter(SimuladorCenario.seq_simulador_cenario.in_(seqs)).delete(
            synchronize_session=False)
        db.session.commit()
    filtro = Qualificador.num_ano_exercicio.in_(EXERCICIOS)
    quals = [q.seq_qualificador for q in Qualificador.query.filter(filtro)]
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(quals)).delete(synchronize_session=False)
        db.session.commit()
        for q in sorted(Qualificador.query.filter(filtro).all(), key=lambda q: -q.num_qualificador.count(".")):
            db.session.delete(q)
            db.session.flush()
        db.session.commit()
    from fluxocaixa.models import SetorPrevisao

    SetorPrevisao.query.filter(SetorPrevisao.nom_setor.like("PR35 %")).delete(synchronize_session=False)
    db.session.commit()
    perfil = Perfil.query.filter_by(cod_perfil=PERFIL_SEM_PREVISAO).first()
    if perfil is not None:
        usuarios = [u.seq_usuario for u in UsuarioPerfil.query.filter_by(seq_perfil=perfil.seq_perfil)]
        UsuarioPerfil.query.filter_by(seq_perfil=perfil.seq_perfil).delete(synchronize_session=False)
        if usuarios:
            Usuario.query.filter(Usuario.seq_usuario.in_(usuarios)).delete(synchronize_session=False)
        PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete(synchronize_session=False)
        db.session.delete(perfil)
        db.session.commit()
    db.session.expunge_all()


# ------------------------------------------------------------------ massa

def _rubrica(num: str, ano: int, raiz: int | None = None):
    from fluxocaixa.models import Qualificador

    db = _db()
    existente = Qualificador.query.filter_by(num_qualificador=num, num_ano_exercicio=ano).first()
    if existente:
        return existente
    partes = num.split(".")
    pai = _rubrica(".".join(partes[:-1]), ano) if len(partes) > 1 else None
    qualificador = Qualificador(num_qualificador=num, dsc_qualificador=f"Rubrica PR35 {num}",
                                cod_qualificador_pai=pai.seq_qualificador if pai else None,
                                num_ano_exercicio=ano, cod_rubrica_raiz=raiz)
    db.session.add(qualificador)
    db.session.commit()
    return qualificador


def _da_rubrica(num: str):
    """Linha mais recente da rubrica `num` nos exercícios da feature."""
    from fluxocaixa.models import Qualificador

    linha = (Qualificador.query.filter(Qualificador.num_qualificador == num,
                                       Qualificador.num_ano_exercicio.in_(EXERCICIOS))
             .order_by(Qualificador.num_ano_exercicio.desc()).first())
    assert linha is not None, f"rubrica {num} não criada"
    return linha


def _versao(contexto, nome_cenario, nome, publicada, ano_base=2163, periodicidade="MENSAL", publicado="S"):
    from fluxocaixa.models import ProjecaoVersao

    db = _db()
    versao = ProjecaoVersao(
        seq_simulador_cenario=contexto["cenarios"][nome_cenario],
        nom_versao=nome, ind_publicado=publicado, num_ano_base=ano_base, cod_periodicidade=periodicidade,
        dat_publicacao=datetime.fromisoformat(publicada) if publicada else None)
    db.session.add(versao)
    db.session.commit()
    contexto["versoes"][nome] = versao.seq_projecao_versao
    return versao


def _valor(seq_versao, seq_qualificador, cod_tipo, periodo, valor, ano=2163):
    from fluxocaixa.models import ProjecaoValor

    db = _db()
    db.session.add(ProjecaoValor(seq_projecao_versao=seq_versao, seq_qualificador=seq_qualificador,
                                 cod_tipo=cod_tipo, ano=ano, num_periodo=periodo,
                                 val_projetado=Decimal(valor)))
    db.session.commit()


@given(parsers.parse('o plano de 2163 com a receita "{receita}" e a despesa "{despesa}"'))
def plano_2163(client, receita, despesa):
    _rubrica(receita, 2163)
    _rubrica(despesa, 2163)


@given(parsers.parse('a receita "{antiga}" do plano de {ano_antigo:d} renumerada para "{nova}" no plano de {ano_novo:d}'))
def renumerada(antiga, ano_antigo, nova, ano_novo):
    original = _rubrica(antiga, ano_antigo)
    _rubrica(nova, ano_novo, raiz=original.cod_rubrica_raiz)


@given(parsers.parse('um lançamento INATIVO de {perna} de "{valor}" na rubrica "{num}" de {ano:d} em "{dat}"'))
def lancamento_inativo(perna, valor, num, ano, dat):
    lancamento(perna, valor, num, ano, dat, status="I")


@given(parsers.parse('um lançamento de {perna} de "{valor}" na rubrica "{num}" de {ano:d} em "{dat}"'))
def lancamento(perna, valor, num, ano, dat, status="A"):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import TIPO_ENTRADA, TIPO_SAIDA, resolver_origem, resolver_tipo

    db = _db()
    qualificador = _rubrica(num, ano)
    db.session.add(Movimento(
        dat_lancamento=date.fromisoformat(dat), seq_qualificador=qualificador.seq_qualificador,
        val_lancamento=Decimal(valor),
        cod_tipo_lancamento=resolver_tipo(TIPO_ENTRADA if perna == "receita" else TIPO_SAIDA).cod_tipo_lancamento,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status=status))
    db.session.commit()


@given(parsers.parse('a receita "{num}" repetida nos planos de {a1:d} e {a2:d} com a mesma raiz'))
def repetida(num, a1, a2):
    raiz = _rubrica(num, 2163).cod_rubrica_raiz
    _rubrica(num, a1, raiz=raiz)
    _rubrica(num, a2, raiz=raiz)


@given(parsers.parse('uma linha inativa "{inativa}" da mesma raiz de "{num}" no plano de {ano:d}'))
def linha_inativa(inativa, num, ano):
    db = _db()
    linha = _rubrica(inativa, ano, raiz=_rubrica(num, 2163).cod_rubrica_raiz)
    linha.ind_status = "I"
    db.session.commit()


@given(parsers.parse('o cenário "{nome}" de {ano:d}'))
def cenario(contexto, nome, ano):
    from fluxocaixa.models import SimuladorCenario

    db = _db()
    novo = SimuladorCenario(nom_cenario=nome, ano_base=ano, num_periodos=12, cod_periodicidade="MENSAL",
                            cod_pessoa_inclusao=1)
    db.session.add(novo)
    db.session.commit()
    contexto["cenarios"][nome] = novo.seq_simulador_cenario


@given(parsers.parse('a versão "{nome}" do cenário "{cen}" publicada em "{publicada}" com "{valor}" em janeiro na rubrica "{num}"'))
def versao_janeiro(contexto, nome, cen, publicada, valor, num):
    versao = _versao(contexto, cen, nome, publicada)
    _valor(versao.seq_projecao_versao, _da_rubrica(num).seq_qualificador, "C", 1, valor)


@given(parsers.parse('o rascunho "{nome}" do cenário "{cen}" com "{valor}" em janeiro na rubrica "{num}"'))
def rascunho(contexto, nome, cen, valor, num):
    versao = _versao(contexto, cen, nome, "2162-12-01", publicado="N")
    _valor(versao.seq_projecao_versao, _da_rubrica(num).seq_qualificador, "C", 1, valor)


@given(parsers.parse('a versão "{nome}" do cenário "{cen}" publicada em "{publicada}" com "{valor}" em junho na rubrica "{num}"'))
def versao_junho(contexto, nome, cen, publicada, valor, num):
    versao = _versao(contexto, cen, nome, publicada)
    _valor(versao.seq_projecao_versao, _da_rubrica(num).seq_qualificador, "C", 6, valor)


@given(parsers.parse('o cenário setorial "{nome}" de {ano:d}'))
def cenario_setorial(contexto, nome, ano):
    from fluxocaixa.models import SetorPrevisao, SimuladorCenario

    db = _db()
    setor = SetorPrevisao(nom_setor=nome, sgl_setor="PR35S")
    db.session.add(setor)
    db.session.commit()
    novo = SimuladorCenario(nom_cenario=nome, ano_base=ano, num_periodos=12, cod_periodicidade="MENSAL",
                            cod_pessoa_inclusao=1, seq_setor_previsao=setor.seq_setor_previsao)
    db.session.add(novo)
    db.session.commit()
    contexto["cenarios"][nome] = novo.seq_simulador_cenario


@given(parsers.parse('a versão "{nome}" do cenário "{cen}" publicada em "{publicada}" com "{valor}" em janeiro e fevereiro na rubrica "{num}"'))
def versao_jan_fev(contexto, nome, cen, publicada, valor, num):
    versao = _versao(contexto, cen, nome, publicada)
    for periodo in (1, 2):
        _valor(versao.seq_projecao_versao, _da_rubrica(num).seq_qualificador, "C", periodo, valor)


@given(parsers.parse('a versão "{nome}" do cenário "{cen}" publicada em "{publicada}" com "{valor}" em janeiro na rubrica de {ano:d} "{num}"'))
def versao_rubrica_do_ano(contexto, nome, cen, publicada, valor, ano, num):
    from fluxocaixa.models import Qualificador

    versao = _versao(contexto, cen, nome, publicada)
    linha = Qualificador.query.filter_by(num_qualificador=num, num_ano_exercicio=ano).one()
    _valor(versao.seq_projecao_versao, linha.seq_qualificador, "C", 1, valor)


@given(parsers.parse('a versão "{nome}" também projeta "{valor}" em janeiro de {ano:d} na rubrica "{num}"'))
def versao_outro_ano(contexto, nome, valor, ano, num):
    _valor(contexto["versoes"][nome], _da_rubrica(num).seq_qualificador, "C", 1, valor, ano=ano)


@given(parsers.parse('a versão "{nome}" do cenário "{cen}" de ano-base {ano:d} publicada em "{publicada}" com "{valor}" em janeiro de {ano2:d} na receita "{num}"'))
def versao_ano_base(contexto, nome, cen, ano, publicada, valor, ano2, num):
    versao = _versao(contexto, cen, nome, publicada, ano_base=ano)
    _valor(versao.seq_projecao_versao, _rubrica(num, 2163).seq_qualificador, "C", 1, valor, ano=ano2)


@given(parsers.parse('a versão "{nome}" também projeta "{valor}" em janeiro e fevereiro na despesa "{num}"'))
def versao_despesa(contexto, nome, valor, num):
    for periodo in (1, 2):
        _valor(contexto["versoes"][nome], _da_rubrica(num).seq_qualificador, "D", periodo, valor)


@given(parsers.parse('a versão "{nome}" também projeta "{valor}" em janeiro sem rubrica na receita'))
def versao_nao_detalhada(contexto, nome, valor):
    _valor(contexto["versoes"][nome], None, "C", 1, valor)


@given(parsers.parse('a versão anual "{nome}" do cenário "{cen}" publicada em "{publicada}" com "{valor}" na rubrica "{num}"'))
def versao_anual(contexto, nome, cen, publicada, valor, num):
    versao = _versao(contexto, cen, nome, publicada, periodicidade="ANUAL")
    _valor(versao.seq_projecao_versao, _da_rubrica(num).seq_qualificador, "C", 1, valor)


@given(parsers.parse('a versão "{nome}" foi publicada com a ressalva "{justificativa}"'))
def versao_com_ressalva(contexto, nome, justificativa):
    from fluxocaixa.models import ProjecaoVersao

    db = _db()
    versao = db.session.get(ProjecaoVersao, contexto["versoes"][nome])
    versao.json_resumo = json.dumps({"publicacao": {
        "justificativa": justificativa, "lacunas": 1, "pendentes": 0, "rubricas_aceitas": ["1.83.1"]}})
    db.session.commit()


@given(parsers.parse('a versão "{nome}" do cenário "{cen}" publicada sem metadados'))
def versao_sem_metadados(contexto, nome, cen):
    _versao(contexto, cen, nome, "2163-01-01", ano_base=None, periodicidade=None)


@given("um usuário com o relatório mas sem consultar cenários", target_fixture="client_perfil")
def usuario_sem_previsao(app):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao

    from ..conftest_permissoes import criar_usuario_com_perfil

    db = _db()
    perfil = Perfil(cod_perfil=PERFIL_SEM_PREVISAO, dsc_perfil="Relatório sem previsão (teste)")
    db.session.add(perfil)
    db.session.commit()
    for cod in ("relatorio_previsao_realizado.emitir",):
        permissao = Permissao.query.filter_by(cod_permissao=cod).one()
        db.session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=permissao.seq_permissao))
    db.session.commit()
    login, senha, _ = criar_usuario_com_perfil(PERFIL_SEM_PREVISAO)
    tc = TestClient(app)
    resp = tc.post("/login", data={"usuario": login, "senha": senha}, follow_redirects=False)
    assert resp.status_code in (302, 303)
    return tc


# ------------------------------------------------------------------ quando

def _consultar(cliente, contexto, ano, cenarios=(), perna=None, hoje=HOJE, ids=None):
    from fluxocaixa.utils import relogio

    params = {"ano": ano}
    if cenarios:
        params["cenarios"] = ",".join(str(contexto["cenarios"][c]) for c in cenarios)
    if ids is not None:
        params["cenarios"] = ids
    if perna is not None:
        params["perna"] = perna
    _db().session.expire_all()
    with relogio.fixar(hoje):
        contexto["resposta"] = cliente.get(URL, params=params, headers={"Accept": "application/json"})


@when(parsers.parse("consulto o previsão × realizado de {ano:d}"))
def consulta(client, contexto, ano):
    _consultar(client, contexto, ano)


@when(parsers.parse('consulto o previsão × realizado de {ano:d} com o cenário "{cen}"'))
def consulta_cenario(client, contexto, ano, cen):
    _consultar(client, contexto, ano, [cen])


@when(parsers.parse('consulto o previsão × realizado de {ano:d} com os cenários "{cens}"'))
def consulta_cenarios(client, contexto, ano, cens):
    _consultar(client, contexto, ano, cens.split(", "))


@when(parsers.parse('consulto em "{dia}" o previsão × realizado de {ano:d} com o cenário "{cen}"'))
def consulta_em(client, contexto, dia, ano, cen):
    hoje = datetime.fromisoformat(dia).replace(hour=12, tzinfo=timezone.utc)
    _consultar(client, contexto, ano, [cen], hoje=hoje)


@when(parsers.parse('consulto o previsão × realizado de {ano:d} da perna "{perna}"'))
def consulta_perna(client, contexto, ano, perna):
    _consultar(client, contexto, ano, perna=perna)


@when(parsers.parse('esse usuário consulta o previsão × realizado de {ano:d} com o cenário "{cen}"'))
def consulta_sem_previsao(client_perfil, contexto, ano, cen):
    _consultar(client_perfil, contexto, ano, [cen])


# ------------------------------------------------------------------ então

def _dados(contexto) -> dict:
    resposta = contexto["resposta"]
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def _linha(contexto, num) -> dict:
    raiz = _da_rubrica(num).cod_rubrica_raiz
    achadas = [linha for linha in _dados(contexto)["linhas"] if linha["seq_rubrica_raiz"] == raiz]
    assert len(achadas) == 1, achadas
    return achadas[0]


def _ano(contexto, num, ano) -> dict:
    anos = [a for a in _linha(contexto, num)["anos"] if a["ano"] == ano]
    assert len(anos) == 1, anos
    return anos[0]


@then(parsers.parse('a linha da rubrica "{num}" tem os anos "{anos}" com os códigos "{codigos}"'))
def anos_e_codigos(contexto, num, anos, codigos):
    linha = _linha(contexto, num)
    assert [str(a["ano"]) for a in linha["anos"]] == anos.split(", ")
    assert [a["codigo"] for a in linha["anos"]] == codigos.split(", ")


@then(parsers.parse('a linha da rubrica "{num}" descreve os códigos "{texto}" e está marcada como renumerada'))
def codigos_renumerada(contexto, num, texto):
    linha = _linha(contexto, num)
    assert (linha["codigos"], linha["renumerada"]) == (texto, True)


@then(parsers.parse('o realizado de {ano:d} da rubrica "{num}" é "{valor}"'))
def realizado_ano(contexto, ano, num, valor):
    assert _ano(contexto, num, ano)["realizado"] == valor


@then(parsers.parse('o realizado de {mes} de {ano:d} da rubrica "{num}" é "{valor}"'))
def realizado_mes(contexto, mes, ano, num, valor):
    assert _ano(contexto, num, ano)["periodos"][MESES[mes] - 1]["realizado"] == valor


@then(parsers.parse('o realizado de {mes} de {ano:d} da rubrica "{num}" fica vazio'))
def realizado_mes_vazio(contexto, mes, ano, num):
    assert _ano(contexto, num, ano)["periodos"][MESES[mes] - 1]["realizado"] is None


@then(parsers.parse('o ano de {ano:d} mostra o rótulo "{rotulo}" e os meses abertos "{abertos}"'))
def rotulo_parcial(contexto, ano, rotulo, abertos):
    usado = next(u for u in _dados(contexto)["anos_usados"] if u["ano"] == ano)
    assert usado["meses_abertos"] == abertos
    assert usado["realizado_ate"] == f"30/04/{ano}"
    assert _ano(contexto, "1.83.1", ano)["rotulo_parcial"] == rotulo


@then(parsers.parse('a previsão de {ano:d} da rubrica "{num}" tem inicial "{inicial}" e final "{final}"'))
def previsao(contexto, ano, num, inicial, final):
    item = _ano(contexto, num, ano)
    assert (item["inicial"], item["final"]) == (inicial, final)


@then(parsers.parse('o cenário de {ano:d} usa a versão inicial "{inicial}" e a final "{final}"'))
def versoes_usadas(contexto, ano, inicial, final):
    usado = next(c for c in _dados(contexto)["cenarios"] if c["ano"] == ano)
    assert (usado["versao_inicial"]["nom_versao"], usado["versao_final"]["nom_versao"]) == (inicial, final)


@then(parsers.parse('a previsão de {ano:d} da rubrica "{num}" fica vazia com o motivo "{motivo}"'))
def previsao_vazia(contexto, ano, num, motivo):
    item = _ano(contexto, num, ano)
    assert (item["inicial"], item["final"], item["sem_previsao"]) == (None, None, True)
    assert item["motivo_sem_previsao"] == motivo


@then(parsers.parse("o relatório é recusado com '{mensagem}'"))
@then(parsers.parse('o relatório é recusado com "{mensagem}"'))
def recusado(contexto, mensagem):
    resposta = contexto["resposta"]
    assert resposta.status_code == 400, resposta.text
    assert resposta.json()["detail"] == mensagem


@then(parsers.parse('o desvio final de {ano:d} da rubrica "{num}" é "{desvio}" e {efeito}'))
def desvio(contexto, ano, num, desvio, efeito):
    item = _ano(contexto, num, ano)
    assert item["desvio_final"] == desvio
    assert item["favoravel_final"] is (efeito == "favorável")


@then(parsers.parse('o desvio final de {ano:d} da rubrica "{num}" fica vazio'))
def desvio_vazio(contexto, ano, num):
    item = _ano(contexto, num, ano)
    assert (item["desvio_final"], item["favoravel_final"]) == (None, None)


@then(parsers.parse('a última linha da receita é "{descricao}"'))
def ultima_receita(contexto, descricao):
    receitas = [linha for linha in _dados(contexto)["linhas"] if linha["cod_tipo"] == "C"]
    assert receitas[-1]["descricao"] == descricao
    assert receitas[-1]["nao_detalhado"] is True


@then(parsers.parse('a linha não detalhada da receita tem final "{valor}" sem realizado nem desvio'))
def nao_detalhada(contexto, valor):
    linha = next(linha for linha in _dados(contexto)["linhas"] if linha["nao_detalhado"] and linha["cod_tipo"] == "C")
    (item,) = [a for a in linha["anos"] if a["ano"] == 2163]
    assert item["final"] == valor
    assert (item["realizado"], item["desvio_final"], item["desvio_inicial"]) == (None, None, None)
    assert all(p["realizado"] is None for p in item["periodos"])


@then(parsers.parse('os meses de {ano:d} da rubrica "{num}" não têm previsão'))
def meses_sem_previsao(contexto, ano, num):
    item = _ano(contexto, num, ano)
    assert all(p["inicial"] is None and p["final"] is None for p in item["periodos"])


@then(parsers.parse("os avisos citam '{trecho}'"))
def avisos(contexto, trecho):
    assert any(trecho in aviso for aviso in _dados(contexto)["avisos"]), _dados(contexto)["avisos"]


@then(parsers.parse('o cenário de {ano:d} lista a versão omitida "{nome}"'))
def omitida(contexto, ano, nome):
    usado = next(c for c in _dados(contexto)["cenarios"] if c["ano"] == ano)
    assert usado["versoes_omitidas"] == [nome]


@then(parsers.parse('o relatório não tem linha da rubrica "{num}"'))
def sem_linha(contexto, num):
    raiz = _da_rubrica(num).cod_rubrica_raiz
    assert all(linha["seq_rubrica_raiz"] != raiz for linha in _dados(contexto)["linhas"])


@then(parsers.parse('o relatório tem linha da rubrica "{num}"'))
def com_linha(contexto, num):
    _linha(contexto, num)


@then(parsers.parse('a linha da rubrica "{num}" só tem o ano {ano:d}'))
def so_um_ano(contexto, num, ano):
    assert [a["ano"] for a in _linha(contexto, num)["anos"]] == [ano]


@then("nenhuma linha do relatório está sem anos")
def sem_linha_vazia(contexto):
    assert all(linha["anos"] for linha in _dados(contexto)["linhas"])


@then(parsers.parse('a linha da rubrica "{num}" descreve os códigos "{texto}"'))
def codigos(contexto, num, texto):
    assert _linha(contexto, num)["codigos"] == texto


@then(parsers.parse('a previsão inicial de {ano:d} da rubrica "{num}" é "{valor}"'))
def previsao_inicial(contexto, ano, num, valor):
    assert _ano(contexto, num, ano)["inicial"] == valor


@when(parsers.parse('consulto o previsão × realizado de {ano:d} da perna "{perna}" com o cenário "{cen}"'))
def consulta_perna_cenario(client, contexto, ano, perna, cen):
    _consultar(client, contexto, ano, [cen], perna=perna)


@when(parsers.parse('consulto o previsão × realizado do ano "{ano}"'))
def consulta_ano_texto(client, contexto, ano):
    _consultar(client, contexto, ano)


@when(parsers.parse('consulto o previsão × realizado de {ano:d} com o id de cenário "{ids}"'))
def consulta_ids(client, contexto, ano, ids):
    _consultar(client, contexto, ano, ids=ids)


@then(parsers.parse('a linha da rubrica "{num}" tem a descrição "{descricao}"'))
def descricao(contexto, num, descricao):
    assert _linha(contexto, num)["descricao"] == descricao


@then(parsers.parse('o aviso de ressalva da versão "{nome}" aparece uma vez'))
def ressalva_uma_vez(contexto, nome):
    avisos = [a for a in _dados(contexto)["avisos"] if a.startswith(f'Versão "{nome}" publicada com ressalva')]
    assert len(avisos) == 1, avisos


@then(parsers.parse("o ano de {ano:d} não tem mês encerrado"))
def sem_mes_encerrado(contexto, ano):
    usado = next(u for u in _dados(contexto)["anos_usados"] if u["ano"] == ano)
    assert (usado["realizado_ate"], usado["meses_abertos"]) == (None, "jan–dez")


@then(parsers.parse('o relatório responde com o cenário "{nome}"'))
def responde_cenario(contexto, nome):
    assert [c["nom_cenario"] for c in _dados(contexto)["cenarios"]] == [nome]
