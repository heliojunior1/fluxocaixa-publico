"""Unitários — lançamento manual endurecido e consulta (cadastros-nucleo R2/R41).

Change: endurecer-lancamento-manual-e-consulta.
"""
from datetime import date, datetime, timezone
from types import SimpleNamespace


def _lanc(origem="Manual", status='A', ano=2157):
    return SimpleNamespace(origem=SimpleNamespace(dsc_origem_lancamento=origem),
                           ind_status=status, dat_lancamento=date(ano, 3, 1))


def test_pode_editar_so_manual_ativo_de_exercicio_aberto(app):
    from fluxocaixa.services.lancamento_service import pode_editar

    assert pode_editar(_lanc(), set())
    assert not pode_editar(_lanc(origem="Importado"), set())
    assert not pode_editar(_lanc(origem="Automático"), set())
    assert not pode_editar(_lanc(status='I'), set())
    assert not pode_editar(_lanc(), {2157})


def test_mensagem_da_data_cita_o_exercicio(app):
    from fluxocaixa.services.lancamento_service import mensagem_data_fora_do_exercicio

    assert mensagem_data_fora_do_exercicio(2157) == (
        "A data do lançamento só pode ser alterada dentro do mesmo exercício (2157). "
        "Para mudar de exercício, inative o lançamento e inclua outro.")


def test_primeira_abertura_mostra_o_mes_anterior(client, relogio_fixo):
    relogio_fixo(datetime(2157, 3, 15, 15, 0, tzinfo=timezone.utc))
    html = client.get("/saldos").text
    assert 'value="2157-02-01"' in html and 'value="2157-02-28"' in html
    relogio_fixo(datetime(2157, 1, 10, 15, 0, tzinfo=timezone.utc))
    html = client.get("/saldos").text
    assert 'value="2156-12-01"' in html and 'value="2156-12-31"' in html


def test_situacao_desconhecida_nao_filtra_e_pagina_tem_20(app):
    from fluxocaixa.services import lancamento_service as ls

    capturado = {}

    class Repo:
        def list(self, **kw):
            capturado.update(kw)
            return [], 0

    ls.list_lancamentos(situacao="xyz", repo=Repo())
    assert capturado["situacao"] == "todos"
    assert capturado["per_page"] == 20 == ls.POR_PAGINA


def test_limpar_mantem_ordenacao_e_volta_ao_mes_anterior(client, relogio_fixo):
    relogio_fixo(datetime(2157, 3, 15, 15, 0, tzinfo=timezone.utc))
    html = client.get("/saldos?sort_by=val_lancamento&sort_order=asc").text
    assert 'value="2157-02-01"' in html and 'id="sort_by" value="val_lancamento"' in html
    assert 'sort_by=val_lancamento&sort_order=asc" data-testid="limpar-filtros"' in html


def test_url_de_retorno_so_leva_chaves_conhecidas(app):
    from types import SimpleNamespace

    from fluxocaixa.web.base import _url_de_retorno

    req = SimpleNamespace(app=SimpleNamespace(url_path_for=lambda nome: '/saldos'))
    assert _url_de_retorno(req, {'retorno': 'situacao=todos&next=https://x.example&page=2'}) == \
        '/saldos?situacao=todos&page=2'
    assert _url_de_retorno(req, {}) == '/saldos'
