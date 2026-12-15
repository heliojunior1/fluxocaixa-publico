"""Unitários — beneficiários de repasse (desembolso R92–R93, controle-acesso
R26; CH-49a).

Ilha: ano 2109 (relógio em 20/03/2109; plano próprio por monkeypatch),
órgãos 975601–975603, rubricas "AL49A …" (2.946.x). Dados fictícios.
"""
from datetime import datetime, timezone

import pytest

ANO = 2109
ORGAOS = (975601, 975602, 975603)


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import BeneficiarioRepasse, Orgao, Qualificador

    sessao = _db().session
    sessao.rollback()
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
def plano(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import qualificador_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session

    def q(numero, pai=None, status='A'):
        item = Qualificador(num_qualificador=numero, dsc_qualificador=f"AL49A {numero}", num_ano_exercicio=ANO,
                            ind_status=status, cod_qualificador_pai=pai.seq_qualificador if pai else None)
        sessao.add(item)
        sessao.flush()
        return item

    desp = q("2.946")
    folhas = {"2.946.1": q("2.946.1", desp), "2.946.2": q("2.946.2", desp), "2.946.3": q("2.946.3", desp, 'I')}
    receita = q("1.946")
    q("1.946.1", receita)
    sessao.add_all([Orgao(cod_orgao=ORGAOS[0], nom_orgao="Poder Um", ind_status='A'),
                    Orgao(cod_orgao=ORGAOS[1], nom_orgao="Poder Dois", ind_status='A'),
                    Orgao(cod_orgao=ORGAOS[2], nom_orgao="Órgão inativo", ind_status='I')])
    sessao.commit()
    yield {k: v.seq_qualificador for k, v in folhas.items()}
    _limpar()


def _dados(**mudancas):
    dados = {'nom_beneficiario': "Poder Um", 'cod_orgao': str(ORGAOS[0]), 'num_rubrica': "2.946.1",
             'cod_grupo': "P", 'ind_referencia': "S"}
    dados.update(mudancas)
    return dados


@pytest.mark.parametrize("mudancas, mensagem", [
    ({'nom_beneficiario': ""}, "Informe o nome do beneficiário (até 100 caracteres)."),
    ({'nom_beneficiario': "x" * 101}, "Informe o nome do beneficiário (até 100 caracteres)."),
    ({'nom_beneficiario': "a\x07b"}, "O texto não pode ter caracteres de controle."),
    ({'cod_orgao': ""}, "Informe o órgão."),
    ({'cod_orgao': "abc"}, "Órgão abc inexistente ou inativo."),
    ({'cod_orgao': "1234567890"}, "Órgão 1234567890 inexistente ou inativo."),
    ({'cod_orgao': "999999999"}, "Órgão 999999999 inexistente ou inativo."),
    ({'cod_orgao': str(ORGAOS[2])}, f"Órgão {ORGAOS[2]} inexistente ou inativo."),
    ({'cod_grupo': "X"}, "O grupo deve ser P (poderes e órgãos autônomos), C (câmara municipal) ou O (outros "
                         "repasses obrigatórios)."),
    ({'cod_grupo': ""}, "O grupo deve ser P (poderes e órgãos autônomos), C (câmara municipal) ou O (outros "
                        "repasses obrigatórios)."),
    ({'ind_referencia': "Z"}, "A referência deve ser S (dotação ÷ 12) ou N (informativa)."),
    ({'num_rubrica': ""}, "Informe a rubrica."),
    ({'num_rubrica': "9.999"}, "Rubrica 9.999 não encontrada no plano de 2109."),
    ({'num_rubrica': "2.946"}, "A rubrica 2.946 precisa ser folha ativa de despesa."),
    ({'num_rubrica': "2.946.3"}, "A rubrica 2.946.3 precisa ser folha ativa de despesa."),
    ({'num_rubrica': "1.946.1"}, "A rubrica 1.946.1 precisa ser folha ativa de despesa."),
])
def test_recusas(plano, mudancas, mensagem):
    """R92."""
    from fluxocaixa.services import beneficiario_repasse_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as exc:
        s.criar(_dados(**mudancas))
    assert exc.value.mensagem == mensagem


def test_sem_plano(plano, monkeypatch):
    from fluxocaixa.services import beneficiario_repasse_service as s
    from fluxocaixa.services import qualificador_service
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: None)
    with pytest.raises(RegraNegocioError) as exc:
        s.criar(_dados())
    assert exc.value.mensagem == "Não há plano de rubricas cadastrado."


