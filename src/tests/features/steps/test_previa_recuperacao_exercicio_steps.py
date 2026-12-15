"""Steps BDD — prévias do exercício e recuperação (cadastros-nucleo R37).

Change: reabrir-exercicio-com-previa-e-recuperacao. Ilhas 2175/2176, ramo
1.975, sistema SIS75, fonte "Fonte BDD75", termos "Natureza BDD75" e
"Fonte BDD75". A execução das fontes na recuperação é ESPIONADA: outras
features deixam fontes de lançamento ativas com conectores próprios, e o que
se afere aqui é QUEM é executado e EM QUAIS janelas.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../cadastros-nucleo/previa_recuperacao_exercicio.feature")

ANOS = (2175, 2176)
RAMO = "1.975"
SIGLA = "SIS75"
FONTE = "Fonte BDD75"
FONTE_INATIVA = "Fonte BDD75 inativa"
CENARIO = "Cenário BDD75"
TERMOS = ("Natureza BDD75", "Fonte BDD75")


def _db():
    from fluxocaixa.models.base import db

    return db


def _data(texto):
    d, m, a = (int(x) for x in texto.split("/"))
    return date(a, m, d)


def _limpar():
    from fluxocaixa.models import (
        EtlStaging, ClassificacaoRodada, FonteExtracao, RegraClassificacao, Movimento, Classificacao,
        Qualificador, SimuladorCenario, TermoRegra,
    )
    from fluxocaixa.models.exercicio import Exercicio, ExercicioHistorico, RecuperacaoExercicio

    sessao = _db().session
    sessao.rollback()
    SimuladorCenario.query.filter_by(nom_cenario=CENARIO).delete()
    RecuperacaoExercicio.query.filter(RecuperacaoExercicio.num_ano_exercicio.in_(ANOS)).delete(
        synchronize_session=False)
    for m in Classificacao.query.filter(Classificacao.num_ano_exercicio.in_(ANOS)).all():
        ClassificacaoRodada.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        RegraClassificacao.query.filter_by(seq_mapeamento=m.seq_mapeamento).delete()
        sessao.delete(m)
    sessao.flush()
    for fonte in FonteExtracao.query.filter(
            FonteExtracao.nom_fonte.in_((FONTE, FONTE_INATIVA))).all():
        EtlStaging.query.filter_by(seq_fonte_extracao=fonte.seq_fonte_extracao).delete()
    EtlStaging.query.filter(EtlStaging.num_ano_exercicio.in_(ANOS)).delete(
        synchronize_session=False)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio.in_(ANOS)).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    ExercicioHistorico.query.filter(ExercicioHistorico.num_ano_exercicio.in_(ANOS)).delete(
        synchronize_session=False)
    Exercicio.query.filter(Exercicio.num_ano_exercicio.in_(ANOS)).delete(
        synchronize_session=False)
    TermoRegra.query.filter(TermoRegra.nom_termo.in_(TERMOS)).delete(synchronize_session=False)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto():
    return {"falhar": set(), "execucoes": []}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto, relogio_fixo, contexto, monkeypatch):
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.services import extracao_service

    definir_usuario_corrente(1)
    contexto["relogio"] = relogio_fixo
    relogio_fixo(datetime(2176, 3, 1, 15, 0, tzinfo=timezone.utc))

    def espiao(seq_fonte, janela=None, disparo=None):
        from fluxocaixa.models import FonteExtracao

        fonte = _db().session.get(FonteExtracao, seq_fonte)
        contexto["execucoes"].append((fonte.nom_fonte, janela.data_inicio, janela.data_fim))
        return SimpleNamespace(cod_status="ERRO" if fonte.nom_fonte in contexto["falhar"]
                               else "SUCESSO")

    monkeypatch.setattr(extracao_service, "executar_fonte", espiao)
    _limpar()
    yield
    _limpar()


def _no_dia(contexto, texto):
    d = _data(texto)
    contexto["relogio"](datetime(d.year, d.month, d.day, 15, 0, tzinfo=timezone.utc))


def _rubrica(codigo, ano=2175):
    from fluxocaixa.models import Qualificador

    q = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=ano).first()
    if q is None:
        pai = _rubrica(codigo.rsplit(".", 1)[0], ano) if codigo.count(".") > 1 else None
        q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BDD75 {codigo}",
                         num_ano_exercicio=ano, ind_status='A',
                         cod_qualificador_pai=pai.seq_qualificador if pai else None)
        _db().session.add(q)
        _db().session.commit()
    return q


def _sistema():
    from fluxocaixa.models import SistemaExterno

    from ..conftest_extracao import garantir_sistema_origem

    garantir_sistema_origem(SIGLA)
    return SistemaExterno.query.filter_by(txt_sigla=SIGLA).first()


def _termo(nome, campo):
    from fluxocaixa.models import TermoRegra
    from fluxocaixa.services.termo_regra_service import criar_termo

    return (TermoRegra.query.filter_by(nom_termo=nome).first()
            or criar_termo(nome, "ATRIBUTO", campo, "TEXTO"))


def _mapear(descricao, itens):
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    return criar_mapeamento(num_ano_exercicio=2175, seq_sistema_origem=_sistema().seq_sistema_origem,
                            dsc_mapeamento=descricao, itens=itens)


def _fechar(contexto, texto):
    from fluxocaixa.services.exercicio_service import fechar_exercicio

    _no_dia(contexto, texto)
    fechar_exercicio(2175, "Encerramento BDD75", confirmado=True, user_id=1)


def _recuperacao():
    from fluxocaixa.models.exercicio import RecuperacaoExercicio

    _db().session.expire_all()
    return RecuperacaoExercicio.query.filter_by(num_ano_exercicio=2175).one()


def _capturar(contexto, funcao, *args, **kwargs):
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        contexto["retorno"] = funcao(*args, **kwargs)
        contexto["erro"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["erro"] = exc


# --- cenário 1 ---------------------------------------------------------------

@given(parsers.parse("o exercício 2175 com um lançamento em {dia} e uma linha pendente na automação"))
def lancamento_e_pendente(dia):
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao, Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    from ..conftest_extracao import garantir_conector_fake
    from .apoio_exercicio import fonte_lancamento

    q = _rubrica(f"{RAMO}.1")
    _db().session.add(Movimento(
        dat_lancamento=_data(dia), seq_qualificador=q.seq_qualificador,
        val_lancamento=Decimal("10.00"), cod_tipo_lancamento=TIPO_CREDITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()  # grava antes de cadastrar a fonte (que gerencia a própria transação)
    garantir_conector_fake()
    fonte = fonte_lancamento(FONTE, SIGLA)
    execucao = ExecucaoExtracao(seq_fonte_extracao=fonte.seq_fonte_extracao,
                                dat_inicio_execucao=datetime(2175, 6, 1), cod_disparo="MANUAL",
                                cod_status="SUCESSO", dat_janela_inicio=date(2175, 6, 1),
                                dat_janela_fim=date(2175, 6, 1))
    _db().session.add(execucao)
    _db().session.flush()
    _db().session.add(EtlStaging(
        seq_fonte_extracao=fonte.seq_fonte_extracao,
        seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=2175,
        dat_referencia=date(2175, 6, 1), val_referencia=Decimal("1.00"),
        json_atributos={"natureza": "x"}, ind_status_processamento='0'))
    _db().session.commit()


@given(parsers.parse("um lançamento inativo em {dia}"))
def lancamento_inativo(dia):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    _db().session.add(Movimento(
        dat_lancamento=_data(dia), seq_qualificador=_rubrica(f"{RAMO}.1").seq_qualificador,
        val_lancamento=Decimal("5.00"), cod_tipo_lancamento=TIPO_CREDITO,
        cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
        cod_pessoa_inclusao=1, ind_status='I'))
    _db().session.commit()


@when(parsers.parse("consulto a prévia do fechamento de {ano:d}"))
def previa_fechamento(contexto, ano):
    from fluxocaixa.services.exercicio_service import previa_fechamento as previa

    _capturar(contexto, previa, ano)


@then(parsers.parse("a prévia mostra {qtd:d} linha pendente e o último lançamento em {dia}"))
def previa_fechamento_mostra(contexto, qtd, dia):
    previa = contexto["retorno"]
    assert previa["pendentes"] == qtd
    assert previa["ultimo_lancamento"] == _data(dia)
    assert previa["ultima_carga"] is not None


@then(parsers.parse("fechar 2175 em {dia} grava a data do fechamento {esperada}"))
def fechar_grava_data(contexto, dia, esperada):
    from fluxocaixa.models.exercicio import Exercicio

    _fechar(contexto, dia)
    _db().session.expire_all()
    assert _db().session.get(Exercicio, 2175).dat_fechamento == _data(esperada)


# --- cenários 2 e 3 ----------------------------------------------------------

@given(parsers.parse('o plano de 2175 com uma rubrica inativa usada por um item do mapeamento "{descricao}"'))
def plano_com_inativa(descricao):
    _termo("Natureza BDD75", "natureza")
    ativa, inativa = _rubrica(f"{RAMO}.1"), _rubrica(f"{RAMO}.2")
    _mapear(descricao, [
        {"seq_qualificador": ativa.seq_qualificador, "txt_regra": "Natureza BDD75 = '1'"},
        {"seq_qualificador": inativa.seq_qualificador, "txt_regra": "Natureza BDD75 = '2'"}])
    inativa.ind_status = 'I'
    _db().session.commit()


@given(parsers.parse('um item inativo no mapeamento "{descricao}"'))
def item_inativo(descricao):
    from fluxocaixa.models import RegraClassificacao, Classificacao

    m = Classificacao.query.filter_by(dsc_mapeamento=descricao, num_ano_exercicio=2175).one()
    _db().session.add(RegraClassificacao(seq_mapeamento=m.seq_mapeamento,
                                     seq_qualificador=_rubrica(f"{RAMO}.1").seq_qualificador,
                                     txt_regra="Natureza BDD75 = '9'", ind_status='I'))
    _db().session.commit()


@given(parsers.parse("um cenário de previsão ativo com ano-base {ano:d}"))
def cenario_ativo(ano):
    from fluxocaixa.models import SimuladorCenario

    _db().session.add(SimuladorCenario(nom_cenario=CENARIO, ano_base=ano, ind_status='A',
                                       cod_pessoa_inclusao=1))
    _db().session.commit()


@then(parsers.parse("a prévia conta {qtd:d} cenário re-apontado"))
def cenarios_reapontados(contexto, qtd):
    assert contexto["previa"]["cenarios_reapontados"] == qtd


@given("o exercício 2176 já com plano")
def ano_novo_com_plano():
    _rubrica(f"{RAMO}.9", 2176)


@when(parsers.parse("consulto a prévia da abertura de {novo:d} a partir de {origem:d}"))
def previa_abertura(contexto, novo, origem):
    from fluxocaixa.services.qualificador_service import planejar_abertura

    _capturar(contexto, planejar_abertura, origem, novo)
    contexto["previa"] = contexto.get("retorno")
    contexto["erro_previa"] = contexto["erro"]


@then(parsers.parse('a prévia lista o mapeamento com a descrição "{descricao}"'))
def previa_mapeamento(contexto, descricao):
    assert [m["descricao"] for m in contexto["previa"]["mapeamentos"]] == [descricao]


@then(parsers.parse('a prévia lista um item não copiado com o motivo "{motivo}"'))
def previa_item_nao_copiado(contexto, motivo):
    itens = contexto["previa"]["itens_nao_copiados"]
    assert len(itens) == 1 and itens[0]["motivo"] == motivo
    assert itens[0]["regra"] == "Natureza BDD75 = '2'"


@then("abrir 2176 grava no evento o mesmo relatório da prévia")
def abertura_grava_relatorio(contexto):
    from fluxocaixa.models.exercicio import EVENTO_ABERTURA, ExercicioHistorico
    from fluxocaixa.services.qualificador_service import abrir_exercicio

    abrir_exercicio(2175, 2176, confirmado=True)
    _db().session.expire_all()
    evento = ExercicioHistorico.query.filter_by(num_ano_exercicio=2176,
                                             cod_tipo_evento=EVENTO_ABERTURA).one()
    assert evento.json_relatorio == contexto["previa"]


@then(parsers.parse('o mapeamento copiado para 2176 tem a descrição "{descricao}"'))
def mapeamento_copiado(descricao):
    from fluxocaixa.models import Classificacao

    copiados = Classificacao.query.filter_by(num_ano_exercicio=2176, ind_status='A').all()
    assert [m.dsc_mapeamento for m in copiados] == [descricao]
    assert len(copiados[0].itens) == 1


@then("a prévia é recusada com a mesma mensagem da abertura")
def previa_recusada(contexto):
    from fluxocaixa.services.qualificador_service import abrir_exercicio
    from fluxocaixa.services.validacao import RegraNegocioError

    assert contexto["erro_previa"] is not None
    with pytest.raises(RegraNegocioError) as abertura:
        abrir_exercicio(2175, 2176, confirmado=True)
    assert str(contexto["erro_previa"]) == str(abertura.value)
    assert "2176 já possui plano" in str(abertura.value)


# --- cenário 4 ---------------------------------------------------------------

@given(parsers.parse('o mapeamento de 2175 com um item que usa o termo "{t1}" e outro que usa o termo "{t2}"'))
def mapeamento_com_termos(t1, t2):
    _termo(t1, "natureza")
    _termo(t2, "fonte")
    _mapear("Mapeamento 2175", [
        {"seq_qualificador": _rubrica(f"{RAMO}.1").seq_qualificador, "txt_regra": f"{t1} = '1'"},
        {"seq_qualificador": _rubrica(f"{RAMO}.2").seq_qualificador, "txt_regra": f"{t2} = '2'"}])


@given(parsers.parse("2175 fechado em {dia}"))
def fechado_em(contexto, dia):
    _fechar(contexto, dia)


@given(parsers.parse('o termo "{nome}" alterado em {dia}'))
def termo_alterado(contexto, nome, dia):
    from fluxocaixa.models import TermoRegra
    from fluxocaixa.services.termo_regra_service import alterar_termo

    _no_dia(contexto, dia)
    termo = TermoRegra.query.filter_by(nom_termo=nome).one()
    alterar_termo(termo.seq_termo_regra, nome, "ATRIBUTO", "natureza_nova", "TEXTO")


@given(parsers.parse('o termo "{nome}" inativado em {dia}'))
def termo_inativado(contexto, nome, dia):
    from fluxocaixa.models import TermoRegra
    from fluxocaixa.services.termo_regra_service import inativar_termo

    _no_dia(contexto, dia)
    inativar_termo(TermoRegra.query.filter_by(nom_termo=nome).one().seq_termo_regra)


@when(parsers.parse("consulto a prévia da reabertura de {ano:d}"))
def previa_reabertura(contexto, ano):
    from fluxocaixa.services.exercicio_service import previa_reabertura as previa

    _capturar(contexto, previa, ano)


@then(parsers.parse('a prévia lista o termo "{nome}" com {qtd:d} item afetado'))
def termo_listado(contexto, nome, qtd):
    alterados = {t["termo"]: t["itens"] for t in contexto["retorno"]["termos_alterados"]}
    assert alterados.get(nome) == qtd, alterados


@then(parsers.parse('a prévia lista o termo "{nome}" como inativo'))
def termo_inativo_listado(contexto, nome):
    situacao = {t["termo"]: t["situacao"] for t in contexto["retorno"]["termos_alterados"]}
    assert situacao.get(nome) == 'I', situacao


@then(parsers.parse("a prévia lista {qtd:d} item com regra inválida"))
def itens_invalidos(contexto, qtd):
    invalidos = contexto["retorno"]["itens_invalidos"]
    assert len(invalidos) == qtd, invalidos
    assert "Fonte BDD75" in invalidos[0]["regra"]


# --- cenários 5 e 6 ----------------------------------------------------------

@given(parsers.parse('a fonte de lançamento "{nome}" ativa'))
def fonte_ativa(nome):
    from ..conftest_extracao import garantir_conector_fake
    from .apoio_exercicio import fonte_lancamento

    garantir_conector_fake()
    fonte_lancamento(nome, SIGLA)


def _reabrir(contexto, dia, motivo="Reabertura BDD75"):
    from fluxocaixa.services.exercicio_service import reabrir_exercicio

    _no_dia(contexto, dia)
    reabrir_exercicio(2175, motivo, user_id=1)


@when(parsers.parse('reabro 2175 em {dia} com o motivo "{motivo}"'))
def reabro(contexto, dia, motivo):
    _reabrir(contexto, dia, motivo)


@given(parsers.parse("2175 reaberto em {dia}"))
def reaberto(contexto, dia):
    _reabrir(contexto, dia)


@given(parsers.parse('a fonte de lançamento "{nome}" inativada'))
def fonte_inativada(nome):
    fonte_ativa(nome)
    from fluxocaixa.models import FonteExtracao

    FonteExtracao.query.filter_by(nom_fonte=nome).one().ind_status = 'I'
    _db().session.commit()


@given(parsers.parse('a fonte "{nome}" falhando'))
def fonte_falhando(contexto, nome):
    contexto["falhar"].add(nome)


@then(parsers.parse("existe uma recuperação Pendente de 2175 desde {dia}"))
def recuperacao_pendente(dia):
    r = _recuperacao()
    assert r.rotulo == "Pendente" and r.dat_inicio == _data(dia)
    assert r.seq_exercicio_evento is not None


@when("executo a recuperação de 2175")
def executo(contexto):
    from fluxocaixa.services.recuperacao_exercicio_service import executar_recuperacao

    contexto["execucoes"].clear()
    executar_recuperacao(_recuperacao().seq_recuperacao_exercicio, user_id=1)


@then(parsers.parse('a fonte "{nome}" foi executada nas janelas {j1} e {j2}'))
def janelas_da_fonte(contexto, nome, j1, j2):
    esperadas = [tuple(_data(p) for p in j.split("–")) for j in (j1, j2)]
    obtidas = [(i, f) for n, i, f in contexto["execucoes"] if n == nome]
    assert obtidas == esperadas, obtidas


@then("toda fonte de lançamento ativa foi executada")
def todas_as_fontes(contexto):
    from fluxocaixa.models import FonteExtracao

    ativas = {f.nom_fonte for f in FonteExtracao.query.filter_by(
        cod_destino="LANCAMENTO", ind_status='A').all()}
    assert {n for n, _, _ in contexto["execucoes"]} == ativas


@then("a recuperação de 2175 fica Concluída com o resumo das execuções")
def concluida():
    r = _recuperacao()
    assert r.rotulo == "Concluída", r.dsc_resultado
    assert f"{FONTE} " in r.dsc_resultado and "SUCESSO" in r.dsc_resultado
    assert r.dat_inicio_execucao is not None and r.dat_fim_execucao is not None


@then(parsers.parse('a recuperação de 2175 fica Erro com "{trecho}" no resumo'))
def em_erro(trecho):
    r = _recuperacao()
    assert r.rotulo == "Erro" and trecho in r.dsc_resultado and "ERRO" in r.dsc_resultado


@when(parsers.parse('a fonte "{nome}" volta a funcionar e executo a recuperação de 2175'))
def volta_e_executa(contexto, nome):
    contexto["falhar"].discard(nome)
    executo(contexto)


@then(parsers.parse('executar de novo a recuperação de 2175 é recusado com "{trecho}"'))
def recusa_repetir(contexto, trecho):
    from fluxocaixa.services.recuperacao_exercicio_service import executar_recuperacao

    _capturar(contexto, executar_recuperacao, _recuperacao().seq_recuperacao_exercicio, user_id=1)
    assert contexto["erro"] is not None and trecho in str(contexto["erro"])
