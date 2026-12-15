"""Versão lida pelo DFC e lista de cenários (previsao R50, R51; CH-40b + CH-40c).

Cenários "Cenário VL40U …" sem rubricas próprias (a faixa, as marcas e a
lista não dependem delas); perfis de teste "VL40U_…".
"""
import json

import pytest

from fluxocaixa.services import projecao_versao_service as pv


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, ProjecaoValor, ProjecaoVersao, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário VL40U %")).all():
        for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).all():
            ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
            sessao.delete(v)
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.commit()


@pytest.fixture()
def cenario(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    definir_usuario_corrente(1)
    _limpar()

    def criar(nome):
        from fluxocaixa.models import ProjecaoValor, ProjecaoVersao

        seq = criar_simulador_cenario(
            nom_cenario=f"Cenário VL40U {nome}", dsc_cenario="vl40u", ano_base=2026, num_periodos=12,
            tipo_cenario_receita='', config_receita={}, tipo_cenario_despesa='', config_despesa={},
            user_id=1).seq_simulador_cenario
        # o SQLite reaproveita seq apagado: versões órfãs de outro teste
        for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=seq).all():
            ProjecaoValor.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
            _db().session.delete(v)
        _db().session.commit()
        return seq
    yield criar
    _limpar()


def _cliente_com(app, permissoes):
    from fastapi.testclient import TestClient

    from fluxocaixa.models import Perfil, PerfilPermissao, Permissao
    from tests.features.conftest_permissoes import criar_usuario_com_perfil

    cod = "VL40U_" + "_".join(p.split(".")[-1] for p in permissoes)
    perfil = Perfil.query.filter_by(cod_perfil=cod).first()
    if perfil is None:
        perfil = Perfil(cod_perfil=cod, dsc_perfil="Perfil de teste VL40U", ind_status="A")
        _db().session.add(perfil)
        _db().session.flush()
    PerfilPermissao.query.filter_by(seq_perfil=perfil.seq_perfil).delete()
    for codigo in set(permissoes) | {"dashboard.exibir"}:
        permissao = Permissao.query.filter_by(cod_permissao=codigo).one()
        _db().session.add(PerfilPermissao(seq_perfil=perfil.seq_perfil, seq_permissao=permissao.seq_permissao))
    _db().session.commit()
    login, senha, _ = criar_usuario_com_perfil(cod)
    tc = TestClient(app, follow_redirects=False)
    assert tc.post("/login", data={"usuario": login, "senha": senha}).status_code in (302, 303)
    return tc


def _inativar(seq):
    from fluxocaixa.models import SimuladorCenario

    _db().session.get(SimuladorCenario, seq).ind_status = 'I'
    _db().session.commit()


@pytest.mark.parametrize("rota", ["", "/editar", "/metodos", "/historico"])
def test_faixa_nas_quatro_telas(cenario, client, rota):
    seq = cenario(f"telas {rota}")
    html = client.get(f"/simulador/{seq}{rota}").text
    assert 'data-testid="faixa-versao-dfc" data-estado="AO_VIVO"' in html


def test_faixa_de_cenario_inexistente(app):
    assert pv.faixa_versao_dfc(999999999) is None
    assert pv.versao_lida_pelo_dfc(999999999) is None


def test_publicada_sem_metadados_pula_para_a_anterior(cenario, client):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    seq = cenario("metadados")
    v1 = salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True, justificativa="Rubricas do seed sem projeção aceitas no teste VL40U")
    v2 = salvar_projecao_como_versao(seq, "v2", user_id=1, publicar=True, justificativa="Rubricas do seed sem projeção aceitas no teste VL40U")
    v2.num_ano_base = None   # sem metadados: o DFC não lê
    _db().session.commit()
    assert pv.versao_lida_pelo_dfc(seq).seq_projecao_versao == v1.seq_projecao_versao
    faixa = pv.faixa_versao_dfc(seq)
    assert faixa['estado'] == 'PUBLICADA' and '"v1"' in faixa['texto']
    html = client.get(f"/simulador/{seq}/historico").text
    assert f'data-testid="lida-pelo-dfc-{v1.seq_projecao_versao}"' in html
    assert f'data-testid="lida-pelo-dfc-{v2.seq_projecao_versao}"' not in html


