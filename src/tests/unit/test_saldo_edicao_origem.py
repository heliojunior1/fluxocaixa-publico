"""Edição de saldo pela tela preserva a origem — inclusive IMPORTADO.

Spec saldo-por-fundo R23 (change preservar-origem-na-edicao-de-saldo). O BDD
cobre automatizado e manual; aqui, o terceiro tipo e a recusa sem gravar.
Ilha 2157, conta fictícia 996/0002/12345-6. Fixture `app` pela ordem de import.
"""
from datetime import date
from decimal import Decimal

import pytest


def _preparar():
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import DomicilioBancario, FundoInvestimento, PosicaoFundo
    from fluxocaixa.models.base import db
    from fluxocaixa.services.fundo_service import criar_fundo

    definir_usuario_corrente(1)
    db.session.rollback()
    conta = DomicilioBancario.query.filter_by(cod_banco="996", num_agencia="0002",
                                          num_conta="12345-6").first()
    if conta is None:
        conta = DomicilioBancario(cod_banco="996", num_agencia="0002", num_conta="12345-6",
                              dsc_conta="Conta unit F02", ind_status="A")
        db.session.add(conta)
        db.session.commit()
    fundo = FundoInvestimento.query.filter_by(cod_fundo="9998").first() or criar_fundo("9998", "Fundo unit F02")
    PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta, seq_fundo=fundo.seq_fundo).delete()
    db.session.commit()
    return conta, fundo


def test_editar_saldo_importado_continua_importado(app):
    from fluxocaixa.models import PosicaoFundo, CanalSaldo
    from fluxocaixa.models.base import db
    from fluxocaixa.services.saldo_conta_service import editar_saldo_tela
    from fluxocaixa.services.saldo_fundo_service import gravar_saldo

    conta, fundo = _preparar()
    dia = date(2157, 3, 1)
    gravar_saldo(conta.seq_conta, fundo.seq_fundo, dia, Decimal("10.00"),
                 sigla_tipo_origem="IMPORTADO")
    editar_saldo_tela(conta.seq_conta, fundo.seq_fundo, dia, "12.00")

    ativa = PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta, dat_saldo=dia,
                                            ind_status="A").one()
    assert db.session.get(CanalSaldo, ativa.seq_tipo_origem).txt_sigla == "IMPORTADO"
    assert Decimal(str(ativa.val_saldo)) == Decimal("12.00")


def test_editar_sem_saldo_ativo_recusa_e_nao_grava(app):
    from fluxocaixa.models import PosicaoFundo
    from fluxocaixa.services.saldo_conta_service import editar_saldo_tela
    from fluxocaixa.services.validacao import RegraNegocioError

    conta, fundo = _preparar()
    dia = date(2157, 3, 2)
    with pytest.raises(RegraNegocioError):
        editar_saldo_tela(conta.seq_conta, fundo.seq_fundo, dia, "1.00")
    assert PosicaoFundo.query.filter_by(seq_conta=conta.seq_conta, dat_saldo=dia).count() == 0
