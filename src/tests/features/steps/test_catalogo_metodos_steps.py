"""Steps BDD — catálogo de métodos com situação e planilha estrita (R45).

Change: ajustar-metodos-de-previsao (CH-38). Ilha: plano de 2240, ramos
1.973 e 9.973 (raiz que não é receita nem despesa), cenários "Cenário CM38 …".
"""
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/catalogo_metodos.feature")

PLANO = 2240


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (
        BacktestCandidato, BacktestRodada, CenarioDefinicao, CenarioTecnica, Qualificador,
        SimuladorCenario,
    )

    sessao = _db().session
    sessao.rollback()
    for e in BacktestRodada.query.filter(BacktestRodada.txt_parametro.like('%CM38%')).all():
        BacktestCandidato.query.filter_by(seq_backtest_execucao=e.seq_backtest_execucao).delete()
        sessao.delete(e)
    for c in SimuladorCenario.query.filter(SimuladorCenario.nom_cenario.like("Cenário CM38 %")).all():
        CenarioTecnica.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        CenarioDefinicao.query.filter_by(seq_simulador_cenario=c.seq_simulador_cenario).delete()
        sessao.delete(c)
    sessao.flush()
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == PLANO).all()
    from fluxocaixa.models import Movimento

    if quals:
        Movimento.query.filter(Movimento.seq_qualificador.in_([q.seq_qualificador for q in quals])
                                ).delete(synchronize_session=False)
        sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


@pytest.fixture()
def contexto():
    return {}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import MetodoPrevisao

    definir_usuario_corrente(1)
    situacao = {t.cod_sigla: t.ind_status for t in MetodoPrevisao.query.all()}
    _limpar()
    yield
    _limpar()
    for t in MetodoPrevisao.query.all():
        t.ind_status = situacao.get(t.cod_sigla, 'A')
    _db().session.commit()


def _folha(codigo):
    from fluxocaixa.models import Qualificador

    existente = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=PLANO).first()
    if existente is not None:
        return existente
    ramo = codigo.rsplit(".", 1)[0]
    pai = Qualificador.query.filter_by(num_qualificador=ramo, num_ano_exercicio=PLANO).first()
    if pai is None:
        pai = Qualificador(num_qualificador=ramo, dsc_qualificador=f"CM38 {ramo}",
                           num_ano_exercicio=PLANO, ind_status='A')
        _db().session.add(pai)
        _db().session.flush()
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"CM38 {codigo}",
                     num_ano_exercicio=PLANO, ind_status='A', cod_qualificador_pai=pai.seq_qualificador)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('as folhas "{a}" e "{b}" no plano de 2240'))
def folhas(a, b):
    _folha(a)
    _folha(b)
    _folha("1.973.2")
    _db().session.commit()


def _criar(contexto, nome, receita='', config_receita=None):
    from fluxocaixa.services.simulador_cenario_service import criar_simulador_cenario

    c = criar_simulador_cenario(
        nom_cenario=nome, dsc_cenario="cm38", ano_base=PLANO, num_periodos=12,
        tipo_cenario_receita=receita, config_receita=config_receita or {},
        tipo_cenario_despesa='', config_despesa={}, user_id=1)
    return c.seq_simulador_cenario


@given(parsers.parse('um cenário "{nome}" de 2240'))
def cenario(contexto, nome):
    contexto["cenario"] = _criar(contexto, nome)


@given(parsers.parse('o método "{sigla}" inativo no catálogo'))
def inativo(sigla):
    from fluxocaixa.models import MetodoPrevisao

    MetodoPrevisao.query.filter_by(cod_sigla=sigla).one().ind_status = 'I'
    _db().session.commit()


def _tentar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = str(exc)


@when(parsers.parse('marco a folha "{codigo}" com valor fixo anual de {valor:d}'))
def marca_valor_fixo(contexto, codigo, valor):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    _tentar(contexto, definir_marcacao, contexto["cenario"], _folha(codigo).seq_qualificador,
            'VALOR_FIXO', {'valor_anual': valor}, user_id=1)