def test_historico_mostra_topo_e_coluna_publicada(cenario, client):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    seq = cenario("topo")
    rascunho = salvar_projecao_como_versao(seq, "rascunho", user_id=1)
    publicada = salvar_projecao_como_versao(seq, "pub", user_id=1, publicar=True, justificativa="Rubricas do seed sem projeção aceitas no teste VL40U")
    html = client.get(f"/simulador/{seq}/historico").text
    assert pv.TEXTO_TOPO_VERSOES in html
    import re

    assert re.search(rf'data-testid="publicada-em-{rascunho.seq_projecao_versao}">\s*-\s*</td>', html)
    assert publicada.dat_publicacao.strftime('%d/%m/%Y') in html
    assert f'data-testid="link-insumos-{publicada.seq_projecao_versao}"' in html


def test_texto_da_ressalva():
    assert pv.texto_da_ressalva(None) is None
    texto = pv.texto_da_ressalva({'justificativa': 'porque sim', 'cod_pessoa': 'x',
                                  'data': '2026-03-04T10:20:00', 'lacunas': 2, 'pendentes': 1})
    assert texto == ("Publicada com ressalva (2 rubrica(s) com lacuna, 1 com distribuição pendente) "
                     "por x em 04/03/2026 10:20: porque sim")
    assert pv.texto_da_ressalva({'data': 'lixo', 'justificativa': 'j'}).endswith("em lixo: j")


def test_nome_da_pessoa(app, _admin_pronto):
    from fluxocaixa.models import Usuario

    usuario = Usuario.query.first()
    assert pv._nome_pessoa(usuario.seq_usuario) == (usuario.nom_completo or usuario.nom_usuario)
    assert pv._nome_pessoa(None) == '-'
    assert pv._nome_pessoa(999999999) == '999999999'


def test_insumos_do_detalhe(cenario):
    from fluxocaixa.models import ProjecaoVersao
    from fluxocaixa.services.projecao_versao_service import (
        get_versao_detalhe, salvar_projecao_como_versao,
    )

    seq = cenario("insumos")
    v = salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True, justificativa="Rubricas do seed sem projeção aceitas no teste VL40U")
    versao = _db().session.get(ProjecaoVersao, v.seq_projecao_versao)
    resumo = json.loads(versao.json_resumo)
    resumo.update({'serie': {'corte': '2026-05-31'}, 'versao_de_para': 7,
                   'degradacoes': [{'perna': 'receita', 'mensagem': 'recuou'}],
                   'avisos_marcacoes': ['aviso da marcação']})
    versao.json_resumo = json.dumps(resumo)
    versao.json_inputs = '{"a": 1}'
    _db().session.commit()
    ins = get_versao_detalhe(v.seq_projecao_versao)['insumos']
    assert (ins['versao_de_para'], ins['corte']) == (7, '2026-05-31')
    assert ins['avisos'] == ['recuou', 'aviso da marcação']
    assert ins['publicada_em'] is not None and ins['publicada_por']
    assert '"a": 1' in ins['json_inputs']
    versao.json_inputs = 'não é json'
    _db().session.commit()
    assert get_versao_detalhe(v.seq_projecao_versao)['insumos']['json_inputs'] == 'não é json'


def test_sem_permissao_nao_reativa(cenario, app):
    seq = cenario("sem permissão")
    _inativar(seq)
    tc = _cliente_com(app, ["previsao.consultar"])
    html = tc.get("/simulador?situacao=inativo").text
    assert f'data-testid="cenario-{seq}"' in html
    assert f'data-testid="reativar-{seq}"' not in html
    assert tc.post(f"/simulador/{seq}/reativar", data={'voltar': 'lista'}).status_code == 403


def test_inativar_exige_permissao_e_inativo_sem_editar(cenario, app, client):
    seq = cenario("inativar")
    tc = _cliente_com(app, ["previsao.consultar"])
    assert f'data-testid="inativar-{seq}"' not in tc.get("/simulador").text
    assert f'data-testid="inativar-{seq}"' in client.get("/simulador").text
    _inativar(seq)
    html = client.get("/simulador?situacao=inativo").text
    linha = html[html.index(f'data-testid="cenario-{seq}"'):]
    linha = linha[:linha.index('</tr>')]
    assert '/editar' not in linha and 'inativar-' not in linha and f'reativar-{seq}' in linha


