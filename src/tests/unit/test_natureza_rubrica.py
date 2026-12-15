"""Unitários — correspondência natureza da despesa → rubrica (desembolso
R47–R48, controle-acesso R22; CH-45c).

Ilha: ano 2109 (relógio em 20/03/2109, plano próprio por monkeypatch de
`resolver_exercicio_do_plano`), órgão 974601, rubricas "AL45C …". Dados
fictícios.
"""
import json
from datetime import date, datetime, timezone

import pytest

ANO = 2109
DIA = date(2109, 3, 10)
ORGAO = 974601
_HTML = {'accept': 'text/html'}


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, LoteDocumento, LoteDocumentoItem, NaturezaRubrica, Orgao,
                                   PosicaoDocumento, Qualificador)

    sessao = _db().session
    sessao.rollback()
    lotes = [l for (l,) in sessao.query(LoteDocumento.seq_lote_documento).filter(LoteDocumento.num_ano_exercicio == ANO)]
    if lotes:
        LoteDocumentoItem.query.filter(LoteDocumentoItem.seq_lote_documento.in_(lotes)).delete(
            synchronize_session=False)
        LoteDocumento.query.filter(LoteDocumento.seq_lote_documento.in_(lotes)).delete(synchronize_session=False)
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ANO).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao == ORGAO).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    raizes = {q.cod_rubrica_raiz or q.seq_qualificador for q in quals}
    if raizes:
        NaturezaRubrica.query.filter(NaturezaRubrica.cod_rubrica_raiz.in_(raizes)).delete(synchronize_session=False)
    for q in quals:
        q.cod_qualificador_pai = None
    sessao.flush()
    for q in quals:
        sessao.delete(q)
    sessao.commit()
    # SQLite reaproveita o rowid depois do DELETE em massa: o objeto antigo não
    # pode ficar no identity map com o mesmo id da linha nova
    sessao.expunge_all()


