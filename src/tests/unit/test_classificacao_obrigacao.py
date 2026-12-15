"""Unitários — classificação obrigatória × discricionária dos documentos a
pagar (desembolso R30–R31, controle-acesso R18; CH-44b).

Ilha: ano 2103 (relógio em 20/03/2103), órgão 974421, regras "AL44B …".
"""
from datetime import date, datetime, timezone
from types import SimpleNamespace as NS

import pytest

DIA = date(2103, 3, 10)


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import DocumentoPagar, Orgao, PosicaoDocumento, RegraClasseObrigacao

    sessao = _db().session
    sessao.rollback()
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == 2103).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == 2103).delete(synchronize_session=False)
    RegraClasseObrigacao.query.filter(RegraClasseObrigacao.dsc_regra.like("AL44B%")).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao == 974421).delete(synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao, RegraClasseObrigacao
    from fluxocaixa.services import documento_pagar_service

    definir_usuario_corrente(1)
    _limpar()
    # regras de outros testes não podem classificar a ilha: só as AL44B valem
    # (e as desligadas voltam no fim — revisão A7)
    desligadas = [r.seq_regra_classificacao for r in RegraClasseObrigacao.query.filter(
        ~RegraClasseObrigacao.dsc_regra.like("AL44B%"), RegraClasseObrigacao.ind_status == 'A')]
    if desligadas:
        RegraClasseObrigacao.query.filter(RegraClasseObrigacao.seq_regra_classificacao.in_(desligadas)) \
            .update({'ind_status': 'I'}, synchronize_session=False)
    _db().session.add(Orgao(cod_orgao=974421, nom_orgao="Órgão AL44B", ind_status='A'))
    _db().session.commit()
    relogio_fixo(datetime(2103, 3, 20, 12, tzinfo=timezone.utc))
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    yield
    _limpar()
    if desligadas:
        RegraClasseObrigacao.query.filter(RegraClasseObrigacao.seq_regra_classificacao.in_(desligadas)) \
            .update({'ind_status': 'A'}, synchronize_session=False)
        _db().session.commit()


def _regra(descricao="AL44B pessoal", **kw):
    from fluxocaixa.services import classificacao_obrigacao_service as s

    dados = {'dsc_regra': descricao, 'cod_tipo_obrigacao': 'O', 'dsc_classe_obrigacao': 'pessoal',
             'txt_mascara_natureza': '____11', 'num_prioridade': '1', 'num_ordem_avaliacao': '10',
             'dat_inicio_vigencia': '2103-01-01'}
    dados.update(kw)
    return s.criar(dados)


def _linha(documento, natureza, **kw):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    return LinhaDocumento(cod_orgao="974421", cod_documento=documento, cod_fonte="500", cod_natureza=natureza,
                          dat_emissao="2103-03-01", dat_programacao="2103-03-12", val_documento="10", **kw)


def _classes(dia=DIA):
    from fluxocaixa.models import DocumentoPagar

    _db().session.expire_all()
    return {d.cod_documento: (d.cod_tipo_obrigacao, d.dsc_classe_obrigacao, d.seq_regra_classificacao)
            for d in DocumentoPagar.query.filter_by(dat_posicao=dia, ind_status='A')}


# ------------------------------------------------------------------ puro

@pytest.mark.parametrize("mascara, natureza, casa", [
    (None, "319011", True), ("", "", True), ("____11", "319011", True), ("____11", "339011", True),
    ("____11", "319012", False), ("31", "319011", True), ("31", "339039", False), ("31901100", "319011", False),
    ("3_9_", "319011", True), ("3_9_", "328111", False),
])
def test_casa_mascara(mascara, natureza, casa):
    from fluxocaixa.services.classificacao_obrigacao_service import casa_mascara

    assert casa_mascara(mascara, natureza) is casa


def test_vigencia_inclusiva_e_status():
    from fluxocaixa.services.classificacao_obrigacao_service import vigente

    r = NS(ind_status='A', dat_inicio_vigencia=date(2103, 3, 1), dat_fim_vigencia=date(2103, 3, 31))
    assert [vigente(r, d) for d in (date(2103, 2, 28), date(2103, 3, 1), date(2103, 3, 31), date(2103, 4, 1))] == \
        [False, True, True, False]
    assert vigente(NS(ind_status='A', dat_inicio_vigencia=date(2103, 3, 1), dat_fim_vigencia=None), date(2999, 1, 1))
    assert not vigente(NS(ind_status='I', dat_inicio_vigencia=date(2103, 3, 1), dat_fim_vigencia=None), DIA)


def test_primeira_que_casa_pela_ordem_e_criterios():
    from fluxocaixa.services.classificacao_obrigacao_service import SEM_REGRA, classificar

    def regra(seq, ordem, mascara=None, classe=None, tipo='O', nome='X', fim=None):
        return NS(seq_regra_classificacao=seq, num_ordem_avaliacao=ordem, txt_mascara_natureza=mascara,
                  cod_classe_prioridade=classe, cod_tipo_obrigacao=tipo, dsc_classe_obrigacao=nome,
                  ind_status='A', dat_inicio_vigencia=date(2103, 1, 1), dat_fim_vigencia=fim)

    regras = [regra(1, 1, mascara='____11', classe='10', nome='PESSOAL_10'),
              regra(2, 2, mascara='____11', nome='PESSOAL', fim=date(2103, 2, 1)),
              regra(3, 3, mascara='3', tipo='D', nome='CORRENTE'),
              regra(4, 4, nome='QUALQUER')]
    assert classificar("319011", " 10 ", DIA, regras).classe == 'PESSOAL_10'
    assert classificar("319011", "99", DIA, regras).classe == 'CORRENTE'           # regra 2 fora da vigência
    assert classificar("319011", "99", date(2103, 1, 15), regras).classe == 'PESSOAL'
    r = classificar("449052", None, DIA, regras)
    assert (r.seq_regra, r.tipo, r.classe) == (4, 'O', 'QUALQUER')
    assert classificar("449052", None, DIA, regras[:3]) == SEM_REGRA
    assert SEM_REGRA.tipo == 'O' and SEM_REGRA.classe == 'NAO_CLASSIFICADA'


# ------------------------------------------------------------------ manutenção

@pytest.mark.parametrize("campos, mensagem", [
    ({'dsc_regra': ' '}, "Informe a descrição da regra."),
    ({'dsc_regra': 'AL44B ' + 'x' * 300}, "A descrição da regra excede o tamanho máximo de 300 caracteres."),
    ({'cod_tipo_obrigacao': 'X'}, "Informe o tipo da obrigação: O (obrigatória) ou D (discricionária)."),
    ({'dsc_classe_obrigacao': ''}, "Informe a classe da obrigação."),
    ({'dsc_classe_obrigacao': 'x' * 31}, "A classe da obrigação excede o tamanho máximo de 30 caracteres."),
    ({'cod_classe_prioridade': 'x' * 21}, "A classe de prioridade excede o tamanho máximo de 20 caracteres."),
    ({'txt_mascara_natureza': '3A'}, "A máscara da natureza aceita só dígitos e _."),
    ({'txt_mascara_natureza': '²'}, "A máscara da natureza aceita só dígitos e _."),
    ({'txt_mascara_natureza': '1' * 21}, "A máscara da natureza excede o tamanho máximo de 20 caracteres."),
    ({'num_prioridade': '-1'}, "Informe a prioridade (inteiro de 0 a 9999)."),
    ({'num_prioridade': '10000'}, "Informe a prioridade (inteiro de 0 a 9999)."),
    ({'num_prioridade': '²'}, "Informe a prioridade (inteiro de 0 a 9999)."),
    ({'num_prioridade': '9' * 5000}, "Informe a prioridade (inteiro de 0 a 9999)."),
    ({'num_ordem_avaliacao': '00010'}, "Informe a ordem de avaliação (inteiro de 0 a 9999)."),
    ({'dsc_regra': 'AL44B \x00'}, "O texto não pode ter caracteres de controle."),
    ({'txt_mascara_natureza': '3\n1'}, "O texto não pode ter caracteres de controle."),
    ({'num_ordem_avaliacao': ''}, "Informe a ordem de avaliação (inteiro de 0 a 9999)."),
    ({'dat_inicio_vigencia': ''}, "Informe o início da vigência."),
    ({'dat_inicio_vigencia': '2103-13-01'}, "Data inválida: 2103-13-01."),
    ({'dat_fim_vigencia': '2102-12-31'}, "O fim da vigência deve ser igual ou posterior ao início."),
])
def test_validacao(ilha, campos, mensagem):
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match=f"^{mensagem.replace('(', '[(]').replace(')', '[)]')}$"):
        _regra(**campos)