@when(parsers.parse('marco a folha "{codigo}" com o modelo "{modelo}"'))
def marca_modelo(contexto, codigo, modelo):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    _tentar(contexto, definir_marcacao, contexto["cenario"], _folha(codigo).seq_qualificador,
            'MODELO', {'modelo': modelo}, user_id=1)


@when(parsers.parse('crio o cenário "{nome}" com ARIMA na receita'))
def cria_arima(contexto, nome):
    _tentar(contexto, _criar, contexto, nome, 'ARIMA',
            {'seq_qualificadores': [_folha("1.973.1").seq_qualificador]})


@then(parsers.parse('a gravação é recusada com "{mensagem}"'))
def recusada(contexto, mensagem):
    assert contexto["erro"] == mensagem


@then(parsers.parse('o formulário rápido da receita não oferece "{opcao}"'))
def sem_opcao(opcao):
    from fluxocaixa.services.metodo_qualificador_service import opcoes_do_formulario

    valores = [v for v, _r in opcoes_do_formulario('C')]
    assert opcao not in valores and valores


@when("importo a planilha de previsão com as linhas")
def importa(contexto, datatable):
    from fluxocaixa.services.preprocessamento_adapters import _AdapterPrevisaoSetorial

    linhas = ["codigo;mes;valor"] + [";".join(l) for l in datatable[1:]]
    preview = _AdapterPrevisaoSetorial().parse_validar(
        "\n".join(linhas).encode("utf-8"), "proposta.csv", {"seq_cenario": contexto["cenario"]})
    contexto["linhas"] = {l.numero: l for l in preview.linhas}


@then(parsers.parse('a linha {n:d} é recusada com "{mensagem}"'))
def linha_recusada(contexto, n, mensagem):
    linha = contexto["linhas"][n]
    assert (linha.status, linha.mensagem) == ("erro", mensagem)


@then(parsers.parse("a linha {n:d} é aceita com o valor {valor}"))
def linha_aceita(contexto, n, valor):
    linha = contexto["linhas"][n]
    assert linha.status in ("ok", "aviso"), linha.mensagem
    assert Decimal(linha.dados["valor_normalizado"]) == Decimal(valor)



@given(parsers.parse('a folha "{codigo}" marcada com valor fixo anual de {valor:d}'))
def marcada_valor_fixo(contexto, codigo, valor):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    definir_marcacao(contexto["cenario"], _folha(codigo).seq_qualificador, 'VALOR_FIXO',
                     {'valor_anual': valor}, user_id=1)
    _db().session.commit()


@when("executo o cenário")
def executa(contexto):
    from fluxocaixa.services.simulador_cenario_service import executar_simulacao

    contexto["resultado"] = executar_simulacao(contexto["cenario"])


@then(parsers.parse('a folha "{codigo}" é projetada em {valor} no ano'))
def projetada_ano(contexto, codigo, valor):
    df = contexto["resultado"]["projecao_receita_detalhada"]
    linhas = df[df["seq_qualificador"] == _folha(codigo).seq_qualificador]
    assert round(float(linhas["valor_projetado"].sum()), 2) == float(valor), (
        contexto["resultado"].get("execucao_marcacoes"), df.head())


def _valor_do_select(html, seq):
    import re

    bloco = re.search(rf'<select name="metodo_{seq}"[\s\S]*?</select>', html).group(0)
    escolhida = re.search(r'<option value="([^"]*)"\s*selected>([^<]*)<', bloco)
    return escolhida.group(1), escolhida.group(2)


@then(parsers.parse('o formulário por qualificador mantém a marcação de "{codigo}" como "{rotulo}"'))
def formulario_mantem(contexto, client, codigo, rotulo):
    from fluxocaixa.services.metodo_qualificador_service import MANTER

    html = client.get(f"/simulador/{contexto['cenario']}/editar").text
    valor, texto = _valor_do_select(html, _folha(codigo).seq_qualificador)
    assert valor == MANTER and texto.startswith(rotulo)
    contexto["formulario"] = {f"metodo_{_folha(codigo).seq_qualificador}": valor}