def test_criar_alterar_inativar_e_unicidade(plano):
    """R92: um ativo por órgão e por rubrica; inativo libera; sem reativação."""
    from fluxocaixa.services import beneficiario_repasse_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    b = s.criar(_dados(nom_beneficiario="  Poder   Um  ", cod_grupo="p", ind_referencia=""))
    assert (b.nom_beneficiario, b.cod_orgao, b.cod_rubrica_raiz, b.cod_grupo, b.ind_referencia, b.ind_status) == (
        "Poder Um", ORGAOS[0], plano["2.946.1"], "P", "S", "A")
    with pytest.raises(RegraNegocioError) as exc:
        s.criar(_dados(num_rubrica="2.946.2"))
    assert exc.value.mensagem == f"O órgão {ORGAOS[0]} já tem beneficiário de repasse ativo."
    with pytest.raises(RegraNegocioError) as exc:
        s.criar(_dados(cod_orgao=str(ORGAOS[1])))
    assert exc.value.mensagem == "A rubrica 2.946.1 já é de outro beneficiário de repasse ativo."
    outro = s.criar(_dados(nom_beneficiario="Poder Dois", cod_orgao=str(ORGAOS[1]), num_rubrica="2.946.2",
                           cod_grupo="C", ind_referencia="N"))
    alterado = s.alterar(b.seq_beneficiario_repasse, _dados(nom_beneficiario="Poder Um novo", cod_grupo="O"))
    assert (alterado.nom_beneficiario, alterado.cod_grupo, alterado.dat_alteracao is not None) == (
        "Poder Um novo", "O", True)
    with pytest.raises(RegraNegocioError) as exc:
        s.alterar(b.seq_beneficiario_repasse, _dados(num_rubrica="2.946.2"))
    assert exc.value.mensagem == "A rubrica 2.946.2 já é de outro beneficiário de repasse ativo."
    assert s.raizes_de_repasse() >= {plano["2.946.1"], plano["2.946.2"]}
    s.inativar(outro.seq_beneficiario_repasse)
    assert plano["2.946.2"] not in s.raizes_de_repasse()
    with pytest.raises(RegraNegocioError) as exc:
        s.inativar(outro.seq_beneficiario_repasse)
    assert exc.value.mensagem == "O beneficiário já está inativo."
    with pytest.raises(RegraNegocioError) as exc:
        s.alterar(outro.seq_beneficiario_repasse, _dados())
    assert exc.value.mensagem == "Beneficiário inativo não pode ser alterado."
    s.alterar(b.seq_beneficiario_repasse, _dados(num_rubrica="2.946.2"))   # a rubrica do inativo ficou livre
    for invalido in (0, -1, 2 ** 31, "1", None):
        with pytest.raises(RegraNegocioError) as exc:
            s.obter(invalido)
        assert exc.value.mensagem == "Beneficiário de repasse não encontrado."


def test_listar_e_grupo_padrao(plano, monkeypatch):
    """R93: lista com a rubrica do plano corrente; grupo pela esfera do ente."""
    from fluxocaixa.services import beneficiario_repasse_service as s

    b = s.criar(_dados())
    linhas = {l.b.seq_beneficiario_repasse: l for l in s.listar('todos')}
    linha = linhas[b.seq_beneficiario_repasse]
    assert (linha.nome_orgao, linha.grupo, linha.referencia, linha.rubrica, linha.num_rubrica) == (
        "Poder Um", "Poderes e órgãos autônomos", "Dotação ÷ 12", "2.946.1 — AL49A 2.946.1", "2.946.1")
    assert b.seq_beneficiario_repasse not in {l.b.seq_beneficiario_repasse for l in s.listar('inativo')}
    assert b in s.ativos()
    for esfera, grupo in (("municipal", "C"), ("outro", "O"), ("estadual", "P"), ("", "P"), ("lixo", "P")):
        monkeypatch.setenv('ESFERA_ENTE', esfera)
        assert s.grupo_padrao() == grupo


def test_rubrica_fora_do_plano_corrente_na_lista(plano, monkeypatch):
    from fluxocaixa.services import beneficiario_repasse_service as s
    from fluxocaixa.services import qualificador_service

    b = s.criar(_dados())
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: None)
    linha = next(l for l in s.listar() if l.b.seq_beneficiario_repasse == b.seq_beneficiario_repasse)
    assert (linha.rubrica, linha.num_rubrica) == ("fora do plano corrente", "")


