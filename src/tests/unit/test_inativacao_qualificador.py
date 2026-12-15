"""Unitários — inativação de qualificador com cascata (cadastros-nucleo R4).

Change: inativar-qualificador-com-impacto-e-cascata. Ilha 2182, ramo 1.982.
"""
from datetime import date
from decimal import Decimal

import pytest


@pytest.fixture()
def folha(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import InativacaoQualificador, Movimento, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    def limpar():
        db.session.rollback()
        quals = [q.seq_qualificador for q in Qualificador.query.filter_by(num_ano_exercicio=2182)]
        if quals:
            InativacaoQualificador.query.filter(
                InativacaoQualificador.seq_qualificador.in_(quals)).delete(
                    synchronize_session=False)
            Movimento.query.filter(Movimento.seq_qualificador.in_(quals)).delete(
                synchronize_session=False)
        Qualificador.query.filter_by(num_ano_exercicio=2182).delete()
        ExercicioHistorico.query.filter_by(num_ano_exercicio=2182).delete()
        Exercicio.query.filter_by(num_ano_exercicio=2182).delete()
        db.session.commit()
        db.session.expunge_all()

    definir_usuario_corrente(1)
    limpar()
    q = Qualificador(num_qualificador="1.982", dsc_qualificador="U82", num_ano_exercicio=2182,
                     ind_status='A')
    db.session.add(q)
    db.session.flush()
    db.session.add(Movimento(dat_lancamento=date(2182, 2, 1), seq_qualificador=q.seq_qualificador,
                              val_lancamento=Decimal("10.00"), cod_tipo_lancamento=TIPO_CREDITO,
                              cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                              cod_pessoa_inclusao=1, ind_status='A'))
    db.session.commit()
    yield q.seq_qualificador
    limpar()


def test_exercicio_fechado_recusa(folha):
    from fluxocaixa.services.exercicio_service import fechar_exercicio
    from fluxocaixa.services.qualificador_service import delete_qualificador
    from fluxocaixa.services.validacao import RegraNegocioError

    fechar_exercicio(2182, "Fechado U82", confirmado=True, user_id=1)
    with pytest.raises(RegraNegocioError, match="2182 está fechado"):
        delete_qualificador(folha, confirmado=True)


def test_falha_no_registro_nao_grava_nada(folha, monkeypatch):
    """Transação ÚNICA: se o registro da inativação falha, nem o qualificador
    nem o lançamento ficam inativos."""
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services import qualificador_service

    class Explode:
        def __init__(self, **_):
            raise RuntimeError("falha simulada no registro")

    monkeypatch.setattr("fluxocaixa.models.InativacaoQualificador", Explode)
    with pytest.raises(RuntimeError):
        qualificador_service.delete_qualificador(folha, confirmado=True)
    db.session.expire_all()
    assert db.session.get(Qualificador, folha).ind_status == 'A'
    assert Movimento.query.filter_by(seq_qualificador=folha, ind_status='A').count() == 1


def test_inexistente_recusa(app):
    from fluxocaixa.services.qualificador_service import impacto_da_inativacao
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="inexistente"):
        impacto_da_inativacao(999999)


def test_confirmacao_com_numero_diferente_pergunta_de_novo(folha):
    """A pessoa confirmou 0 lançamentos (o que viu); o banco tem 1: pede de
    novo, com o impacto atual, e não grava."""
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import delete_qualificador
    from fluxocaixa.services.validacao import ConfirmacaoNecessariaError

    with pytest.raises(ConfirmacaoNecessariaError, match="mudaram") as exc:
        delete_qualificador(folha, confirmado=True,
                            previsto={"lancamentos": 0, "itens_mapeamento": 0})
    assert exc.value.impacto["lancamentos"] == 1
    db.session.rollback()
    assert db.session.get(Qualificador, folha).ind_status == 'A'
    delete_qualificador(folha, confirmado=True, previsto={"lancamentos": 1, "itens_mapeamento": 0})
    db.session.expire_all()
    assert db.session.get(Qualificador, folha).ind_status == 'I'


def test_item_de_mapeamento_inativo_nao_conta(folha):
    """Item ativo dentro de mapeamento INATIVO não classifica nada: fora do impacto."""
    from fluxocaixa.models import RegraClassificacao, Classificacao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import impacto_da_inativacao

    from fluxocaixa.models import SistemaExterno

    sistema = SistemaExterno.query.first()
    if sistema is None:
        sistema = SistemaExterno(txt_sigla="U82", dsc_sistema_origem="U82")
        db.session.add(sistema)
        db.session.flush()
    m = Classificacao(num_ano_exercicio=2182, dsc_mapeamento="U82", ind_status='I',
                   seq_sistema_origem=sistema.seq_sistema_origem)
    db.session.add(m)
    db.session.flush()
    db.session.add(RegraClassificacao(seq_mapeamento=m.seq_mapeamento, seq_qualificador=folha,
                                  txt_regra="x", ind_status='A'))
    db.session.commit()
    try:
        assert impacto_da_inativacao(folha)["itens_mapeamento"] == 0
    finally:
        RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        db.session.delete(m)
        db.session.commit()


def test_ano_tocado_fechado_recusa(folha):
    """Lançamento de 2184 (sem plano próprio — usa o plano 2182) entra na
    cascata; com 2184 fechado, a inativação é recusada."""
    from datetime import date
    from decimal import Decimal

    from fluxocaixa.models import Movimento
    from fluxocaixa.models.base import db
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem
    from fluxocaixa.services.exercicio_service import fechar_exercicio
    from fluxocaixa.services.qualificador_service import delete_qualificador
    from fluxocaixa.services.validacao import RegraNegocioError

    db.session.add(Movimento(dat_lancamento=date(2184, 3, 1), seq_qualificador=folha,
                              val_lancamento=Decimal("1.00"), cod_tipo_lancamento=TIPO_CREDITO,
                              cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                              cod_pessoa_inclusao=1, ind_status='A'))
    db.session.commit()
    fechar_exercicio(2184, "Fechado U84", confirmado=True, user_id=1)
    try:
        with pytest.raises(RegraNegocioError, match="2184 está fechado"):
            delete_qualificador(folha, confirmado=True)
    finally:
        db.session.rollback()
        ExercicioHistorico.query.filter_by(num_ano_exercicio=2184).delete()
        Exercicio.query.filter_by(num_ano_exercicio=2184).delete()
        db.session.commit()
