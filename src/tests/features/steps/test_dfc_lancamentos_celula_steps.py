"""Steps BDD — lançamentos da célula do DFC (relatorios R30).

Change detalhar-lancamentos-da-celula-do-dfc. Plano-ilha 2194 (ramo 1.70x);
termos com prefixo DFC94; staging da fonte "Fonte DFC94".
"""
import logging
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../relatorios/dfc_lancamentos_celula.feature")

ANO = 2194
SENTINELA = "CPF 123"


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import EtlStaging, Movimento, Qualificador, TermoRegra

    _db().session.rollback()
    quals = [q.seq_qualificador for q in Qualificador.query.filter(
        Qualificador.num_qualificador.like("1.70%"), Qualificador.num_ano_exercicio.in_([2193, ANO]))]
    if quals:
        stagings = [s for (s,) in _db().session.query(Movimento.seq_etl_staging).filter(
            Movimento.seq_qualificador.in_(quals), Movimento.seq_etl_staging.isnot(None))]
        Movimento.query.filter(Movimento.seq_qualificador.in_(quals)).delete(synchronize_session=False)
        if stagings:
            EtlStaging.query.filter(EtlStaging.seq_etl_staging.in_(stagings)).delete(synchronize_session=False)
        for seq in sorted(quals, reverse=True):  # filhos antes do pai
            Qualificador.query.filter_by(seq_qualificador=seq).delete()
    TermoRegra.query.filter(TermoRegra.nom_termo.like("DFC94%")).delete(synchronize_session=False)
    from fluxocaixa.models import SimuladorCenario

    SimuladorCenario.query.filter_by(nom_cenario="CEN_DFC94").delete()
    _db().session.commit()


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    _limpar()
    yield
    _limpar()


@pytest.fixture()
def contexto():
    return {}


def _qual(num, ano=ANO):
    from fluxocaixa.models import Qualificador

    return Qualificador.query.filter_by(num_qualificador=num, num_ano_exercicio=ano).one()


def _criar_qual(num, ano=ANO, pai=None):
    from fluxocaixa.models import Qualificador

    q = Qualificador(num_qualificador=num, dsc_qualificador=f"Rubrica {num}", num_ano_exercicio=ano,
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    _db().session.add(q)
    _db().session.commit()
    return q


@given(parsers.parse('o plano de 2194 com o pai "{pai}" e as folhas "{a}" e "{b}"'))
def plano(pai, a, b):
    p = _criar_qual(pai)
    _criar_qual(a, pai=p)
    _criar_qual(b, pai=p)


@given(parsers.parse('o qualificador "{num}" do plano de 2193'))
def outro_plano(num):
    _criar_qual(num, ano=2193)


def _lancar(num, valor, dia, tipo="entrada", staging=None):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import TIPO_ENTRADA, TIPO_SAIDA, resolver_origem, resolver_tipo

    lanc = Movimento(
        dat_lancamento=date.fromisoformat(dia), seq_qualificador=_qual(num).seq_qualificador,
        val_lancamento=Decimal(valor),
        cod_tipo_lancamento=resolver_tipo(TIPO_ENTRADA if tipo == "entrada" else TIPO_SAIDA).cod_tipo_lancamento,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status="A", seq_etl_staging=staging)
    _db().session.add(lanc)
    _db().session.commit()
    return lanc


@given(parsers.re(r'um lançamento (?P<inativo>inativo )?de (?P<tipo>entrada|saída) de "(?P<valor>[^"]+)" '
                  r'em "(?P<num>[^"]+)" no dia (?P<dia>\S+)$'))
def lancamento(tipo, valor, num, dia, inativo=None):
    lanc = _lancar(num, valor, dia, "entrada" if tipo == "entrada" else "saida")
    if inativo:
        lanc.ind_status = "I"
        _db().session.commit()


@given(parsers.re(r'um lançamento de entrada de "(?P<valor>[^"]+)" em "(?P<num>[^"]+)" no dia (?P<dia>\S+) '
                  r'vindo da staging com o documento "(?P<doc>[^"]+)" e os atributos ug "(?P<ug>[^"]+)" '
                  r'e obs "(?P<obs>[^"]+)"$'))
def lancamento_staging(contexto, valor, num, dia, doc, ug, obs):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao

    from .apoio_exercicio import fonte_lancamento
    from ..conftest_extracao import garantir_conector_fake

    def _escape(t):
        return t.encode().decode("unicode_escape")

    garantir_conector_fake()
    fonte = fonte_lancamento("Fonte DFC94", "SIS94")
    execucao = ExecucaoExtracao(seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ANO, 3, 1),
                                cod_disparo="MANUAL", cod_status="SUCESSO",
                                dat_janela_inicio=date(ANO, 3, 1), dat_janela_fim=date(ANO, 3, 1))
    _db().session.add(execucao)
    _db().session.flush()
    linha = EtlStaging(seq_fonte_extracao=fonte.seq_fonte_extracao,
                       seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=ANO,
                       dat_referencia=date.fromisoformat(dia), val_referencia=Decimal(valor),
                       cod_documento=_escape(doc), json_atributos={"ug": _escape(ug), "obs": _escape(obs)},
                       ind_status_processamento="1")
    _db().session.add(linha)
    _db().session.commit()
    contexto["lancamento_staging"] = _lancar(num, valor, dia, staging=linha.seq_etl_staging).seq_lancamento
    contexto["staging"] = linha.seq_etl_staging


