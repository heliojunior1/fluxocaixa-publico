"""Cotas da programação com qualificador e fonte (desembolso R21, CH-39a).

Ilha: ano/plano 2254, ramo 2.969, órgãos 969001/969002, fontes 1.969 (2254)
e 1.968 (vigências 2252 e 2253, para a escolha pela vigência).
"""
from decimal import Decimal

import pytest

ANO = 2254


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import FonteRecurso, ProgramacaoDesembolso, Qualificador

    sessao = _db().session
    sessao.rollback()
    ProgramacaoDesembolso.query.filter(ProgramacaoDesembolso.num_ano == ANO).delete(
        synchronize_session=False)
    FonteRecurso.query.filter(FonteRecurso.cod_fonte_stn.in_(('969', '968'))).delete(
        synchronize_session=False)
    sessao.flush()
    sessao.expunge_all()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


@pytest.fixture()
def ilha(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services.fonte_recurso_service import criar_fonte
    from fluxocaixa.services.orgao_service import criar_orgao

    definir_usuario_corrente(1)
    _limpar()
    for cod in (969001, 969002, 96901):
        if _db().session.get(Orgao, cod) is None:
            criar_orgao(cod, f"Órgão CD39U {cod}")
    raiz = Qualificador(num_qualificador="2.969", dsc_qualificador="CD39U bloco",
                        num_ano_exercicio=ANO, ind_status='A')
    _db().session.add(raiz)
    _db().session.flush()
    folha = Qualificador(num_qualificador="2.969.1", dsc_qualificador="CD39U folha",
                         num_ano_exercicio=ANO, ind_status='A',
                         cod_qualificador_pai=raiz.seq_qualificador)
    _db().session.add(folha)
    receita = Qualificador(num_qualificador="1.969", dsc_qualificador="CD39U receita",
                           num_ano_exercicio=ANO, ind_status='A')
    _db().session.add(receita)
    _db().session.flush()
    # número começa por "2", mas a raiz é de receita: o prefixo não basta
    _db().session.add(Qualificador(num_qualificador="2.968.1", dsc_qualificador="CD39U falsa despesa",
                                   num_ano_exercicio=ANO, ind_status='A',
                                   cod_qualificador_pai=receita.seq_qualificador))
    _db().session.commit()
    f969 = criar_fonte('1', '969', 'CD39U 969', ANO)
    f968_antiga = criar_fonte('1', '968', 'CD39U 968 antiga', 2252)
    f968 = criar_fonte('1', '968', 'CD39U 968', 2253)
    _db().session.commit()
    yield {'folha': folha.seq_qualificador, 'bloco': raiz.seq_qualificador,
           'f969': f969.seq_fonte_recurso, 'f968': f968.seq_fonte_recurso,
           'f968_antiga': f968_antiga.seq_fonte_recurso}
    _limpar()


def _cota(mes, valor, orgao=969001, **kw):
    from fluxocaixa.services.programacao_service import registrar_cota

    return registrar_cota(num_ano=ANO, num_mes=mes, cod_orgao=orgao, val_cota=Decimal(valor),
                          dsc_referencia_ato="decreto-cd39u", **kw)


def test_grade_le_codigo_mesmo_de_qualificador_e_fonte_inativados(ilha):
    from fluxocaixa.models import FonteRecurso, Qualificador
    from fluxocaixa.services.programacao_service import grade

    _cota(3, '100', seq_qualificador=ilha['folha'], seq_fonte_recurso=ilha['f969'])
    _db().session.get(Qualificador, ilha['folha']).ind_status = 'I'
    _db().session.get(FonteRecurso, ilha['f969']).ind_status = 'I'
    _db().session.commit()
    lida = grade(ANO)
    assert lida['linhas'] == [(3, '2.969.1', '1.969', '969001', Decimal('100.00'))]
    assert lida['lido_em'] is not None


def test_grade_ignora_cota_inativada_e_outro_ano(ilha):
    from fluxocaixa.services.programacao_service import grade

    _cota(4, '100')
    _cota(4, '150')   # revisão: a anterior fica inativa
    assert grade(ANO)['linhas'] == [(4, '', '', '969001', Decimal('150.00'))]
    assert all(linha[3] != '969001' for linha in grade(ANO - 1)['linhas'])


def test_opcoes_ordena_orgaos_como_numero(ilha):
    from fluxocaixa.services.programacao_service import opcoes

    _cota(1, '10', orgao=969002)
    _cota(1, '10', orgao=969001, seq_qualificador=ilha['folha'])
    _cota(1, '10', orgao=96901)   # como texto viria depois de 969001
    assert opcoes(ANO) == {'qualificadores': ['2.969.1'], 'fontes': [],
                           'orgaos': ['96901', '969001', '969002']}


def test_aviso_so_quando_global_e_detalhada_coexistem(ilha):
    from fluxocaixa.services.programacao_service import avisos_de_coexistencia

    _cota(5, '10', seq_qualificador=ilha['folha'])
    _cota(6, '10')
    assert avisos_de_coexistencia(ANO) == []
    _cota(5, '20', seq_fonte_recurso=ilha['f969'])   # detalhada só por fonte
    assert avisos_de_coexistencia(ANO) == []
    _cota(5, '30')
    assert avisos_de_coexistencia(ANO) == [
        "O órgão 969001 tem cota global e cota detalhada em 05/2254: as duas somam no previsto."]


def test_qualificador_nao_folha_de_despesa_e_aceito(ilha):
    cota = _cota(2, '10', seq_qualificador=ilha['bloco'])
    assert cota.seq_qualificador == ilha['bloco']


def test_planilha_escolhe_a_fonte_pela_vigencia(ilha):
    from fluxocaixa.services.preprocessamento_adapters import _fonte_da_cota

    assert _fonte_da_cota('1.968', 2253) == ilha['f968']
    assert _fonte_da_cota('1.968', 2252) == ilha['f968_antiga']
    assert _fonte_da_cota('1.968', ANO) == ilha['f968']   # sem a do ano, a mais recente
    assert _fonte_da_cota('', ANO) is None


def test_planilha_ignora_fonte_inativa(ilha):
    from fluxocaixa.models import FonteRecurso
    from fluxocaixa.services.preprocessamento_adapters import _fonte_da_cota
    from fluxocaixa.services.validacao import RegraNegocioError

    _db().session.get(FonteRecurso, ilha['f969']).ind_status = 'I'
    _db().session.commit()
    with pytest.raises(RegraNegocioError, match=r"^Fonte '1\.969' não cadastrada\.$"):
        _fonte_da_cota('1.969', ANO)


def test_tela_oferece_qualificador_de_despesa_e_fonte(ilha, client):
    html = client.get(f'/desembolso/programacao?ano={ANO}').text
    assert f'<option value="{ilha["folha"]}">2.969.1 · CD39U folha</option>' in html
    assert f'<option value="{ilha["f969"]}">1.969 · CD39U 969</option>' in html
    assert '1.968 · CD39U 968' not in html   # fonte de outra vigência fica fora
    assert '1.969 · CD39U receita' not in html   # receita fica fora
    assert 'CD39U falsa despesa' not in html


def test_tela_sem_fonte_do_ano_oferece_as_ativas(ilha, client):
    html = client.get(f'/desembolso/programacao?ano={ANO + 50}').text
    assert '1.969 · CD39U 969' in html and '1.968 · CD39U 968</option>' in html
    assert html.count('1.968 · CD39U 968') == 1   # uma opção por código, a vigência mais próxima


def test_tela_mostra_o_aviso_de_coexistencia(ilha, client):
    _cota(7, '10', seq_qualificador=ilha['folha'])
    _cota(7, '10')
    html = client.get(f'/desembolso/programacao?ano={ANO}').text
    assert 'data-testid="avisos-programacao"' in html
    assert 'cota global e cota detalhada em 07/2254' in html


def test_rota_grava_qualificador_e_fonte_e_aceita_vazio(ilha, client):
    from fluxocaixa.models import ProgramacaoDesembolso

    base = {'num_ano': str(ANO), 'num_mes': '8', 'cod_orgao': '969001', 'val_cota': '10',
            'dsc_referencia_ato': 'd'}
    r = client.post('/desembolso/programacao/cota', follow_redirects=False,
                    data={**base, 'seq_qualificador': str(ilha['folha']),
                          'seq_fonte_recurso': str(ilha['f969'])})
    assert r.status_code == 303
    r = client.post('/desembolso/programacao/cota', follow_redirects=False,
                    data={**base, 'num_mes': '9', 'seq_qualificador': '', 'seq_fonte_recurso': ''})
    assert r.status_code == 303
    cotas = {c.num_mes: c for c in ProgramacaoDesembolso.query.filter_by(num_ano=ANO, ind_status='A')}
    assert (cotas[8].seq_qualificador, cotas[8].seq_fonte_recurso) == (ilha['folha'], ilha['f969'])
    assert (cotas[9].seq_qualificador, cotas[9].seq_fonte_recurso) == (None, None)


def test_rota_recusa_qualificador_invalido(ilha, client):
    r = client.post('/desembolso/programacao/cota', follow_redirects=True,
                    data={'num_ano': str(ANO), 'num_mes': '8', 'cod_orgao': '969001',
                          'val_cota': '10', 'dsc_referencia_ato': 'd', 'seq_qualificador': 'abc'})
    assert r.status_code == 400
    assert "Valor inválido para 'qualificador'." in r.json()['detail']


def test_revisao_pela_raiz_depois_da_abertura_do_exercicio(ilha):
    """Revisão D5: a mesma rubrica com outro seq (plano copiado na abertura)
    é a mesma chave — a anterior é inativada, nunca somada."""
    from fluxocaixa.models import ProgramacaoDesembolso, Qualificador
    from fluxocaixa.services.programacao_service import grade

    _cota(3, '100', seq_qualificador=ilha['folha'])
    antiga = _db().session.get(Qualificador, ilha['folha'])
    # simula o plano reaberto com seq novo, mesma raiz
    _db().session.query(ProgramacaoDesembolso).filter_by(num_ano=ANO).update(
        {'num_ano': ANO})
    nova = Qualificador(num_qualificador="2.969.1", dsc_qualificador="CD39U folha nova",
                        num_ano_exercicio=ANO, ind_status='A',
                        cod_qualificador_pai=antiga.cod_qualificador_pai,
                        cod_rubrica_raiz=antiga.cod_rubrica_raiz)
    antiga.ind_status = 'I'
    _db().session.add(nova)
    _db().session.commit()
    _cota(3, '130', seq_qualificador=nova.seq_qualificador)
    assert [linha[4] for linha in grade(ANO)['linhas'] if linha[0] == 3] == [Decimal('130.00')]


def test_fonte_de_outra_vigencia_vira_a_do_ano_e_revisa(ilha):
    from fluxocaixa.models import ProgramacaoDesembolso
    from fluxocaixa.services.programacao_service import grade

    cota = _cota(4, '100', seq_fonte_recurso=ilha['f968_antiga'])
    # gravada com a vigência mais próxima do ano (2253), não a de 2252
    assert cota.seq_fonte_recurso == ilha['f968']
    _cota(4, '120', seq_fonte_recurso=ilha['f968'])
    assert [linha[4] for linha in grade(ANO)['linhas'] if linha[0] == 4] == [Decimal('120.00')]
    assert ProgramacaoDesembolso.query.filter_by(num_ano=ANO, num_mes=4).count() == 2


def test_fonte_do_ano_escolhe_a_vigencia_mais_proxima(ilha):
    from fluxocaixa.services.programacao_service import fonte_do_ano

    assert fonte_do_ano('1.968', 2252).seq_fonte_recurso == ilha['f968_antiga']
    assert fonte_do_ano('1.968', 2253).seq_fonte_recurso == ilha['f968']
    assert fonte_do_ano('1.968', 2300).seq_fonte_recurso == ilha['f968']
    assert fonte_do_ano('1.968', 2100).seq_fonte_recurso == ilha['f968_antiga']  # antes de todas
    assert fonte_do_ano('1.967', ANO) is None


def test_planilha_aceita_codigo_de_fonte_sem_ponto(ilha):
    from fluxocaixa.services.preprocessamento_adapters import _fonte_da_cota

    assert _fonte_da_cota('1969', ANO) == ilha['f969']


def test_planilha_sem_ano_recusa_cedo(ilha):
    from fluxocaixa.services.preprocessamento import _adapter
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match=r"^Ano da programação não informado\.$"):
        _adapter("programacao").parse_validar(b"mes;orgao;valor;ato\n1;969001;10;d\n", "p.csv", None)