def test_criar_normaliza_alterar_e_inativar(ilha):
    from fluxocaixa.services import classificacao_obrigacao_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    r = _regra(txt_mascara_natureza='3.1.90.11', cod_classe_prioridade=' 10 ', dat_fim_vigencia='2103-01-01',
               cod_tipo_obrigacao='d')
    assert (r.txt_mascara_natureza, r.cod_classe_prioridade, r.dsc_classe_obrigacao, r.cod_tipo_obrigacao,
            r.dat_fim_vigencia) == ('319011', '10', 'PESSOAL', 'D', date(2103, 1, 1))
    s.alterar(r.seq_regra_classificacao, {'dsc_regra': 'AL44B nova', 'cod_tipo_obrigacao': 'O',
                                          'dsc_classe_obrigacao': 'x', 'num_prioridade': '2',
                                          'num_ordem_avaliacao': '3', 'dat_inicio_vigencia': '2103-02-01'})
    r = s.obter(r.seq_regra_classificacao)
    assert (r.dsc_regra, r.txt_mascara_natureza, r.cod_classe_prioridade, r.dat_fim_vigencia, r.num_ordem_avaliacao) == \
        ('AL44B nova', None, None, None, 3)
    s.inativar(r.seq_regra_classificacao)
    with pytest.raises(RegraNegocioError, match="^Regra de classificação inativa não pode ser alterada.$"):
        s.alterar(r.seq_regra_classificacao, {'dsc_regra': 'AL44B x'})
    for seq in (0, -1, 99999999, 2 ** 40):
        with pytest.raises(RegraNegocioError, match="^Regra de classificação não encontrada.$"):
            s.obter(seq)
    assert r in s.listar('inativo') and r not in s.listar('ativo') and r in s.listar('todos')


