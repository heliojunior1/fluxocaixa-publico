"""Steps BDD — ciclo de vida do cadastro de mapeamento (automacao-lancamentos R41–R45).

Change ciclo-de-vida-do-cadastro-de-mapeamento. Ilha 2231, sistemas
SIS19/SIS19B, ramo 1.79. Massa fictícia.
"""
import html as html_mod
import json
import re
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import CONFIG_FAKE_VALIDO, garantir_conector_fake, garantir_sistema_origem
from .conftest_regra import garantir_termos_padrao, sistema_por_sigla

scenarios("../automacao-lancamentos/ciclo_de_vida_mapeamento.feature")

ANO = 2231
SISTEMAS = ("SIS19", "SIS19B")
LAYOUT = {"campos": [{"caminho": "d", "destino": "dat_saldo"},
                     {"caminho": "v", "destino": "val_saldo"}],
          "capturar_atributos": True}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        EtlStaging,
        ClassificacaoRodada,
        FonteExtracao,
        RegraClassificacao,
        Movimento,
        Classificacao,
        Qualificador,
        SistemaExterno,
    )

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_qualificador.like("1.79%"),
                                      Qualificador.num_ano_exercicio == ANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    for sistema in SistemaExterno.query.filter(SistemaExterno.txt_sigla.in_(SISTEMAS)).all():
        for m in Classificacao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            ClassificacaoRodada.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            sessao.delete(m)
        for fonte in FonteExtracao.query.filter_by(seq_sistema_origem=sistema.seq_sistema_origem).all():
            EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico

    ExercicioHistorico.query.filter(ExercicioHistorico.num_ano_exercicio == ANO).delete(
        synchronize_session=False)
    Exercicio.query.filter(Exercicio.num_ano_exercicio == ANO).delete(
        synchronize_session=False)
    for sistema in SistemaExterno.query.filter(SistemaExterno.txt_sigla.in_(SISTEMAS)).all():
        sistema.ind_status = 'A'
    sessao.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


def _rubrica(codigo):
    from . import apoio_exercicio as apoio

    return apoio.rubrica(codigo, ANO)


def _mapeamento(contexto, chave="principal"):
    from fluxocaixa.models import Classificacao

    _db().session.expire_all()
    return Classificacao.query.get(contexto[chave])


def _itens_como_dados(m, **por_codigo):
    dados = []
    for i in sorted(m.itens, key=lambda i: i.seq_item_mapeamento):
        item = {"seq_item_mapeamento": i.seq_item_mapeamento,
                "seq_qualificador": i.seq_qualificador, "txt_regra": i.txt_regra,
                "ind_inversao_sinal": i.ind_inversao_sinal, "ind_status": i.ind_status}
        item.update(por_codigo.get(i.qualificador.num_qualificador, {}))
        dados.append(item)
    return dados


def _post_alteracao(contexto, itens, dsc=None, **extra):
    m = _mapeamento(contexto)
    dados = {"seq_sistema_origem": str(m.seq_sistema_origem),
             "num_ano_exercicio": str(m.num_ano_exercicio),
             "dsc_mapeamento": dsc or m.dsc_mapeamento,
             "itens_raw": json.dumps(itens), **extra}
    contexto["postados"] = len(itens)
    contexto["resp"] = contexto["cliente"].post(f"/mapeamentos/salvar/{m.seq_mapeamento}",
                                                data=dados)


def _mensagem(contexto):
    """Texto da próxima página (flash) ou da própria resposta."""
    resp = contexto["resp"]
    if resp.status_code in (302, 303):
        resp = contexto["cliente"].get(resp.headers["location"])
    return html_mod.unescape(resp.text)


# --- Dado -----------------------------------------------------------------------

