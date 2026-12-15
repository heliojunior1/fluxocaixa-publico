"""Unitários — calculadora e painel do duodécimo (desembolso R97–R100; CH-49c).

Ilha: ano 2109 (relógio em 20/03/2109; plano próprio por monkeypatch),
órgãos 975631–975633, rubricas "AL49D …" (2.943.x). Dados fictícios.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

ANO = 2109
ORGAOS = (975631, 975632, 975633)


# ------------------------------------------------------------------ calculadora (pura)


def test_spec_acima_do_esperado():
    from fluxocaixa.services.duodecimo import calcular

    d = calcular(Decimal("1000000.00"), 11, Decimal("0"), Decimal("950000.00"))
    assert (d.doze_avos, d.esperado, d.desvio_acumulado, d.percentual, d.situacao, d.rotulo) == (
        Decimal("83333.33"), Decimal("916666.67"), Decimal("33333.33"), Decimal("95.00"), "ACIMA",
        "ACIMA DO ESPERADO")
    assert d.desvio_mes == Decimal("-83333.33") and d.referencia == Decimal("1000000.00")


def test_spec_em_dia_no_limite():
    from fluxocaixa.services.duodecimo import calcular

    d = calcular(Decimal("1200000.00"), 11, Decimal("100000"), Decimal("1100000.00"))
    assert (d.desvio_acumulado, d.situacao, d.rotulo, d.desvio_mes) == (Decimal("0.00"), "EM_DIA", "EM DIA",
                                                                       Decimal("0.00"))


@pytest.mark.parametrize("referencia, mes, acumulado, campo, esperado", [
    ("0.06", 1, "0", "doze_avos", "0.01"),          # meio para cima (meio para par daria 0,00)
    ("800.00", 1, "1.00", "percentual", "0.13"),    # meio para cima (daria 0,12)
    ("100.00", 6, "0", "esperado", "50.00"),        # multiplica antes de dividir (daria 49,98)
    ("100.00", 12, "100.00", "esperado", "100.00"),
    ("0.18", 1, "0", "doze_avos", "0.02"),          # 0,015 → 0,02 (meio para par também)
    ("0.30", 1, "0", "doze_avos", "0.03"),          # 0,025 → 0,03 (meio para par daria 0,02)
])
def test_arredondamento(referencia, mes, acumulado, campo, esperado):
    from fluxocaixa.services.duodecimo import calcular

    d = calcular(Decimal(referencia), mes, Decimal("0"), Decimal(acumulado))
    assert getattr(d, campo) == Decimal(esperado)


@pytest.mark.parametrize("referencia, com_referencia, situacao, rotulo", [
    (None, True, "SEM_REFERENCIA", "SEM REFERÊNCIA"), ("0", True, "SEM_REFERENCIA", "SEM REFERÊNCIA"),
    ("-5", True, "SEM_REFERENCIA", "SEM REFERÊNCIA"), ("1200", False, "INFORMATIVA", "INFORMATIVA"),
])
def test_sem_regua(referencia, com_referencia, situacao, rotulo):
    from fluxocaixa.services.duodecimo import calcular

    d = calcular(Decimal(referencia) if referencia else None, 3, Decimal("10.005"), Decimal("30"), com_referencia)
    assert (d.situacao, d.rotulo, d.repasse_mes, d.acumulado) == (situacao, rotulo, Decimal("10.01"),
                                                                  Decimal("30.00"))
    assert (d.referencia, d.doze_avos, d.desvio_mes, d.esperado, d.desvio_acumulado, d.percentual) == (None,) * 6


def test_abaixo_do_esperado_tambem_e_em_dia():
    from fluxocaixa.services.duodecimo import calcular

    d = calcular(Decimal("1200"), 3, Decimal("0"), Decimal("0"))
    assert (d.situacao, d.desvio_acumulado, d.percentual) == ("EM_DIA", Decimal("-300.00"), Decimal("0.00"))
    assert calcular(Decimal("1200"), 3, Decimal("0"), Decimal("300.01")).situacao == "ACIMA"


# ------------------------------------------------------------------ painel


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (BeneficiarioRepasse, CreditoAdicional, Dotacao, Orgao, Qualificador,
                                   RepasseMensal)

    sessao = _db().session
    sessao.rollback()
    bens = [b for (b,) in sessao.query(BeneficiarioRepasse.seq_beneficiario_repasse)
            .filter(BeneficiarioRepasse.cod_orgao.in_(ORGAOS))]
    if bens:
        RepasseMensal.query.filter(RepasseMensal.seq_beneficiario_repasse.in_(bens)).delete(synchronize_session=False)
    BeneficiarioRepasse.query.filter(BeneficiarioRepasse.cod_orgao.in_(ORGAOS)).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    dots = [d for (d,) in sessao.query(Dotacao.seq_dotacao).filter(
        Dotacao.seq_qualificador.in_([q.seq_qualificador for q in quals] or [-1]))]
    if dots:
        CreditoAdicional.query.filter(CreditoAdicional.seq_dotacao.in_(dots)).delete(synchronize_session=False)
        Dotacao.query.filter(Dotacao.seq_dotacao.in_(dots)).delete(synchronize_session=False)
    Orgao.query.filter(Orgao.cod_orgao.in_(ORGAOS)).delete(synchronize_session=False)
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
    from fluxocaixa.models import CreditoAdicional, Dotacao, Orgao, Qualificador
    from fluxocaixa.services import beneficiario_repasse_service as bs
    from fluxocaixa.services import qualificador_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.943", dsc_qualificador="AL49D despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    folhas = {}
    for n in (1, 2, 3):
        q = Qualificador(num_qualificador=f"2.943.{n}", dsc_qualificador=f"AL49D {n}", num_ano_exercicio=ANO,
                         ind_status='A', cod_qualificador_pai=desp.seq_qualificador)
        sessao.add(q)
        sessao.flush()
        folhas[n] = q
    sessao.add_all([Orgao(cod_orgao=o, nom_orgao=f"Beneficiário {o}", ind_status='A') for o in ORGAOS])
    sessao.flush()
    dot = Dotacao(num_ano=ANO, seq_qualificador=folhas[1].seq_qualificador, val_dotacao_inicial=Decimal("1200"),
                  ind_status='A')
    sessao.add(dot)
    sessao.flush()
    sessao.add_all([
        CreditoAdicional(seq_dotacao=dot.seq_dotacao, cod_tipo_credito='S', val_credito=Decimal("700"),
                         dat_credito=date(2109, 10, 5), dsc_referencia_ato="Ato", ind_status='A'),
        CreditoAdicional(seq_dotacao=dot.seq_dotacao, cod_tipo_credito='R', val_credito=Decimal("100"),
                         dat_credito=date(2109, 11, 5), dsc_referencia_ato="Ato", ind_status='A'),
        CreditoAdicional(seq_dotacao=dot.seq_dotacao, cod_tipo_credito='E', val_credito=Decimal("999"),
                         dat_credito=date(2109, 2, 5), dsc_referencia_ato="Ato", ind_status='I')])
    sessao.commit()
    criar = bs.criar
    um = criar({'nom_beneficiario': "Poder Um", 'cod_orgao': str(ORGAOS[0]), 'num_rubrica': "2.943.1",
                'cod_grupo': "P", 'ind_referencia': "S"})
    dois = criar({'nom_beneficiario': "Poder sem dotação", 'cod_orgao': str(ORGAOS[1]), 'num_rubrica': "2.943.2",
                  'cod_grupo': "P", 'ind_referencia': "S"})
    tres = criar({'nom_beneficiario': "Câmara", 'cod_orgao': str(ORGAOS[2]), 'num_rubrica': "2.943.3",
                  'cod_grupo': "C", 'ind_referencia': "N"})
    yield {'um': um.seq_beneficiario_repasse, 'dois': dois.seq_beneficiario_repasse,
           'tres': tres.seq_beneficiario_repasse, 'folha1': folhas[1].seq_qualificador}
    _limpar()


def test_dotacao_atualizada_pela_raiz(ilha):
    """R99: exercício inteiro (crédito de outubro conta em março); inativo fora."""
    from fluxocaixa.services.dotacao_service import atualizada_por_raiz

    d = atualizada_por_raiz(ANO, {ilha['folha1'], -1, None})
    assert set(d) == {ilha['folha1']}
    item = d[ilha['folha1']]
    assert (item.inicial, item.creditos, item.reducoes, item.atualizada) == (
        Decimal("1200"), Decimal("700"), Decimal("100"), Decimal("1800.00"))
    assert atualizada_por_raiz(ANO, set()) == {} and atualizada_por_raiz(2108, {ilha['folha1']}) == {}


def test_painel_do_mes(ilha):
    """R100: grupos, situações, acumulado de janeiro ao mês, total."""
    from fluxocaixa.services.repasse_service import gravar_repasses, painel

    gravar_repasses(ANO, {(1, ilha['um']): Decimal("150"), (2, ilha['um']): Decimal("200"),
                          (3, ilha['um']): Decimal("160"), (4, ilha['um']): Decimal("999"),
                          (3, ilha['tres']): Decimal("40")}, 'M')
    _db().session.commit()
    p = painel(ANO, 3)
    assert [(g.codigo, g.nome, g.repasse_mes, g.acumulado) for g in p.grupos] == [
        ("P", "Poderes e órgãos autônomos", Decimal("160.00"), Decimal("510.00")),
        ("C", "Câmara municipal", Decimal("40.00"), Decimal("40.00"))]
    linhas = {x.linha.b.seq_beneficiario_repasse: x for g in p.grupos for x in g.linhas}
    um = linhas[ilha['um']].d
    assert (um.referencia, um.doze_avos, um.repasse_mes, um.desvio_mes, um.acumulado, um.esperado,
            um.desvio_acumulado, um.percentual, um.situacao) == (
        Decimal("1800.00"), Decimal("150.00"), Decimal("160.00"), Decimal("10.00"), Decimal("510.00"),
        Decimal("450.00"), Decimal("60.00"), Decimal("28.33"), "ACIMA")
    assert linhas[ilha['um']].composicao.inicial == Decimal("1200")
    dois = linhas[ilha['dois']].d
    assert (dois.situacao, dois.repasse_mes, dois.acumulado) == ("SEM_REFERENCIA", Decimal("0.00"), Decimal("0.00"))
    assert linhas[ilha['tres']].d.situacao == "INFORMATIVA"
    assert (p.repasse_mes, p.acumulado) == (Decimal("200.00"), Decimal("550.00"))
    assert painel(ANO, 1).grupos[0].linhas[0].d.situacao == "EM_DIA"


def test_painel_vazio_e_tela(ilha, client):
    from fluxocaixa.services import beneficiario_repasse_service as bs
    from fluxocaixa.services.repasse_service import painel

    pagina = client.get('/programacao-financeira/repasses', params={'mes': '2109-03'}).text
    assert 'data-testid="painel-repasses"' in pagina and f'data-testid="situacao-{ilha["um"]}">EM DIA' in pagina
    assert 'Total de repasses — 03/2109' in pagina and 'dotação inicial R$ 1.200,00' in pagina
    assert 'Grade do exercício 2109' in pagina
    r = client.get('/programacao-financeira/repasses', params={'mes': '2109-13'}, headers={'accept': 'text/html'},
                   follow_redirects=False)
    assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/repasses')
    for seq in (ilha['um'], ilha['dois'], ilha['tres']):
        bs.inativar(seq)
    p = painel(ANO, 3)
    vivos = [x for g in p.grupos for x in g.linhas if x.linha.b.cod_orgao in ORGAOS]
    assert vivos == [] and p.msg_vazio == "Nenhum beneficiário de repasse cadastrado."


def test_mes_fora_de_1_a_12_e_recusado():
    from fluxocaixa.services.duodecimo import calcular

    for mes in (0, 13):
        with pytest.raises(ValueError):
            calcular(Decimal("12"), mes, Decimal(0), Decimal(0))


def test_dotacao_em_no_de_outro_plano_soma_pela_raiz(ilha):
    """Revisão M1/M3 da 49c: dotação gravada num nó de outro plano com a mesma
    raiz entra; duas dotações somam e contam; dotação inativa fica fora."""
    from fluxocaixa.models import CreditoAdicional, Dotacao, Qualificador
    from fluxocaixa.services.dotacao_service import atualizada_por_raiz

    sessao = _db().session
    outro_plano = Qualificador(num_qualificador="2.943.1", dsc_qualificador="AL49D outro plano", num_ano_exercicio=ANO,
                               ind_status='I', cod_rubrica_raiz=ilha['folha1'])
    sessao.add(outro_plano)
    sessao.flush()
    assert outro_plano.cod_rubrica_raiz == ilha['folha1'] and outro_plano.seq_qualificador != ilha['folha1']
    sessao.add(Dotacao(num_ano=ANO, seq_qualificador=outro_plano.seq_qualificador, val_dotacao_inicial=Decimal("50"),
                       ind_status='A'))
    inativa = Dotacao(num_ano=ANO, seq_qualificador=outro_plano.seq_qualificador, val_dotacao_inicial=Decimal("7"),
                      ind_status='I')
    sessao.add(inativa)
    sessao.flush()
    sessao.add(CreditoAdicional(seq_dotacao=inativa.seq_dotacao, cod_tipo_credito='S', val_credito=Decimal("9"),
                                dat_credito=date(2109, 3, 1), dsc_referencia_ato="Ato", ind_status='A'))
    sessao.commit()
    item = atualizada_por_raiz(ANO, {ilha['folha1']})[ilha['folha1']]
    assert (item.inicial, item.dotacoes, item.atualizada) == (Decimal("1250"), 2, Decimal("1850.00"))


def test_rota_mes_e_ano(ilha, client):
    """Revisão M2 da 49c: mês prevalece; ano passado → dezembro; futuro → janeiro."""
    for params, titulo in (({'mes': '2109-05', 'ano': '2108'}, 'Repasses de 05/2109'),
                           ({'ano': '2108'}, 'Repasses de 12/2108'), ({'ano': '2110'}, 'Repasses de 01/2110'),
                           ({'ano': '2109'}, 'Repasses de 03/2109'), ({}, 'Repasses de 03/2109')):
        assert titulo in client.get('/programacao-financeira/repasses', params=params).text
    for params in ({'mes': '1950-03'}, {'ano': '21'}):
        r = client.get('/programacao-financeira/repasses', params=params, headers={'accept': 'text/html'},
                       follow_redirects=False)
        assert (r.status_code, r.headers['location']) == (303, '/programacao-financeira/repasses')
