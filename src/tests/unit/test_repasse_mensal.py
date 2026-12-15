"""Unitários — repasses mensais consolidados e planilha (desembolso R94–R96,
controle-acesso R27; CH-49b).

Ilha: ano 2109 (relógio em 20/03/2109; plano próprio por monkeypatch),
órgãos 975621–975622, rubricas "AL49C …" (2.944.x). Dados fictícios.
"""
from datetime import datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
ORGAOS = (975621, 975622)


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import BeneficiarioRepasse, Orgao, Qualificador, RepasseMensal

    sessao = _db().session
    sessao.rollback()
    bens = [b for (b,) in sessao.query(BeneficiarioRepasse.seq_beneficiario_repasse)
            .filter(BeneficiarioRepasse.cod_orgao.in_(ORGAOS))]
    if bens:
        RepasseMensal.query.filter(RepasseMensal.seq_beneficiario_repasse.in_(bens)).delete(synchronize_session=False)
    BeneficiarioRepasse.query.filter(BeneficiarioRepasse.cod_orgao.in_(ORGAOS)).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao.in_(ORGAOS)).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    for q in quals:
        q.cod_qualificador_pai = None
    sessao.flush()
    for q in quals:
        sessao.delete(q)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import beneficiario_repasse_service as bs
    from fluxocaixa.services import qualificador_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.944", dsc_qualificador="AL49C despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    for n in (1, 2):
        sessao.add(Qualificador(num_qualificador=f"2.944.{n}", dsc_qualificador=f"AL49C {n}", num_ano_exercicio=ANO,
                                ind_status='A', cod_qualificador_pai=desp.seq_qualificador))
    sessao.add_all([Orgao(cod_orgao=ORGAOS[0], nom_orgao="Poder Um", ind_status='A'),
                    Orgao(cod_orgao=ORGAOS[1], nom_orgao="Câmara", ind_status='A')])
    sessao.commit()
    um = bs.criar({'nom_beneficiario': "Poder Um", 'cod_orgao': str(ORGAOS[0]), 'num_rubrica': "2.944.1",
                   'cod_grupo': "P", 'ind_referencia': "S"})
    dois = bs.criar({'nom_beneficiario': "Câmara", 'cod_orgao': str(ORGAOS[1]), 'num_rubrica': "2.944.2",
                     'cod_grupo': "C", 'ind_referencia': "N"})
    yield {'um': um.seq_beneficiario_repasse, 'dois': dois.seq_beneficiario_repasse}
    _limpar()


def _ativos(ben):
    from fluxocaixa.models import RepasseMensal as R

    _db().session.expire_all()
    return {(r.num_mes, Decimal(r.val_repasse), r.cod_origem) for r in
            R.query.filter_by(seq_beneficiario_repasse=ben, ind_status='A')}


def test_somar_e_validar_ano():
    from fluxocaixa.services.repasse_service import somar, validar_ano
    from fluxocaixa.services.validacao import RegraNegocioError

    assert somar([(3, 1, "100"), ("3", "1", "-30"), (4, 1, "5"), (3, 2, "1")]) == {
        (3, 1): Decimal("70"), (4, 1): Decimal("5"), (3, 2): Decimal("1")}
    assert validar_ano("2109") == 2109 and validar_ano(2000) == 2000 and validar_ano(" 9998 ") == 9998
    for invalido in ("1999", "9999", "21", "abc", "", None, "２１０９"):
        with pytest.raises(RegraNegocioError) as exc:
            validar_ano(invalido)
        assert exc.value.mensagem == "Exercício inválido: informe um ano de 2000 a 9998."


def test_gravacao_idempotente(ilha):
    """R94: igual mantém; diferente substitui; zero remove; trilha preservada."""
    from fluxocaixa.models import RepasseMensal
    from fluxocaixa.services.repasse_service import gravar_repasses

    um = ilha['um']
    r = gravar_repasses(ANO, {(3, um): Decimal("100"), (4, um): Decimal("50")}, 'M')
    _db().session.commit()
    assert (r.incluidas, r.alteradas, r.mantidas, r.removidas) == (2, 0, 0, 0)
    r = gravar_repasses(ANO, {(3, um): Decimal("100.00"), (4, um): Decimal("60")}, 'M')
    _db().session.commit()
    assert (r.incluidas, r.alteradas, r.mantidas, r.removidas) == (0, 1, 1, 0)
    assert _ativos(um) == {(3, Decimal("100.00"), 'M'), (4, Decimal("60.00"), 'M')}
    r = gravar_repasses(ANO, {(3, um): Decimal("100"), (4, um): Decimal("0")}, 'A')
    _db().session.commit()
    assert (r.incluidas, r.alteradas, r.mantidas, r.removidas) == (0, 1, 0, 1)
    assert _ativos(um) == {(3, Decimal("100.00"), 'A')}
    r = gravar_repasses(ANO, {(5, um): Decimal("0")}, 'M')
    assert (r.incluidas, r.removidas) == (0, 0)
    assert gravar_repasses(ANO, {}, 'M').incluidas == 0
    assert RepasseMensal.query.filter_by(seq_beneficiario_repasse=um, ind_status='I').count() == 3


