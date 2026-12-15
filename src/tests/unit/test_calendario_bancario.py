"""Calendário bancário — funções puras (cadastros-nucleo R33).

Change: criar-calendario-bancario. Datas de Páscoa e feriados móveis
conferidas contra o calendário oficial. Fixture `app` pela ordem de import.
"""
from datetime import date

import pytest


def _cal():
    from fluxocaixa.services import calendario_bancario_service

    return calendario_bancario_service


@pytest.mark.parametrize("ano, pascoa", [
    (2024, date(2024, 3, 31)), (2025, date(2025, 4, 20)),
    (2026, date(2026, 4, 5)), (2027, date(2027, 3, 28)), (2038, date(2038, 4, 25)),
])
def test_pascoa(app, ano, pascoa):
    assert _cal().pascoa(ano) == pascoa


@pytest.mark.parametrize("ano, carnaval, sexta_santa, corpus", [
    (2024, (date(2024, 2, 12), date(2024, 2, 13)), date(2024, 3, 29), date(2024, 5, 30)),
    (2025, (date(2025, 3, 3), date(2025, 3, 4)), date(2025, 4, 18), date(2025, 6, 19)),
    (2026, (date(2026, 2, 16), date(2026, 2, 17)), date(2026, 4, 3), date(2026, 6, 4)),
    (2027, (date(2027, 2, 8), date(2027, 2, 9)), date(2027, 3, 26), date(2027, 5, 27)),
])
def test_feriados_moveis(app, ano, carnaval, sexta_santa, corpus):
    datas = {d for d, _ in _cal().feriados_nacionais(ano)}
    assert set(carnaval) <= datas
    assert sexta_santa in datas and corpus in datas


def test_feriados_fixos_e_consciencia_negra_desde_2024(app):
    datas_2026 = {d for d, _ in _cal().feriados_nacionais(2026)}
    for mes, dia in ((1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15),
                     (11, 20), (12, 25)):
        assert date(2026, mes, dia) in datas_2026
    assert date(2023, 11, 20) not in {d for d, _ in _cal().feriados_nacionais(2023)}
    assert len(datas_2026) == 13


FERIADOS = {date(2163, 11, 15)}  # terça-feira


@pytest.mark.parametrize("dia, util", [
    (date(2163, 11, 14), True),    # segunda
    (date(2163, 11, 12), False),   # sábado
    (date(2163, 11, 13), False),   # domingo
    (date(2163, 11, 15), False),   # terça, feriado bancário
])
def test_dia_util(app, dia, util):
    assert _cal().eh_dia_util(dia, FERIADOS) is util


def test_dia_util_anterior_salta_fim_de_semana_feriado_e_ano(app):
    cal = _cal()
    assert cal.dia_util_anterior(date(2163, 11, 16), FERIADOS) == date(2163, 11, 14)
    assert cal.dia_util_anterior(date(2027, 1, 4), {date(2027, 1, 1)}) == date(2026, 12, 31)


def test_dias_uteis_do_intervalo(app):
    cal = _cal()
    uteis = cal.dias_uteis(date(2163, 11, 11), date(2163, 11, 17), FERIADOS)
    assert uteis == [date(2163, 11, 11), date(2163, 11, 14), date(2163, 11, 16),
                     date(2163, 11, 17)]
    assert cal.dias_uteis(date(2163, 11, 17), date(2163, 11, 11), FERIADOS) == []


def test_so_dias_nao_uteis_entre(app):
    cal = _cal()
    # depois de sexta 11 até domingo 13: só fim de semana -> sim
    assert cal.so_dias_nao_uteis_entre(date(2163, 11, 11), date(2163, 11, 13), FERIADOS)
    # depois de segunda 14 até terça 15 (feriado) -> sim
    assert cal.so_dias_nao_uteis_entre(date(2163, 11, 14), date(2163, 11, 15), FERIADOS)
    # depois de sexta 11 até segunda 14 -> não (14 é útil)
    assert not cal.so_dias_nao_uteis_entre(date(2163, 11, 11), date(2163, 11, 14), FERIADOS)
    # intervalo vazio (mesma data): não há dia útil no meio
    assert cal.so_dias_nao_uteis_entre(date(2163, 11, 14), date(2163, 11, 14), FERIADOS)


def test_datas_coincidentes_viram_um_feriado_so(app):
    """2079: Sexta-feira Santa em 21/04, junto com Tiradentes."""
    nacionais = _cal().feriados_nacionais(2079)
    em_21_04 = [dsc for d, dsc in nacionais if d == date(2079, 4, 21)]
    assert em_21_04 == ["Sexta-feira Santa / Tiradentes"] or em_21_04 == ["Tiradentes / Sexta-feira Santa"]
    assert len(nacionais) == len({d for d, _ in nacionais}) == 12


def test_carga_de_ano_com_coincidencia_grava_um_registro_por_data(app):
    from fluxocaixa.models import Feriado
    from fluxocaixa.models.base import db

    cal = _cal()
    db.session.rollback()
    Feriado.query.filter(Feriado.dat_feriado >= date(2079, 1, 1),
                         Feriado.dat_feriado <= date(2079, 12, 31)).delete()
    db.session.commit()
    try:
        assert cal.garantir_feriados_nacionais(anos=[2079]) == 12
        assert Feriado.query.filter_by(dat_feriado=date(2079, 4, 21)).count() == 1
        assert cal.garantir_feriados_nacionais(anos=[2079]) == 0
    finally:
        Feriado.query.filter(Feriado.dat_feriado >= date(2079, 1, 1),
                             Feriado.dat_feriado <= date(2079, 12, 31)).delete()
        db.session.commit()


def test_dia_util_anterior_atravessa_sequencia_longa_sem_expediente(app):
    """45 dias seguidos de feriado bancário (calamidade cadastrada dia a dia):
    a busca não pode parar numa janela fixa e devolver um dia fechado."""
    from datetime import timedelta

    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import Feriado
    from fluxocaixa.models.base import db

    cal = _cal()
    definir_usuario_corrente(1)
    inicio, fim = date(2166, 3, 1), date(2166, 4, 14)
    db.session.rollback()
    Feriado.query.filter(Feriado.dat_feriado >= date(2166, 1, 1),
                         Feriado.dat_feriado <= date(2166, 12, 31)).delete()
    db.session.commit()
    try:
        dia = inicio
        while dia <= fim:
            cal.criar_feriado(dia, "BDD66 Calamidade", "M", True, commit=False)
            dia += timedelta(days=1)
        db.session.commit()
        anterior = cal.dia_util_anterior(fim + timedelta(days=1))
        assert anterior < inicio
        assert cal.eh_dia_util(anterior)
    finally:
        Feriado.query.filter(Feriado.dat_feriado >= date(2166, 1, 1),
                             Feriado.dat_feriado <= date(2166, 12, 31)).delete()
        db.session.commit()
