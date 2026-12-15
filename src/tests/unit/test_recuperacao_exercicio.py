"""Unitários — prévias e recuperação do exercício (cadastros-nucleo R37).

Change: reabrir-exercicio-com-previa-e-recuperacao. Ano-ilha 2177.
"""
from datetime import date

import pytest


def test_janelas_de_ate_90_dias_cobrem_o_periodo_sem_buraco():
    from fluxocaixa.services.recuperacao_exercicio_service import janelas

    fatias = janelas(date(2177, 1, 1), date(2177, 12, 31))
    assert fatias[0] == (date(2177, 1, 1), date(2177, 3, 31))
    assert fatias[-1][1] == date(2177, 12, 31)
    for (_, fim), (inicio, _) in zip(fatias, fatias[1:]):
        assert (inicio - fim).days == 1
    assert all((f - i).days + 1 <= 90 for i, f in fatias)
    assert janelas(date(2177, 5, 1), date(2177, 5, 1)) == [(date(2177, 5, 1), date(2177, 5, 1))]
    assert janelas(date(2177, 5, 2), date(2177, 5, 1)) == []


@pytest.mark.parametrize("antes, depois", [
    ("Mapeamento 2175", "Mapeamento 2176"),
    ("2175 - receitas 2175", "2176 - receitas 2176"),
    ("Código 21750", "Código 21750"),
    ("Sem ano", "Sem ano"),
    (None, None),
])
def test_ano_na_descricao_so_como_palavra_inteira(antes, depois):
    from fluxocaixa.services.qualificador_service import descricao_no_ano

    assert descricao_no_ano(antes, 2175, 2176) == depois


def test_termos_da_regra_respeitam_o_mais_longo_e_ignoram_literal():
    from fluxocaixa.services.exercicio_service import termos_da_regra

    nomes = ["Natureza", "Natureza Detalhada", "Valor"]
    assert termos_da_regra("Natureza Detalhada = 'Natureza' e Valor > 1", nomes) == {
        "natureza detalhada", "valor"}
    assert termos_da_regra("NATUREZA = '3'", nomes) == {"natureza"}
    assert termos_da_regra("Naturezas = '3'", nomes) == set()


@pytest.fixture()
def recuperacao(app, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models.base import db
    from fluxocaixa.models.exercicio import RecuperacaoExercicio
    from fluxocaixa.services import recuperacao_exercicio_service as svc

    definir_usuario_corrente(1)
    monkeypatch.setattr(svc, "_fontes_de_lancamento",
                        lambda: [type("F", (), {"seq_fonte_extracao": 1, "nom_fonte": "F77"})()])
    from datetime import timedelta

    from tests import tempo

    r = RecuperacaoExercicio(num_ano_exercicio=2177, dat_inicio=tempo.hoje() - timedelta(days=5),
                             cod_situacao='P')
    db.session.add(r)
    db.session.commit()
    yield r.seq_recuperacao_exercicio
    db.session.rollback()
    RecuperacaoExercicio.query.filter_by(num_ano_exercicio=2177).delete()
    db.session.commit()


def test_excecao_na_extracao_vira_erro_sem_vazar_detalhe(recuperacao, monkeypatch):
    from fluxocaixa.services import extracao_service
    from fluxocaixa.services.recuperacao_exercicio_service import executar_recuperacao

    def explode(*_a, **_k):
        raise RuntimeError("senha=segredo host=interno")

    monkeypatch.setattr(extracao_service, "executar_fonte", explode)
    r = executar_recuperacao(recuperacao, user_id=1)
    assert r.cod_situacao == 'X'
    assert "falha interna" in r.dsc_resultado and "segredo" not in r.dsc_resultado


def test_sem_fonte_conclui_dizendo_que_nada_foi_reexecutado(recuperacao, monkeypatch):
    from fluxocaixa.services import recuperacao_exercicio_service as svc

    monkeypatch.setattr(svc, "_fontes_de_lancamento", lambda: [])
    r = svc.executar_recuperacao(recuperacao, user_id=1)
    assert r.cod_situacao == 'C' and "nenhuma fonte" in r.dsc_resultado


def test_em_execucao_recusa(recuperacao):
    from fluxocaixa.models.base import db
    from fluxocaixa.models.exercicio import RecuperacaoExercicio
    from fluxocaixa.services.recuperacao_exercicio_service import executar_recuperacao
    from fluxocaixa.services.validacao import RegraNegocioError

    db.session.get(RecuperacaoExercicio, recuperacao).cod_situacao = 'E'
    db.session.commit()
    with pytest.raises(RegraNegocioError, match="em execução"):
        executar_recuperacao(recuperacao, user_id=1)


def test_inexistente_recusa(app):
    from fluxocaixa.services.recuperacao_exercicio_service import executar_recuperacao
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="não encontrada"):
        executar_recuperacao(999999, user_id=1)