def _planilha(texto: str):
    from fluxocaixa.services.preprocessamento_adapters import _AdapterRepasse

    adapter = _AdapterRepasse()
    preview = adapter.parse_validar(texto.encode("utf-8"), "repasses.csv")
    return adapter, preview


def test_planilha_valida_e_grava(ilha):
    """R95: estorno soma; mês 13 é aviso; mês 0 e órgão sem beneficiário são erro;
    erro numa linha invalida a chave inteira (revisão M1)."""
    adapter, preview = _planilha(
        "mes;orgao;valor\n"
        f"3;{ORGAOS[0]};100,00\n"
        f"3;{ORGAOS[0]};-30\n"
        f"13;{ORGAOS[0]};999\n"
        f"0;{ORGAOS[0]};1\n"
        f"x;{ORGAOS[0]};1\n"
        f"3;999999;1\n"
        f"3;abc;1\n"
        f"5;{ORGAOS[1]};1,234\n"
        f"5;{ORGAOS[1]};2\n"
        f"6;{ORGAOS[1]};1e3\n"
        f"4;{ORGAOS[1]};1.000,50\n")
    assert [(l.status, l.mensagem) for l in preview.linhas] == [
        ("ok", None), ("ok", None), ("aviso", "mês de encerramento: ignorada"), ("erro", "Mês inválido '0'"),
        ("erro", "Mês inválido 'x'"), ("erro", "Órgão 999999 sem beneficiário de repasse ativo"),
        ("erro", "Órgão abc sem beneficiário de repasse ativo"), ("erro", "Valor inválido '1,234'"),
        ("erro", "Outra linha do mesmo mês e órgão tem erro: a soma ficaria incompleta"),
        ("erro", "Valor inválido '1e3'"), ("ok", None)]
    resultado = adapter.gravar([l for l in preview.linhas if l.status in ("ok", "aviso")], {"ano": ANO})
    assert resultado == {"sucesso": 2, "erros": []}
    assert _ativos(ilha['um']) == {(3, Decimal("70.00"), 'M')}
    assert _ativos(ilha['dois']) == {(4, Decimal("1000.50"), 'M')}
    # reimportar a mesma planilha não altera nada; a ausente não é removida
    adapter, preview = _planilha(f"mes;orgao;valor\n3;{ORGAOS[0]};70\n")
    assert adapter.gravar(preview.linhas, {"ano": ANO}) == {"sucesso": 0, "erros": []}
    assert _ativos(ilha['dois']) == {(4, Decimal("1000.50"), 'M')}


def test_planilha_em_windows_1252_e_so_aviso(ilha):
    """Revisão A1/M2: CSV do Excel (cp1252) é lido; planilha só de mês 13 não grava."""
    from fluxocaixa.services.preprocessamento_adapters import _AdapterRepasse

    adapter = _AdapterRepasse()
    preview = adapter.parse_validar(f"mês;órgão;valor\n3;{ORGAOS[0]};10\n".encode("cp1252"), "r.csv")
    assert [l.status for l in preview.linhas] == ["ok"]
    preview = adapter.parse_validar(f"mes;orgao;valor\n13;{ORGAOS[0]};10\n".encode(), "r.csv")
    assert adapter.gravar(preview.linhas, {"ano": ANO}) == {"sucesso": 0, "erros": []}
    assert _ativos(ilha['um']) == set()


def test_beneficiario_inativado_entre_previa_e_confirmacao(ilha):
    """Revisão B1."""
    from fluxocaixa.services import beneficiario_repasse_service as bs

    adapter, preview = _planilha(f"mes;orgao;valor\n3;{ORGAOS[0]};10\n")
    bs.inativar(ilha['um'])
    assert adapter.gravar(preview.linhas, {"ano": ANO}) == {
        "sucesso": 0, "erros": ["linha 1: beneficiário de repasse inativado depois da prévia"]}


def test_porta_unica_recusa_casas_e_limite(ilha):
    """Revisão B3/M4: a gravação recusa mais de duas casas e soma acima do limite."""
    from fluxocaixa.services.repasse_service import gravar_repasses
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        gravar_repasses(ANO, {(3, ilha['um']): Decimal("1.005")}, 'A')
    assert exc.value.mensagem == "O repasse de 03/2109 tem mais de duas casas decimais."
    with pytest.raises(RegraNegocioError) as exc:
        gravar_repasses(ANO, {(4, ilha['um']): Decimal("1e16")}, 'A')
    assert exc.value.mensagem == "A soma do repasse de 04/2109 passa do limite."
    _db().session.rollback()
    # cada linha cabe (14 dígitos), mas a soma da chave passa do limite
    adapter, preview = _planilha("mes;orgao;valor\n" + f"3;{ORGAOS[0]};99999999999999,99\n" * 101)
    assert {l.status for l in preview.linhas} == {"ok"}
    assert adapter.gravar(preview.linhas, {"ano": ANO}) == {
        "sucesso": 0, "erros": ["A soma do repasse de 03/2109 passa do limite."]}
    assert _ativos(ilha['um']) == set()


