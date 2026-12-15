"""Conta fictícia para testes que incluem lançamento MANUAL.

Desde a change `endurecer-lancamento-manual-e-consulta` (cadastros-nucleo R2,
como a referência) o lançamento manual exige conta bancária. Testes que não
tratam de conta usam esta, ativa e sem data de inativação — nunca é
inativada por ninguém, então vale em qualquer data. Import de `fluxocaixa`
tardio (dentro da função), como manda o CLAUDE.md.
"""

BANCO, AGENCIA, NUMERO = "990", "0990", "990001"


def conta_de_teste() -> int:
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.models.base import db

    conta = DomicilioBancario.query.filter_by(cod_banco=BANCO, num_agencia=AGENCIA,
                                          num_conta=NUMERO).first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=BANCO, num_agencia=AGENCIA, num_conta=NUMERO,
                              dsc_conta="Conta de teste de lançamento", ind_status='A')
        db.session.add(conta)
        db.session.commit()
    return conta.seq_conta


# Conta Única de teste (change definir-conta-de-destino-do-lancamento-automatico):
# o lançamento automático vai para a ÚNICA conta ativa do tipo Conta Única quando
# a fonte não tem conta de destino. A suíte garante uma (fixture em conftest.py).
NUMERO_CONTA_UNICA = "990002"


def conta_unica_de_teste() -> int | None:
    """Garante uma conta ativa do tipo CONTA_UNICA. Se já houver alguma, não
    cria outra (duas recusariam o processamento); devolve a primeira."""
    from fluxocaixa.models import DomicilioBancario
    from fluxocaixa.models.base import db
    from fluxocaixa.services.classificacao_conta_service import contas_ativas_do_tipo
    from fluxocaixa.models.classificacao_conta import TipoDomicilioBancario

    existentes = contas_ativas_do_tipo("CONTA_UNICA")
    if existentes:
        return existentes[0].seq_conta
    tipo = TipoDomicilioBancario.query.filter_by(txt_sigla="CONTA_UNICA").first()
    if tipo is None or tipo.ind_status != 'A':
        return None  # teste que mexe no tipo cuida do próprio estado
    conta = DomicilioBancario.query.filter_by(cod_banco=BANCO, num_agencia=AGENCIA,
                                          num_conta=NUMERO_CONTA_UNICA).first()
    if conta is None:
        conta = DomicilioBancario(cod_banco=BANCO, num_agencia=AGENCIA, num_conta=NUMERO_CONTA_UNICA,
                              dsc_conta="Conta Única de teste", ind_status='A')
        db.session.add(conta)
    conta.ind_status, conta.dat_inativacao = 'A', None
    conta.seq_tipo_conta = tipo.seq_tipo_conta
    db.session.commit()
    return conta.seq_conta
