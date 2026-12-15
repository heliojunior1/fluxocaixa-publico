"""Unitários — fila de documentos a pagar (desembolso R32–R37, controle-acesso
R19, extracao R41; CH-44c).

Ilha: ano 2105 (relógio em 20/03/2105), órgãos 974441 e 974442. Dados
fictícios.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

DIA = date(2105, 3, 10)
_HTML = {'accept': 'text/html'}
ORGAO, ORGAO2 = 974441, 974442


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import DocumentoPagar, Orgao, PosicaoDocumento

    sessao = _db().session
    sessao.rollback()
    DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == 2105).delete(synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == 2105).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao.in_([ORGAO, ORGAO2])).delete(synchronize_session=False)
    sessao.commit()


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Orgao
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service
    from fluxocaixa.services.documento_pagar_service import _norm_conta

    definir_usuario_corrente(1)
    _limpar()
    _db().session.add_all([Orgao(cod_orgao=ORGAO, nom_orgao="Órgão Fila A", ind_status='A'),
                           Orgao(cod_orgao=ORGAO2, nom_orgao="Órgão Fila B", ind_status='A')])
    _db().session.commit()
    relogio_fixo(datetime(2105, 3, 20, 12, tzinfo=timezone.utc))
    # Conta Única fictícia 0001/99999: conta diferente marca "outra conta"
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: (_norm_conta('0001'), _norm_conta('99999')))
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    yield
    _limpar()


def _linha(documento, orgao=ORGAO, **kw):
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento

    dados = dict(cod_orgao=str(orgao), cod_documento=documento, cod_fonte="500", cod_natureza="339039",
                 dat_emissao="2105-03-01", dat_programacao="2105-03-12", val_documento="10",
                 num_agencia="0001", num_conta="99999")
    dados.update(kw)
    return LinhaDocumento(**dados)


def _importar(linhas, dia=DIA):
    from fluxocaixa.services.documento_pagar_service import importar_posicao

    resultado = importar_posicao(dia, linhas)
    assert resultado.com_erro == 0, resultado.detalhe_erros
    return resultado


def _filtro(**kw):
    from fluxocaixa.services.fila_documentos_service import Filtro

    return Filtro(**kw)


def _docs(pagina):
    return [(d.cod_orgao, d.cod_documento) for d in pagina.documentos]


# ---------------------------------------------------------------- consulta

def test_sem_posicao_devolve_vazio(ilha):
    from fluxocaixa.services import fila_documentos_service as fila

    pagina = fila.consultar(_filtro())
    assert (pagina.posicao, pagina.documentos, pagina.quantidade, pagina.total) == (None, [], 0, Decimal(0))
    assert fila.opcoes() == {'orgaos': [], 'fontes': [], 'competencias': [], 'classes': [], 'credores': []}
    assert fila.outra_conta() == (None, [])
    with pytest.raises(Exception, match="Não há posição"):
        fila.detalhe(ORGAO, "NE1")


def test_documento_inteiro_quando_um_item_casa(ilha):
    """desembolso R33: o filtro escolhe o documento; valor soma os itens,
    retenção é a maior (repetida nos itens)."""
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha("NE1", cod_fonte="500", cod_natureza="339039", val_documento="10", val_retencao="2"),
               _linha("NE1", cod_fonte="501", cod_natureza="319011", val_documento="5.50", val_retencao="2"),
               _linha("NE2", cod_fonte="501", val_documento="7")])
    pagina = fila.consultar(_filtro(fontes=["500"]), DIA)
    assert _docs(pagina) == [(ORGAO, "NE1")]
    doc = pagina.documentos[0]
    assert (doc.valor, doc.retencao, doc.itens) == (Decimal("15.50"), Decimal("2"), 2)
    assert (pagina.quantidade, pagina.total) == (1, Decimal("15.50"))
    tudo = fila.consultar(_filtro(), DIA)
    assert tudo.quantidade == 2 and tudo.total == Decimal("22.50")


def test_ultima_posicao_ate_hoje(ilha, relogio_fixo):
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha("NE-VELHA")], date(2105, 3, 9))
    _importar([_linha("NE-NOVA")], DIA)
    # posição gravada quando o relógio estava adiante: depois de hoje, não é a da tela
    relogio_fixo(datetime(2105, 3, 25, 12, tzinfo=timezone.utc))
    _importar([_linha("NE-FUTURA")], date(2105, 3, 25))
    relogio_fixo(datetime(2105, 3, 20, 12, tzinfo=timezone.utc))
    assert _docs(fila.consultar(_filtro())) == [(ORGAO, "NE-NOVA")]
    assert _docs(fila.consultar(_filtro(), date(2105, 3, 9))) == [(ORGAO, "NE-VELHA")]


@pytest.mark.parametrize("filtro, esperados", [
    ({'emissao_ate': date(2105, 3, 1)}, ["A"]),
    ({'programacao_de': date(2105, 3, 13)}, ["B", "C"]),
    ({'programacao_de': date(2105, 3, 12)}, ["A", "B", "C"]),   # limite inclusivo
    ({'programacao_ate': date(2105, 3, 12)}, ["A"]),
    ({'competencias': ["2105-02"]}, ["B"]),
    ({'competencias': ["SEM"]}, ["A", "C"]),
    ({'competencias': ["2105-02", "sem"]}, ["A", "B", "C"]),
    ({'orgaos': [ORGAO2]}, ["C"]),
    ({'tipo': 'D'}, []),
    ({'tipo': 'O'}, ["A", "B", "C"]),
    ({'classes': ["NAO_CLASSIFICADA"]}, ["A", "B", "C"]),
    ({'classes': ["PESSOAL"]}, []),
    ({'situacao': 'E'}, ["B"]),
    ({'natureza': '3.3.90'}, ["A", "C"]),
    ({'natureza': '3190'}, ["B"]),
    ({'natureza': '9039'}, []),                 # prefixo, não "contém"
    ({'credor': '12345678000199'}, ["B"]),
    ({'credor': '1234567800019'}, []),          # código exato, não "contém"
    ({'documento': 'ne_'}, ["B"]),              # _ é literal, não curinga
    ({'documento': '%'}, ["C"]),
    ({'documento': 'ne'}, ["A", "B"]),
])
def test_filtros(ilha, filtro, esperados):
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([
        _linha("NEXA", dat_emissao="2105-03-01", dat_programacao="2105-03-12"),
        _linha("NE_B", cod_natureza="319011", dat_emissao="2105-03-02", dat_programacao="2105-03-14",
               num_ano_competencia="2105", num_mes_competencia="2", cod_situacao="E", cod_credor="12345678000199"),
        _linha("X%C", orgao=ORGAO2, dat_emissao="2105-03-03", dat_programacao="2105-03-15"),
    ])
    nomes = {"NEXA": "A", "NE_B": "B", "X%C": "C"}
    assert sorted(nomes[d] for _, d in _docs(fila.consultar(_filtro(**filtro), DIA))) == esperados


def test_outra_conta_fica_fora_da_fila_e_tem_lista_propria(ilha):
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha("NE1"), _linha("NE2", cod_banco="001", num_agencia="0002", num_conta="123", val_documento="3"),
               _linha("NE3", cod_banco="001", num_agencia="0002", num_conta="123", val_documento="4.25"),
               _linha("NE3", cod_fonte="501", cod_banco="001", num_agencia="0002", num_conta="123",
                      val_documento="1"),
               _linha("NE4", orgao=ORGAO2, cod_banco="104", num_agencia="0003", num_conta="9", val_documento="1")])
    assert _docs(fila.consultar(_filtro(), DIA)) == [(ORGAO, "NE1")]
    assert sorted(d for _, d in _docs(fila.consultar(_filtro(outra_conta=True), DIA))) == ["NE2", "NE3", "NE4"]
    dia, linhas = fila.outra_conta(DIA)
    assert dia == DIA
    assert [(o, n, q, v) for o, _b, _a, n, q, v in linhas] == [(ORGAO, "123", 2, Decimal("8.25")),
                                                               (ORGAO2, "9", 1, Decimal("1.00"))]


def test_paginacao_50_por_pagina(ilha):
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha(f"NE{n:03d}", val_documento="1") for n in range(51)])
    primeira = fila.consultar(_filtro(), DIA, 1)
    assert (len(primeira.documentos), primeira.quantidade, primeira.paginas) == (50, 51, 2)
    assert primeira.total == Decimal("51.00")
    segunda = fila.consultar(_filtro(), DIA, 2)
    assert _docs(segunda) == [(ORGAO, "NE050")]
    assert fila.consultar(_filtro(), DIA, 99).pagina == 2      # além do fim: última
    assert fila.consultar(_filtro(), DIA, -3).pagina == 1


def test_ordem_por_programacao_e_documento(ilha):
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha("NE-B", dat_programacao="2105-03-12"), _linha("NE-A", dat_programacao="2105-03-13"),
               _linha("NE-0", dat_programacao="2105-03-12")])
    assert [d for _, d in _docs(fila.consultar(_filtro(), DIA))] == ["NE-0", "NE-B", "NE-A"]


# ---------------------------------------------------------------- validação

def test_validar_periodo_e_competencia():
    from fluxocaixa.services import fila_documentos_service as fila
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="não pode ser posterior"):
        fila.validar(_filtro(programacao_de=date(2105, 3, 2), programacao_ate=date(2105, 3, 1)))
    assert fila.validar(_filtro(programacao_de=date(2105, 3, 1), programacao_ate=date(2105, 3, 1)))
    for ruim in ("2105-13", "2105-00", "03/2105", "2105-3"):
        with pytest.raises(RegraNegocioError, match=f"Competência inválida: {ruim}"):
            fila.validar(_filtro(competencias=[ruim]))
    f = fila.validar(_filtro(competencias=[" 2105-12 ", "", "sem"], natureza="3.3.90.3٩9", credor=" X ",
                             documento=" d ", fontes=[" 500 ", ""], classes=["", "PESSOAL"], tipo=" o ",
                             situacao=""))
    assert f.competencias == ["2105-12", "SEM"]
    assert (f.natureza, f.credor, f.documento) == ("339039", "X", "d")
    assert (f.fontes, f.classes, f.tipo, f.situacao) == (["500"], ["PESSOAL"], "O", None)


def test_filtro_padrao():
    from fluxocaixa.services.fila_documentos_service import Filtro

    f = Filtro.padrao(date(2105, 3, 20))
    assert (f.emissao_ate, f.programacao_de, f.programacao_ate, f.situacao) == (
        date(2105, 3, 20), date(2105, 3, 1), date(2105, 3, 20), 'D')
    assert (f.competencias, f.orgaos, f.outra_conta) == ([], [], False)


@pytest.mark.parametrize("entrada, saida", [
    ("339039", "3.3.90.39"), ("33903901", "3.3.90.39.01"), ("33903", "33903"), ("3390", "3390"), ("", ""),
    (None, ""),
])
def test_natureza_com_pontos(entrada, saida):
    from fluxocaixa.services.fila_documentos_service import natureza_com_pontos

    assert natureza_com_pontos(entrada) == saida


# ---------------------------------------------------------------- opções e detalhe

def test_opcoes_da_posicao(ilha):
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha("NE1", num_ano_competencia="2105", num_mes_competencia="1", cod_credor="A2", nom_credor="beta"),
               _linha("NE2", orgao=ORGAO2, num_ano_competencia="2105", num_mes_competencia="2", cod_fonte="501",
                      cod_credor="Z1", nom_credor="Alfa"),
               _linha("NE3", cod_credor="Z9")])
    o = fila.opcoes(DIA)
    assert o['orgaos'] == [(ORGAO, f"{ORGAO} - Órgão Fila A"), (ORGAO2, f"{ORGAO2} - Órgão Fila B")]
    assert o['competencias'] == [("2105-02", "02/2105"), ("2105-01", "01/2105"), ("SEM", "Sem competência")]
    assert o['fontes'] == ["500", "501"]
    # pelo nome (sem caixa), sem nome no fim
    assert o['credores'] == [("Z1", "Z1 - Alfa"), ("A2", "A2 - beta"), ("Z9", "Z9")]
    assert o['classes'] == ["NAO_CLASSIFICADA"]


def test_detalhe(ilha):
    from fluxocaixa.services import fila_documentos_service as fila
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([_linha("NE1", cod_fonte="501", cod_natureza="33903901", val_documento="2", val_retencao="1",
                      dat_programacao="2105-03-14", cod_credor="C1", nom_credor="Credor"),
               _linha("NE1", cod_fonte="500", val_documento="3", val_retencao="1", dat_emissao="2105-02-27"),
               _linha("NE2", num_conta="123")])
    d = fila.detalhe(ORGAO, "NE1", DIA)
    assert (d['valor'], d['retencao'], d['outra_conta']) == (Decimal("5"), Decimal("1"), False)
    assert (d['emissao'], d['programacao']) == (date(2105, 2, 27), date(2105, 3, 12))
    assert [i['fonte'] for i in d['itens']] == ["500", "501"]
    assert d['itens'][1]['natureza'] == "3.3.90.39.01"
    assert fila.detalhe(ORGAO, "NE2", DIA)['outra_conta'] is True
    with pytest.raises(RegraNegocioError, match=f"O documento {ORGAO}/NE9 não está na fila de 10/03/2105"):
        fila.detalhe(ORGAO, "NE9", DIA)


# ---------------------------------------------------------------- telas

def test_tela_fila_padrao_filtro_e_detalhe(ilha, client):
    _importar([_linha("NE1", dat_programacao="2105-03-12", cod_situacao="D"),
               _linha("NE2", dat_programacao="2105-02-12", cod_situacao="D"),
               _linha("NE3", num_conta="123")])
    pagina = client.get('/programacao-financeira/fila')
    assert pagina.status_code == 200
    # valores iniciais: programação no mês corrente, situação disponível
    assert f'doc-{ORGAO}-NE1' in pagina.text and f'doc-{ORGAO}-NE2' not in pagina.text
    assert f'doc-{ORGAO}-NE3' not in pagina.text   # outra conta: lista própria
    filtrada = client.get('/programacao-financeira/fila', params={'documento': 'NE2'})
    assert f'doc-{ORGAO}-NE2' in filtrada.text and f'doc-{ORGAO}-NE1' not in filtrada.text
    assert f'/programacao-financeira/fila/documento?orgao={ORGAO}&amp;documento=NE1&amp;posicao=2105-03-10' \
        in pagina.text
    detalhe = client.get('/programacao-financeira/fila/documento', params={'orgao': ORGAO, 'documento': 'NE1'})
    assert detalhe.status_code == 200 and 'itens-documento' in detalhe.text
    outra = client.get('/programacao-financeira/fila/outra-conta')
    assert f'outra-conta-{ORGAO}-123' in outra.text


def test_tela_recusas_viram_mensagem(ilha, client):
    _importar([_linha("NE1")])
    for params in ({'programacao_de': '2105-03-05', 'programacao_ate': '2105-03-01'},
                   {'competencia': '2105-13'}, {'orgao': 'abc'}, {'orgao': '1234567890'},
                   {'posicao': 'ontem'}):
        r = client.get('/programacao-financeira/fila', params=params, follow_redirects=False, headers=_HTML)
        assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/fila'), params
    for params in ({'orgao': ORGAO, 'documento': 'NE9'}, {'orgao': '9' * 30, 'documento': 'NE1'},
                   {'orgao': ORGAO}, {'documento': 'NE1'}, {'orgao': ORGAO, 'documento': 'NE1', 'posicao': 'x'}):
        r = client.get('/programacao-financeira/fila/documento', params=params, follow_redirects=False, headers=_HTML)
        assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/fila'), params
    r = client.get('/programacao-financeira/fila/documento', params={'orgao': ORGAO, 'documento': 'NE9'},
                   follow_redirects=False, headers=_HTML)
    pagina = client.get('/programacao-financeira/fila', headers=_HTML)
    assert f"O documento {ORGAO}/NE9 não está na fila de 10/03/2105." in pagina.text


def test_tela_sem_posicao(ilha, client):
    r = client.get('/programacao-financeira/fila')
    assert r.status_code == 200 and 'sem-posicao' in r.text
    assert 'sem-posicao' in client.get('/programacao-financeira/fila/outra-conta').text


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


@pytest.mark.parametrize("permissoes, status", [
    (("dashboard.exibir",), 403),
    (("dashboard.exibir", "documento_pagar.consultar"), 200),
])
def test_permissao_da_fila(ilha, app, permissoes, status):
    """controle-acesso R19: só quem tem documento_pagar.consultar vê a fila e o menu."""
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "AL44D_CONS"
    try:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil AL44D", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        for codigo in permissoes:
            p = Permissao.query.filter_by(cod_permissao=codigo).one()
            _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        for rota in ('/programacao-financeira/fila', '/programacao-financeira/fila/outra-conta',
                     f'/programacao-financeira/fila/documento?orgao={ORGAO}&documento=NE1'):
            esperado = status if status == 403 or not rota.endswith('NE1') else 303
            assert tc.get(rota, headers=_HTML).status_code == esperado, rota
        menu = tc.get('/').text
        assert ('menu-fila-documentos' in menu) is (status == 200)
    finally:
        _remover_perfil(cod)


def test_permissao_no_catalogo():
    from fluxocaixa.auth.catalogo import MATRIZ_PERFIS, PERMISSOES

    assert "documento_pagar.consultar" in {c for c, _ in PERMISSOES}
    assert all("documento_pagar.consultar" in perms for perfil, perms in MATRIZ_PERFIS.items()
               if "regra_obrigacao.consultar" in perms)


# ---------------------------------------------------------------- extracao R41

def test_campos_do_mapeamento_por_destino():
    from fluxocaixa.extracao.mapeamento_json import _DESTINOS_MAPEAMENTO, CAMPOS_POR_DESTINO

    doc = set(CAMPOS_POR_DESTINO["DOCUMENTO_PAGAR"])
    assert {"cod_orgao", "cod_documento", "cod_fonte", "num_conta", "val_retencao"} <= doc
    assert not doc & {"val_saldo", "cod_fundo", "cod_fundo+dsc_fundo", "val_total"}
    saldo = set(CAMPOS_POR_DESTINO["SALDO_FUNDO"])
    assert {"val_saldo", "cod_fundo+dsc_fundo", "cod_documento"} <= saldo
    assert not saldo & {"cod_orgao", "val_total", "cod_fonte"}
    posicao = set(CAMPOS_POR_DESTINO["POSICAO_CONTABIL"])
    assert {"val_total", "cod_fonte", "num_conta", "dat_saldo"} <= posicao
    assert not posicao & {"val_saldo", "cod_orgao"}
    assert CAMPOS_POR_DESTINO["LANCAMENTO"] == CAMPOS_POR_DESTINO["ANULACAO"] == CAMPOS_POR_DESTINO["SALDO_FUNDO"]
    for campos in CAMPOS_POR_DESTINO.values():
        assert set(campos) - {"cod_fundo+dsc_fundo"} <= _DESTINOS_MAPEAMENTO


@pytest.mark.parametrize("tipo", ["API_REST", "BANCO_SQL"])
def test_formulario_entrega_campos_por_destino(app, _admin_pronto, client, tipo):
    r = client.get('/extracao/fontes/nova', params={'tipo': tipo})
    assert r.status_code == 200
    assert 'const CAMPOS_POR_DESTINO' in r.text and '"DOCUMENTO_PAGAR": [' in r.text
    assert 'fonte-somente-dias-sem-saldo-rotulo' in r.text and 'fonte-defasagem' in r.text


# ---------------------------------------------------------------- revisão (M1–M5, R2–R4, R7)

def test_documento_misto_e_todo_de_outra_conta(ilha):
    """M1: um item de outra conta leva o documento inteiro para a lista de
    outra conta — sem contar duas vezes."""
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha("NEMIX", val_documento="10"), _linha("NEMIX", cod_fonte="501", num_conta="123",
                                                           val_documento="90"),
               _linha("NE1", val_documento="1")])
    assert _docs(fila.consultar(_filtro(), DIA)) == [(ORGAO, "NE1")]
    outra = fila.consultar(_filtro(outra_conta=True), DIA)
    assert [(d.cod_documento, d.valor) for d in outra.documentos] == [("NEMIX", Decimal("100"))]
    _dia, linhas = fila.outra_conta(DIA)
    assert sorted((n, q, v) for _o, _b, _a, n, q, v in linhas) == [("123", 1, Decimal("90.00")),
                                                                   ("99999", 1, Decimal("10.00"))]
    assert fila.detalhe(ORGAO, "NEMIX", DIA)['outra_conta'] is True


def test_lista_usa_o_primeiro_item(ilha):
    """M4: credor, situação e classe do primeiro item (ordem do detalhe), não o
    mínimo de cada coluna."""
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha("NE1", cod_fonte="500", cod_credor="2", nom_credor="Alfa", cod_situacao="E"),
               _linha("NE1", cod_fonte="501", cod_credor="1", nom_credor="Zeta", cod_situacao="D")])
    d = fila.consultar(_filtro(situacao="E"), DIA).documentos[0]
    assert (d.cod_credor, d.nom_credor, d.situacao, d.tipo, d.classe) == ("2", "Alfa", "E", "O", "NAO_CLASSIFICADA")
    detalhe = fila.detalhe(ORGAO, "NE1", DIA)
    assert (detalhe['cod_credor'], detalhe['nom_credor'], detalhe['situacao']) == ("2", "Alfa", "E")


def test_posicao_pedida_sem_importacao_e_recusada(ilha, client):
    """M5: data sem posição importada é recusada, não vira fila vazia."""
    from fluxocaixa.services import fila_documentos_service as fila
    from fluxocaixa.services.validacao import RegraNegocioError

    _importar([], DIA)   # posição vazia existe: fila zerada
    assert fila.consultar(_filtro(), DIA).quantidade == 0
    for funcao in (lambda: fila.consultar(_filtro(), date(2105, 3, 5)), lambda: fila.outra_conta(date(2105, 3, 5)),
                   lambda: fila.detalhe(ORGAO, "NE1", date(2105, 3, 5))):
        with pytest.raises(RegraNegocioError, match="Não há posição da fila de documentos em 05/03/2105."):
            funcao()
    for rota in ('/programacao-financeira/fila', '/programacao-financeira/fila/outra-conta'):
        r = client.get(rota, params={'posicao': '2105-03-05'}, follow_redirects=False, headers=_HTML)
        assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/fila'), rota
    pagina = client.get('/programacao-financeira/fila', params={'posicao': '2105-03-10'})
    assert 'data-testid="filtro-posicao"' in pagina.text
    assert 'href="/programacao-financeira/fila/outra-conta?posicao=2105-03-10"' in pagina.text


def test_documento_com_barra_abre_o_detalhe(ilha, client):
    """M2: código de documento com "/" (numeração comum) abre pelo link da lista."""
    _importar([_linha("2105NE/001")])
    pagina = client.get('/programacao-financeira/fila')
    assert 'documento=2105NE%2F001' in pagina.text
    detalhe = client.get('/programacao-financeira/fila/documento',
                         params={'orgao': ORGAO, 'documento': '2105NE/001', 'posicao': '2105-03-10'})
    assert detalhe.status_code == 200 and '2105NE/001' in detalhe.text


def test_entradas_hostis(ilha, client):
    """R2–R4: NUL descartado, página inválida volta à fila, eco curto."""
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha("NE1")])
    assert fila.validar(_filtro(documento="N\x00E1", credor="\x00")).documento == "NE1"
    r = client.get('/programacao-financeira/fila', params={'pagina': 'abc'}, follow_redirects=False, headers=_HTML)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/fila')
    r = client.get('/programacao-financeira/fila', params={'orgao': 'x' * 6000}, headers=_HTML)
    assert ('Órgão inválido: ' + 'x' * 30 + '….') in r.text
    assert fila.msg_competencia('9' * 50) == f"Competência inválida: {'9' * 30}…. Use AAAA-MM."


def test_abas_conforme_permissao(ilha, app):
    """desembolso R37: a aba Regras só com regra_obrigacao.consultar; a tela de
    regras só mostra as abas com documento_pagar.consultar."""
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    def entrar(cod, permissoes):
        perfil = Perfil(cod_perfil=cod, dsc_perfil=f"Perfil {cod}", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
        for codigo in ("dashboard.exibir", *permissoes):
            p = Permissao.query.filter_by(cod_permissao=codigo).one()
            _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=p.seq_permissao))
        _db().session.commit()
        login, senha, _ = criar_usuario_com_perfil(cod)
        tc = TestClient(app, follow_redirects=False)
        assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
        return tc

    try:
        so_fila = entrar("AL44D_FILA", ("documento_pagar.consultar",))
        pagina = so_fila.get('/programacao-financeira/fila', headers=_HTML).text
        assert 'aba-fila' in pagina and 'aba-outra-conta' in pagina and 'aba-regras' not in pagina
        so_regras = entrar("AL44D_REGRA", ("regra_obrigacao.consultar",))
        regras = so_regras.get('/programacao-financeira/regras-obrigacao', headers=_HTML)
        assert regras.status_code == 200 and 'abas-programacao' not in regras.text
        ambos = entrar("AL44D_AMBOS", ("documento_pagar.consultar", "regra_obrigacao.consultar"))
        regras = ambos.get('/programacao-financeira/regras-obrigacao', headers=_HTML).text
        assert 'aba-regras' in regras and 'aba-fila' in regras
    finally:
        for cod in ("AL44D_FILA", "AL44D_REGRA", "AL44D_AMBOS"):
            _remover_perfil(cod)


def test_item_inativo_de_outra_conta_nao_marca_o_documento(ilha):
    """M1: a reimportação que tira o item de outra conta devolve o documento à
    fila principal (o item inativado não conta)."""
    from fluxocaixa.services import fila_documentos_service as fila

    _importar([_linha("NEMIX"), _linha("NEMIX", cod_fonte="501", num_conta="123")])
    _importar([_linha("NEMIX")])
    assert _docs(fila.consultar(_filtro(), DIA)) == [(ORGAO, "NEMIX")]
    assert fila.outra_conta(DIA)[1] == []
