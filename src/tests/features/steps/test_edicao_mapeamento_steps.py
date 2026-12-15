"""Steps BDD — edição de mapeamento (automacao-lancamentos R11 e R22).

Change: corrigir-permissao-e-exercicio-na-edicao-de-mapeamento. Ilhas
2151/2152, sistemas SIS51/SIS51B, folha 1.951.1. As requisições não pedem HTML:
erro de negócio volta como 400 JSON e falta de permissão como 403, sem o
redirect com flash da tela.
"""
import json
import re

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from ..conftest_extracao import garantir_sistema_origem
from ..conftest_permissoes import criar_usuario_com_perfil

scenarios("../automacao-lancamentos/edicao_mapeamento.feature")

ANOS = (2151, 2152)
SISTEMAS = ("SIS51", "SIS51B")
FOLHA = "1.951.1"
DESCRICAO = "Mapeamento BDD51"


@pytest.fixture()
def contexto():
    return {}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar_perfis_de_teste():
    """Perfis e usuários criados pelos cenários saem junto: perfil de teste
    ativo esquecido quebra quem confere "admin vinculado a todos os perfis"."""
    from fluxocaixa.models import Perfil, PerfilPermissao, Usuario, UsuarioPerfil

    sessao = _db().session
    for perfil in Perfil.query.filter(Perfil.cod_perfil.like("BDD51_%")).all():
        for vinculo in UsuarioPerfil.query.filter_by(seq_perfil=perfil.seq_perfil).all():
            usuario = sessao.get(Usuario, vinculo.seq_usuario)
            sessao.delete(vinculo)
            sessao.flush()
            if usuario is not None and usuario.nom_usuario.startswith("teste_bdd51_"):
                UsuarioPerfil.query.filter_by(seq_usuario=usuario.seq_usuario).delete()
                sessao.delete(usuario)
        PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
        sessao.delete(perfil)
    sessao.flush()


def _limpar():
    from fluxocaixa.models import RegraClassificacao, Classificacao, Qualificador, SistemaExterno

    sessao = _db().session
    sessao.rollback()
    _limpar_perfis_de_teste()
    sistemas = [s.seq_sistema_origem for s in SistemaExterno.query.filter(
        SistemaExterno.txt_sigla.in_(SISTEMAS)).all()]
    for m in Classificacao.query.filter(Classificacao.seq_sistema_origem.in_(sistemas)).all():
        RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        sessao.delete(m)
    for s in SistemaExterno.query.filter(SistemaExterno.txt_sigla.in_(SISTEMAS)).all():
        s.ind_status = "A"
    sessao.flush()
    quals = Qualificador.query.filter(
        Qualificador.num_qualificador.like("1.951%")).all()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


def _rubrica(codigo, ano):
    from fluxocaixa.models import Qualificador

    pai = None
    if codigo.count(".") > 1:
        pai = Qualificador.query.filter_by(
            num_qualificador=codigo.rsplit(".", 1)[0], num_ano_exercicio=ano,
            ind_status="A").first() or _rubrica(codigo.rsplit(".", 1)[0], ano)
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BDD51 {codigo}",
                     num_ano_exercicio=ano, ind_status="A",
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    _db().session.add(q)
    _db().session.commit()
    return q


def _sistema(sigla):
    from fluxocaixa.models import SistemaExterno

    garantir_sistema_origem(sigla)
    return SistemaExterno.query.filter_by(txt_sigla=sigla).first()


def _mapeamento(contexto):
    from fluxocaixa.models import Classificacao

    _db().session.expire_all()
    return _db().session.get(Classificacao, contexto["seq_mapeamento"])


def _perfil_com(permissoes: list[str]) -> str:
    """Perfil de teste com exatamente estas permissões (+ o painel, de onde o
    cliente de teste lê o token CSRF)."""
    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao

    cod = "BDD51_" + "_".join(p.split(".")[-1] for p in permissoes)
    sessao = _db().session
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil de teste BDD51", ind_status="A")
        sessao.add(perfil)
        sessao.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    for cod_permissao in set(permissoes) | {"dashboard.exibir"}:
        permissao = Permissao.query.filter_by(cod_permissao=cod_permissao).first()
        assert permissao is not None, cod_permissao
        sessao.add(PerfilPermissao(seq_perfil=perfil.seq_perfil,
                                   seq_permissao=permissao.seq_permissao))
    sessao.commit()
    return cod


