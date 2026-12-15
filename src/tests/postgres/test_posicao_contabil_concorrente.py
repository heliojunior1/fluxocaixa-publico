"""Concorrência real em PostgreSQL — carga da posição contábil por dia
(changes registrar/extrair-posicao-contabil-por-conta, saldo-por-fundo R28,
extracao R36).

Determinístico: a primeira carga do dia planeja e PARA antes de comitar; a
segunda (outra origem, outra chave do mesmo dia) tem de esperar e, liberada,
enxergar o que a primeira gravou. Sem a trava, as duas comitariam sem
enxergar uma à outra.
"""
import threading
import time
from datetime import date
from decimal import Decimal

DIA = date(2252, 3, 2)


def _linha(conta, fonte="500"):
    from fluxocaixa.services.posicao_contabil_service import LinhaPosicao

    return LinhaPosicao(cod_banco="952", num_agencia="1", num_conta=conta, cod_fonte=fonte,
                        val_conta_corrente=Decimal("1"), val_aplicacao=Decimal("0"), numero=1)


def test_duas_cargas_do_mesmo_dia_se_serializam(app, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import PosicaoContabilConta
    from fluxocaixa.models.base import db
    from fluxocaixa.services import posicao_contabil_service as svc

    definir_usuario_corrente(1)
    PosicaoContabilConta.query.filter_by(cod_banco="952").delete()
    db.session.commit()
    planejou, liberar, fim = threading.Event(), threading.Event(), {}
    original = svc._planejar

    def planejar_e_esperar(*args, **kwargs):
        resultado = original(*args, **kwargs)
        if threading.current_thread().name == "A":
            planejou.set()
            liberar.wait(15)  # parado DENTRO da transação, com a trava do dia
        return resultado

    monkeypatch.setattr(svc, "_planejar", planejar_e_esperar)

    def carrega(nome, conta):
        try:
            definir_usuario_corrente(1)
            inicio = time.monotonic()
            svc.importar_dia(DIA, DIA.year, [_linha(conta)])
            fim[nome] = time.monotonic() - inicio
        finally:
            db.session.remove()

    a = threading.Thread(target=carrega, args=("A", "A1"), name="A", daemon=True)
    a.start()
    assert planejou.wait(10)
    b = threading.Thread(target=carrega, args=("B", "B1"), name="B", daemon=True)
    b.start()
    time.sleep(1.0)
    assert "B" not in fim, "a segunda carga do dia não esperou a primeira"
    liberar.set()
    a.join(15)
    b.join(15)

    db.session.expire_all()
    # mesma origem (planilha): a segunda, ao enxergar a primeira, inativa a A1
    situacao = {p.num_conta: p.ind_status
                for p in PosicaoContabilConta.query.filter_by(cod_banco="952")}
    assert situacao == {"A1": "I", "B1": "A"}, situacao
