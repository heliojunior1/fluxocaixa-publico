"""Unitários — reativação de qualificador (cadastros-nucleo R39).

Change: reativar-qualificador. Ilha 2188, ramo 1.988.
"""
import pytest


@pytest.fixture()
def ilha(app):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import InativacaoQualificador, RegraClassificacao, Classificacao, Qualificador
    from fluxocaixa.models.base import db

    def limpar():
        db.session.rollback()
        from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico

        quals = [q.seq_qualificador for q in Qualificador.query.filter(
            Qualificador.num_ano_exercicio.in_((2188, 2189)))]
        ExercicioHistorico.query.filter(ExercicioHistorico.num_ano_exercicio.in_((2188, 2189))).delete(
            synchronize_session=False)
        Exercicio.query.filter(Exercicio.num_ano_exercicio.in_((2188, 2189))).delete(
            synchronize_session=False)
        for m in Classificacao.query.filter(Classificacao.num_ano_exercicio.in_((2188, 2189))).all():
            RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
            db.session.delete(m)
        if quals:
            InativacaoQualificador.query.filter(
                InativacaoQualificador.seq_qualificador.in_(quals)).delete(
                    synchronize_session=False)
        db.session.flush()
        for q in sorted(Qualificador.query.filter(
                Qualificador.num_ano_exercicio.in_((2188, 2189))).all(),
                        key=lambda q: -len(q.num_qualificador)):
            db.session.delete(q)
            db.session.flush()
        db.session.commit()
        db.session.expunge_all()

    definir_usuario_corrente(1)
    limpar()
    yield
    limpar()


def _qual(codigo, status='A', pai=None):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db

    from fluxocaixa.models import InativacaoQualificador

    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"U88 {codigo}",
                     num_ano_exercicio=2188, ind_status=status,
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    db.session.add(q)
    db.session.flush()
    # o SQLite reaproveita o seq de qualificador apagado por outro teste, e o
    # registro de inativação dele (sem FK imposta) ficaria "deste" qualificador
    InativacaoQualificador.query.filter_by(seq_qualificador=q.seq_qualificador).delete()
    db.session.commit()
    return q


def _sistema(sigla="U88"):
    from fluxocaixa.models import SistemaExterno
    from fluxocaixa.models.base import db

    sistema = SistemaExterno.query.filter_by(txt_sigla=sigla).first()
    if sistema is None:
        sistema = SistemaExterno(txt_sigla=sigla, dsc_sistema_origem=sigla)
        db.session.add(sistema)
        db.session.commit()
    return sistema


def _item_e_inativar(folha, ano=2188, n=1, inativar=True):
    """`n` itens do qualificador em mapeamentos (de sistemas distintos) do
    `ano`; inativa o qualificador com a cascata. Devolve os seq dos itens."""
    from fluxocaixa.models import RegraClassificacao, Classificacao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import delete_qualificador

    seqs = []
    for i in range(n):
        m = Classificacao(num_ano_exercicio=ano, dsc_mapeamento=f"U88 {i}", ind_status='A',
                       seq_sistema_origem=_sistema(f"U88{i}").seq_sistema_origem)
        db.session.add(m)
        db.session.flush()
        item = RegraClassificacao(seq_mapeamento=m.seq_mapeamento,
                              seq_qualificador=folha.seq_qualificador,
                              txt_regra="Natureza = '88'", ind_status='A')
        db.session.add(item)
        db.session.flush()
        seqs.append(item.seq_item_mapeamento)
    db.session.commit()
    if inativar:
        delete_qualificador(folha.seq_qualificador, confirmado=True)
    return seqs[0] if n == 1 else seqs


def test_inativado_sem_registro_reativa_sem_religar(ilha):
    from fluxocaixa.services.qualificador_service import impacto_da_reativacao, reativar_qualificador

    q = _qual("1.988", status='I')
    assert impacto_da_reativacao(q.seq_qualificador)["sem_registro"] is True
    assert reativar_qualificador(q.seq_qualificador, confirmado=True)["religados"] == []


def test_item_transferido_fica_de_fora(ilha):
    from fluxocaixa.models import RegraClassificacao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import MOTIVO_TRANSFERIDO, impacto_da_reativacao

    pai = _qual("1.988")
    folha = _qual("1.988.1", pai=pai)
    outro = _qual("1.988.2", pai=pai)
    seq_item = _item_e_inativar(folha)
    db.session.get(RegraClassificacao, seq_item).seq_qualificador = outro.seq_qualificador
    db.session.commit()
    fora = impacto_da_reativacao(folha.seq_qualificador)["fora"]
    assert [f["motivo"] for f in fora] == [MOTIVO_TRANSFERIDO]


def test_qualificador_que_deixou_de_ser_folha_nao_religa(ilha):
    from fluxocaixa.services.qualificador_service import MOTIVO_NAO_FOLHA, impacto_da_reativacao

    pai = _qual("1.988")
    folha = _qual("1.988.1", pai=pai)
    _item_e_inativar(folha)
    _qual("1.988.1.1", pai=folha)  # filho ativo criado enquanto inativo
    impacto = impacto_da_reativacao(folha.seq_qualificador)
    assert impacto["religar"] == [] and impacto["fora"][0]["motivo"] == MOTIVO_NAO_FOLHA


def test_sem_confirmacao_devolve_a_previa(ilha):
    from fluxocaixa.services.qualificador_service import reativar_qualificador
    from fluxocaixa.services.validacao import ConfirmacaoNecessariaError

    q = _qual("1.988", status='I')
    with pytest.raises(ConfirmacaoNecessariaError) as exc:
        reativar_qualificador(q.seq_qualificador)
    assert exc.value.operacao == "reativar_qualificador"