# ------------------------------------------------------------------ na importação

def test_importacao_grava_a_classificacao_e_nao_reescreve_o_historico(ilha):
    from fluxocaixa.services import classificacao_obrigacao_service as s
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    pessoal = _regra()
    discricionaria = _regra("AL44B investimento", cod_tipo_obrigacao='D', dsc_classe_obrigacao='INVESTIMENTO',
                            txt_mascara_natureza='44', num_ordem_avaliacao='20')
    importar_posicao(DIA, [_linha("A", "3.1.90.11"), _linha("B", "449052"), _linha("C", "339039")])
    assert _classes() == {"A": ('O', 'PESSOAL', pessoal.seq_regra_classificacao),
                          "B": ('D', 'INVESTIMENTO', discricionaria.seq_regra_classificacao),
                          "C": ('O', 'NAO_CLASSIFICADA', None)}
    s.inativar(pessoal.seq_regra_classificacao)
    importar_posicao(date(2103, 3, 11), [_linha("A", "319011")])
    assert _classes(date(2103, 3, 11))["A"] == ('O', 'NAO_CLASSIFICADA', None)
    assert _classes()["A"][1] == 'PESSOAL'                         # a data anterior não muda
    importar_posicao(DIA, [_linha("A", "319011")])                 # reimportar a data reclassifica
    assert _classes()["A"] == ('O', 'NAO_CLASSIFICADA', None)


def test_classe_de_prioridade_da_origem_e_vigencia_pela_data_da_posicao(ilha):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    _regra("AL44B prioridade 10", txt_mascara_natureza='', cod_classe_prioridade='10', dsc_classe_obrigacao='VINC10',
           dat_inicio_vigencia='2103-03-11')
    importar_posicao(DIA, [_linha("A", "339039", cod_classe_prioridade="10")])
    assert _classes()["A"][1] == 'NAO_CLASSIFICADA'                # vigência começa depois da posição
    importar_posicao(date(2103, 3, 11), [_linha("A", "339039", cod_classe_prioridade="10"),
                                         _linha("B", "339039", cod_classe_prioridade="20")])
    assert {k: v[1] for k, v in _classes(date(2103, 3, 11)).items()} == {"A": 'VINC10', "B": 'NAO_CLASSIFICADA'}


# ------------------------------------------------------------------ tela