@pytest.fixture()
def plano(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao, Qualificador
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service, qualificador_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    # a trava pelo caixa (CH-46a) tem testes próprios; aqui o caixa vazio recusaria tudo
    from fluxocaixa.services import trava_lote_service as _trava
    monkeypatch.setattr(_trava, 'trava_ligada', lambda: False)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session

    def q(numero, pai=None, status='A'):
        item = Qualificador(num_qualificador=numero, dsc_qualificador=f"AL45C {numero}", num_ano_exercicio=ANO,
                            ind_status=status, cod_qualificador_pai=pai.seq_qualificador if pai else None)
        sessao.add(item)
        sessao.flush()
        return item

    desp = q("2.947")
    pessoal, custeio = q("2.947.1", desp), q("2.947.2", desp)
    inativa = q("2.947.3", desp, status='I')
    receita = q("1.947")
    rec1 = q("1.947.1", receita)
    sessao.add(Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Rubrica", ind_status='A'))
    sessao.commit()
    yield {'desp': desp, 'pessoal': pessoal, 'custeio': custeio, 'inativa': inativa, 'rec1': rec1}
    _limpar()


def _criar(mascara, rubrica, ordem='10'):
    from fluxocaixa.services import natureza_rubrica_service as s

    return s.criar({'txt_mascara_natureza': mascara, 'num_rubrica': rubrica, 'num_ordem_avaliacao': ordem})


# ---------------------------------------------------------------- cadastro

def test_criar_guarda_a_raiz(plano):
    regra = _criar("3.1.90", "2.947.1")
    assert (regra.txt_mascara_natureza, regra.cod_rubrica_raiz, regra.num_ordem_avaliacao, regra.ind_status) == (
        "3190", plano['pessoal'].cod_rubrica_raiz or plano['pessoal'].seq_qualificador, 10, 'A')
    assert regra.cod_pessoa_inclusao == 1


@pytest.mark.parametrize("dados, mensagem", [
    ({'txt_mascara_natureza': ''}, "Informe a máscara da natureza."),
    ({'txt_mascara_natureza': '..'}, "Informe a máscara da natureza."),
    ({'txt_mascara_natureza': '31a'}, "A máscara da natureza aceita só dígitos e _."),
    ({'txt_mascara_natureza': '3١'}, "A máscara da natureza aceita só dígitos e _."),
    ({'txt_mascara_natureza': '1' * 21}, "A máscara da natureza tem no máximo 20 caracteres."),
    ({'txt_mascara_natureza': '3\x00'}, "O texto não pode ter caracteres de controle."),
    ({'num_ordem_avaliacao': 'x'}, "Informe a ordem de avaliação (inteiro de 0 a 9999)."),
    ({'num_ordem_avaliacao': '10000'}, "Informe a ordem de avaliação (inteiro de 0 a 9999)."),
    ({'num_ordem_avaliacao': '9' * 5000}, "Informe a ordem de avaliação (inteiro de 0 a 9999)."),
    ({'num_rubrica': ''}, "Informe a rubrica."),
    ({'num_rubrica': '9.9.9'}, "Rubrica 9.9.9 não encontrada no plano de 2109."),
    ({'num_rubrica': '2.947.3'}, "A rubrica 2.947.3 precisa ser folha ativa de despesa."),   # inativa (R3)
    ({'num_rubrica': '2.947'}, "A rubrica 2.947 precisa ser folha ativa de despesa."),
    ({'num_rubrica': '1.947.1'}, "A rubrica 1.947.1 precisa ser folha ativa de despesa."),
])
def test_validacao(plano, dados, mensagem):
    from fluxocaixa.services import natureza_rubrica_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    base = {'txt_mascara_natureza': '3190', 'num_rubrica': '2.947.1', 'num_ordem_avaliacao': '10'}
    base.update(dados)
    with pytest.raises(RegraNegocioError) as exc:
        s.criar(base)
    assert exc.value.mensagem == mensagem


def test_sem_plano(plano, monkeypatch):
    from fluxocaixa.services import qualificador_service
    from fluxocaixa.services.validacao import RegraNegocioError

    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: None)
    with pytest.raises(RegraNegocioError, match="Não há plano de rubricas cadastrado."):
        _criar("3190", "2.947.1")


def test_mascara_repetida_entre_ativas(plano):
    from fluxocaixa.services import natureza_rubrica_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    a = _criar("3190", "2.947.1")
    with pytest.raises(RegraNegocioError, match="Já existe correspondência ativa para a máscara 3190."):
        _criar("3.1.90", "2.947.2")
    s.alterar(a.seq_natureza_rubrica, {'txt_mascara_natureza': '3190', 'num_rubrica': '2.947.2',
                                       'num_ordem_avaliacao': '5'})   # a própria não conta
    s.inativar(a.seq_natureza_rubrica)
    assert _criar("3190", "2.947.1").ind_status == 'A'   # inativa não bloqueia


def test_alterar_e_inativar(plano):
    from fluxocaixa.services import natureza_rubrica_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    a = _criar("3190", "2.947.1")
    s.alterar(a.seq_natureza_rubrica, {'txt_mascara_natureza': '33', 'num_rubrica': '2.947.2',
                                       'num_ordem_avaliacao': '7'})
    _db().session.expire_all()
    a = s.obter(a.seq_natureza_rubrica)
    assert (a.txt_mascara_natureza, a.cod_rubrica_raiz, a.num_ordem_avaliacao, a.cod_pessoa_alteracao) == (
        "33", plano['custeio'].cod_rubrica_raiz or plano['custeio'].seq_qualificador, 7, 1)
    s.inativar(a.seq_natureza_rubrica)
    with pytest.raises(RegraNegocioError, match="A correspondência já está inativa."):
        s.inativar(a.seq_natureza_rubrica)
    with pytest.raises(RegraNegocioError, match="Correspondência inativa não pode ser alterada."):
        s.alterar(a.seq_natureza_rubrica, {})
    for seq in (None, 0, -1, 2 ** 31, "1", 99999999):
        with pytest.raises(RegraNegocioError, match="Correspondência não encontrada."):
            s.obter(seq)


# ---------------------------------------------------------------- resolução

def test_primeira_que_casa_pela_ordem(plano):
    from fluxocaixa.services import natureza_rubrica_service as s

    _criar("3", "2.947.2", ordem='20')
    especifica = _criar("3190", "2.947.1", ordem='10')
    r = s.resolver("3.1.90.11.00", ANO)
    assert (r.regra.seq_natureza_rubrica, r.rubrica.num_qualificador, r.motivo) == (
        especifica.seq_natureza_rubrica, "2.947.1", '')
    assert s.resolver("33903900", ANO).rubrica.num_qualificador == "2.947.2"
    sem = s.resolver("44905200", ANO)
    assert (sem.regra, sem.rubrica, sem.motivo) == (None, None, "sem correspondência")


def test_empate_de_ordem_vale_a_mais_antiga(plano):
    from fluxocaixa.services import natureza_rubrica_service as s

    _criar("31", "2.947.1", ordem='10')
    _criar("3", "2.947.2", ordem='10')
    assert s.resolver("31901100", ANO).rubrica.num_qualificador == "2.947.1"


def test_rubrica_que_deixou_de_ser_folha_nao_resolve(plano):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services import natureza_rubrica_service as s

    _criar("3190", "2.947.1")
    filha = Qualificador(num_qualificador="2.947.1.1", dsc_qualificador="AL45C filha", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=plano['pessoal'].seq_qualificador)
    _db().session.add(filha)
    _db().session.commit()
    r = s.resolver("31901100", ANO)
    assert r.rubrica is None and r.regra is not None and "não é folha ativa de despesa" in r.motivo
    linhas = s.listar()
    assert [(g.txt_mascara_natureza, valida) for g, _rubrica, valida in linhas
            if g.txt_mascara_natureza == "3190"] == [("3190", False)]


def test_listar_por_situacao(plano):
    from fluxocaixa.services import natureza_rubrica_service as s

    a, b = _criar("3190", "2.947.1", '20'), _criar("33", "2.947.2", '5')
    s.inativar(a.seq_natureza_rubrica)
    ativos = [g.seq_natureza_rubrica for g, _r, _v in s.listar('ativo')]
    assert b.seq_natureza_rubrica in ativos and a.seq_natureza_rubrica not in ativos
    assert a.seq_natureza_rubrica in [g.seq_natureza_rubrica for g, _r, _v in s.listar('inativo')]
    todos = [g.seq_natureza_rubrica for g, _r, _v in s.listar('todos')]
    assert todos.index(b.seq_natureza_rubrica) < todos.index(a.seq_natureza_rubrica)   # pela ordem


# ---------------------------------------------------------------- lote (R48)

def _importar(itens, dia=DIA):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    importar_posicao(dia, [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=d, cod_fonte=f, cod_natureza=n,
                                          dat_emissao="2109-03-01", dat_programacao="2109-03-12",
                                          val_documento="10") for d, f, n in itens])


