"""Tipos de erro estruturados e tradução da violação de integridade.

Spec infraestrutura-banco R20 (change padronizar-erros-e-confirmacoes). O
handler é exercitado num app MÍNIMO — rota de teste no app real quebraria a
completude de permissões. Fixture `app` só pela ordem de import do banco.
"""
import asyncio

import pytest


def test_tipos_herdam_do_erro_de_negocio(app):
    from fluxocaixa.services.validacao import (
        ConfirmacaoNecessariaError,
        ConflitoError,
        RegraNegocioError,
    )

    conf = ConfirmacaoNecessariaError("Confirme", operacao="op_teste", impacto={"linhas": 2})
    assert isinstance(conf, RegraNegocioError) and conf.mensagem == "Confirme"
    assert (conf.operacao, conf.impacto) == ("op_teste", {"linhas": 2})
    assert ConfirmacaoNecessariaError("x", operacao="y").impacto == {}
    assert isinstance(ConflitoError("conflito"), RegraNegocioError)


def test_wrapper_traduz_integrity_error_sem_detalhe_do_banco(app, caplog, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    from fluxocaixa.services.validacao import ConflitoError
    from fluxocaixa.web.safe_router import handle_exceptions

    async def grava():
        raise IntegrityError("INSERT INTO fluxo_x (num_conta) VALUES (?)", ("1",),
                             Exception("UNIQUE constraint failed: fluxo_x.num_conta"))

    # loop PRÓPRIO: `asyncio.run` deixaria a thread principal sem loop
    # corrente, e testes seguintes que usam `get_event_loop()` quebrariam
    from fluxocaixa.web import safe_router

    desfeitas = []
    monkeypatch.setattr(safe_router, "_rollback_session", lambda: desfeitas.append(True))
    loop = asyncio.new_event_loop()
    try:
        with pytest.raises(ConflitoError) as erro:
            loop.run_until_complete(handle_exceptions(grava)())
    finally:
        loop.close()
    texto = erro.value.mensagem.lower()
    assert "conflito" in texto
    for termo in ("fluxo_", "unique", "insert", "num_conta"):
        assert termo not in texto
    assert "UNIQUE constraint failed" in caplog.text  # o detalhe vai para o log
    assert desfeitas, "a sessão não foi desfeita"


def _app_minimo():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from fluxocaixa.auth.dependencies import registrar_handlers
    from fluxocaixa.services.validacao import (
        ConfirmacaoNecessariaError,
        ConflitoError,
        RegraNegocioError,
    )

    mini = FastAPI()
    registrar_handlers(mini)

    @mini.get("/confirma")
    def confirma():
        raise ConfirmacaoNecessariaError("Confirme a operação", operacao="op_teste",
                                         impacto={"lancamentos": 3})

    @mini.get("/conflito")
    def conflito():
        raise ConflitoError("Registro em conflito")

    @mini.get("/recusa")
    def recusa():
        raise RegraNegocioError("Recusado")

    return TestClient(mini)


def test_handler_da_api_por_tipo(app):
    tc = _app_minimo()
    r = tc.get("/confirma")
    assert r.status_code == 400
    assert r.json() == {"detail": "Confirme a operação", "confirmacao_necessaria": True,
                        "operacao": "op_teste", "impacto": {"lancamentos": 3}}
    r = tc.get("/conflito")
    assert (r.status_code, r.json()) == (409, {"detail": "Registro em conflito"})
    r = tc.get("/recusa")
    assert (r.status_code, r.json()) == (400, {"detail": "Recusado"})