def test_tela_incluir_editar_e_inativar(ilha, client):
    from fluxocaixa.models import RegraClasseObrigacao

    pagina = client.get('/programacao-financeira/regras-obrigacao')
    assert pagina.status_code == 200 and 'form-regra-obrigacao' in pagina.text
    r = client.post('/programacao-financeira/regras-obrigacao', follow_redirects=False, data={
        'dsc_regra': 'AL44B tela', 'cod_tipo_obrigacao': 'D', 'dsc_classe_obrigacao': 'custeio',
        'txt_mascara_natureza': '33', 'num_prioridade': '5', 'num_ordem_avaliacao': '7',
        'dat_inicio_vigencia': '2103-01-01'})
    assert r.status_code == 303
    regra = RegraClasseObrigacao.query.filter_by(dsc_regra='AL44B tela').one()
    edicao = client.get(f'/programacao-financeira/regras-obrigacao?editar={regra.seq_regra_classificacao}')
    assert 'Salvar alteração' in edicao.text and 'value="CUSTEIO"' in edicao.text
    r = client.post(f'/programacao-financeira/regras-obrigacao/{regra.seq_regra_classificacao}/alterar',
                    follow_redirects=False, data={
                        'dsc_regra': 'AL44B tela 2', 'cod_tipo_obrigacao': 'D', 'dsc_classe_obrigacao': 'custeio',
                        'num_prioridade': '5', 'num_ordem_avaliacao': '7', 'dat_inicio_vigencia': '2103-01-01'})
    assert r.status_code == 303
    r = client.post('/programacao-financeira/regras-obrigacao', data={'dsc_regra': ''},
                    headers={'accept': 'application/json'})
    assert r.status_code == 400 and r.json()['detail'] == "Informe a descrição da regra."
    client.post(f'/programacao-financeira/regras-obrigacao/{regra.seq_regra_classificacao}/inativar')
    _db().session.expire_all()
    assert _db().session.get(RegraClasseObrigacao, regra.seq_regra_classificacao).ind_status == 'I'
    assert client.get('/programacao-financeira/regras-obrigacao?editar=99999999',
                      headers={'accept': 'application/json'}).status_code == 400


def test_sem_permissao_de_manter(ilha, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL44B_CONS"
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL44B", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    for codigo in ("regra_obrigacao.consultar", "dashboard.exibir"):
        p = Permissao.query.filter_by(cod_permissao=codigo).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    pagina = tc.get('/programacao-financeira/regras-obrigacao')
    assert pagina.status_code == 200 and 'form-regra-obrigacao' not in pagina.text
    assert 'menu-regras-obrigacao' in pagina.text and 'menu-grupo-desembolso' in pagina.text
    assert tc.post('/programacao-financeira/regras-obrigacao', data={'dsc_regra': 'x'}).status_code == 403



def test_ordem_de_avaliacao_vinda_do_banco(ilha):
    from fluxocaixa.services.classificacao_obrigacao_service import regras_em_ordem
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    _regra("AL44B depois", num_ordem_avaliacao='20', dsc_classe_obrigacao='DEPOIS', txt_mascara_natureza='3')
    _regra("AL44B antes", num_ordem_avaliacao='5', dsc_classe_obrigacao='ANTES', txt_mascara_natureza='3')
    _regra("AL44B empate", num_ordem_avaliacao='5', dsc_classe_obrigacao='EMPATE', txt_mascara_natureza='3')
    assert [r.dsc_classe_obrigacao for r in regras_em_ordem() if r.dsc_regra.startswith("AL44B")] == \
        ['ANTES', 'EMPATE', 'DEPOIS']
    importar_posicao(DIA, [_linha("A", "339039")])
    assert _classes()["A"][1] == 'ANTES'



def test_inativar_duas_vezes_e_editar_inativa(ilha, client):
    from fluxocaixa.services import classificacao_obrigacao_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    r = _regra()
    s.inativar(r.seq_regra_classificacao)
    with pytest.raises(RegraNegocioError, match="^A regra de classificação já está inativa.$"):
        s.inativar(r.seq_regra_classificacao)
    resposta = client.get(f'/programacao-financeira/regras-obrigacao?editar={r.seq_regra_classificacao}',
                          headers={'accept': 'application/json'})
    assert resposta.status_code == 400 and resposta.json()['detail'] == s.MSG_INATIVA


def test_classe_de_prioridade_com_escala_e_contador_de_nao_classificadas(ilha):
    from fluxocaixa.services.classificacao_obrigacao_service import normalizar_classe
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    assert [normalizar_classe(v) for v in (" 10.0 ", 10.0, "010", None, "1.5", "².0")] == \
        ["10", "10", "010", "", "1.5", "².0"]
    _regra("AL44B vinc 10", txt_mascara_natureza='', cod_classe_prioridade='10', dsc_classe_obrigacao='VINC10')
    r = importar_posicao(DIA, [_linha("A", "339039", cod_classe_prioridade="10.0"),
                               _linha("B", "339039", cod_classe_prioridade="11")])
    assert _classes()["A"][1] == 'VINC10' and r.nao_classificadas == 1