@when("salvo o formulário por qualificador sem mudar nada")
def salva_formulario(contexto):
    from fluxocaixa.services.metodo_qualificador_service import (
        aplicar_marcacoes_do_formulario, marcacoes_do_formulario,
    )

    aplicar_marcacoes_do_formulario(contexto["cenario"], marcacoes_do_formulario(contexto["formulario"]), 1)
    _db().session.commit()


@then(parsers.parse('a folha "{codigo}" continua marcada com "{metodo}"'))
def continua_marcada(contexto, codigo, metodo):
    from fluxocaixa.services.metodo_qualificador_service import carregar_marcacoes

    assert carregar_marcacoes(contexto["cenario"])[_folha(codigo).seq_qualificador].cod_metodo == metodo


@when(parsers.parse('marco a folha "{codigo}" com valor fixo sem valor'))
def marca_valor_fixo_vazio(contexto, codigo):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    _tentar(contexto, definir_marcacao, contexto["cenario"], _folha(codigo).seq_qualificador,
            'VALOR_FIXO', {}, user_id=1)


@when(parsers.parse('marco a folha "{codigo}" com o método "{metodo}"'))
def marca_metodo(contexto, codigo, metodo):
    from fluxocaixa.services.metodo_qualificador_service import definir_marcacao

    _tentar(contexto, definir_marcacao, contexto["cenario"], _folha(codigo).seq_qualificador,
            metodo, {}, user_id=1)


@given(parsers.parse('recomendações de backtest de "{m1}" para "{f1}" e "{m2}" para "{f2}"'))
def recomendacoes(m1, f1, m2, f2):
    from fluxocaixa.models import BacktestCandidato, BacktestRodada
    from fluxocaixa.utils import relogio

    e = BacktestRodada(cod_situacao='C', cod_tipo_lancamento='C', txt_parametro='{"ilha": "CM38"}',
                         dat_inclusao=relogio.agora())
    _db().session.add(e)
    _db().session.flush()
    for modelo, codigo in ((m1, f1), (m2, f2)):
        _db().session.add(BacktestCandidato(
            seq_backtest_execucao=e.seq_backtest_execucao,
            seq_qualificador=_folha(codigo).seq_qualificador, ind_folha='S', cod_modelo=modelo,
            val_wmape=1.0, ind_recomendado='S'))
    _db().session.commit()


@then(parsers.parse('a tela de métodos oferece "{modelo}" para "{codigo}" e não oferece "{inativo}"'))
def tela_recomendacoes(contexto, modelo, codigo, inativo):
    from fluxocaixa.models import SimuladorCenario
    from fluxocaixa.services.metodo_qualificador_service import recomendacoes_aplicaveis

    recs = recomendacoes_aplicaveis(_db().session.get(SimuladorCenario, contexto["cenario"]))
    modelos = {r['num_qualificador']: r['modelo'] for r in recs}
    assert modelos.get(codigo) == modelo
    assert inativo not in modelos.values()


@when(parsers.parse('duplico o cenário como "{nome}"'))
def duplica(contexto, nome):
    from fluxocaixa.services.simulador_cenario_service import duplicar_cenario

    contexto["copia"] = duplicar_cenario(contexto["cenario"], nome, user_id=1).seq_simulador_cenario


@then(parsers.parse('a cópia tem a folha "{codigo}" marcada com "{metodo}"'))
def copia_marcada(contexto, codigo, metodo):
    from fluxocaixa.services.metodo_qualificador_service import carregar_marcacoes

    assert carregar_marcacoes(contexto["copia"])[_folha(codigo).seq_qualificador].cod_metodo == metodo



@given(parsers.parse('a folha "{codigo}" com {valor} de realizado em janeiro de {ano:d}'))
def realizado(codigo, valor, ano):
    from datetime import date

    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=date(ano, 1, 10), seq_qualificador=_folha(codigo).seq_qualificador,
        val_lancamento=Decimal(valor), cod_tipo_lancamento=TIPO_CREDITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()