def test_reativar_pela_tela_do_cenario_volta_para_ele(cenario, client):
    seq = cenario("pela tela")
    _inativar(seq)
    r = client.post(f"/simulador/{seq}/reativar", follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == f'/simulador/{seq}'


def test_reativar_pela_lista_com_situacao_invalida_volta_para_ativos(cenario, client):
    seq = cenario("volta")
    _inativar(seq)
    r = client.post(f"/simulador/{seq}/reativar", follow_redirects=False,
                    data={'voltar': 'lista', 'situacao': 'xyz'})
    assert r.headers['location'] == '/simulador?situacao=ativo'


def test_listar_por_situacao(cenario):
    from fluxocaixa.services.simulador_cenario_service import listar_por_situacao

    ativo = cenario("ativo")
    inativo = cenario("inativo")
    _inativar(inativo)
    assert listar_por_situacao(None)[0] == 'ativo'
    seqs = {s.seq_simulador_cenario for s in listar_por_situacao('inativo')[1]}
    assert inativo in seqs and ativo not in seqs
    todos = {s.seq_simulador_cenario for s in listar_por_situacao('todos')[1]}
    assert {ativo, inativo} <= todos
    assert inativo not in {s.seq_simulador_cenario for s in listar_por_situacao('ativo')[1]}


def test_coluna_situacao_so_em_todos(cenario, client):
    cenario("coluna")
    assert 'data-testid="coluna-situacao"' not in client.get("/simulador").text
    assert 'data-testid="coluna-situacao"' not in client.get("/simulador?situacao=inativo").text
    assert 'data-testid="coluna-situacao"' in client.get("/simulador?situacao=todos").text


def test_faixa_publicada_com_texto_e_data(cenario, client):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    seq = cenario("texto")
    v = salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True,
                                    justificativa="Rubricas do seed sem projeção aceitas no teste VL40U")
    esperado = pv.FAIXA_PUBLICADA.format(nome="v1", data=v.dat_publicacao.strftime('%d/%m/%Y %H:%M'))
    assert pv.faixa_versao_dfc(seq)['texto'] == esperado
    assert esperado.replace('"', '&#34;') in client.get(f"/simulador/{seq}").text


def test_faixa_ao_vivo_texto_integral_e_sem_metadados(cenario):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    seq = cenario("ao vivo")
    assert pv.faixa_versao_dfc(seq)['texto'] == pv.FAIXA_AO_VIVO
    v = salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True,
                                    justificativa="Rubricas do seed sem projeção aceitas no teste VL40U")
    v.num_ano_base = None
    _db().session.commit()
    faixa = pv.faixa_versao_dfc(seq)
    assert faixa['estado'] == 'AO_VIVO' and faixa['texto'] == pv.FAIXA_SEM_METADADOS


def test_faixa_sem_data_de_publicacao(cenario):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    seq = cenario("sem data")
    v = salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True,
                                    justificativa="Rubricas do seed sem projeção aceitas no teste VL40U")
    v.dat_publicacao = None
    _db().session.commit()
    assert 'publicada em data não registrada' in pv.faixa_versao_dfc(seq)['texto']


def test_desempate_pelo_id_com_a_mesma_data(cenario):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    seq = cenario("desempate")
    j = "Rubricas do seed sem projeção aceitas no teste VL40U"
    v1 = salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True, justificativa=j)
    v2 = salvar_projecao_como_versao(seq, "v2", user_id=1, publicar=True, justificativa=j)
    v2.dat_publicacao = v1.dat_publicacao
    _db().session.commit()
    assert pv.versao_lida_pelo_dfc(seq).seq_projecao_versao == v2.seq_projecao_versao