def _cliente_com_perfil(app, cod_perfil):
    from fastapi.testclient import TestClient

    login, senha, _ = criar_usuario_com_perfil(cod_perfil)
    tc = TestClient(app, follow_redirects=False)
    resp = tc.post("/login", data={"usuario": login, "senha": senha})
    assert resp.status_code in (302, 303), f"login do perfil {cod_perfil} falhou"
    return tc


def _formulario(contexto, *, ano=None, sigla=None, descricao=None, com_seq=True):
    m = _mapeamento(contexto)
    itens = [{"seq_item_mapeamento": i.seq_item_mapeamento,
              "seq_qualificador": i.seq_qualificador,
              "txt_regra": i.txt_regra,
              "ind_inversao_sinal": i.ind_inversao_sinal}
             for i in m.itens if i.ind_status == "A"]
    dados = {
        "num_ano_exercicio": str(ano or m.num_ano_exercicio),
        "seq_sistema_origem": str(_sistema(sigla).seq_sistema_origem if sigla
                                  else m.seq_sistema_origem),
        "dsc_mapeamento": descricao if descricao is not None else m.dsc_mapeamento,
        "itens_raw": json.dumps(itens),
    }
    if com_seq:
        dados["seq_mapeamento"] = str(m.seq_mapeamento)
    return dados


def _alterar(navegador, contexto, **campos):
    dados = _formulario(contexto, **campos)
    contexto["resp"] = navegador.post(
        f"/mapeamentos/salvar/{contexto['seq_mapeamento']}", data=dados)


# ------------------------------------------------------------------ Dado


@given(parsers.parse(
    'um mapeamento ativo do exercício {ano:d} para o sistema "{sigla}" com um item na folha "{folha}"'))
def mapeamento_existente(app, contexto, ano, sigla, folha):
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from .conftest_regra import garantir_termos_padrao

    garantir_termos_padrao()
    folha_ = _rubrica(folha, ano)
    m = criar_mapeamento(
        num_ano_exercicio=ano, seq_sistema_origem=_sistema(sigla).seq_sistema_origem,
        dsc_mapeamento=DESCRICAO,
        itens=[{"seq_qualificador": folha_.seq_qualificador,
                "txt_regra": "Unidade Gestora = '999051'"}])
    contexto["seq_mapeamento"] = m.seq_mapeamento
    contexto["seq_folha"] = folha_.seq_qualificador


@given(parsers.parse('um usuário com as permissões "{permissoes}"'), target_fixture="navegador")
def usuario_com_permissoes(app, permissoes):
    return _cliente_com_perfil(app, _perfil_com(permissoes.split(",")))


@given("que estou autenticado como administrador", target_fixture="navegador")
def autenticado_admin(client):
    return client


@given(parsers.parse('a folha "{folha}" no plano do exercício corrente'))
def folha_no_corrente(app, contexto, folha):
    from tests import tempo

    contexto["seq_folha_corrente"] = _rubrica(folha, tempo.hoje().year).seq_qualificador


@given(parsers.parse('o sistema de origem "{sigla}" inativado'))
def sistema_inativado(app, sigla):
    s = _sistema(sigla)
    s.ind_status = "I"
    _db().session.commit()


@given(parsers.parse('um sistema de origem "{sigla}" cadastrado'))
def sistema_cadastrado(app, sigla):
    _sistema(sigla)


# ---------------------------------------------------------------- Quando


@when(parsers.parse('altero a descrição do mapeamento para "{descricao}" e salvo'))
def altera_descricao(navegador, contexto, descricao):
    _alterar(navegador, contexto, descricao=descricao)


@when(parsers.parse('envio pela rota de inclusão a alteração da descrição para "{descricao}"'))
def altera_pela_inclusao(navegador, contexto, descricao):
    dados = _formulario(contexto, descricao=descricao)
    contexto["resp"] = navegador.post("/mapeamentos/salvar", data=dados)


@when(parsers.parse('envio um mapeamento novo do exercício {ano:d} para o sistema "{sigla}"'))
def envia_novo(navegador, contexto, ano, sigla):
    dados = {
        "num_ano_exercicio": str(ano),
        "seq_sistema_origem": str(_sistema(sigla).seq_sistema_origem),
        "dsc_mapeamento": "Mapeamento BDD51 novo",
        "itens_raw": json.dumps([{"seq_qualificador": contexto["seq_folha"],
                                  "txt_regra": "Unidade Gestora = '999051'"}]),
    }
    contexto["resp"] = navegador.post("/mapeamentos/salvar", data=dados)