@given(parsers.re(r'o termo "(?P<nome>[^"]+)" do atributo "(?P<campo>[^"]+)" (?P<exib>exibível|não exibível)$'))
def termo(nome, campo, exib):
    from fluxocaixa.services.termo_regra_service import criar_termo

    criar_termo(nome, "ATRIBUTO", campo, "TEXTO", exibivel=exib == "exibível")


def _abrir(contexto, num, dia=None, mes=None, pagina=0, tamanho=None, chave="celula"):
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_eventos

    extra = {} if tamanho is None else {"tamanho": tamanho}  # sem tamanho = o padrão do serviço
    contexto[chave] = get_dfc_eventos(_qual(num).seq_qualificador, dia=dia, mes=mes,
                                      pagina=pagina, **extra)
    contexto["num"] = num


@when(parsers.parse('abro a célula de "{num}" no dia "{dia}"'))
def abrir_dia(contexto, num, dia, caplog):
    caplog.set_level(logging.DEBUG, logger="fluxocaixa")
    _abrir(contexto, num, dia=dia)


@when(parsers.parse('abro a célula de "{num}" no mês "{mes}"'))
def abrir_mes(contexto, num, mes):
    _abrir(contexto, num, mes=mes)


@when(parsers.parse('abro a célula de "{num}" no mês "{mes}" na página {p:d} com {t:d} por página'))
def abrir_pagina(contexto, num, mes, p, t):
    contexto["mes"] = mes
    _abrir(contexto, num, mes=mes, pagina=p, tamanho=t, chave="p0")


@when(parsers.parse("abro também a página {p:d} com {t:d} por página"))
def abrir_outra(contexto, p, t):
    _abrir(contexto, contexto["num"], mes=contexto["mes"], pagina=p, tamanho=t, chave="p1")


@when(parsers.parse('abro pela rota a célula de "{num}" com "{parametros}"'))
@when(parsers.parse('abro pela rota a célula de "{num}" com ""'))
def abrir_rota(contexto, client, num, parametros=""):
    url = f"/relatorios/dfc/eventos?seq={_qual(num, 2193 if num == '1.702' else ANO).seq_qualificador}"
    contexto["resp"] = client.get(url + (f"&{parametros}" if parametros else ""))


@when(parsers.parse('um usuário sem acesso ao DFC abre a célula de "{num}" no mês "{mes}"'))
def sem_permissao(contexto, app, num, mes):
    from fastapi.testclient import TestClient

    from ..conftest_permissoes import criar_usuario_com_perfil

    login, senha, _ = criar_usuario_com_perfil("EXTRACAO")
    cliente = TestClient(app, follow_redirects=False)
    assert cliente.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["resp"] = cliente.get(f"/relatorios/dfc/eventos?seq={_qual(num).seq_qualificador}&mes={mes}")


@when(parsers.parse("peço o detalhe do lançamento {seq:d}"))
def detalhe_inexistente(contexto, client, seq):
    contexto["resp"] = client.get(f"/relatorios/dfc/lancamentos/{seq}/detalhe")


@when("peço o detalhe do último lançamento da staging")
def detalhe_staging(contexto, client):
    contexto["resp"] = client.get(f"/relatorios/dfc/lancamentos/{contexto['lancamento_staging']}/detalhe")


@then(parsers.parse('a célula tem {n:d} lançamentos e total "{total}"'))
def total_celula(contexto, n, total):
    c = contexto["celula"]
    assert (c["total_linhas"], c["total"], len(c["eventos"])) == (n, Decimal(total), n)


@then(parsers.parse('os valores listados são "{valores}"'))
def valores(contexto, valores):
    assert [e["valor"] for e in contexto["celula"]["eventos"]] == [Decimal(v) for v in valores.split(", ")]


