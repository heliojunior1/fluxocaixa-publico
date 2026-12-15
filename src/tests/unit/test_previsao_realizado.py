"""Regras puras do Previsão × Realizado (relatorios R32)."""
from decimal import Decimal

from fluxocaixa.services import previsao_service as svc


def test_desvio_arredonda_meio_para_cima():
    assert svc._desvio(Decimal("80.06"), Decimal("80")) == (Decimal("0.1"), False)


def test_desvio_sem_diferenca_e_favoravel():
    assert svc._desvio(Decimal("80"), Decimal("80")) == (Decimal("0.0"), True)


def test_desvio_com_realizado_zero_e_nulo():
    assert svc._desvio(Decimal("80"), Decimal("0")) == (None, None)


def test_ordem_numerica_do_codigo():
    def linha(codigo, raiz):
        return {"cod_tipo": "C", "nao_detalhado": False, "codigo_recente": codigo, "seq_rubrica_raiz": raiz}

    linhas = [linha("1.10", 1), linha("1.2", 2), linha(None, 3)]
    assert [l["codigo_recente"] for l in sorted(linhas, key=svc._ordem)] == ["1.2", "1.10", None]


def test_meses_encerrados():
    assert svc.meses_encerrados(2164, (2163, 4)) == 0
    assert svc.meses_encerrados(2163, (2163, 4)) == 4
    assert svc.meses_encerrados(2162, (2163, 4)) == 12