@given("que estou autenticado como administrador na tela de mapeamentos")
def admin(app, client, contexto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    client.headers.update({"Accept": "text/html"})
    client.follow_redirects = False
    contexto["cliente"] = client


@given(parsers.parse('um mapeamento de {ano:d} do "{sigla}" com os itens "{c1}" "{r1}" e "{c2}" "{r2}" processado com {n:d} lançamentos'))
def mapeamento_processado(contexto, ano, sigla, c1, r1, c2, r2, n):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.mapeamento_service import criar_mapeamento
    from fluxocaixa.services.processamento_service import processar_mapeamento

    from ..conftest_extracao import fonte_por_nome

    garantir_termos_padrao()
    garantir_conector_fake()
    garantir_sistema_origem(sigla)
    nome = f"Fonte {sigla} BDD19"
    fonte = fonte_por_nome(nome) or criar_fonte(
        nom_fonte=nome, cod_tipo_conector="FAKE", sigla_sistema=sigla,
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout=LAYOUT, cod_destino="LANCAMENTO")
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ano, 6, 1),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ano, 6, 1), dat_janela_fim=date(ano, 6, 1))
    _db().session.add(execucao)
    _db().session.flush()
    for natureza in ("11", "22"):
        _db().session.add(EtlStaging(
            seq_fonte_extracao=fonte.seq_fonte_extracao,
            seq_execucao_extracao=execucao.seq_execucao_extracao,
            num_ano_exercicio=ano, dat_referencia=date(ano, 6, 1),
            val_referencia=Decimal("10.00"), json_atributos={"natureza": natureza},
            ind_status_processamento='0'))
    _db().session.commit()
    m = criar_mapeamento(
        num_ano_exercicio=ano, seq_sistema_origem=sistema_por_sigla(sigla).seq_sistema_origem,
        dsc_mapeamento=f"BDD19 {sigla} {ano}",
        itens=[{"seq_qualificador": _rubrica(c1).seq_qualificador, "txt_regra": r1},
               {"seq_qualificador": _rubrica(c2).seq_qualificador, "txt_regra": r2}])
    contexto["principal"] = m.seq_mapeamento
    assert processar_mapeamento(m.seq_mapeamento).qtd_lancamentos_gerados == n


@given(parsers.parse('um mapeamento vazio de {ano:d} do "{sigla}"'))
def vazio(contexto, ano, sigla):
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    m = criar_mapeamento(num_ano_exercicio=ano,
                         seq_sistema_origem=sistema_por_sigla(sigla).seq_sistema_origem,
                         dsc_mapeamento=f"BDD19 vazio {sigla}", itens=[])
    contexto["vazio"] = m.seq_mapeamento


@given(parsers.parse("o mapeamento de {ano:d} inativado"))
def inativado(contexto, ano):
    from fluxocaixa.services.mapeamento_service import inativar_mapeamento

    inativar_mapeamento(contexto["principal"], confirmado=True)


@given(parsers.parse('o item "{codigo}" inativado'))
def item_inativado(contexto, codigo):
    from fluxocaixa.services.mapeamento_service import alterar_mapeamento

    m = _mapeamento(contexto)
    alterar_mapeamento(m.seq_mapeamento, m.num_ano_exercicio, m.seq_sistema_origem,
                       m.dsc_mapeamento, _itens_como_dados(m, **{codigo: {"ind_status": "I"}}),
                       confirmado_itens=True)


@given(parsers.parse('a folha "{codigo}" com um lançamento manual ativo em {ano:d}'))
def folha_com_manual(codigo, ano):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import ORIGEM_MANUAL, resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=date(ano, 3, 1), seq_qualificador=_rubrica(codigo).seq_qualificador,
        val_lancamento=Decimal("1.00"), cod_tipo_lancamento='C', ind_status='A',
        cod_origem_lancamento=resolver_origem(ORIGEM_MANUAL).cod_origem_lancamento,
        cod_pessoa_inclusao=1))
    _db().session.commit()


@given(parsers.parse('a folha "{codigo}" sem lançamento'))
def folha(codigo):
    _rubrica(codigo)


# --- Quando ---------------------------------------------------------------------

@when(parsers.parse("abro a prévia de inativação do mapeamento de {ano:d}"))
def previa(contexto, ano):
    contexto["html"] = html_mod.unescape(
        contexto["cliente"].get(f"/mapeamentos?inativar={contexto['principal']}").text)


@when(parsers.parse("inativo o mapeamento de {ano:d} sem confirmar"))
def inativa_sem(contexto, ano):
    contexto["resp"] = contexto["cliente"].post(f"/mapeamentos/inativar/{contexto['principal']}")


@when(parsers.parse("inativo o mapeamento de {ano:d} confirmando"))
def inativa_com(contexto, ano):
    contexto["resp"] = contexto["cliente"].post(f"/mapeamentos/inativar/{contexto['principal']}",
                                                data={"confirmado": "true"})


@when("inativo o mapeamento vazio sem confirmar")
def inativa_vazio(contexto):
    contexto["resp"] = contexto["cliente"].post(f"/mapeamentos/inativar/{contexto['vazio']}")