def test_planilha_desfaz_tudo_em_falha(ilha, monkeypatch):
    from fluxocaixa.services import repasse_service

    adapter, preview = _planilha(f"mes;orgao;valor\n3;{ORGAOS[0]};10\n")

    def falha(*_a, **_k):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(repasse_service, 'gravar_repasses', falha)
    assert adapter.gravar(preview.linhas, {"ano": ANO}) == {
        "sucesso": 0, "erros": ["Não foi possível gravar os repasses; nada foi gravado."]}
    assert _ativos(ilha['um']) == set()


def test_grade_do_exercicio(ilha):
    """R96: beneficiário × 12 meses, com origem e total."""
    from fluxocaixa.services.repasse_service import grade, gravar_repasses

    gravar_repasses(ANO, {(1, ilha['um']): Decimal("10"), (2, ilha['um']): Decimal("-3")}, 'M')
    gravar_repasses(ANO, {(2, ilha['dois']): Decimal("7")}, 'A')
    _db().session.commit()
    g = grade(ANO)
    linhas = {l.linha.b.seq_beneficiario_repasse: l for l in g.linhas}
    um = linhas[ilha['um']]
    assert [(m.mes, m.valor, m.origem) for m in um.meses[:3]] == [
        (1, Decimal("10.00"), "planilha"), (2, Decimal("-3.00"), "planilha"), (3, None, None)]
    assert um.total == Decimal("7.00") and linhas[ilha['dois']].meses[1].origem == "carga"
    assert all(m.valor is None for m in grade(2110).linhas[0].meses)


def test_tela_e_importacao(ilha, client):
    from fluxocaixa.services.repasse_service import gravar_repasses

    gravar_repasses(ANO, {(3, ilha['um']): Decimal("10")}, 'M')
    _db().session.commit()
    tela = client.get('/programacao-financeira/repasses', params={'ano': str(ANO)}).text
    assert 'data-testid="grade-repasses"' in tela and f'data-testid="grade-{ilha["um"]}-3">R$ 10,00' in tela
    assert 'data-testid="form-importar-repasse"' in tela
    r = client.post('/programacao-financeira/repasses/importar', data={'ano_import': str(ANO)},
                    files={'arquivo': ('repasses.csv', f"mes;orgao;valor\n4;{ORGAOS[0]};5\n".encode(), 'text/csv')})
    assert r.status_code == 200 and 'repasses.csv' in r.text
    import re

    token = re.search(r'/importacoes/([^/]+)/confirmar', r.text).group(1)
    r = client.post(f'/importacoes/{token}/confirmar', data={'somente_validas': 'true'}, follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == f'/programacao-financeira/repasses?ano={ANO}'
    assert (4, Decimal("5.00"), 'M') in _ativos(ilha['um'])
    for dados in ({'ano_import': '21'}, {'ano_import': str(ANO)}):
        r = client.post('/programacao-financeira/repasses/importar', data=dados, headers={'accept': 'text/html'},
                        follow_redirects=False)
        assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/repasses')
    for nome in ('repasses.pdf', 'repasses.xlsx'):   # revisão A1/M3: só CSV, e o erro volta à tela
        r = client.post('/programacao-financeira/repasses/importar', data={'ano_import': str(ANO)},
                        files={'arquivo': (nome, b'x', 'application/octet-stream')},
                        headers={'accept': 'text/html'}, follow_redirects=False)
        assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/repasses')
    r = client.get('/programacao-financeira/repasses', params={'ano': 'xx'}, headers={'accept': 'text/html'},
                   follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/repasses')


def test_permissao_de_importar(ilha, app):
    """controle-acesso R27."""
    from fastapi.testclient import TestClient

    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS
    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    assert "repasse.importar" in MATRIZ_PERFIS["OPERADOR"] and "repasse.importar" not in MATRIZ_PERFIS["CONSULTA"]
    cod = "AL49C_CONS"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL49C", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        p = Permissao.query.filter_by(cod_permissao="repasse.consultar").one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        tela = tc.get('/programacao-financeira/repasses')
        assert tela.status_code == 200 and 'data-testid="form-importar-repasse"' not in tela.text
        assert tc.post('/programacao-financeira/repasses/importar').status_code == 403
    finally:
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
