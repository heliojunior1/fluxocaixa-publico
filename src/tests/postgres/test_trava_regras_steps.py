"""Concorrência real em PostgreSQL — trava das regras (R27).

Change: criar-filtros-reutilizaveis-de-regra. Cada processo é uma thread com
a própria sessão.
"""
import threading
import time

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("trava_regras.feature")

ESPERA = 1.0


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import FiltroRegra

    _db().session.rollback()
    FiltroRegra.query.filter(FiltroRegra.dsc_filtro.like("PG15%")).delete(synchronize_session=False)
    _db().session.commit()


@pytest.fixture()
def contexto():
    return {"liberar": threading.Event(), "resultado": {}}


@pytest.fixture(autouse=True)
def _estado_limpo(app, contexto):
    _limpar()
    yield
    contexto["liberar"].set()
    for t in contexto.get("threads", []):
        t.join(15)
    _limpar()


@given(parsers.parse('um filtro de regra "{dsc}" com a regra "{txt}"'))
def filtro(dsc, txt):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import filtro_regra_service

    from tests.features.steps.conftest_regra import garantir_termos_padrao

    definir_usuario_corrente(1)
    garantir_termos_padrao()
    filtro_regra_service.criar(dsc, txt)


@given("um processamento em curso segurando a trava das regras")
def processamento_em_curso(contexto):
    from fluxocaixa.services.exercicio_service import travar_regras

    pronto = threading.Event()

    def segura():
        try:
            travar_regras()  # compartilhada, como o processar_mapeamento
            pronto.set()
            contexto["liberar"].wait(15)
            _db().session.commit()
        finally:
            _db().session.remove()

    t = threading.Thread(target=segura, daemon=True)
    contexto.setdefault("threads", []).append(t)
    t.start()
    assert pronto.wait(10)


@when(parsers.parse('outro processo altera a regra do filtro "{dsc}"'))
def altera(contexto, dsc):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import FiltroRegra
    from fluxocaixa.services import filtro_regra_service

    seq = FiltroRegra.query.filter_by(dsc_filtro=dsc).one().seq_filtro_regra

    def altera_filtro():
        try:
            definir_usuario_corrente(1)
            filtro_regra_service.alterar(seq, dsc, "Natureza = '2'", confirmado=True)
            contexto["resultado"]["fim"] = time.monotonic()
        except Exception as exc:  # noqa: BLE001
            contexto["resultado"]["erro"] = exc
        finally:
            _db().session.remove()

    t = threading.Thread(target=altera_filtro, daemon=True)
    contexto["threads"].append(t)
    t.start()
    contexto["alteracao"] = t


@then("a alteração fica esperando enquanto o processamento não termina")
def espera(contexto):
    time.sleep(ESPERA)
    assert "fim" not in contexto["resultado"] and "erro" not in contexto["resultado"]


@then("depois que o processamento termina a alteração conclui")
def conclui(contexto):
    from fluxocaixa.models import FiltroRegra

    liberado = time.monotonic()
    contexto["liberar"].set()
    contexto["alteracao"].join(15)
    assert "erro" not in contexto["resultado"], contexto["resultado"].get("erro")
    assert contexto["resultado"]["fim"] >= liberado
    _db().session.expire_all()
    assert FiltroRegra.query.filter_by(dsc_filtro="PG15 A").one().txt_filtro == "Natureza = '2'"