@when(parsers.parse("reativo o mapeamento de {ano:d}"))
def reativa(contexto, ano):
    contexto["resp"] = contexto["cliente"].post(f"/mapeamentos/reativar/{contexto['principal']}")


@when(parsers.parse('reativo pela edição o item "{codigo}"'))
def reativa_item(contexto, codigo):
    m = _mapeamento(contexto)
    _post_alteracao(contexto, _itens_como_dados(m, **{codigo: {"ind_status": "A"}}))
    assert contexto["resp"].status_code in (302, 303), contexto["resp"].text[:500]


@when(parsers.parse('retiro pela tela o item "{codigo}" sem confirmar'))
def retira_sem(contexto, codigo):
    m = _mapeamento(contexto)
    _post_alteracao(contexto, [i for i in _itens_como_dados(m)
                               if i["seq_qualificador"] != _rubrica(codigo).seq_qualificador])


@when(parsers.parse('retiro pela tela o item "{codigo}" confirmando'))
def retira_com(contexto, codigo):
    m = _mapeamento(contexto)
    _post_alteracao(contexto, [i for i in _itens_como_dados(m)
                               if i["seq_qualificador"] != _rubrica(codigo).seq_qualificador],
                    confirmado_itens="true")


@when(parsers.parse('incluo pela edição um item novo para "{codigo}"'))
def inclui_novo(contexto, codigo):
    m = _mapeamento(contexto)
    itens = _itens_como_dados(m) + [{"seq_qualificador": _rubrica(codigo).seq_qualificador,
                                     "txt_regra": "Natureza começa com '9'"}]
    _post_alteracao(contexto, itens, confirmado="true")


@when(parsers.parse('altero a descrição do mapeamento de {ano:d} para "{dsc}"'))
def altera_descricao(contexto, ano, dsc):
    m = _mapeamento(contexto)
    _post_alteracao(contexto, _itens_como_dados(m), dsc=dsc)


@when(parsers.parse("abro o formulário de edição do mapeamento de {ano:d}"))
def abre_form(contexto, ano):
    contexto["html"] = contexto["cliente"].get(f"/mapeamentos/form/{contexto['principal']}").text


# --- Então ----------------------------------------------------------------------

@then(parsers.parse('a prévia diz "{texto}"'))
def previa_diz(contexto, texto):
    assert texto in contexto["html"]


@then(parsers.parse('recebo a mensagem "{texto}"'))
def mensagem(contexto, texto):
    assert texto in _mensagem(contexto)


@then(parsers.parse('a tela mostra "{texto}"'))
def tela_mostra(contexto, texto):
    assert texto in _mensagem(contexto)


@then(parsers.parse("o mapeamento de {ano:d} está inativo com {n:d} item ativo"))
def inativo_itens(contexto, ano, n):
    m = _mapeamento(contexto)
    assert m.ind_status == 'I'
    assert len([i for i in m.itens if i.ind_status == 'A']) == n


@then(parsers.parse("o mapeamento de {ano:d} está ativo com {n:d} item ativo"))
def ativo_itens(contexto, ano, n):
    m = _mapeamento(contexto)
    assert m.ind_status == 'A'
    assert len([i for i in m.itens if i.ind_status == 'A']) == n


@then("o mapeamento vazio está inativo")
def vazio_inativo(contexto):
    assert _mapeamento(contexto, "vazio").ind_status == 'I'


def _item(contexto, codigo):
    m = _mapeamento(contexto)
    return next(i for i in m.itens if i.qualificador.num_qualificador == codigo)


@then(parsers.parse('o item "{codigo}" está sujo'))
def sujo(contexto, codigo):
    assert _item(contexto, codigo).dat_ultima_execucao is None


@then(parsers.parse('a tela pede a confirmação "{texto}"'))
def pede(contexto, texto):
    resp = contexto["resp"]
    assert resp.status_code == 200, (resp.status_code, resp.headers.get("location"))
    html = html_mod.unescape(resp.text)
    assert 'data-testid="confirmar-inativar-itens"' in html and texto in html
    estado = re.search(r'<script type="application/json" id="regras-estado">(.*?)</script>',
                       resp.text, re.S)
    assert len(json.loads(estado.group(1))) == contexto["postados"]  # formulário como enviado


@then(parsers.parse('o item "{codigo}" continua ativo'))
def continua_ativo(contexto, codigo):
    assert _item(contexto, codigo).ind_status == 'A'