def test_pendencias_no_lote(plano, client):
    from fluxocaixa.services import lote_documento_service as lotes
    from fluxocaixa.services import natureza_rubrica_service as s

    _criar("3190", "2.947.1")
    _importar([("NE1", "500", "31901100"), ("NE2", "500", "33903900"), ("NE2", "501", "44905200"),
               ("NE3", "500", "33903900")])
    lote = lotes.registrar(json.dumps([{'orgao': ORGAO, 'documento': d} for d in ("NE1", "NE2", "NE3")]), "F")
    assert s.pendencias_do_lote(lote) == {(ORGAO, "NE2"): ["3.3.90.39.00", "4.4.90.52.00"],
                                          (ORGAO, "NE3"): ["3.3.90.39.00"]}
    pagina = client.get(f'/programacao-financeira/lotes/{lote.seq_lote_documento}').text
    assert 'data-testid="aviso-sem-rubrica"' in pagina and '2 documento(s) com natureza sem rubrica' in pagina
    assert 'sem rubrica: 3.3.90.39.00, 4.4.90.52.00' in pagina
    _criar("33", "2.947.2")
    _criar("44", "2.947.2")
    _db().session.expire_all()
    assert s.pendencias_do_lote(lote) == {}
    lotes.recusar(lote.seq_lote_documento, "fim")
    _db().session.expire_all()
    from fluxocaixa.models import LoteDocumento

    assert s.pendencias_do_lote(_db().session.get(LoteDocumento, lote.seq_lote_documento)) == {}


def test_pendencias_ignoram_lote_encerrado(plano):
    from fluxocaixa.models import LoteDocumento
    from fluxocaixa.services import lote_documento_service as lotes
    from fluxocaixa.services import natureza_rubrica_service as s

    _importar([("NE1", "500", "44905200")])
    lote = lotes.registrar(json.dumps([{'orgao': ORGAO, 'documento': "NE1"}]), "F")
    assert s.pendencias_do_lote(lote) == {(ORGAO, "NE1"): ["4.4.90.52.00"]}
    lotes.recusar(lote.seq_lote_documento, "fim")
    _db().session.expire_all()
    assert s.pendencias_do_lote(_db().session.get(LoteDocumento, lote.seq_lote_documento)) == {}


# ---------------------------------------------------------------- telas e permissões