@pytest.mark.parametrize("publicacao", ["texto", ["lista"], {"data": 123, "justificativa": "j"}])
def test_ressalva_fora_do_formato_nao_derruba(cenario, client, publicacao):
    from fluxocaixa.models import ProjecaoVersao
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    seq = cenario(f"malformada {type(publicacao).__name__}")
    v = salvar_projecao_como_versao(seq, "v1", user_id=1)
    versao = _db().session.get(ProjecaoVersao, v.seq_projecao_versao)
    resumo = json.loads(versao.json_resumo)
    resumo.update({'publicacao': publicacao, 'avisos_marcacoes': 5, 'degradacoes': 'abc'})
    versao.json_resumo = json.dumps(resumo)
    _db().session.commit()
    assert client.get(f"/simulador/{seq}/historico").status_code == 200
    r = client.get(f"/simulador/{seq}/historico/{v.seq_projecao_versao}")
    assert r.status_code == 200
    assert 'data-testid="insumo-avisos"' not in r.text


def test_avisos_so_textos_e_mensagens(cenario):
    from fluxocaixa.models import ProjecaoVersao
    from fluxocaixa.services.projecao_versao_service import (
        get_versao_detalhe, salvar_projecao_como_versao,
    )

    seq = cenario("avisos")
    v = salvar_projecao_como_versao(seq, "v1", user_id=1)
    versao = _db().session.get(ProjecaoVersao, v.seq_projecao_versao)
    resumo = json.loads(versao.json_resumo)
    resumo.update({'degradacoes': [{'mensagem': 'm1'}, {'a': 1}, 7, 'm2'],
                   'avisos_marcacoes': ['m3', None, {'x': 1}]})
    versao.json_resumo = json.dumps(resumo)
    _db().session.commit()
    assert get_versao_detalhe(v.seq_projecao_versao)['insumos']['avisos'] == ['m1', 'm2', 'm3']


def test_nome_da_pessoa_tipos(app, _admin_pronto):
    from fluxocaixa.models import Usuario

    usuario = Usuario.query.first()
    nome = usuario.nom_completo or usuario.nom_usuario
    assert pv._nome_pessoa(str(usuario.seq_usuario)) == nome
    assert pv._nome_pessoa(True) == 'True'


def test_confirmacoes_com_o_nome_do_cenario(cenario, client):
    seq = cenario("confirma")
    html = client.get("/simulador").text
    # CH-60: confirmação por data-confirmar (texto escapado pelo template)
    assert 'data-confirmar="Tem certeza que deseja inativar o cenário Cenário VL40U confirma?"' in html
    _inativar(seq)
    html = client.get("/simulador?situacao=inativo").text
    assert 'data-confirmar="Tem certeza que deseja reativar o cenário Cenário VL40U confirma?"' in html


def test_lista_vazia_por_situacao(app, client, monkeypatch):
    from fluxocaixa.services import simulador_cenario_service

    monkeypatch.setattr(simulador_cenario_service, 'listar_por_situacao',
                        lambda situacao: (situacao or 'ativo', []))
    assert 'Nenhum cenário inativo.' in client.get("/simulador?situacao=inativo").text
    html = client.get("/simulador?situacao=ativo").text
    assert 'Nenhum cenário ativo.' in html and 'Criar cenário' in html


def test_inativo_nao_tem_versao_lida(cenario):
    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    seq = cenario("inativo lida")
    salvar_projecao_como_versao(seq, "v1", user_id=1, publicar=True,
                                justificativa="Rubricas do seed sem projeção aceitas no teste VL40U")
    assert pv.versao_lida_pelo_dfc(seq) is not None
    _inativar(seq)
    assert pv.versao_lida_pelo_dfc(seq) is None


def test_listas_pela_data_de_criacao_mais_recente(cenario):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.simulador_cenario_service import listar_por_situacao
    from datetime import date

    b = cenario("B ordem")
    a = cenario("A ordem")
    _db().session.get(SimuladorCenario, b).dat_criacao = date(2030, 1, 2)
    _db().session.get(SimuladorCenario, a).dat_criacao = date(2030, 1, 1)
    _db().session.commit()
    _inativar(a)
    _inativar(b)
    for situacao in ('inativo', 'todos'):
        seqs = [s.seq_simulador_cenario for s in listar_por_situacao(situacao)[1]
                if s.seq_simulador_cenario in (a, b)]
        assert seqs == [b, a], situacao