def test_tela(plano, client, monkeypatch):
    monkeypatch.setenv('ESFERA_ENTE', 'municipal')
    tela = client.get('/programacao-financeira/repasses/beneficiarios').text
    assert 'data-testid="aba-repasses"' in tela
    assert '<option value="C" selected>Câmara municipal</option>' in tela
    r = client.post('/programacao-financeira/repasses/beneficiarios', data=_dados(), follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/repasses/beneficiarios')
    from fluxocaixa.models import BeneficiarioRepasse

    b = BeneficiarioRepasse.query.filter_by(cod_orgao=ORGAOS[0], ind_status='A').one()
    tela = client.get('/programacao-financeira/repasses/beneficiarios', params={'editar': b.seq_beneficiario_repasse}).text
    assert 'value="2.946.1"' in tela and 'Salvar alteração' in tela
    r = client.post(f'/programacao-financeira/repasses/beneficiarios/{b.seq_beneficiario_repasse}/alterar',
                    data=_dados(num_rubrica="9.9"), headers={'accept': 'text/html'}, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (
        303, f'/programacao-financeira/repasses/beneficiarios?editar={b.seq_beneficiario_repasse}')
    r = client.post(f'/programacao-financeira/repasses/beneficiarios/{b.seq_beneficiario_repasse}/inativar',
                    follow_redirects=False)
    assert r.status_code == 303
    r = client.get('/programacao-financeira/repasses/beneficiarios', params={'editar': b.seq_beneficiario_repasse},
                   headers={'accept': 'text/html'}, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/repasses/beneficiarios')
    r = client.post('/programacao-financeira/repasses/beneficiarios/abc/inativar', headers={'accept': 'text/html'},
                    follow_redirects=False)
    assert r.status_code == 303
    tela = client.get('/programacao-financeira/repasses/beneficiarios', params={'situacao': 'inativo'}).text
    assert f'data-testid="beneficiario-{b.seq_beneficiario_repasse}"' in tela and 'Inativo' in tela


def test_permissoes(plano, app):
    """controle-acesso R26."""
    from fastapi.testclient import TestClient

    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS
    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao, Usuario, UsuarioPerfil
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    assert "repasse.consultar" in MATRIZ_PERFIS["OPERADOR"] and "repasse.consultar" in MATRIZ_PERFIS["CONSULTA"]
    assert "beneficiario_repasse.manter" not in MATRIZ_PERFIS["OPERADOR"]
    assert "beneficiario_repasse.manter" in MATRIZ_PERFIS["GESTOR_FINANCEIRO"]
    cod = "AL49A_CONS"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL49A", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        p = Permissao.query.filter_by(cod_permissao="repasse.consultar").one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        tela = tc.get('/programacao-financeira/repasses/beneficiarios')
        assert tela.status_code == 200 and 'data-testid="form-beneficiario"' not in tela.text
        # revisão M1: sem a permissão da fila, as abas da fila não aparecem
        assert 'data-testid="aba-repasses"' in tela.text and 'data-testid="aba-fila"' not in tela.text
        assert tc.post('/programacao-financeira/repasses/beneficiarios', data=_dados()).status_code == 403
        assert tc.post('/programacao-financeira/repasses/beneficiarios/1/inativar').status_code == 403
        assert tc.post('/programacao-financeira/repasses/beneficiarios/1/alterar').status_code == 403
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


def test_corrida_vira_conflito_com_mensagem(plano, monkeypatch):
    """Revisão B1 da 49a: o índice parcial barra a corrida e vira conflito."""
    from fluxocaixa.services import beneficiario_repasse_service as s
    from fluxocaixa.services.validacao import ConflitoError

    s.criar(_dados())
    normal = s.validar(_dados(cod_orgao=str(ORGAOS[1]), num_rubrica="2.946.2"))
    monkeypatch.setattr(s, 'validar', lambda dados, seq_atual=None: dict(normal, cod_orgao=ORGAOS[0]))
    with pytest.raises(ConflitoError) as exc:
        s.criar(_dados())
    assert exc.value.mensagem.startswith(f"O órgão {ORGAOS[0]} já tem beneficiário de repasse ativo.")


def test_escape_do_nome_e_situacao_todos(plano, client):
    from fluxocaixa.services import beneficiario_repasse_service as s

    b = s.criar(_dados(nom_beneficiario="<script>x</script>"))
    tela = client.get('/programacao-financeira/repasses/beneficiarios', params={'situacao': 'todos'}).text
    assert '&lt;script&gt;x&lt;/script&gt;' in tela and '<script>x</script>' not in tela
    assert f'data-testid="beneficiario-{b.seq_beneficiario_repasse}"' in tela