@then(parsers.parse('as duas páginas somam {n:d} linhas sem repetir e o total é "{total}" nas duas'))
def duas_paginas(contexto, n, total):
    p0, p1 = contexto["p0"], contexto["p1"]
    seqs = [e["seq_lancamento"] for e in p0["eventos"] + p1["eventos"]]
    assert len(seqs) == n and len(set(seqs)) == n
    assert (len(p0["eventos"]), len(p1["eventos"])) == (3, n - 3)
    assert p0["total"] == p1["total"] == Decimal(total)
    assert p0["total_linhas"] == p1["total_linhas"] == n


@then("as linhas seguem a ordem de data e de inclusão")
def ordem(contexto):
    eventos = contexto["p0"]["eventos"] + contexto["p1"]["eventos"]
    chaves = [(date.fromisoformat("-".join(reversed(e["data"].split("/")))), e["seq_lancamento"]) for e in eventos]
    assert chaves == sorted(chaves)


@then(parsers.parse('a rota recusa com 400 e a mensagem "{mensagem}"'))
def recusa_400(contexto, mensagem):
    resp = contexto["resp"]
    assert resp.status_code == 400, resp.text[:300]
    assert resp.json()["detail"] == mensagem


@then(parsers.parse("a rota recusa com {status:d}"))
def recusa(contexto, status):
    assert contexto["resp"].status_code == status


@then(parsers.parse('o lançamento traz o documento "{doc}" e a coluna "{rotulo}" com "{valor}"'))
def documento(contexto, doc, rotulo, valor):
    c = contexto["celula"]
    chave = next(col["chave"] for col in c["colunas_extras"] if col["rotulo"] == rotulo)
    ev = c["eventos"][0]
    assert (ev["documento"], ev["extras"][chave], ev["tem_detalhe"]) == (doc, valor, True)
    assert "DFC94 Observação" not in [col["rotulo"] for col in c["colunas_extras"]]


@then(parsers.parse('nenhum valor do atributo "{atributo}" aparece na resposta'))
def sem_obs(contexto, atributo):
    assert SENTINELA not in repr(contexto["celula"])


@then(parsers.parse('o detalhe do lançamento traz "{rotulo}" com "{valor}" e não traz "{outro}"'))
def detalhe(contexto, client, rotulo, valor, outro):
    resp = client.get(f"/relatorios/dfc/lancamentos/{contexto['lancamento_staging']}/detalhe")
    d = resp.json()
    assert resp.status_code == 200 and d["documento"] == "NE 0042"
    assert {a["rotulo"]: a["valor"] for a in d["atributos"]} == {rotulo: valor}
    assert outro not in resp.text and SENTINELA not in resp.text


@then("o texto livre do documento não foi para o log")
def sem_log(caplog):
    # só os logs da aplicação (o pytest-bdd registra o texto do próprio passo)
    texto = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("fluxocaixa"))
    assert SENTINELA not in texto and "UG<b>1" not in texto


@then("o lançamento não tem detalhe")
def sem_detalhe(contexto):
    eventos = contexto["celula"]["eventos"]
    assert eventos and not any(e["tem_detalhe"] for e in eventos)
    contexto["sem_staging"] = eventos[0]["seq_lancamento"]


@then(parsers.parse('pedir o detalhe dele responde 404 com "{mensagem}"'))
def detalhe_404(contexto, client, mensagem):
    resp = client.get(f"/relatorios/dfc/lancamentos/{contexto['sem_staging']}/detalhe")
    assert resp.status_code == 404 and resp.json()["detail"] == mensagem


@then(parsers.parse('a rota responde 404 com "{mensagem}"'))
def rota_404(contexto, mensagem):
    assert contexto["resp"].status_code == 404 and contexto["resp"].json()["detail"] == mensagem


@then(parsers.parse('o detalhe avisa "{mensagem}"'))
def detalhe_avisa(contexto, mensagem):
    d = contexto["resp"].json()
    assert contexto["resp"].status_code == 200 and d["mensagem"] == mensagem and d["atributos"] == []


@given(parsers.parse('seis termos exibíveis "DFC94 A" a "DFC94 F" do atributo "{campo}"'))
def seis_termos(campo):
    from fluxocaixa.services.termo_regra_service import criar_termo

    for letra in "FEDCBA":  # criados fora de ordem: a coluna segue a ordem alfabética
        criar_termo(f"DFC94 {letra}", "ATRIBUTO", campo, "TEXTO", exibivel=True)


@then(parsers.parse('as colunas extras são "{rotulos}"'))
def colunas_extras(contexto, rotulos):
    assert [c["rotulo"] for c in contexto["celula"]["colunas_extras"]] == rotulos.split(", ")