def test_tela_incluir_editar_inativar(plano, client):
    tela = '/programacao-financeira/rubricas-natureza'
    assert 'data-testid="form-natureza-rubrica"' in client.get(tela).text
    r = client.post(tela, data={'txt_mascara_natureza': '3190', 'num_rubrica': '2.947.1', 'num_ordem_avaliacao': '10'},
                    follow_redirects=False)
    assert r.status_code == 303
    from fluxocaixa.models import NaturezaRubrica

    regra = NaturezaRubrica.query.filter_by(txt_mascara_natureza='3190', ind_status='A').one()
    lista = client.get(tela).text
    assert f'natureza-rubrica-{regra.seq_natureza_rubrica}' in lista and '2.947.1 - AL45C 2.947.1' in lista
    edicao = client.get(tela, params={'editar': regra.seq_natureza_rubrica}).text
    assert 'value="2.947.1"' in edicao and f'/{regra.seq_natureza_rubrica}/alterar' in edicao
    r = client.post(f'{tela}/{regra.seq_natureza_rubrica}/alterar',
                    data={'txt_mascara_natureza': '3190', 'num_rubrica': '2.947', 'num_ordem_avaliacao': '10'},
                    headers=_HTML, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, f'{tela}?editar={regra.seq_natureza_rubrica}')
    r = client.post(f'{tela}/{regra.seq_natureza_rubrica}/inativar', follow_redirects=False)
    assert r.status_code == 303
    for url in (f'{tela}?editar={regra.seq_natureza_rubrica}', f'{tela}?editar=abc', f'{tela}?editar=99999999'):
        r = client.get(url, headers=_HTML, follow_redirects=False)
        assert (r.status_code, r.headers['location']) == (303, tela), url
    r = client.post(f'{tela}/abc/inativar', headers=_HTML, follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, tela)
    r = client.post(tela, files={'num_rubrica': ('x.txt', b'1')}, data={'txt_mascara_natureza': '3'},
                    headers=_HTML, follow_redirects=False)
    assert r.status_code == 303   # arquivo no lugar do texto: recusa, não 500


def test_rubrica_fora_do_plano_na_lista(plano, client, monkeypatch):
    _criar("3190", "2.947.1")
    from fluxocaixa.services import qualificador_service

    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: 1901)
    assert 'data-testid="fora-do-plano"' in client.get('/programacao-financeira/rubricas-natureza').text


def _remover_perfil(cod):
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


def test_permissoes(plano, app):
    from fastapi.testclient import TestClient

    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS
    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    assert "natureza_rubrica.consultar" in MATRIZ_PERFIS["OPERADOR"] and "natureza_rubrica.consultar" in MATRIZ_PERFIS["CONSULTA"]
    assert "natureza_rubrica.manter" not in MATRIZ_PERFIS["OPERADOR"]
    assert "natureza_rubrica.manter" in MATRIZ_PERFIS["GESTOR_FINANCEIRO"]
    regra = _criar("3190", "2.947.1")
    cod = "AL45C_CONS"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL45C", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        for codigo in ("dashboard.exibir", "natureza_rubrica.consultar", "documento_pagar.consultar"):
            p = Permissao.query.filter_by(cod_permissao=codigo).one()
            _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        tela = tc.get('/programacao-financeira/rubricas-natureza')
        assert tela.status_code == 200 and 'form-natureza-rubrica' not in tela.text and 'aba-rubricas' in tela.text
        assert tc.post('/programacao-financeira/rubricas-natureza', data={}).status_code == 403
        assert tc.post(f'/programacao-financeira/rubricas-natureza/{regra.seq_natureza_rubrica}/inativar').status_code == 403
        assert tc.post(f'/programacao-financeira/rubricas-natureza/{regra.seq_natureza_rubrica}/alterar',
                       data={}).status_code == 403
    finally:
        _remover_perfil(cod)


def test_valores_nao_texto_no_servico(plano):
    """Chamada direta ao serviço: número vale como texto, None como vazio."""
    from fluxocaixa.services import natureza_rubrica_service as s
    from fluxocaixa.services.validacao import RegraNegocioError

    regra = s.criar({'txt_mascara_natureza': 3190, 'num_rubrica': '2.947.1', 'num_ordem_avaliacao': 10})
    assert (regra.txt_mascara_natureza, regra.num_ordem_avaliacao) == ("3190", 10)
    with pytest.raises(RegraNegocioError) as exc:
        s.criar({'txt_mascara_natureza': '33', 'num_rubrica': None, 'num_ordem_avaliacao': '1'})
    assert exc.value.mensagem == "Informe a rubrica."



