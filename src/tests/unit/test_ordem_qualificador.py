"""Unitários — ordem numérica, listagem e candidatas (cadastros-nucleo R30/R40).

Change: ajustar-cadastro-e-listagem-de-qualificador.
"""
import pytest


def test_chave_codigo_ordena_por_segmento_numerico(app):
    # `app` primeiro: importar `fluxocaixa` antes dele cria o engine no banco
    # de desenvolvimento (instance/fluxo.db) quando o arquivo roda sozinho
    from fluxocaixa.models.qualificador import chave_codigo

    codigos = ["1.10", "1.2", "1", "1.2.10", "1.2.9", "2", "1.x"]
    assert sorted(codigos, key=chave_codigo) == ["1", "1.2", "1.2.9", "1.2.10", "1.10", "1.x", "2"]


def test_situacao_invalida_e_recusada(app):
    from fluxocaixa.services.qualificador_service import listar_qualificadores
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="Situação inválida"):
        listar_qualificadores(2190, situacao="xyz")


def test_candidatas_excluem_identidade_em_uso_no_ano(app):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import candidatas_para_heranca

    def limpar():
        db.session.rollback()
        Qualificador.query.filter(Qualificador.num_ano_exercicio.in_((2193, 2194))).delete(
            synchronize_session=False)
        db.session.commit()

    limpar()
    try:
        antiga = Qualificador(num_qualificador="1.993", dsc_qualificador="U93 antiga",
                              num_ano_exercicio=2193, ind_status='A')
        db.session.add(antiga)
        db.session.commit()
        assert antiga.cod_rubrica_raiz in {c.cod_rubrica_raiz for c in candidatas_para_heranca(2194)}
        db.session.add(Qualificador(num_qualificador="1.993", dsc_qualificador="U93 em uso",
                                    num_ano_exercicio=2194, ind_status='A',
                                    cod_rubrica_raiz=antiga.cod_rubrica_raiz))
        db.session.commit()
        assert antiga.cod_rubrica_raiz not in {
            c.cod_rubrica_raiz for c in candidatas_para_heranca(2194)}
    finally:
        limpar()


def test_combos_da_tela_em_ordem_numerica(app):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db
    from fluxocaixa.services.qualificador_service import list_active_qualificadores

    def limpar():
        db.session.rollback()
        Qualificador.query.filter_by(num_ano_exercicio=2195).delete()
        db.session.commit()

    limpar()
    try:
        for codigo in ("1.10", "1.2", "1.1"):
            db.session.add(Qualificador(num_qualificador=codigo, dsc_qualificador=f"U95 {codigo}",
                                        num_ano_exercicio=2195, ind_status='A'))
        db.session.commit()
        assert [q.num_qualificador for q in list_active_qualificadores(2195)] == ["1.1", "1.2", "1.10"]
    finally:
        limpar()


def test_chave_codigo_com_digito_nao_ascii_nao_quebra(app):
    from fluxocaixa.models.qualificador import chave_codigo

    assert chave_codigo("1.²") > chave_codigo("1.9")


@pytest.fixture()
def ilha_2196(app):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db

    def limpar():
        db.session.rollback()
        for q in sorted(Qualificador.query.filter_by(num_ano_exercicio=2196).all(),
                        key=lambda q: -len(q.num_qualificador)):
            db.session.delete(q)
            db.session.flush()
        db.session.commit()
        db.session.expunge_all()

    limpar()
    yield
    limpar()


def _q(codigo, pai=None, ano=2196, raiz=None, status='A'):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.models.base import db

    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"U96 {codigo}",
                     num_ano_exercicio=ano, ind_status=status, cod_rubrica_raiz=raiz,
                     cod_qualificador_pai=pai.seq_qualificador if pai else None)
    db.session.add(q)
    db.session.commit()
    return q


def test_edicao_nao_muda_o_codigo(ilha_2196):
    """R18 (como a referência): renumerar na edição é recusado."""
    from fluxocaixa.services.qualificador_service import update_qualificador
    from fluxocaixa.services.validacao import RegraNegocioError

    pai = _q("1.996")
    filho = _q("1.996.1", pai)
    with pytest.raises(RegraNegocioError, match="O código do qualificador não pode ser alterado."):
        update_qualificador(filho.seq_qualificador, "1.996.1.2", filho.dsc_qualificador,
                            cod_qualificador_pai=pai.seq_qualificador)


def test_candidata_mais_recente_no_mesmo_exercicio_e_a_ultima_cadastrada(ilha_2196):
    from fluxocaixa.services.qualificador_service import candidatas_para_heranca

    antiga = _q("1.996.5", status='I')
    nova = _q("1.996.6", raiz=antiga.cod_rubrica_raiz, status='I')
    escolhidas = [c.seq_qualificador for c in candidatas_para_heranca(2197)
                  if c.cod_rubrica_raiz == antiga.cod_rubrica_raiz]
    assert escolhidas == [nova.seq_qualificador]


def test_no_mesmo_exercicio_a_candidata_ativa_vence_a_inativa(ilha_2196):
    """R30 (como a referência): mesmo exercício, a ATIVA vence, mesmo
    cadastrada antes da inativa."""
    from fluxocaixa.services.qualificador_service import candidatas_para_heranca

    ativa = _q("1.996.7")
    _q("1.996.8", raiz=ativa.cod_rubrica_raiz, status='I')
    escolhidas = [c.seq_qualificador for c in candidatas_para_heranca(2197)
                  if c.cod_rubrica_raiz == ativa.cod_rubrica_raiz]
    assert escolhidas == [ativa.seq_qualificador]


def test_arvore_renderizada_em_ordem_numerica_com_indicadores(ilha_2196, client):
    from datetime import date
    from decimal import Decimal

    from fluxocaixa.models import Movimento
    from fluxocaixa.models.base import db
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    raiz10, raiz2 = _q("1.10"), _q("1.2")
    filho10, filho2 = _q("1.2.10", raiz2), _q("1.2.2", raiz2)
    db.session.add(Movimento(dat_lancamento=date(2196, 1, 2), seq_qualificador=filho2.seq_qualificador,
                              val_lancamento=Decimal("1.00"), cod_tipo_lancamento=TIPO_CREDITO,
                              cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                              cod_pessoa_inclusao=1, ind_status='A'))
    db.session.commit()
    try:
        html = client.get("/qualificadores?exercicio=2196").text
        posicao = {c: html.index(f'data-id="{q.seq_qualificador}"')
                   for c, q in (("1.2", raiz2), ("1.10", raiz10), ("1.2.2", filho2),
                                ("1.2.10", filho10))}
        assert posicao["1.2"] < posicao["1.10"]
        assert posicao["1.2.2"] < posicao["1.2.10"]
        assert 'data-testid="arvore-lancamento-1.2.2"' in html
        assert 'data-testid="arvore-lancamento-1.2.10"' not in html
    finally:
        db.session.rollback()
        Movimento.query.filter_by(seq_qualificador=filho2.seq_qualificador).delete()
        db.session.commit()