@then(parsers.parse("o detalhe do último lançamento da staging traz {n:d} atributos"))
def detalhe_n(contexto, client, n):
    resp = client.get(f"/relatorios/dfc/lancamentos/{contexto['lancamento_staging']}/detalhe")
    assert len(resp.json()["atributos"]) == n


@then(parsers.parse("o tamanho da página é {n:d}"))
def tamanho(contexto, n):
    assert contexto["celula"]["tamanho"] == n


@then(parsers.re(r'a rota responde 200 com (?P<n>\d+) lançamentos(?: e total "(?P<total>[^"]+)")?$'))
def rota_200(contexto, n, total):
    resp = contexto["resp"]
    assert resp.status_code == 200, resp.text[:300]
    d = resp.json()
    assert d["total_linhas"] == int(n) and len(d["eventos"]) == int(n)
    if total:
        assert Decimal(str(d["total"])) == Decimal(total)


@when(parsers.parse('abro pela rota a célula de seq {seq:d} com "{parametros}"'))
def abrir_rota_seq(contexto, client, seq, parametros):
    contexto["resp"] = client.get(f"/relatorios/dfc/eventos?seq={seq}&{parametros}")


@then(parsers.parse('as datas listadas são "{datas}"'))
def datas(contexto, datas):
    assert [e["data"] for e in contexto["celula"]["eventos"]] == datas.split(", ")


@given(parsers.parse('o termo "{nome}" é inativado'))
def inativar_termo(nome):
    from fluxocaixa.models import TermoRegra
    from fluxocaixa.services.termo_regra_service import inativar_termo as inativar

    inativar(TermoRegra.query.filter_by(nom_termo=nome, ind_status="A").one().seq_termo_regra)


@then('as colunas extras são ""')
def sem_colunas(contexto):
    assert contexto["celula"]["colunas_extras"] == []


@given("um cenário qualquer para a célula")
def cenario(contexto):
    from fluxocaixa.models import SimuladorCenario

    c = SimuladorCenario(nom_cenario="CEN_DFC94", dsc_cenario="célula", ano_base=ANO, num_periodos=12,
                         cod_periodicidade="MENSAL", ind_status="A")
    _db().session.add(c)
    _db().session.commit()
    contexto["cenario"] = c.seq_simulador_cenario


@given(parsers.parse("hoje é {dia} na célula"))
def hoje(relogio_fixo, dia):
    from datetime import datetime, timezone

    d, m, a = dia.split("/")
    relogio_fixo(datetime(int(a), int(m), int(d), 15, 0, tzinfo=timezone.utc))


@when(parsers.parse('abro a célula projetada de "{num}" no mês "{mes}"'))
def abrir_projetada(contexto, num, mes):
    from fluxocaixa.services.relatorio.dfc_service import get_dfc_eventos

    contexto["celula"] = get_dfc_eventos(_qual(num).seq_qualificador, mes=mes, estrategia="projetado",
                                         cenario_id=contexto["cenario"])


@given("a linha de staging desse lançamento foi removida")
def staging_removida(contexto):
    from fluxocaixa.models import EtlStaging

    EtlStaging.query.filter_by(seq_etl_staging=contexto["staging"]).delete()
    _db().session.commit()


@given("esse lançamento foi inativado")
def inativado(contexto):
    from fluxocaixa.models import Movimento

    Movimento.query.get(contexto["lancamento_staging"]).ind_status = "I"
    _db().session.commit()


@when("um usuário sem acesso ao DFC pede o detalhe do último lançamento da staging")
def detalhe_sem_permissao(contexto, app):
    from fastapi.testclient import TestClient

    from ..conftest_permissoes import criar_usuario_com_perfil

    login, senha, _ = criar_usuario_com_perfil("EXTRACAO")
    cliente = TestClient(app, follow_redirects=False)
    assert cliente.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["resp"] = cliente.get(f"/relatorios/dfc/lancamentos/{contexto['lancamento_staging']}/detalhe")



@then("a célula traz só o item informativo da projeção")
def item_informativo(contexto):
    c = contexto["celula"]
    assert c["total_linhas"] == 1 and len(c["eventos"]) == 1
    assert c["eventos"][0]["descricao"].startswith("Projeção do cenário")



@then(parsers.parse("a rota responde 200 com {n:d} lançamentos e tamanho {t:d}"))
def rota_tamanho(contexto, n, t):
    d = contexto["resp"].json()
    assert contexto["resp"].status_code == 200 and d["total_linhas"] == n and d["tamanho"] == t
