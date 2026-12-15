"""Unitários — série congelada na versão (previsao R39) e o perfil do ANUAL.

Imports de app sempre tardios (isolamento de banco da suíte).
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pandas as pd
import pytest

ANOS = (2151, 2152)


@pytest.fixture(autouse=True)
def _ilha(app):
    _limpar()
    yield
    _limpar()


def _limpar():
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.models.base import db

    db.session.rollback()
    quals = [q.seq_qualificador for q in Qualificador.query.filter(Qualificador.num_ano_exercicio.in_(ANOS))]
    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_(quals)).delete(synchronize_session=False)
        db.session.commit()
    for q in Qualificador.query.filter(Qualificador.num_ano_exercicio.in_(ANOS)).all():
        db.session.delete(q)
    db.session.commit()


def _criar(num, ano, raiz=None):
    from fluxocaixa.services import qualificador_service

    return qualificador_service.create_qualificador(
        num, f"Serie {num} {ano}", num_ano_exercicio=ano, cod_rubrica_raiz=raiz)


def _serie(pontos, estimados=(), pendencias=()):
    df = pd.DataFrame({'data': [pd.Timestamp(a, m, 1) for a, m, _v in pontos],
                       'valor': [v for _a, _m, v in pontos]})
    df.attrs['meses_estimados'] = list(estimados)
    df.attrs['pendencias'] = list(pendencias)
    return df


def test_montar_marca_estimado_pula_pendente_e_serie_zerada(monkeypatch):
    from fluxocaixa.services import modelos_economicos_service, serie_congelada_service

    com_rateio = _criar("1.941", 2152)
    pendente = _criar("1.942", 2152)
    zerada = _criar("1.943", 2152)
    despesa = _criar("2.941", 2152)
    series = {
        com_rateio.seq_qualificador: _serie([(2150, 1, 10.005), (2150, 2, -3)], estimados=["2150-02"]),
        pendente.seq_qualificador: _serie([(2150, 1, 5)], pendencias=[99]),
        zerada.seq_qualificador: _serie([(2150, 1, 0), (2150, 2, 0)]),
        despesa.seq_qualificador: _serie([(2149, 12, -7.5)]),
    }
    janelas = []

    def falso(seqs, inicio, fim, *a, **k):
        janelas.append((inicio, fim))
        return series.get(seqs[0], _serie([]))

    monkeypatch.setattr(modelos_economicos_service, 'obter_dados_historicos_agregados', falso)
    simulador = SimpleNamespace(seq_simulador_cenario=1, ano_base=2152, seq_setor_previsao=None)
    linhas, marcador = serie_congelada_service.montar_serie(simulador, None)

    por_raiz = {}
    for linha in linhas:
        por_raiz.setdefault(linha['cod_rubrica_raiz'], []).append(
            (linha['cod_tipo'], linha['ano'], linha['mes'], linha['val_serie'], linha['ind_estimado']))
    assert por_raiz[com_rateio.cod_rubrica_raiz] == [
        ('C', 2150, 1, Decimal('10.01'), 'N'), ('C', 2150, 2, Decimal('3.00'), 'S')]
    assert por_raiz[despesa.cod_rubrica_raiz] == [('D', 2149, 12, Decimal('7.50'), 'N')]
    assert pendente.cod_rubrica_raiz not in por_raiz
    assert zerada.cod_rubrica_raiz not in por_raiz
    assert set(janelas) == {(date(2148, 1, 1), date(2151, 12, 31))}
    assert marcador == {'pontos': 3, 'ano_inicial': 2148, 'ano_final': 2151, 'corte': '2150-02'}


def test_sem_simulador_ou_ano_base_nao_grava():
    from fluxocaixa.services.serie_congelada_service import montar_serie

    assert montar_serie(None, None) == ([], None)
    assert montar_serie(SimpleNamespace(seq_simulador_cenario=1, ano_base=None), None) == ([], None)


def test_perfil_da_serie_por_raiz_e_soma_da_perna_sem_qualificador():
    from fluxocaixa.services.relatorio.dfc_projecao import _redistribuir_por_perfil

    folha = _criar("1.944", 2152)
    perfil = {m: Decimal(0) for m in range(1, 13)}
    perfil[3] = Decimal("30")
    outra = dict(perfil)
    outra[3], outra[6] = Decimal("0"), Decimal("10")
    serie = {('C', folha.cod_rubrica_raiz): perfil, ('C', 987654): outra,
             ('D', 987655): {m: Decimal(5) for m in range(1, 13)}}
    bruto = {(folha.seq_qualificador, 'C', 1): Decimal("120.00"), (None, 'C', 1): Decimal("40.00"),
             (None, 'D', 1): Decimal("12.00")}
    saida = _redistribuir_por_perfil(bruto, 2151, serie)
    assert saida[(folha.seq_qualificador, 'C', 3)] == Decimal("120.00")
    assert saida[(None, 'C', 3)] == Decimal("30.00") and saida[(None, 'C', 6)] == Decimal("10.00")
    assert saida[(None, 'D', 1)] == Decimal("1.00")
    # raiz sem série → k/12
    sem = _redistribuir_por_perfil({(folha.seq_qualificador, 'C', 1): Decimal("120.00")}, 2151, {})
    assert sem[(folha.seq_qualificador, 'C', 1)] == Decimal("10.00")


def test_perfil_do_realizado_pela_raiz_alcanca_o_plano_anterior():
    """D9: sem série gravada, o realizado do ano anterior está no plano
    anterior (outro `seq` da mesma raiz)."""
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.base import db
    from fluxocaixa.services.dominio_lancamento import TIPO_ENTRADA, resolver_origem, resolver_tipo
    from fluxocaixa.services.relatorio.dfc_projecao import _redistribuir_por_perfil

    antiga = _criar("1.945", 2151)
    nova = _criar("1.945", 2152, raiz=antiga.cod_rubrica_raiz)
    db.session.add(Movimento(
        dat_lancamento=date(2151, 4, 10), seq_qualificador=antiga.seq_qualificador, val_lancamento=Decimal("5"),
        cod_tipo_lancamento=resolver_tipo(TIPO_ENTRADA).cod_tipo_lancamento,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento, cod_pessoa_inclusao=1,
        ind_status='A'))
    db.session.commit()
    saida = _redistribuir_por_perfil({(nova.seq_qualificador, 'C', 1): Decimal("120.00")}, 2151)
    assert saida[(nova.seq_qualificador, 'C', 4)] == Decimal("120.00")


def test_setor_versao_do_de_para_e_raiz_repetida(monkeypatch):
    """No setorial só o recorte; a série é montada com a versão do De/Para da
    execução; a mesma raiz listada duas vezes grava uma série só."""
    from fluxocaixa.services import (metodo_qualificador_service, modelos_economicos_service,
                                     serie_congelada_service, setor_previsao_service)
    from fluxocaixa.services.serie_historica import _versao_vigente

    dentro = _criar("1.946", 2152)
    fora = _criar("1.947", 2152)
    versoes = []

    def falso(seqs, inicio, fim, *a, **k):
        versoes.append(_versao_vigente())
        return _serie([(2150, 1, 1)])

    monkeypatch.setattr(modelos_economicos_service, 'obter_dados_historicos_agregados', falso)
    monkeypatch.setattr(setor_previsao_service, 'no_no_recorte',
                        lambda folha, setor, memo: folha.seq_qualificador == dentro.seq_qualificador)
    monkeypatch.setattr(metodo_qualificador_service, 'folhas_da_perna',
                        lambda perna, exercicio: [dentro, dentro, fora] if perna == 'C' else [])
    simulador = SimpleNamespace(seq_simulador_cenario=1, ano_base=2152, seq_setor_previsao=5)
    linhas, _marcador = serie_congelada_service.montar_serie(simulador, 4242)
    assert [(l['cod_rubrica_raiz'], l['ano'], l['mes']) for l in linhas] == [(dentro.cod_rubrica_raiz, 2150, 1)]
    assert versoes == [4242]


def test_gravar_substitui_sobra_orfa_do_mesmo_id():
    """SQLite sem FK ativa: id de versão reaproveitado não pode colidir com a
    série que sobrou da versão apagada."""
    from fluxocaixa.models import ProjecaoSerie
    from fluxocaixa.models.base import db
    from fluxocaixa.services.serie_congelada_service import gravar_serie

    linha = {'cod_tipo': 'C', 'cod_rubrica_raiz': 4321, 'seq_qualificador': None, 'ano': 2150, 'mes': 1,
             'val_serie': Decimal("1.00"), 'ind_estimado': 'N'}
    try:
        gravar_serie(987654, [linha])
        db.session.commit()
        gravar_serie(987654, [{**linha, 'val_serie': Decimal("2.00")}])
        db.session.commit()
        assert [Decimal(s.val_serie) for s in ProjecaoSerie.query.filter_by(seq_projecao_versao=987654)] == [
            Decimal("2.00")]
    finally:
        db.session.rollback()
        ProjecaoSerie.query.filter_by(seq_projecao_versao=987654).delete(synchronize_session=False)
        db.session.commit()


def test_raiz_herdada_folha_de_outro_exercicio_e_leitor_pela_raiz(monkeypatch):
    """A série grava a RAIZ (não o seq da folha); só entram folhas do plano do
    cenário; o leitor acha a série pela raiz do seq projetado."""
    from fluxocaixa.services import modelos_economicos_service, serie_congelada_service
    from fluxocaixa.services.relatorio.dfc_projecao import _perfil_da_serie

    antiga = _criar("1.948", 2151)
    nova = _criar("1.948", 2152, raiz=antiga.cod_rubrica_raiz)
    assert nova.cod_rubrica_raiz != nova.seq_qualificador
    monkeypatch.setattr(modelos_economicos_service, 'obter_dados_historicos_agregados',
                        lambda seqs, *a, **k: _serie([(2150, 6, 9)]))
    simulador = SimpleNamespace(seq_simulador_cenario=1, ano_base=2152, seq_setor_previsao=None)
    linhas, _m = serie_congelada_service.montar_serie(simulador, None)
    assert {(l['cod_rubrica_raiz'], l['seq_qualificador']) for l in linhas} == {
        (antiga.cod_rubrica_raiz, nova.seq_qualificador)}  # a folha de 2151 não entra

    perfil = {m: Decimal(0) for m in range(1, 13)}
    perfil[6] = Decimal(9)
    assert _perfil_da_serie({('C', antiga.cod_rubrica_raiz): perfil}, nova.seq_qualificador, 'C')[6] == Decimal(9)
    # raiz sem série recebe zeros (k/12), mesmo com outras raízes na perna
    outra = _criar("1.949", 2152)
    assert sum(_perfil_da_serie({('C', antiga.cod_rubrica_raiz): perfil}, outra.seq_qualificador,
                                'C').values()) == 0


def test_perfis_do_ano_so_le_o_ano_pedido():
    from fluxocaixa.models import ProjecaoSerie
    from fluxocaixa.models.base import db
    from fluxocaixa.services.serie_congelada_service import perfis_do_ano

    try:
        for ano, mes in ((2150, 2), (2151, 7)):
            db.session.add(ProjecaoSerie(seq_projecao_versao=987655, cod_tipo='C', cod_rubrica_raiz=55,
                                         ano=ano, mes=mes, val_serie=Decimal("3.00"), ind_estimado='N'))
        db.session.commit()
        perfil = perfis_do_ano(987655, 2151)[('C', 55)]
        assert perfil[7] == Decimal("3.00") and perfil[2] == 0
    finally:
        db.session.rollback()
        ProjecaoSerie.query.filter_by(seq_projecao_versao=987655).delete(synchronize_session=False)
        db.session.commit()
