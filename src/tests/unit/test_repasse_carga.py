"""Unitários — carga dos repasses da origem (extracao R46, desembolso R101; CH-49d).

Ilha: ano 2109 (relógio em 20/03/2109; plano próprio por monkeypatch),
órgãos 975641–975642, rubricas "AL49E …" (2.941.x), fontes "RP-…". Dados fictícios.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

ANO = 2109
ORGAOS = (975641, 975642)


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import BeneficiarioRepasse, FonteExtracao, Orgao, Qualificador, RepasseMensal
    from fluxocaixa.models.extracao import ExecucaoExtracao

    sessao = _db().session
    sessao.rollback()
    bens = [b for (b,) in sessao.query(BeneficiarioRepasse.seq_beneficiario_repasse)
            .filter(BeneficiarioRepasse.cod_orgao.in_(ORGAOS))]
    if bens:
        RepasseMensal.query.filter(RepasseMensal.seq_beneficiario_repasse.in_(bens)).delete(synchronize_session=False)
    BeneficiarioRepasse.query.filter(BeneficiarioRepasse.cod_orgao.in_(ORGAOS)).delete(synchronize_session=False)
    for f in FonteExtracao.query.filter(FonteExtracao.nom_fonte.like("RP-%")):
        ExecucaoExtracao.query.filter_by(seq_fonte_extracao=f.seq_fonte_extracao).delete()
        f.ind_status = "I"
        f.nom_fonte = f"{f.nom_fonte}#{f.seq_fonte_extracao}"
    Orgao.query.filter(Orgao.cod_orgao.in_(ORGAOS)).delete(synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO).all()
    for q in quals:
        q.cod_qualificador_pai = None
    sessao.flush()
    for q in quals:
        sessao.delete(q)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def ilha(app, _admin_pronto, relogio_fixo, monkeypatch, tmp_path):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import FonteExtracao, Orgao, Qualificador
    from fluxocaixa.services import beneficiario_repasse_service as bs
    from fluxocaixa.services import qualificador_service

    definir_usuario_corrente(1)
    _limpar()
    # fonte ativa de repasses de outra origem não pode interferir na unicidade
    outras = [f.seq_fonte_extracao for f in FonteExtracao.query.filter_by(cod_destino='REPASSE', ind_status='A')]
    FonteExtracao.query.filter(FonteExtracao.seq_fonte_extracao.in_(outras or [-1])).update({'ind_status': 'I'})
    monkeypatch.setattr(qualificador_service, 'resolver_exercicio_do_plano', lambda ano: ANO)
    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    sessao = _db().session
    desp = Qualificador(num_qualificador="2.941", dsc_qualificador="AL49E despesa", num_ano_exercicio=ANO,
                        ind_status='A')
    sessao.add(desp)
    sessao.flush()
    for n in (1, 2):
        sessao.add(Qualificador(num_qualificador=f"2.941.{n}", dsc_qualificador=f"AL49E {n}", num_ano_exercicio=ANO,
                                ind_status='A', cod_qualificador_pai=desp.seq_qualificador))
    sessao.add_all([Orgao(cod_orgao=o, nom_orgao=f"Beneficiário {o}", ind_status='A') for o in ORGAOS])
    sessao.commit()
    um = bs.criar({'nom_beneficiario': "Poder Um", 'cod_orgao': str(ORGAOS[0]), 'num_rubrica': "2.941.1",
                   'cod_grupo': "P", 'ind_referencia': "S"})
    dois = bs.criar({'nom_beneficiario': "Poder Dois", 'cod_orgao': str(ORGAOS[1]), 'num_rubrica': "2.941.2",
                     'cod_grupo': "P", 'ind_referencia': "S"})
    yield {'um': um.seq_beneficiario_repasse, 'dois': dois.seq_beneficiario_repasse, 'tmp': tmp_path}
    _limpar()
    FonteExtracao.query.filter(FonteExtracao.seq_fonte_extracao.in_(outras or [-1])).update({'ind_status': 'A'})
    _db().session.commit()


def _linha(mes, valor, orgao=ORGAOS[0], ano=ANO, erro=None):
    from fluxocaixa.extracao.conector import LinhaExtraida

    return LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="", dsc_fundo="", val_saldo=Decimal(0),
                         documento={'cod_orgao': str(orgao), 'num_ano_repasse': str(ano), 'num_mes_repasse': str(mes),
                                    'val_repasse': valor}, erro_previo=erro)


def _carregar(*linhas):
    from fluxocaixa.services.repasse_carga_service import importar_repasses

    resultado = importar_repasses(SimpleNamespace(seq_fonte_extracao=None), list(linhas))
    _db().session.commit()
    return resultado


def _ativos(ben):
    from fluxocaixa.models import RepasseMensal as R

    _db().session.expire_all()
    return {(r.num_ano, r.num_mes, Decimal(r.val_repasse), r.cod_origem) for r in
            R.query.filter_by(seq_beneficiario_repasse=ben, ind_status='A')}


def test_soma_avisos_e_erros(ilha):
    """R101: soma por chave com estorno; mês 13 e órgão sem beneficiário viram aviso único."""
    gravadas, erros, avisos = _carregar(_linha(3, "100"), _linha(3, "-30.00"), _linha(13, "5"), _linha(13, "6"),
                                        _linha(3, "7", orgao=999999), _linha(4, "1", orgao=ORGAOS[1]))
    assert erros == [] and gravadas == 2
    assert [a.mensagem for a in avisos] == ["2 linha(s) de mês de encerramento (fora de 1 a 12) ignorada(s)",
                                            "órgão(s) sem beneficiário de repasse ativo ignorado(s): 999999"]
    assert _ativos(ilha['um']) == {(ANO, 3, Decimal("70.00"), 'A')}


@pytest.mark.parametrize("linha, trecho", [
    (dict(mes="x", valor="1"), "mês inválido: x"), (dict(mes="", valor="1"), "mês inválido: vazio"),
    (dict(mes=3, valor="1", ano="21"), "exercício inválido: 21"), (dict(mes=3, valor="1", orgao="abc"),
                                                                   "órgão inválido: abc"),
    (dict(mes=3, valor=""), "informe o valor do repasse"), (dict(mes=3, valor="1.005"), "valor inválido: 1.005"),
    (dict(mes=3, valor="abc"), "valor inválido: abc"), (dict(mes=3, valor="1e20"), "valor inválido: 1e20"),
    (dict(mes=3, valor="1e30"), "valor inválido: 1e30"), (dict(mes=3, valor="1e400"), "valor inválido: 1e400"),
    (dict(mes=3, valor="1_000"), "valor inválido: 1_000"), (dict(mes=3, valor="１２"), "valor inválido: １２"),
    (dict(mes=3, valor="999999999999999"), "valor inválido: 999999999999999"),
])
def test_linha_invalida(ilha, linha, trecho):
    _gravadas, erros, _avisos = _carregar(_linha(**linha))
    assert len(erros) == 1 and trecho in erros[0].mensagem


def test_erro_previo_e_virgula(ilha):
    _gravadas, erros, _avisos = _carregar(_linha(3, "1", erro="campo quebrado"), _linha(4, "12,5"))
    assert [e.mensagem for e in erros] == ["campo quebrado"]
    assert _ativos(ilha['um']) == {(ANO, 4, Decimal("12.50"), 'A')}


def test_substitui_o_exercicio_e_preserva_a_planilha(ilha):
    """R101: carga ausente sai; planilha fica com aviso; outro exercício não é tocado."""
    from fluxocaixa.services.repasse_service import gravar_repasses

    _carregar(_linha(1, "10"), _linha(2, "20"), _linha(1, "5", ano=2108))
    gravar_repasses(ANO, {(3, ilha['um']): Decimal("30")}, 'M')
    _db().session.commit()
    gravadas, erros, avisos = _carregar(_linha(2, "25"), _linha(3, "99"))
    assert erros == [] and gravadas == 2   # fevereiro alterado + janeiro removido (mutação)
    assert [a.mensagem for a in avisos] == ["repasses de 2109 informados por planilha mantidos (1): 03 Poder Um"]
    assert _ativos(ilha['um']) == {(ANO, 2, Decimal("25.00"), 'A'), (ANO, 3, Decimal("30.00"), 'M'),
                                   (2108, 1, Decimal("5.00"), 'A')}


def test_erro_de_valor_suspende_a_remocao_e_a_chave(ilha):
    """R101 e revisão M1: erro de valor suspende a remoção e deixa a chave como estava."""
    _carregar(_linha(1, "10"), _linha(2, "20"), _linha(3, "150"))
    _gravadas, erros, avisos = _carregar(_linha(2, "21"), _linha(3, "100"), _linha(3, "abc"))
    assert len(erros) == 1
    assert any("ausentes da carga não foram removidos" in a.mensagem for a in avisos)
    assert _ativos(ilha['um']) == {(ANO, 1, Decimal("10.00"), 'A'), (ANO, 2, Decimal("21.00"), 'A'),
                                   (ANO, 3, Decimal("150.00"), 'A')}


def test_linha_sem_chave_nao_grava_nada(ilha):
    """Revisão M1: mês, exercício ou órgão inválido — nenhuma gravação."""
    _carregar(_linha(1, "10"))
    gravadas, erros, avisos = _carregar(_linha(1, "99"), _linha("x", "1"))
    assert gravadas == 0 and len(erros) == 1
    assert "houve linha sem exercício, mês ou órgão válido: nenhum repasse foi gravado" in [a.mensagem for a in avisos]
    assert _ativos(ilha['um']) == {(ANO, 1, Decimal("10.00"), 'A')}


def test_beneficiario_inativo_nao_perde_o_historico(ilha):
    """Revisão M3: o órgão ignorado (sem beneficiário ativo) não tem as linhas removidas."""
    from fluxocaixa.services import beneficiario_repasse_service as bs

    _carregar(_linha(1, "10"), _linha(1, "7", orgao=ORGAOS[1]))
    bs.inativar(ilha['dois'])
    _carregar(_linha(2, "5"), _linha(1, "8", orgao=ORGAOS[1]))
    assert _ativos(ilha['dois']) == {(ANO, 1, Decimal("7.00"), 'A')}
    assert _ativos(ilha['um']) == {(ANO, 2, Decimal("5.00"), 'A')}


def test_recarga_identica_mantem(ilha):
    from fluxocaixa.models import RepasseMensal

    _carregar(_linha(1, "10"))
    antes = RepasseMensal.query.filter_by(seq_beneficiario_repasse=ilha['um']).count()
    gravadas, _erros, _avisos = _carregar(_linha(1, "10.00"))
    assert gravadas == 1 and RepasseMensal.query.filter_by(seq_beneficiario_repasse=ilha['um']).count() == antes


def test_fonte_de_repasses_pela_extracao(ilha):
    """extracao R46: layout obrigatório, uma fonte ativa, execução e saúde."""
    import sqlalchemy as sa

    from fluxocaixa.models import FonteExtracao
    from fluxocaixa.services import saude_cargas_service
    from fluxocaixa.services.extracao_service import criar_fonte, executar_fonte
    from fluxocaixa.services.validacao import RegraNegocioError
    from tests.features.conftest_extracao import garantir_sistema_origem

    url = f"sqlite:///{ilha['tmp'] / 'repasses_ext.db'}"
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE rep (orgao TEXT, ano TEXT, mes TEXT, valor TEXT)"))
        conn.execute(sa.text(f"INSERT INTO rep VALUES ('{ORGAOS[0]}', '2109', '2', '40'), "
                             f"('{ORGAOS[0]}', '2109', '13', '1')"))
    eng.dispose()
    garantir_sistema_origem("SIS_RPX")
    campos = [{"caminho": "orgao", "destino": "cod_orgao"}, {"caminho": "ano", "destino": "num_ano_repasse"},
              {"caminho": "mes", "destino": "num_mes_repasse"}, {"caminho": "valor", "destino": "val_repasse"}]
    config = {"url_conexao": url, "query": "SELECT orgao, ano, mes, valor FROM rep", "cod_banco": "001"}
    with pytest.raises(RegraNegocioError, match="Fonte de repasses exige o layout mapeando mês."):
        criar_fonte(nom_fonte="RP-Falta", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_RPX", json_config=config,
                    json_layout={"campos": campos[:2] + campos[3:]}, cod_destino="REPASSE")
    _db().session.rollback()
    fonte = criar_fonte(nom_fonte="RP-Repasses", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_RPX",
                        json_config=config, json_layout={"campos": campos}, cod_destino="REPASSE")
    with pytest.raises(RegraNegocioError, match="Já existe uma fonte ativa de repasses: RP-Repasses."):
        criar_fonte(nom_fonte="RP-Outra", cod_tipo_conector="BANCO_SQL", sigla_sistema="SIS_RPX", json_config=config,
                    json_layout={"campos": campos}, cod_destino="REPASSE")
    _db().session.rollback()
    execucao = executar_fonte(fonte.seq_fonte_extracao, disparo="MANUAL")
    assert execucao.cod_status in ('SUCESSO', 'PARCIAL'), execucao.txt_detalhe_erros
    assert _ativos(ilha['um']) == {(ANO, 2, Decimal("40.00"), 'A')}
    assert saude_cargas_service.ultima_data(_db().session.get(FonteExtracao, fonte.seq_fonte_extracao),
                                            date(2109, 3, 20)) == date(2109, 2, 28)


def test_campos_do_destino_no_editor():
    from fluxocaixa.extracao.mapeamento_json import CAMPOS_POR_DESTINO, _DESTINOS_CRUS

    assert CAMPOS_POR_DESTINO["REPASSE"] == sorted({"cod_orgao", "num_ano_repasse", "num_mes_repasse", "val_repasse"})
    assert "num_ano_exercicio" not in _DESTINOS_CRUS