def _motivos(seq):
    from fluxocaixa.services.qualificador_service import impacto_da_reativacao

    return [f["motivo"] for f in impacto_da_reativacao(seq)["fora"]]


def test_mapeamento_inativo_fica_de_fora(ilha):
    from fluxocaixa.models import RegraClassificacao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import MOTIVO_MAPEAMENTO

    folha = _qual("1.988.1", pai=_qual("1.988"))
    seq = _item_e_inativar(folha)
    db.session.get(RegraClassificacao, seq).mapeamento.ind_status = 'I'
    db.session.commit()
    assert _motivos(folha.seq_qualificador) == [MOTIVO_MAPEAMENTO]


def test_mapeamento_de_ano_com_plano_proprio_fica_de_fora(ilha):
    """Item em mapeamento de 2189 desligado pela cascata quando 2189 ainda
    usava o plano 2188; DEPOIS 2189 ganhou plano próprio: o item já não é do
    exercício do qualificador e fica de fora."""
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import MOTIVO_MAPEAMENTO

    folha = _qual("1.988.1", pai=_qual("1.988"))
    _item_e_inativar(folha, ano=2189)
    db.session.add(Qualificador(num_qualificador="1.989", dsc_qualificador="U88 plano 2189",
                                num_ano_exercicio=2189, ind_status='A'))
    db.session.commit()
    assert _motivos(folha.seq_qualificador) == [MOTIVO_MAPEAMENTO]


def test_unico_qualificador_do_exercicio_religa(ilha):
    """Inativo e ÚNICO do plano 2188: o plano dele não conta entre os "com
    plano" agora — a elegibilidade avalia como se ele já estivesse ativo."""
    from fluxocaixa.services.qualificador_service import impacto_da_reativacao

    raiz = _qual("1.988")  # raiz sem filhos = folha, único do exercício
    _item_e_inativar(raiz)
    impacto = impacto_da_reativacao(raiz.seq_qualificador)
    assert len(impacto["religar"]) == 1 and impacto["fora"] == []


def test_dois_itens_no_mesmo_mapeamento_religa_so_um(ilha):
    from fluxocaixa.models import RegraClassificacao, Classificacao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import (
        MOTIVO_ITEM_DUPLICADO, delete_qualificador, impacto_da_reativacao,
    )

    folha = _qual("1.988.1", pai=_qual("1.988"))
    m = Classificacao(num_ano_exercicio=2188, dsc_mapeamento="U88 dup", ind_status='A',
                   seq_sistema_origem=_sistema("U88D").seq_sistema_origem)
    db.session.add(m)
    db.session.flush()
    for regra in ("Natureza = '1'", "Natureza = '2'"):
        db.session.add(RegraClassificacao(seq_mapeamento=m.seq_mapeamento,
                                      seq_qualificador=folha.seq_qualificador,
                                      txt_regra=regra, ind_status='A'))
    db.session.commit()
    delete_qualificador(folha.seq_qualificador, confirmado=True)
    impacto = impacto_da_reativacao(folha.seq_qualificador)
    assert len(impacto["religar"]) == 1
    assert [f["motivo"] for f in impacto["fora"]] == [MOTIVO_ITEM_DUPLICADO]


def test_item_ja_ativo_tem_motivo_proprio(ilha):
    from fluxocaixa.models import RegraClassificacao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import MOTIVO_JA_ATIVO

    folha = _qual("1.988.1", pai=_qual("1.988"))
    seq = _item_e_inativar(folha)
    db.session.get(RegraClassificacao, seq).ind_status = 'A'  # escrita direta
    db.session.commit()
    assert _motivos(folha.seq_qualificador) == [MOTIVO_JA_ATIVO]


def test_exercicio_fechado_recusa_mesmo_sem_itens(ilha):
    from fluxocaixa.services.exercicio_service import fechar_exercicio
    from fluxocaixa.services.qualificador_service import impacto_da_reativacao
    from fluxocaixa.services.validacao import RegraNegocioError

    q = _qual("1.988", status='I')
    fechar_exercicio(2188, "Fechado U88", confirmado=True, user_id=1)
    with pytest.raises(RegraNegocioError, match="2188 está fechado"):
        impacto_da_reativacao(q.seq_qualificador)


def test_item_de_ano_fechado_fica_de_fora_na_previa(ilha):
    """Mapeamento de 2189 (sem plano: usa o de 2188) e 2189 fechado: o item
    sai da prévia com motivo, em vez de a confirmação recusar tudo."""
    from fluxocaixa.services.exercicio_service import fechar_exercicio
    from fluxocaixa.services.qualificador_service import (
        MOTIVO_ANO_FECHADO, reativar_qualificador,
    )

    folha = _qual("1.988.1", pai=_qual("1.988"))
    _item_e_inativar(folha, ano=2189)
    fechar_exercicio(2189, "Fechado U89", confirmado=True, user_id=1)
    assert _motivos(folha.seq_qualificador) == [MOTIVO_ANO_FECHADO]
    assert reativar_qualificador(folha.seq_qualificador, confirmado=True)["religados"] == []


def test_pai_inexistente_recusa(ilha):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import impacto_da_reativacao
    from fluxocaixa.services.validacao import RegraNegocioError

    q = Qualificador(num_qualificador="1.988.7", dsc_qualificador="U88 órfão",
                     num_ano_exercicio=2188, ind_status='I', cod_qualificador_pai=99999999)
    db.session.add(q)
    db.session.commit()
    try:
        with pytest.raises(RegraNegocioError, match="pai está inativo"):
            impacto_da_reativacao(q.seq_qualificador)
    finally:
        db.session.rollback()
        db.session.delete(db.session.get(Qualificador, q.seq_qualificador))
        db.session.commit()
