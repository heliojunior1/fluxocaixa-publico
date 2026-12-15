"""Steps BDD — classificação dos documentos a pagar (desembolso R30–R31,
controle-acesso R18; CH-44b). Ilha: ano 2104, órgão 974431, regras "AL44C …"."""
from datetime import date, datetime, timezone

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/classificacao_documentos.feature")


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    dia, mes, ano = (int(p) for p in texto.split("/"))
    return date(ano, mes, dia)


def _limpar():
    from fluxocaixa.models import DocumentoPagar, Orgao, PosicaoDocumento, RegraClasseObrigacao

    sessao = _db().session
    sessao.rollback()
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == 2104).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == 2104).delete(synchronize_session=False)
    RegraClasseObrigacao.query.filter(RegraClasseObrigacao.dsc_regra.like("AL44C%")).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao == 974431).delete(synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def contexto(app, _admin_pronto, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    original = classificacao_obrigacao_service.regras_em_ordem
    # só as regras da ilha valem (sem mexer nas de outros testes)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem',
                        lambda: [r for r in original() if r.dsc_regra.startswith("AL44C")])
    yield {}
    _limpar()
    _remover_perfil("AL44C_CONS")


def _remover_perfil(cod):
    """O perfil de teste sai no fim: a matriz de perfis do boot (controle-acesso)
    é conferida por outro cenário, que roda depois deste."""
    from fluxocaixa.models import Perfil, PerfilPermissao, Usuario, UsuarioPerfil

    sessao = _db().session
    sessao.rollback()
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is not None:
        UsuarioPerfil.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
        PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
        sessao.delete(perfil)
    usuario = Usuario.query.filter_by(nom_usuario=f"teste_{cod.lower()}").first()
    if usuario is not None:
        UsuarioPerfil.query.filter_by(seq_usuario=usuario.seq_usuario).delete()
        sessao.delete(usuario)
    sessao.commit()


@given(parsers.parse("hoje é {data} para a classificação"))
def hoje(relogio_fixo, data):
    d = _data(data)
    relogio_fixo(datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc))


@given(parsers.parse("o órgão {codigo:d} para a classificação"))
def orgao(contexto, codigo):
    from fluxocaixa.models import Orgao

    _db().session.add(Orgao(cod_orgao=codigo, nom_orgao=f"Órgão {codigo}", ind_status='A'))
    _db().session.commit()


@given(parsers.parse('a regra "{nome}" com máscara "{mascara}", tipo "{tipo}", classe "{classe}" e ordem {ordem:d}'))
def regra(contexto, nome, mascara, tipo, classe, ordem):
    from fluxocaixa.services import classificacao_obrigacao_service as s

    s.criar({'dsc_regra': nome, 'txt_mascara_natureza': mascara, 'cod_tipo_obrigacao': tipo,
             'dsc_classe_obrigacao': classe, 'num_prioridade': '1', 'num_ordem_avaliacao': str(ordem),
             'dat_inicio_vigencia': '2104-01-01'})


@given(parsers.parse('a posição de {data} traz o documento "{documento}" de natureza "{natureza}"'))
@when(parsers.parse('a posição de {data} traz o documento "{documento}" de natureza "{natureza}"'))
def posicao(contexto, data, documento, natureza):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia = _data(data)
    importar_posicao(dia, [LinhaDocumento(cod_orgao="974431", cod_documento=documento, cod_natureza=natureza,
                                          dat_emissao=dia.replace(day=1), dat_programacao=dia,
                                          val_documento="10")])


@when(parsers.parse('a regra "{nome}" é inativada'))
def inativar(contexto, nome):
    from fluxocaixa.models import RegraClasseObrigacao
    from fluxocaixa.services import classificacao_obrigacao_service as s

    s.inativar(RegraClasseObrigacao.query.filter_by(dsc_regra=nome).one().seq_regra_classificacao)


@then(parsers.parse('o documento "{documento}" de {data} tem a classe "{classe}" e o tipo "{tipo}"'))
def classe(contexto, documento, data, classe, tipo):
    from fluxocaixa.models import DocumentoPagar

    _db().session.expire_all()
    d = DocumentoPagar.query.filter_by(dat_posicao=_data(data), cod_documento=documento).one()
    assert (d.dsc_classe_obrigacao, d.cod_tipo_obrigacao) == (classe, tipo)


@when(parsers.parse('um usuário só com "{permissao}" inclui uma regra'))
def sem_permissao(contexto, app, permissao):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL44C_CONS"
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL44C", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    for codigo in (permissao, "dashboard.exibir"):
        p = Permissao.query.filter_by(cod_permissao=codigo).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    contexto["resposta"] = tc.post('/programacao-financeira/regras-obrigacao', data={'dsc_regra': 'AL44C x'})


@then(parsers.parse("a resposta da inclusão é {codigo:d}"))
def resposta(contexto, codigo):
    assert contexto["resposta"].status_code == codigo
