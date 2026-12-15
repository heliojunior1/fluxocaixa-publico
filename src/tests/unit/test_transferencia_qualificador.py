"""Unitários — transferência de vínculos de qualificador (cadastros-nucleo R38).

Change: transferir-vinculos-de-qualificador. Ilhas 2185/2186, ramo 1.985.
"""
from datetime import date
from decimal import Decimal

import pytest


@pytest.fixture()
def plano(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import InativacaoQualificador, Movimento, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    anos = (2185, 2186)

    def limpar():
        db.session.rollback()
        quals = [q.seq_qualificador for q in
                 Qualificador.query.filter(Qualificador.num_ano_exercicio.in_(anos))]
        if quals:
            InativacaoQualificador.query.filter(
                InativacaoQualificador.seq_qualificador.in_(quals)).delete(
                    synchronize_session=False)
            Movimento.query.filter(Movimento.seq_qualificador.in_(quals)).delete(
                synchronize_session=False)
        for q in sorted(Qualificador.query.filter(Qualificador.num_ano_exercicio.in_(anos)).all(),
                        key=lambda q: -len(q.num_qualificador)):
            db.session.delete(q)
            db.session.flush()
        db.session.commit()
        db.session.expunge_all()

    definir_usuario_corrente(1)
    limpar()
    origem = Qualificador(num_qualificador="1.985.1", dsc_qualificador="U85 origem",
                          num_ano_exercicio=2185, ind_status='A')
    destino = Qualificador(num_qualificador="1.985.2", dsc_qualificador="U85 destino",
                           num_ano_exercicio=2185, ind_status='A')
    # 2186 com plano próprio: lançamento de 2186 na origem é histórico
    db.session.add_all([origem, destino, Qualificador(
        num_qualificador="1.985.9", dsc_qualificador="U85 plano 2186",
        num_ano_exercicio=2186, ind_status='A')])
    db.session.flush()
    manual = resolver_origem("Manual").cod_origem_lancamento
    for dia in (date(2185, 3, 1), date(2186, 3, 1)):
        db.session.add(Movimento(dat_lancamento=dia, seq_qualificador=origem.seq_qualificador,
                                  val_lancamento=Decimal("10.00"), cod_tipo_lancamento=TIPO_CREDITO,
                                  cod_origem_lancamento=manual, cod_pessoa_inclusao=1,
                                  ind_status='A'))
    db.session.commit()
    yield origem.seq_qualificador, destino.seq_qualificador
    limpar()


def test_lancamento_de_ano_com_plano_proprio_fica_na_origem(plano):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import transferir_e_inativar

    origem, destino = plano
    transferir_e_inativar(origem, destino, confirmado=True)
    db.session.expire_all()
    assert Movimento.query.filter_by(seq_qualificador=destino).count() == 1
    historico = Movimento.query.filter_by(seq_qualificador=origem).one()
    assert historico.dat_lancamento.year == 2186 and historico.ind_status == 'A'


def test_falha_no_registro_nao_move_nada(plano, monkeypatch):
    from fluxocaixa.models import Movimento, Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import transferir_e_inativar

    class Explode:
        def __init__(self, **_):
            raise RuntimeError("falha simulada no registro")

    origem, destino = plano
    monkeypatch.setattr("fluxocaixa.models.InativacaoQualificador", Explode)
    with pytest.raises(RuntimeError):
        transferir_e_inativar(origem, destino, confirmado=True)
    db.session.expire_all()
    assert db.session.get(Qualificador, origem).ind_status == 'A'
    assert Movimento.query.filter_by(seq_qualificador=destino).count() == 0


def test_destinos_listados_sao_os_validos(plano):
    from fluxocaixa.services.qualificador_service import destinos_para_transferencia

    origem, destino = plano
    seqs = [d.seq_qualificador for d in destinos_para_transferencia(origem)]
    assert destino in seqs and origem not in seqs
    assert all(d.num_ano_exercicio == 2185 for d in destinos_para_transferencia(origem))


def test_numero_visto_diferente_pergunta_de_novo(plano):
    from fluxocaixa.services.qualificador_service import transferir_e_inativar
    from fluxocaixa.services.validacao import ConfirmacaoNecessariaError

    origem, destino = plano
    with pytest.raises(ConfirmacaoNecessariaError, match="mudaram"):
        transferir_e_inativar(origem, destino, confirmado=True,
                              previsto={"lancamentos": 5, "itens_mapeamento": 0})


def _qual(codigo, ano, pai=None):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db

    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"U85 {codigo}",
                     num_ano_exercicio=ano, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    db.session.add(q)
    db.session.commit()
    return q


def test_natureza_fora_de_receita_e_despesa_exige_a_mesma_raiz(plano):
    from fluxocaixa.services.qualificador_service import transferir_e_inativar
    from fluxocaixa.services.validacao import RegraNegocioError

    tres = _qual("3", 2185)
    tres_1 = _qual("3.1", 2185, tres)
    quatro = _qual("4", 2185)
    quatro_1 = _qual("4.1", 2185, quatro)
    with pytest.raises(RegraNegocioError, match="mesma natureza"):
        transferir_e_inativar(tres_1.seq_qualificador, quatro_1.seq_qualificador, confirmado=True)


def test_destino_com_item_em_mapeamento_inativo_e_aceito(plano):
    """Item ativo dentro de mapeamento INATIVO não classifica nada."""
    from fluxocaixa.models import RegraClassificacao, Classificacao, SistemaExterno
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import transferir_e_inativar

    origem, destino = plano
    sistema = SistemaExterno.query.first() or SistemaExterno(txt_sigla="U85", dsc_sistema_origem="U85")
    db.session.add(sistema)
    db.session.flush()
    m = Classificacao(num_ano_exercicio=2185, dsc_mapeamento="U85", ind_status='I',
                   seq_sistema_origem=sistema.seq_sistema_origem)
    db.session.add(m)
    db.session.flush()
    db.session.add(RegraClassificacao(seq_mapeamento=m.seq_mapeamento, seq_qualificador=destino,
                                  txt_regra="x", ind_status='A'))
    db.session.commit()
    try:
        transferir_e_inativar(origem, destino, confirmado=True)
    finally:
        RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        db.session.delete(m)
        db.session.commit()


def test_criar_filho_nao_move_vinculo_de_ano_fechado(plano):
    """Folha do plano 2186 com lançamento em 2187 (sem plano próprio, usa o
    de 2186) e 2187 fechado: criar o filho é recusado e nada se move."""
    from datetime import date
    from decimal import Decimal

    from fluxocaixa.models import Movimento
    from fluxocaixa.models.base import db
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem
    from fluxocaixa.services.exercicio_service import fechar_exercicio
    from fluxocaixa.services.qualificador_service import create_qualificador
    from fluxocaixa.services.validacao import RegraNegocioError

    folha = _qual("1.986", 2186)
    db.session.add(Movimento(dat_lancamento=date(2187, 2, 1), seq_qualificador=folha.seq_qualificador,
                              val_lancamento=Decimal("1.00"), cod_tipo_lancamento=TIPO_CREDITO,
                              cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                              cod_pessoa_inclusao=1, ind_status='A'))
    db.session.commit()
    fechar_exercicio(2187, "Fechado U87", confirmado=True, user_id=1)
    try:
        with pytest.raises(RegraNegocioError, match="2187 está fechado"):
            create_qualificador("1.986.1", "U85 filho", cod_qualificador_pai=folha.seq_qualificador,
                                confirmado=True, num_ano_exercicio=2186)
        db.session.rollback()
        assert Movimento.query.filter_by(seq_qualificador=folha.seq_qualificador).count() == 1
    finally:
        db.session.rollback()
        Movimento.query.filter_by(seq_qualificador=folha.seq_qualificador).delete()
        ExercicioHistorico.query.filter_by(num_ano_exercicio=2187).delete()
        Exercicio.query.filter_by(num_ano_exercicio=2187).delete()
        db.session.commit()


def test_lancamento_so_em_ano_com_plano_proprio_nao_pede_confirmacao(plano):
    """O lançamento de 2186 da origem é histórico (2186 tem plano próprio):
    criar filho sob uma folha de 2185 só com esse vínculo não pergunta nada."""
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import create_qualificador

    origem, _ = plano
    Movimento.query.filter(Movimento.seq_qualificador == origem,
                            Movimento.dat_lancamento < date(2186, 1, 1)).delete()
    db.session.commit()
    filho = create_qualificador("1.985.1.1", "U85 filho", cod_qualificador_pai=origem,
                                num_ano_exercicio=2185)
    assert filho.seq_qualificador
    assert Movimento.query.filter_by(seq_qualificador=origem).count() == 1