def test_previas_recusam_situacao_errada(app):
    from fluxocaixa.services.exercicio_service import previa_reabertura
    from fluxocaixa.services.validacao import RegraNegocioError

    with pytest.raises(RegraNegocioError, match="não está fechado"):
        previa_reabertura(2177)


def test_em_execucao_abandonada_pode_ser_executada_de_novo(recuperacao, monkeypatch):
    """Processo morto no meio (timeout, deploy) deixaria a recuperação presa
    em EM EXECUÇÃO para sempre; depois do limite ela volta a ser executável."""
    from datetime import timedelta

    from fluxocaixa.models.base import db
    from fluxocaixa.models.exercicio import RecuperacaoExercicio
    from fluxocaixa.services import extracao_service
    from fluxocaixa.services import recuperacao_exercicio_service as svc
    from fluxocaixa.utils import relogio

    r = db.session.get(RecuperacaoExercicio, recuperacao)
    r.cod_situacao = 'E'
    r.dat_inicio_execucao = relogio.agora() - timedelta(minutes=svc.MINUTOS_PARA_ABANDONO + 1)
    db.session.commit()
    monkeypatch.setattr(extracao_service, "executar_fonte",
                        lambda *a, **k: type("X", (), {"cod_status": "SUCESSO"})())
    assert svc.executar_recuperacao(recuperacao, user_id=1).cod_situacao == 'C'


def test_resumo_poe_as_falhas_primeiro_e_indica_o_corte():
    from fluxocaixa.services.recuperacao_exercicio_service import resumo

    linhas = [f"Fonte {i} 01/01/2177–31/03/2177: SUCESSO" for i in range(200)]
    linhas.append("Fonte Z 01/01/2177–31/03/2177: ERRO")
    texto = resumo(linhas)
    assert len(texto) <= 2000
    assert texto.startswith("Fonte Z") and "omitida" in texto


def test_reabertura_sem_data_de_fechamento_avisa_no_resumo(app, monkeypatch):
    """design D5: ano fechado antes da migração 0045 não tem a data — a
    recuperação começa na reabertura e o resumo diz isso."""
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models.base import db
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico, RecuperacaoExercicio
    from fluxocaixa.services import extracao_service
    from fluxocaixa.services import recuperacao_exercicio_service as svc
    from fluxocaixa.services.exercicio_service import reabrir_exercicio

    definir_usuario_corrente(1)

    def limpar():
        db.session.rollback()
        RecuperacaoExercicio.query.filter_by(num_ano_exercicio=2178).delete()
        ExercicioHistorico.query.filter_by(num_ano_exercicio=2178).delete()
        Exercicio.query.filter_by(num_ano_exercicio=2178).delete()
        db.session.commit()

    limpar()
    try:
        db.session.add(Exercicio(num_ano_exercicio=2178, cod_situacao='F'))  # sem data
        db.session.commit()
        reabrir_exercicio(2178, "Legado sem data", user_id=1)
        r = RecuperacaoExercicio.query.filter_by(num_ano_exercicio=2178).one()
        assert r.dsc_resultado == svc.AVISO_SEM_DATA
        monkeypatch.setattr(svc, "_fontes_de_lancamento", lambda: [])
        monkeypatch.setattr(extracao_service, "executar_fonte", lambda *a, **k: None)
        executada = svc.executar_recuperacao(r.seq_recuperacao_exercicio, user_id=1)
        assert executada.dsc_resultado.startswith(svc.AVISO_SEM_DATA)
    finally:
        limpar()
