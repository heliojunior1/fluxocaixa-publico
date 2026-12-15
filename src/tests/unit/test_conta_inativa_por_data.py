"""`DomicilioBancario.aceita_movimento_em` nas bordas (cadastros-nucleo R34).

Change: inativar-conta-com-data-preservando-historico. Fixture `app` pela ordem
de import.
"""
from datetime import date

import pytest


def _conta(status, dat_inativacao=None):
    from fluxocaixa.models import DomicilioBancario

    return DomicilioBancario(cod_banco="993", num_agencia="0001", num_conta="12345-6",
                         ind_status=status, dat_inativacao=dat_inativacao)


@pytest.mark.parametrize("dia, aceita", [
    (date(2167, 3, 14), True),    # véspera
    (date(2167, 3, 15), False),   # o próprio dia
    (date(2167, 3, 16), False),   # depois
    (date(2100, 1, 1), True),     # carga retroativa
])
def test_inativa_aceita_so_antes_da_data(app, dia, aceita):
    assert _conta("I", date(2167, 3, 15)).aceita_movimento_em(dia) is aceita


def test_ativa_aceita_qualquer_data(app):
    assert _conta("A").aceita_movimento_em(date(2999, 12, 31))


def test_inativa_sem_data_recusa_tudo(app):
    """Defesa para dado legado sem data (a migração preenche, mas a regra não
    depende disso)."""
    assert not _conta("I").aceita_movimento_em(date(2000, 1, 1))


def test_mensagem_padrao_cita_a_data(app):
    from fluxocaixa.services.conta_bancaria_service import exigir_conta_aceita
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError) as erro:
        exigir_conta_aceita(_conta("I", date(2167, 3, 15)), date(2167, 3, 20))
    assert erro.value.mensagem == "Conta bancária inativa desde 15/03/2167."
    exigir_conta_aceita(_conta("I", date(2167, 3, 15)), date(2167, 3, 14))