@when(parsers.parse("envio a alteração do mapeamento com o exercício {ano:d}"))
def altera_exercicio(navegador, contexto, ano):
    _alterar(navegador, contexto, ano=ano)


@when(parsers.parse('envio a alteração do mapeamento com o sistema "{sigla}"'))
def altera_sistema(navegador, contexto, sigla):
    _alterar(navegador, contexto, sigla=sigla)


@when("abro a edição do mapeamento")
def abre_edicao(navegador, contexto):
    resp = navegador.get(f"/mapeamentos/form/{contexto['seq_mapeamento']}")
    assert resp.status_code == 200, resp.text[:300]
    contexto["html"] = resp.text


# ------------------------------------------------------------------ Então


@then("a gravação é aceita")
def gravacao_aceita(contexto):
    assert contexto["resp"].status_code == 303, contexto["resp"].text[:300]


@then("a gravação é recusada por falta de permissão")
def recusada_permissao(contexto):
    assert contexto["resp"].status_code == 403, contexto["resp"].status_code


@then("a gravação é recusada")
def recusada(contexto):
    assert contexto["resp"].status_code in (400, 403), contexto["resp"].status_code


@then(parsers.parse('a gravação é recusada com mensagem contendo "{trecho}"'))
def recusada_com_mensagem(contexto, trecho):
    resp = contexto["resp"]
    assert resp.status_code == 400, resp.status_code
    assert trecho in resp.json()["detail"], resp.json()["detail"]


@then(parsers.parse('a descrição do mapeamento é "{descricao}"'))
def descricao_e(contexto, descricao):
    assert _mapeamento(contexto).dsc_mapeamento == descricao


@then(parsers.parse('o mapeamento continua no exercício {ano:d} e no sistema "{sigla}"'))
def mapeamento_intacto(contexto, ano, sigla):
    m = _mapeamento(contexto)
    assert m.num_ano_exercicio == ano
    assert m.seq_sistema_origem == _sistema(sigla).seq_sistema_origem


@then(parsers.parse(
    'a lista de qualificadores dos itens oferece a folha "{folha}" do exercício {ano:d}'))
def combo_do_exercicio(contexto, folha, ano):
    from fluxocaixa.models import Qualificador

    q = Qualificador.query.filter_by(num_qualificador=folha, num_ano_exercicio=ano,
                                     ind_status="A").first()
    achado = re.search(r"const QUALIF = (\[.*?\]);", contexto["html"], re.S)
    assert achado, "o formulário não expõe a lista de qualificadores"
    seqs = set(json.loads(achado.group(1)))
    assert q.seq_qualificador in seqs


@then(parsers.parse('a lista não oferece a folha "{folha}" do exercício corrente'))
def combo_sem_corrente(contexto, folha):
    achado = re.search(r"const QUALIF = (\[.*?\]);", contexto["html"], re.S)
    assert contexto["seq_folha_corrente"] not in set(json.loads(achado.group(1)))


@then(parsers.parse('o sistema de origem exibido é "{sigla}"'))
def sistema_exibido(contexto, sigla):
    select = re.search(r'<select[^>]*data-testid="campo-origem".*?</select>', contexto["html"], re.S)
    selecionada = re.search(r"<option[^>]*selected[^>]*>\s*([^<]+?)\s*</option>", select.group(0))
    assert selecionada and selecionada.group(1) == sigla, select.group(0)


@then("os campos de exercício e de sistema de origem aparecem somente para leitura")
def campos_somente_leitura(contexto):
    html = contexto["html"]
    ano = re.search(r'<input[^>]*data-testid="campo-ano"[^>]*>', html)
    assert ano and "readonly" in ano.group(0), ano.group(0) if ano else "sem campo-ano"
    origem = re.search(r'<select[^>]*data-testid="campo-origem"[^>]*>', html)
    assert origem and "disabled" in origem.group(0), origem.group(0) if origem else "sem campo-origem"
    # `disabled` não é enviado: o valor viaja num oculto, para o serviço
    # conferir que não mudou
    assert re.search(r'<input[^>]*type="hidden"[^>]*name="seq_sistema_origem"', html)
