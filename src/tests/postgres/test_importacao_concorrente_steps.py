"""Concorrência real em PostgreSQL — importação de lançamentos (R15).

Change: importar-lancamentos-com-previa-fiel-e-substituicao. Cada processo é
uma thread com a própria sessão (o `scoped_session` é por thread).
"""
import threading
from datetime import date

import pytest
from pytest_bdd import given, scenarios, then, when

scenarios("importacao_concorrente.feature")

ANO = 2204
CSV = ("DATA;QUALIFICADOR;BANCO;AGENCIA;DOMICILIO;TIPO_LANCAMENTO;VALOR\n"
       "10/03/2204;1.204.1;994;0994;994001;C;100,00\n").encode()


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import DomicilioBancario, Movimento, Qualificador

    sessao = _db().session
    sessao.rollback()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    DomicilioBancario.query.filter_by(cod_banco="994").delete()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture(autouse=True)
def _estado_limpo(app):
    _limpar()
    yield
    _limpar()


@given('o plano de 2204 com a folha "1.204.1" e a conta 994/0994/994001')
def plano_e_conta():
    from fluxocaixa.models import DomicilioBancario, Qualificador

    pai = Qualificador(num_qualificador="1.204", dsc_qualificador="PG04 bloco",
                       num_ano_exercicio=ANO, ind_status='A')
    _db().session.add(pai)
    _db().session.flush()
    _db().session.add(Qualificador(num_qualificador="1.204.1", dsc_qualificador="PG04 folha",
                                   num_ano_exercicio=ANO, ind_status='A',
                                   cod_qualificador_pai=pai.seq_qualificador))
    _db().session.add(DomicilioBancario(cod_banco="994", num_agencia="0994", num_conta="994001",
                                    dsc_conta="Conta PG04", ind_status='A'))
    _db().session.commit()


@when("dois processos confirmam ao mesmo tempo o mesmo arquivo com uma linha")
def dois_confirmam(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services.importacao_lancamento_service import confirmar

    largada = threading.Barrier(2)
    erros = []

    def processo():
        try:
            definir_usuario_corrente(1)
            largada.wait()
            confirmar(CSV, "lanc.csv", date(ANO, 3, 1), date(ANO, 3, 31))
        except Exception as exc:  # noqa: BLE001
            erros.append(exc)
            _db().session.rollback()
        finally:
            _db().session.remove()

    threads = [threading.Thread(target=processo) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not erros, erros


@then('há 1 lançamento importado ativo na folha "1.204.1"')
def um_so():
    from fluxocaixa.models import Movimento, Qualificador

    _db().session.expire_all()
    folha = Qualificador.query.filter_by(num_qualificador="1.204.1", num_ano_exercicio=ANO).one()
    ativos = Movimento.query.filter_by(seq_qualificador=folha.seq_qualificador, ind_status='A').all()
    assert len(ativos) == 1, [(l.seq_lancamento, l.ind_status) for l in ativos]
    total = Movimento.query.filter_by(seq_qualificador=folha.seq_qualificador).count()
    assert total == 2  # o primeiro foi substituído (inativado) pelo segundo
