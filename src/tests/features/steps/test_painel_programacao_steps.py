"""Steps BDD — painel da programação financeira (desembolso R78–R82; CH-48a).
Ilha: ano 2110, órgão 975511. Caixa da trava por monkeypatch. Dados fictícios."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../desembolso/painel_programacao.feature")

ANO = 2110
ORGAO = 975511


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import (DocumentoPagar, ExecucaoEvento, ExecucaoOrcamentaria, Orgao, ParametroDesembolso,
                                   PosicaoDocumento, Qualificador)

    sessao = _db().session
    sessao.rollback()
    execs = [e for (e,) in sessao.query(ExecucaoOrcamentaria.seq_execucao).filter_by(cod_orgao=ORGAO)]
    if execs:
        ExecucaoEvento.query.filter(ExecucaoEvento.seq_execucao.in_(execs)).delete(synchronize_session=False)
        ExecucaoOrcamentaria.query.filter(ExecucaoOrcamentaria.seq_documento_pai.isnot(None),
                                          ExecucaoOrcamentaria.seq_execucao.in_(execs)).delete(synchronize_session=False)
        ExecucaoOrcamentaria.query.filter(ExecucaoOrcamentaria.seq_execucao.in_(execs)).delete(
            synchronize_session=False)
    Qualificador.query.filter(Qualificador.dsc_qualificador == "AL48B folha").delete(synchronize_session=False)
    for ano in (ANO, 2109):
        DocumentoPagar.query.filter(DocumentoPagar.num_ano_exercicio == ano, DocumentoPagar.cod_orgao == ORGAO).delete(
            synchronize_session=False)
    PosicaoDocumento.query.filter(PosicaoDocumento.num_ano_exercicio == ANO).delete(synchronize_session=False)
    ParametroDesembolso.query.filter(ParametroDesembolso.cod_parametro.in_(
        ('DIA_PAGAMENTO', 'TOLERANCIA_CONCILIACAO_FILA'))).delete(synchronize_session=False)
    Orgao.query.filter_by(cod_orgao=ORGAO).delete(synchronize_session=False)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto(app, _admin_pronto, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import classificacao_obrigacao_service, documento_pagar_service

    definir_usuario_corrente(1)
    _limpar()
    monkeypatch.setattr(documento_pagar_service, '_conta_unica', lambda: None)
    monkeypatch.setattr(classificacao_obrigacao_service, 'regras_em_ordem', lambda: [])
    yield {'monkeypatch': monkeypatch}
    _limpar()


@given(parsers.parse('caixa de {caixa}, previsto de {previsto}, pago de {pago} e atrasadas de {atrasadas}'))
def termos(contexto, caixa, previsto, pago, atrasadas):
    contexto['termos'] = tuple(Decimal(v) for v in (caixa, previsto, pago, atrasadas))


@when("calculo a projeção do mês")
def calcular(contexto):
    from fluxocaixa.services.painel_programacao_service import calcular_projecao

    contexto['resultado'] = calcular_projecao(*contexto['termos'])


@then(parsers.parse('o a pagar do previsto é {restante} e a projeção é {projecao}'))
def conferir(contexto, restante, projecao):
    assert contexto['resultado'] == (Decimal(restante), Decimal(projecao))


@given(parsers.parse('hoje é {data} com caixa de {caixa} e a fila com "{d1}" obrigatório de {v1} e "{d2}" '
                     'discricionário de restos a pagar de {v2}'))
def fila(contexto, relogio_fixo, data, caixa, d1, v1, d2, v2):
    from fluxocaixa.models import DocumentoPagar, Orgao
    from fluxocaixa.services import trava_lote_service
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia, mes, ano = (int(p) for p in data.split("/"))
    relogio_fixo(datetime(ano, mes, dia, 12, tzinfo=timezone.utc))
    contexto['monkeypatch'].setattr(trava_lote_service, '_caixa', lambda d: (Decimal(caixa), "BDD", []))
    _db().session.add(Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD painel", ind_status='A'))
    _db().session.commit()
    importar_posicao(date(ANO, 3, 10), [
        LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=d, cod_fonte="500", cod_natureza="33903900",
                       dat_emissao="2110-03-01", dat_programacao="2110-03-25", val_documento=v,
                       ind_restos_a_pagar='S' if d == d2 else 'N')
        for d, v in ((d1, v1), (d2, v2))])
    DocumentoPagar.query.filter_by(cod_orgao=ORGAO, cod_documento=d2).update({'cod_tipo_obrigacao': 'D'})
    _db().session.commit()


@when(parsers.parse('abro o painel de {mes}'))
def abrir(contexto, client, mes):
    contexto['pagina'] = client.get('/programacao-financeira/analise', params={'mes': mes}).text


@then(parsers.parse('a cobertura é {texto}'))
def cobertura(contexto, texto):
    assert f'data-testid="valor-cobertura">{texto}' in contexto['pagina']


@then(parsers.parse('o grupo "{nome}" tem {valor}'))
def grupo(contexto, nome, valor):
    pagina = contexto['pagina']
    trecho = pagina[pagina.index('data-testid="grupo-RP"'):][:400]
    from fluxocaixa.utils.formatters import reais

    assert nome in trecho and reais(Decimal(valor)).replace("R$", "").strip() in trecho


@then(parsers.parse('o total programado é "{texto}"'))
def total(contexto, texto):
    assert f'data-testid="valor-programado">{texto}' in contexto['pagina']


@given(parsers.parse('o dia de pagamento {dia:d} e um documento programado para {programacao} na posição de {posicao}'))
def dia_e_documento(contexto, relogio_fixo, dia, programacao, posicao):
    from fluxocaixa.models import Orgao
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao
    from fluxocaixa.services.painel_programacao_service import definir_dias

    relogio_fixo(datetime(2109, 3, 20, 12, tzinfo=timezone.utc))
    _db().session.add(Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD painel", ind_status='A'))
    _db().session.commit()
    definir_dias(str(dia))
    d, m, a = (int(x) for x in posicao.split("/"))
    pd, pm, pa = (int(x) for x in programacao.split("/"))
    importar_posicao(date(a, m, d), [LinhaDocumento(cod_orgao=str(ORGAO), cod_documento="NEF", cod_fonte="500",
                                                    cod_natureza="33903900", dat_emissao=f"{a}-{m:02d}-01",
                                                    dat_programacao=f"{pa}-{pm:02d}-{pd:02d}", val_documento="10")])
    contexto['limpar_ano'] = a


@when(parsers.parse('consulto o painel de fevereiro de {ano:d}'))
def abrir_fevereiro(contexto, ano):
    from fluxocaixa.services.painel_programacao_service import painel

    contexto['painel'] = painel(f"{ano}-02")


@then(parsers.parse('o documento cai na faixa "{rotulo}"'))
def cai_na_faixa(contexto, rotulo):
    assert [f.rotulo for f in contexto['painel'].faixas if f.quantidade] == [rotulo]


@given(parsers.parse('uma liquidação de {antiga} do exercício anterior com {pago} pagos e uma de {nova} do exercício '
                     'sem pagamento'))
def execucao(contexto, antiga, pago, nova):
    from fluxocaixa.models import ExecucaoEvento, ExecucaoOrcamentaria, Orgao, Qualificador

    sessao = _db().session
    sessao.add(Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD painel", ind_status='A'))
    folha = Qualificador(num_qualificador="2.948", dsc_qualificador="AL48B folha", num_ano_exercicio=ANO,
                         ind_status='A')
    sessao.add(folha)
    sessao.flush()

    def documento(estagio, numero, ano, valor, pai=None):
        doc = ExecucaoOrcamentaria(cod_estagio=estagio, num_documento=numero, num_ano=ano, cod_orgao=ORGAO,
                                   seq_qualificador=folha.seq_qualificador, seq_documento_pai=pai,
                                   dat_documento=date(ano, 1, 10), ind_status='A')
        sessao.add(doc)
        sessao.flush()
        sessao.add(ExecucaoEvento(seq_execucao=doc.seq_execucao, cod_tipo_evento='I', val_evento=Decimal(valor),
                                  dat_evento=date(ano, 2, 1), ind_status='A'))
        return doc.seq_execucao

    anterior = documento('L', "BDD-L1", ANO - 1, antiga)
    documento('P', "BDD-P1", ANO - 1, pago, pai=anterior)
    documento('L', "BDD-L2", ANO, nova)
    sessao.commit()


@when(parsers.parse('consulto a dívida de {ano:d} com corte em {data}'))
def consultar_divida(contexto, ano, data):
    from fluxocaixa.services.execucao_orcamentaria_service import divida_por_orgao_e_fonte

    d, m, a = (int(x) for x in data.split("/"))
    divida = divida_por_orgao_e_fonte(ano, date(a, m, d))
    contexto['divida'] = divida.por_chave[(ORGAO, None)], divida


@then(parsers.parse('o liquidado a pagar é {exercicio}, os restos a pagar processados {restos} e a dívida total {total}'))
def conferir_divida(contexto, exercicio, restos, total):
    do_orgao, divida = contexto['divida']
    assert do_orgao == Decimal(total)
    assert divida.exercicio >= Decimal(exercicio) and divida.restos >= Decimal(restos)


@given(parsers.parse('hoje é {data} com onze credores na fila'))
def onze_credores(contexto, relogio_fixo, data):
    from fluxocaixa.models import Orgao
    from fluxocaixa.services.documento_pagar_service import LinhaDocumento, importar_posicao

    dia, mes, ano = (int(p) for p in data.split("/"))
    relogio_fixo(datetime(ano, mes, dia, 12, tzinfo=timezone.utc))
    _db().session.add(Orgao(cod_orgao=ORGAO, nom_orgao="Órgão BDD painel", ind_status='A'))
    _db().session.commit()
    importar_posicao(date(ANO, 3, 10), [
        LinhaDocumento(cod_orgao=str(ORGAO), cod_documento=f"CR{n:02d}", cod_fonte="500", cod_natureza="33903900",
                       dat_emissao="2110-03-01", dat_programacao="2110-03-25", val_documento=str(n * 10),
                       cod_credor=f"K{n:02d}", nom_credor=f"Credor {n}") for n in range(1, 12)])


@then('vejo os dez credores de maior valor')
def dez_credores(contexto):
    pagina = contexto['pagina']
    assert pagina.count('data-testid="credor-') == 10 and 'K11' in pagina and 'K01' not in pagina


@then(parsers.parse('vejo "{texto}" com o link da fila filtrada pelo órgão e pela fonte "{fonte}"'))
def liberar_linha(contexto, texto, fonte):
    assert (f'fila?posicao=2110-03-10&amp;orgao={ORGAO}&amp;fonte={fonte}&amp;situacao=D">{texto}</a>'
            in contexto['pagina'])


@given(parsers.parse('a posição registrou {importados:d} itens importados e {gravados:d} gravados'))
def posicao_com_erro(contexto, importados, gravados):
    from fluxocaixa.models.documento_pagar import PosicaoDocumento

    PosicaoDocumento.query.filter_by(dat_posicao=date(ANO, 3, 10)).update({'qtd_importada': importados,
                                                                           'qtd_ativa': gravados})
    _db().session.commit()


@given(parsers.parse('a tolerância de {tolerancia} e a diferença de {diferenca} na posição'))
def tolerancia_e_diferenca(contexto, tolerancia, diferenca):
    from fluxocaixa.models.documento_pagar import PosicaoDocumento
    from fluxocaixa.services.painel_programacao_service import definir_tolerancia

    definir_tolerancia(tolerancia)
    posicao = PosicaoDocumento.query.filter_by(dat_posicao=date(ANO, 3, 10)).one()
    posicao.val_importada = Decimal(posicao.val_ativa) + Decimal(diferenca)
    _db().session.commit()


@then(parsers.parse('o cartão da conciliação mostra "{texto}"'))
def conciliacao_mostra(contexto, texto):
    assert 'data-testid="fila-divergente">' in contexto['pagina'] and texto in contexto['pagina']


@then(parsers.parse('o cartão da conciliação não mostra "{texto}"'))
def conciliacao_nao_mostra(contexto, texto):
    assert 'data-testid="fila-divergente"' not in contexto['pagina'] and 'data-testid="conciliacao-dia"' in \
        contexto['pagina']