def test_planilha_confirmacao_e_tudo_ou_nada(ilha):
    from fluxocaixa.models import ProgramacaoDesembolso, Qualificador
    from fluxocaixa.services.preprocessamento import _adapter
    from fluxocaixa.services.validacao import RegraNegocioError

    adapter = _adapter("programacao")
    csv = (b"mes;orgao;valor;ato;qualificador\n1;969001;10;d;\n2;969001;10;d;2.969.1\n"
           b"3;969001;10;d;\n")
    preview = adapter.parse_validar(csv, "p.csv", {"ano": ANO})
    assert [linha.status for linha in preview.linhas] == ['ok', 'ok', 'ok']
    _db().session.get(Qualificador, ilha['folha']).ind_status = 'I'   # muda entre prévia e confirmação
    _db().session.commit()
    with pytest.raises(RegraNegocioError):
        adapter.gravar(preview.linhas, {"ano": ANO})
    assert ProgramacaoDesembolso.query.filter_by(num_ano=ANO).count() == 0


@pytest.mark.parametrize("campo, valor, mensagem", [
    ('seq_qualificador', '99999999999999999999', "Qualificador da cota inexistente ou inativo."),
    ('seq_fonte_recurso', '99999999999999999999', "Fonte de recurso da cota inexistente ou inativa."),
    ('num_ano', 'x', "Valor inválido para 'ano'."),
    ('num_ano', '0', "Informe o ano da cota entre 1900 e 9998."),
    ('val_cota', 'abc', "Informe um valor de cota válido."),
    ('val_cota', 'NaN', "Informe um valor de cota válido."),
    ('val_cota', 'Infinity', "Informe um valor de cota válido."),
    ('num_mes', '', "Informe o parâmetro 'mês'."),
])
def test_rota_recusa_entrada_invalida_sem_500(ilha, client, campo, valor, mensagem):
    dados = {'num_ano': str(ANO), 'num_mes': '8', 'cod_orgao': '969001', 'val_cota': '10',
             'dsc_referencia_ato': 'd', campo: valor}
    r = client.post('/desembolso/programacao/cota', follow_redirects=True, data=dados)
    assert r.status_code == 400
    assert r.json()['detail'] == mensagem


def test_aviso_aparece_para_quem_so_consulta(ilha, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao

    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    _cota(7, '10', seq_qualificador=ilha['folha'])
    _cota(7, '10')
    cod = "CD39U_CONS"
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil de teste CD39U", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    for cod_permissao in ("programacao.consultar", "dashboard.exibir"):
        permissao = Permissao.query.filter_by(cod_permissao=cod_permissao).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil,
                                          seq_permissao=permissao.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    html = tc.get(f'/desembolso/programacao?ano={ANO}').text
    assert 'cota global e cota detalhada em 07/2254' in html
    assert 'data-testid="form-cota"' not in html