def test_raiz_atravessa_os_exercicios_com_o_resolvedor_real(plano, monkeypatch):
    """M2: sem monkeypatch do plano — a correspondência cadastrada em 2109
    resolve, em 2110, para a rubrica de mesma raiz e outro código; ano sem
    plano próprio cai no plano anterior."""
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services import natureza_rubrica_service as s
    from fluxocaixa.services import qualificador_service as q

    monkeypatch.setattr(q, 'resolver_exercicio_do_plano', lambda ano: q._resolver_entre(q.exercicios_com_plano(), ano))
    _criar("3190", "2.947.1")
    sessao = _db().session
    raiz_pessoal = plano['pessoal'].cod_rubrica_raiz or plano['pessoal'].seq_qualificador
    try:
        desp = Qualificador(num_qualificador="2.947", dsc_qualificador="AL45C 2110", num_ano_exercicio=2110,
                            ind_status='A', cod_rubrica_raiz=plano['desp'].cod_rubrica_raiz or plano['desp'].seq_qualificador)
        sessao.add(desp)
        sessao.flush()
        sessao.add(Qualificador(num_qualificador="2.947.7", dsc_qualificador="AL45C renumerada", num_ano_exercicio=2110,
                                ind_status='A', cod_qualificador_pai=desp.seq_qualificador, cod_rubrica_raiz=raiz_pessoal))
        sessao.commit()
        assert s.resolver("31901100", 2109).rubrica.num_qualificador == "2.947.1"
        assert s.resolver("31901100", 2110).rubrica.num_qualificador == "2.947.7"
        assert s.resolver("31901100", 2111).rubrica.num_qualificador == "2.947.7"   # sem plano: o anterior
    finally:
        sessao.rollback()
        quals = Qualificador.query.filter_by(num_ano_exercicio=2110).all()
        for item in quals:
            item.cod_qualificador_pai = None
        sessao.flush()
        for item in quals:
            sessao.delete(item)
        sessao.commit()


def test_consultas_nao_crescem_com_as_naturezas(plano):
    """M1: o plano é carregado uma vez por chamada, não por linha."""
    from sqlalchemy import event

    from fluxocaixa.services import lote_documento_service as lotes
    from fluxocaixa.services import natureza_rubrica_service as s

    def contar(funcao):
        contagem = []
        motor = _db().session.get_bind()
        ouvinte = lambda *a, **k: contagem.append(1)   # noqa: E731
        event.listen(motor, 'before_cursor_execute', ouvinte)
        try:
            funcao()
        finally:
            event.remove(motor, 'before_cursor_execute', ouvinte)
        return len(contagem)

    _criar("3190", "2.947.1")
    _importar([(f"NE{n}", "500", f"3{n:07d}") for n in range(5)])
    lote5 = lotes.registrar(json.dumps([{'orgao': ORGAO, 'documento': f"NE{n}"} for n in range(5)]), "F")
    poucas = contar(lambda: s.pendencias_do_lote(lote5))
    lotes.recusar(lote5.seq_lote_documento, "x")
    _importar([(f"NE{n}", "500", f"3{n:07d}") for n in range(40)])
    lote40 = lotes.registrar(json.dumps([{'orgao': ORGAO, 'documento': f"NE{n}"} for n in range(40)]), "F")
    _db().session.expire_all()
    lote40 = _db().session.get(type(lote40), lote40.seq_lote_documento)
    _ = lote40.itens
    muitas = contar(lambda: s.pendencias_do_lote(lote40))
    assert muitas <= poucas + 1, (poucas, muitas)
    for n in range(30):
        _criar(f"9{n:02d}", "2.947.2", ordem=str(n))
    assert contar(lambda: s.listar()) <= 6


def test_natureza_vazia_tem_rotulo(plano):
    """R1: documento sem natureza aparece como "(sem natureza)"."""
    from fluxocaixa.services import lote_documento_service as lotes
    from fluxocaixa.services import natureza_rubrica_service as s

    _importar([("NE1", "500", "")])
    lote = lotes.registrar(json.dumps([{'orgao': ORGAO, 'documento': "NE1"}]), "F")
    assert s.pendencias_do_lote(lote) == {(ORGAO, "NE1"): ["(sem natureza)"]}


def test_mascara_ativa_unica_no_banco(plano):
    """R4: o índice parcial recusa a segunda ativa mesmo sem a validação."""
    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.models import NaturezaRubrica

    a = _criar("3190", "2.947.1")
    _db().session.add(NaturezaRubrica(txt_mascara_natureza="3190", cod_rubrica_raiz=a.cod_rubrica_raiz,
                                      num_ordem_avaliacao=1, ind_status='A', dat_inclusao=DIA))
    with pytest.raises(IntegrityError):
        _db().session.commit()
    _db().session.rollback()
    _db().session.add(NaturezaRubrica(txt_mascara_natureza="3190", cod_rubrica_raiz=a.cod_rubrica_raiz,
                                      num_ordem_avaliacao=1, ind_status='I', dat_inclusao=DIA))
    _db().session.commit()   # inativa não conta