@then(parsers.parse('o item "{codigo}" está inativo'))
def item_inativo(contexto, codigo):
    assert contexto["resp"].status_code in (302, 303), contexto["resp"].text[:500]
    assert _item(contexto, codigo).ind_status == 'I'


@then(parsers.parse('o mapeamento de {ano:d} está inativo com a descrição "{dsc}"'))
def inativo_descricao(contexto, ano, dsc):
    assert contexto["resp"].status_code in (302, 303), contexto["resp"].text[:500]
    m = _mapeamento(contexto)
    assert m.ind_status == 'I' and m.dsc_mapeamento == dsc


def _combo(contexto):
    casado = re.search(r"const QUALIF_ROTULO = \{(.*?)\};", contexto["html"], re.S)
    assert casado, "combo de qualificadores não encontrado"
    return [json.loads(r) for r in re.findall(r'\d+: ("(?:[^"\\]|\\.)*"),', casado.group(1))]


@then(parsers.parse('o combo oferece "{c1}" e "{c2}"'))
def combo_oferece(contexto, c1, c2):
    rotulos = " | ".join(_combo(contexto))
    assert c1 in rotulos and c2 in rotulos, rotulos


@then(parsers.parse('o combo não oferece "{codigo}"'))
def combo_nao(contexto, codigo):
    assert not any(r.startswith(codigo + " ") for r in _combo(contexto)), list(_combo(contexto))


# --- cenários da revisão ----------------------------------------------------------

def _troca(contexto, velho, novo, regra, **extra):
    m = _mapeamento(contexto)
    itens = _itens_como_dados(m, **{velho: {"seq_qualificador": _rubrica(novo).seq_qualificador,
                                            "txt_regra": regra}})
    contexto["ultimo"] = itens
    _post_alteracao(contexto, itens, **extra)


@when(parsers.parse('troco pela tela o item "{velho}" para "{novo}" com a regra "{regra}" sem confirmar'))
def troca_sem(contexto, velho, novo, regra):
    _troca(contexto, velho, novo, regra)


@then("a tela pede a confirmação da sobreposição")
def pede_sobreposicao(contexto):
    resp = contexto["resp"]
    assert resp.status_code == 200 and 'data-testid="confirmar-sobreposicao"' in resp.text


@when("reenvio confirmando a sobreposição")
def reenvia_sobreposicao(contexto):
    _post_alteracao(contexto, contexto["ultimo"], confirmado="true")


@then("a tela pede a confirmação dos itens mantendo a da sobreposição")
def pede_itens(contexto):
    resp = contexto["resp"]
    assert resp.status_code == 200 and 'data-testid="confirmar-inativar-itens"' in resp.text
    assert 'id="campo-confirmado" value="true"' in resp.text


@when("reenvio com as duas confirmações")
def reenvia_tudo(contexto):
    _post_alteracao(contexto, contexto["ultimo"], confirmado="true", confirmado_itens="true")


@then(parsers.parse('o item do qualificador "{codigo}" está ativo'))
def item_ativo(contexto, codigo):
    assert contexto["resp"].status_code in (302, 303), contexto["resp"].text[:300]
    assert _item(contexto, codigo).ind_status == 'A'


@given(parsers.parse('o qualificador "{codigo}" inativado'))
def qualificador_inativado(codigo):
    q = _rubrica(codigo)
    q.ind_status = 'I'
    _db().session.commit()


@then(parsers.parse('o combo oferece "{codigo}" marcado como inativo'))
def combo_inativo(contexto, codigo):
    assert any(r.startswith(codigo + " ") and r.endswith("(inativo)") for r in _combo(contexto))


@when(parsers.parse('troco o qualificador do item inativo "{velho}" para "{novo}" mantendo-o inativo'))
def troca_inativo(contexto, velho, novo):
    from fluxocaixa.models import Qualificador

    m = _mapeamento(contexto)
    alvo = Qualificador.query.filter_by(num_qualificador=novo, num_ano_exercicio=ANO,
                                        ind_status='A').first()
    _post_alteracao(contexto, _itens_como_dados(m, **{velho: {"seq_qualificador": alvo.seq_qualificador}}))


@when(parsers.parse('reenvio o item "{codigo}" sem identificador com a mesma regra'))
def reenvia_sem_id(contexto, codigo):
    m = _mapeamento(contexto)
    itens = _itens_como_dados(m)
    for item in itens:
        if item["seq_qualificador"] == _rubrica(codigo).seq_qualificador:
            del item["seq_item_mapeamento"]
    _post_alteracao(contexto, itens)


