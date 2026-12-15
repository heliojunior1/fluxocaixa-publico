"""Steps BDD — queda dos modelos (previsao R42).

Change: robustecer-modelos-de-previsao (CH-55c). Ilhas 2236–2239, ramo
1.978, cenários "Cenário QM55 …". A falha é provocada por monkeypatch do
modelo da biblioteca — série patológica não falha de forma reprodutível.
"""
from datetime import date
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/queda_dos_modelos.feature")

ANO_PLANO = 2239


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        CenarioDefinicao, CenarioTecnica, Movimento, ProjecaoSerie, ProjecaoValor, ProjecaoVersao,
        Qualificador, SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for c in SimuladorCenario.query.filter(
            SimuladorCenario.nom_cenario.like("Cenário QM55 %")).all():
        for v in ProjecaoVersao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).all():
            for modelo in (ProjecaoValor, ProjecaoSerie):
                modelo.query.filter_by(seq_projecao_versao=v.seq_projecao_versao).delete()
            sessao.delete(v)
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == ANO_PLANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _folha(codigo):
    from fluxocaixa.models import Qualificador

    existente = Qualificador.query.filter_by(num_qualificador=codigo,
                                             num_ano_exercicio=ANO_PLANO).first()
    if existente is not None:
        return existente
    ramo = codigo.rsplit(".", 1)[0]
    pai = Qualificador.query.filter_by(num_qualificador=ramo, num_ano_exercicio=ANO_PLANO).first()
    if pai is None:
        pai = Qualificador(num_qualificador=ramo, dsc_qualificador=f"QM55 {ramo}",
                           num_ano_exercicio=ANO_PLANO, ind_status='A')
        _db().session.add(pai)
        _db().session.flush()
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"QM55 {codigo}",
                     num_ano_exercicio=ANO_PLANO, ind_status='A',
                     cod_qualificador_pai=pai.seq_qualificador)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('a folha "{codigo}" com {valor} por mês de {ano1:d} a {ano2:d}'))
def lancamentos(codigo, valor, ano1, ano2):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    q = _folha(codigo)
    for ano in range(ano1, ano2 + 1):
        for mes in range(1, 13):
            _db().session.add(Movimento(
                dat_lancamento=date(ano, mes, 10), seq_qualificador=q.seq_qualificador,
                val_lancamento=Decimal(valor), cod_tipo_lancamento=TIPO_CREDITO,
                cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


def _quebrar(monkeypatch, nome):
    from fluxocaixa.services import modelos_economicos_service as modelos

    def _falha(*args, **kwargs):
        raise RuntimeError("falha provocada pelo teste")

    monkeypatch.setattr(modelos, nome, _falha)


@given("o ajuste do Holt-Winters falha")
def hw_falha(monkeypatch):
    _quebrar(monkeypatch, 'ExponentialSmoothing')


@given("o ajuste do ARIMA falha")
def arima_falha(monkeypatch):
    _quebrar(monkeypatch, 'ARIMA')


def _cenario(contexto, nome, receita='', config_receita=None):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="qm55", ano_base=ANO_PLANO, num_periodos=12,
        tipo_cenario_receita=receita, config_receita=config_receita or {},
        tipo_cenario_despesa='', config_despesa={}, user_id=1)
    contexto["cenario"] = c.seq_simulador_cenario
    return c


@given(parsers.parse('um cenário "{nome}" com a folha "{codigo}" marcada com o modelo "{modelo}"'))
def cenario_modelo(contexto, nome, codigo, modelo):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    _cenario(contexto, nome)
    definir_marcacao(contexto["cenario"], _folha(codigo).seq_qualificador, 'MODELO',
                     {'modelo': modelo}, user_id=1)
    _db().session.commit()


@given(parsers.parse('um cenário "{nome}" com ARIMA na receita para "{codigo}"'))
def cenario_arima(contexto, nome, codigo):
    _cenario(contexto, nome, 'ARIMA', {'seq_qualificadores': [_folha(codigo).seq_qualificador]})


@when(parsers.parse('executo o cenário "{nome}"'))
def executo(contexto, nome):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.metodo_qualificador_service import cobertura
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    contexto["resultado"] = executar_simulacao(contexto["cenario"])
    contexto["cobertura"] = cobertura(SimuladorCenario.query.get(contexto["cenario"]),
                                      contexto["resultado"])


@then(parsers.parse('a folha "{codigo}" é projetada em {valor} em março'))
def projetada(contexto, codigo, valor):
    seq = _folha(codigo).seq_qualificador
    df = contexto["resultado"]["projecao_receita_detalhada"]
    marco = df[(df["seq_qualificador"] == seq) & (df["data"].map(lambda d: d.month) == 3)]
    assert round(float(marco["valor_projetado"].sum()), 2) == float(valor)


@then(parsers.parse('a cobertura da folha "{codigo}" diz "{nota}"'))
def nota_cobertura(contexto, codigo, nota):
    item = next(i for i in contexto["cobertura"]["C"] if i["num_qualificador"] == codigo)
    assert (item["status"], item["nota"]) == ("PROJETADA", nota)


@then(parsers.parse('a execução avisa "{aviso}"'))
def avisa(contexto, aviso):
    avisos = contexto["resultado"]["execucao_marcacoes"]["avisos"]
    assert aviso in avisos, avisos


@then(parsers.parse("a receita é projetada em {valor} em cada mês"))
def receita_mes_a_mes(contexto, valor):
    df = contexto["resultado"]["projecao_receita"]
    assert len(df) == 12
    assert {round(float(v), 2) for v in df["valor_projetado"]} == {float(valor)}


@then(parsers.parse('a degradação da receita diz "{texto}"'))
def degradacao(contexto, texto):
    assert {"perna": "receita", "mensagem": texto} in contexto["resultado"]["degradacoes"]


@then(parsers.parse('a tela de métodos mostra o recuo de "{codigo}"'))
def tela_metodos(contexto, client, codigo):
    html = client.get(f"/simulador/{contexto['cenario']}/metodos?cobertura=1").text
    assert f'data-testid="recuo-{codigo}"' in html
    assert f'data-testid="selo-recuo-{codigo}"' in html and "recuo: MEDIA_HISTORICA" in html


@then(parsers.parse('a tela do cenário mostra o aviso "{aviso}"'))
def tela_cenario(contexto, client, aviso):
    import html as html_lib

    pagina = client.get(f"/simulador/{contexto['cenario']}").text
    assert 'data-testid="avisos-modelos"' in pagina
    assert html_lib.escape(aviso, quote=False) in pagina or aviso in pagina


@then("a versão salva guarda a degradação da receita")
def versao_guarda(contexto):
    import json

    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    versao = salvar_projecao_como_versao(contexto["cenario"], nom_versao="QM55", user_id=1)
    resumo = json.loads(versao.json_resumo)
    assert {"perna": "receita", "mensagem": contexto["resultado"]["degradacoes"][0]["mensagem"]} \
        in resumo["degradacoes"]


@then(parsers.parse('a versão salva guarda a folha "{codigo}" projetada por recuo'))
def versao_guarda_folha(contexto, codigo):
    import json

    from fluxocaixa.services.projecao_versao_service import salvar_projecao_como_versao

    versao = salvar_projecao_como_versao(contexto["cenario"], nom_versao="QM55 A", user_id=1)
    resumo = json.loads(versao.json_resumo)
    assert {"codigo": codigo, "metodo_efetivo": "MEDIA_HISTORICA"} in resumo["folhas_degradadas"]
    assert any(a.startswith(f"{codigo}: Holt-Winters não convergiu") for a in resumo["avisos_marcacoes"])