@then(parsers.parse("o mapeamento de {ano:d} tem {n:d} itens, todos ativos"))
def itens_todos(contexto, ano, n):
    assert contexto["resp"].status_code in (302, 303), contexto["resp"].text[:300]
    m = _mapeamento(contexto)
    assert len(m.itens) == n and all(i.ind_status == 'A' for i in m.itens)


@given(parsers.parse('o sistema "{sigla}" inativado'))
def sistema_inativado(sigla):
    sistema_por_sigla(sigla).ind_status = 'I'
    _db().session.commit()


@given(parsers.parse('o sistema "{sigla}" reativado'))
def sistema_reativado(sigla):
    from fluxocaixa.models import SistemaExterno

    SistemaExterno.query.filter_by(txt_sigla=sigla).first().ind_status = 'A'
    _db().session.commit()


@given(parsers.parse("o exercício {ano:d} fechado"))
def fechado(ano):
    from fluxocaixa.services.exercicio_service import fechar_exercicio

    fechar_exercicio(ano, "Encerramento BDD19", confirmado=True, user_id=1)


@then("a prévia não aparece")
def sem_previa(contexto):
    assert 'data-testid="faixa-inativar"' not in contexto["html"]


@when(parsers.parse('inativo pela tela o item "{codigo}" sem confirmar'))
def inativa_item(contexto, codigo):
    m = _mapeamento(contexto)
    _post_alteracao(contexto, _itens_como_dados(m, **{codigo: {"ind_status": "I"}}))


@given(parsers.parse('os lançamentos automáticos do qualificador "{codigo}" inativados'))
def automaticos_inativados(codigo):
    from fluxocaixa.models import Movimento

    for lancamento in Movimento.query.filter_by(seq_qualificador=_rubrica(codigo).seq_qualificador).all():
        lancamento.ind_status = 'I'
    _db().session.commit()


@then(parsers.parse("o formulário abre com os {n:d} itens inativos"))
def form_inativo(contexto, n):
    estado = re.search(r'<script type="application/json" id="regras-estado">(.*?)</script>',
                       contexto["html"], re.S)
    itens = json.loads(estado.group(1))
    assert len(itens) == n and all(i["ind_status"] == "I" for i in itens)


@when(parsers.parse("um usuário só de consulta reativa o mapeamento de {ano:d}"))
def consulta_reativa(app, contexto, ano):
    from fastapi.testclient import TestClient

    from ..conftest_permissoes import criar_usuario_com_perfil

    login, senha, _ = criar_usuario_com_perfil("CONSULTA")
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["resp"] = tc.post(f"/mapeamentos/reativar/{contexto['principal']}")


@then("a reativação é recusada por permissão")
def recusa_permissao(contexto):
    assert contexto["resp"].status_code in (302, 303, 403)
    assert _mapeamento(contexto).ind_status == 'I'


@given(parsers.parse('a folha "{codigo}" com um lançamento manual inativo em {ano:d}'))
def folha_manual_inativo(codigo, ano):
    from fluxocaixa.models import Movimento
    from fluxocaixa.services.dominio_lancamento import ORIGEM_MANUAL, resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=date(ano, 3, 1), seq_qualificador=_rubrica(codigo).seq_qualificador,
        val_lancamento=Decimal("1.00"), cod_tipo_lancamento='C', ind_status='I',
        cod_origem_lancamento=resolver_origem(ORIGEM_MANUAL).cod_origem_lancamento,
        cod_pessoa_inclusao=1))
    _db().session.commit()


@when(parsers.parse('confiro o item "{codigo}" com outro item inativo de mesma regra'))
def confere_com_inativo(contexto, codigo):
    from fluxocaixa.services.regra.conferencia import conferir_regra

    m = _mapeamento(contexto)
    itens = [{"seq_qualificador": _rubrica(codigo).seq_qualificador,
              "txt_regra": "Natureza começa com '1'"},
             {"seq_qualificador": _rubrica("1.79.2").seq_qualificador,
              "txt_regra": "Natureza começa com '1'", "ind_status": "I"}]
    contexto["conferencia"] = conferir_regra(itens, 0, m.seq_sistema_origem, ANO, f"{ANO}-06")


@then("a conferência não aponta sobreposição")
def sem_sobreposicao(contexto):
    r = contexto["conferencia"]
    assert r["quantidade"] == 1 and r["sobreposicoes"] == [], r
