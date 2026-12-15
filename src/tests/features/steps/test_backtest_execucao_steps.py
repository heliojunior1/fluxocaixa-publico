"""Steps BDD — backtest agendado por execução (previsao R44, CH-37a).

Ilhas 2216–2218, ramo 1.975; execuções da ilha marcadas no parâmetro
("ilha": "BE37"). O executor síncrono do conftest roda a tarefa na hora.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("../previsao/backtest_execucao.feature")

PLANO = 2218
MARCA = '"ilha": "BE37"'


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import BacktestCandidato, BacktestRodada, Movimento, Qualificador

    sessao = _db().session
    sessao.rollback()
    for e in BacktestRodada.query.filter(BacktestRodada.txt_parametro.like(f'%{MARCA}%')).all():
        BacktestCandidato.query.filter_by(seq_backtest_execucao=e.seq_backtest_execucao).delete()
        sessao.delete(e)
    quals = Qualificador.query.filter(Qualificador.num_ano_exercicio == PLANO).all()
    seqs = [q.seq_qualificador for q in quals]
    if seqs:
        BacktestCandidato.query.filter(BacktestCandidato.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
        Movimento.query.filter(Movimento.seq_qualificador.in_(seqs)).delete(
            synchronize_session=False)
    sessao.flush()
    for q in sorted(quals, key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    sessao.commit()


@pytest.fixture()
def contexto(request):
    from contextlib import ExitStack

    with ExitStack() as pilha:
        yield {"pilha": pilha}


@pytest.fixture(autouse=True)
def _estado_limpo(app, _admin_pronto):
    from fluxocaixa.auth.contexto import definir_usuario_corrente

    definir_usuario_corrente(1)
    _limpar()
    yield
    _limpar()


def _folha(codigo):
    from fluxocaixa.models import Qualificador

    existente = Qualificador.query.filter_by(num_qualificador=codigo, num_ano_exercicio=PLANO).first()
    if existente is not None:
        return existente
    ramo = codigo.rsplit(".", 1)[0]
    pai = Qualificador.query.filter_by(num_qualificador=ramo, num_ano_exercicio=PLANO).first()
    if pai is None:
        pai = Qualificador(num_qualificador=ramo, dsc_qualificador=f"BE37 {ramo}",
                           num_ano_exercicio=PLANO, ind_status='A')
        _db().session.add(pai)
        _db().session.flush()
    q = Qualificador(num_qualificador=codigo, dsc_qualificador=f"BE37 {codigo}",
                     num_ano_exercicio=PLANO, ind_status='A', cod_qualificador_pai=pai.seq_qualificador)
    _db().session.add(q)
    _db().session.flush()
    return q


@given(parsers.parse('a folha "{codigo}" com {v1} por mês em {a1:d} e {v2} por mês em {a2:d}'))
def lancamentos(codigo, v1, a1, v2, a2):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.lancamento import TIPO_CREDITO
    from fluxocaixa.services.dominio_lancamento import resolver_origem

    q = _folha(codigo)
    for ano, valor in ((a1, v1), (a2, v2)):
        for mes in range(1, 13):
            _db().session.add(Movimento(
                dat_lancamento=date(ano, mes, 15), seq_qualificador=q.seq_qualificador,
                val_lancamento=Decimal(valor), cod_tipo_lancamento=TIPO_CREDITO,
                cod_origem_lancamento=resolver_origem("Manual").cod_origem_lancamento,
                cod_pessoa_inclusao=1, ind_status='A'))
    _db().session.commit()


@given("o relógio em fevereiro de 2218")
def relogio_fixo(contexto):
    from fluxocaixa.utils import relogio

    contexto["pilha"].enter_context(relogio.fixar(datetime(2218, 2, 15, 12, tzinfo=timezone.utc)))


def _marcar_parametro(seq):
    from fluxocaixa.models import BacktestRodada

    e = _db().session.get(BacktestRodada, seq)
    p = json.loads(e.txt_parametro)
    p["ilha"] = "BE37"
    e.txt_parametro = json.dumps(p)
    _db().session.commit()


@when(parsers.parse('peço o backtest da {perna} da folha "{codigo}" testando {ano:d} só com média '
                    'histórica'))
def pede_so_media(contexto, perna, codigo, ano):
    _pedir(contexto, perna, codigo, ano, ['MEDIA_HISTORICA'])


@when(parsers.parse('peço o backtest da {perna} da folha "{codigo}" testando {ano:d} com média '
                    'histórica e XGBoost'))
def pede(contexto, perna, codigo, ano):
    _pedir(contexto, perna, codigo, ano, ['MEDIA_HISTORICA', 'XGBOOST'])


def _pedir(contexto, perna, codigo, ano, modelos):
    from fluxocaixa.services import backtest_execucao_service as be
    from fluxocaixa.services.validacao import RegraNegocioError

    try:
        execucao = be.agendar({'perna': 'C' if perna == 'receita' else 'D', 'anos_teste': [ano],
                               'anos_treino': [2216],
                               'modelos': modelos,
                               'qualificadores_ids': [_folha(codigo).seq_qualificador]}, 1)
        _marcar_parametro(execucao.seq_backtest_execucao)
        contexto["seq"], contexto["erro"] = execucao.seq_backtest_execucao, None
    except RegraNegocioError as exc:
        contexto["erro"] = str(exc)


def _criar(n, situacao):
    from fluxocaixa.models import BacktestRodada
    from fluxocaixa.utils import relogio

    for _ in range(n):
        _db().session.add(BacktestRodada(cod_situacao=situacao, cod_tipo_lancamento='C',
                                           txt_parametro='{%s}' % MARCA,
                                           dat_inclusao=relogio.agora()))
    _db().session.commit()


@given(parsers.parse("{n:d} execuções de backtest pendentes"))
def pendentes(n):
    from fluxocaixa.models import BacktestRodada

    ja = BacktestRodada.query.filter(BacktestRodada.cod_situacao.in_(('P', 'E'))).count()
    _criar(max(n - ja, 0), 'P')


@given(parsers.parse("{n:d} execução de backtest em execução"))
def em_execucao(n):
    _criar(n, 'E')


@given(parsers.parse("{n:d} execução de backtest pendente"))
def uma_pendente(n):
    _criar(n, 'P')


@when("o servidor sobe")
def sobe():
    from fluxocaixa.services.backtest_execucao_service import encerrar_orfas

    encerrar_orfas()


@then(parsers.parse('a execução fica concluída com o resumo "{inicio}"'))
def concluida(contexto, inicio):
    from fluxocaixa.services.backtest_execucao_service import detalhar

    detalhe = detalhar(contexto["seq"])
    contexto["detalhe"] = detalhe
    assert detalhe["situacao"] == 'C', detalhe["mensagem"]
    assert detalhe["mensagem"].startswith(inicio), detalhe["mensagem"]


def _candidato(contexto, modelo, codigo):
    return next(c for c in contexto["detalhe"]["candidatos"]
                if c["modelo"] == modelo and c["num_qualificador"] == codigo)


@then(parsers.parse('o candidato "{modelo}" da folha "{codigo}" é o recomendado'))
def recomendado(contexto, modelo, codigo):
    assert _candidato(contexto, modelo, codigo)["recomendado"] is True


@then(parsers.parse('o candidato "{modelo}" da folha "{codigo}" traz o motivo "{motivo}"'))
def com_motivo(contexto, modelo, codigo, motivo):
    assert _candidato(contexto, modelo, codigo)["motivo"] == motivo


@then(parsers.parse('a última execução recomenda "{modelo}" para a folha "{codigo}"'))
def ultima_recomenda(modelo, codigo):
    from fluxocaixa.services.backtest_execucao_service import recomendacoes_da_ultima_execucao

    assert recomendacoes_da_ultima_execucao('C')[_folha(codigo).seq_qualificador]["modelo"] == modelo


@then(parsers.parse('o pedido é recusado com "{mensagem}"'))
def recusado(contexto, mensagem):
    assert contexto["erro"] == mensagem


@then(parsers.parse('as execuções da ilha ficam em erro com "{mensagem}"'))
def orfas_em_erro(mensagem):
    from fluxocaixa.models import BacktestRodada

    _db().session.expire_all()
    da_ilha = BacktestRodada.query.filter(BacktestRodada.txt_parametro.like(f'%{MARCA}%')).all()
    assert da_ilha and all((e.cod_situacao, e.dsc_mensagem) == ('X', mensagem) for e in da_ilha)


@then(parsers.parse('o nó "{codigo}" também tem o candidato "{modelo}"'))
def no_tem_candidato(contexto, codigo, modelo):
    no = [c for c in contexto["detalhe"]["candidatos"]
          if c["num_qualificador"] == codigo and c["modelo"] == modelo]
    assert len(no) == 1 and no[0]["folha"] is False


@then(parsers.parse('a recomendação da última execução não inclui o nó "{codigo}"'))
def recomendacao_sem_no(contexto, codigo):
    from fluxocaixa.services.backtest_execucao_service import recomendacoes_da_ultima_execucao

    no = _folha(codigo)
    recomendado_no = [c for c in contexto["detalhe"]["candidatos"]
                      if c["num_qualificador"] == codigo and c["recomendado"]]
    assert recomendado_no, "o nó precisa ter recomendação para o teste provar o filtro"
    assert no.seq_qualificador not in recomendacoes_da_ultima_execucao('C')


@then(parsers.parse('a execução fica em erro com "{mensagem}"'))
def em_erro(contexto, mensagem):
    from fluxocaixa.services.backtest_execucao_service import detalhar

    detalhe = detalhar(contexto["seq"])
    assert (detalhe["situacao"], detalhe["mensagem"]) == ('X', mensagem)


@given("o relógio em julho de 2217 só no pedido")
def relogio_julho(contexto):
    contexto["pedido_em"] = datetime(2217, 7, 15, 12, tzinfo=timezone.utc)


@when(parsers.parse('peço o backtest da receita da folha "{codigo}" testando {ano:d} e a fila o '
                    'executa depois'))
def pede_e_executa_depois(contexto, codigo, ano, monkeypatch):
    from fluxocaixa.services import backtest_execucao_service as be
    from fluxocaixa.utils import relogio

    adiadas = []

    class _Adiado:
        sincrono = True

        def submit(self, funcao, *args):
            adiadas.append((funcao, args))

    monkeypatch.setattr(be, '_executor', _Adiado())
    with relogio.fixar(contexto["pedido_em"]):
        execucao = be.agendar({'perna': 'C', 'anos_teste': [ano], 'anos_treino': [2216],
                               'modelos': ['MEDIA_HISTORICA'],
                               'qualificadores_ids': [_folha(codigo).seq_qualificador]}, 1)
    _marcar_parametro(execucao.seq_backtest_execucao)
    contexto["seq"] = execucao.seq_backtest_execucao
    for funcao, args in adiadas:  # a fila roda depois, com o relógio já em 2218
        funcao(*args)


@then(parsers.parse("a execução mede só os meses {m1:d} a {m2:d} de {ano:d}"))
def mede_meses(contexto, m1, m2, ano):
    from fluxocaixa.services.backtest_execucao_service import detalhar

    detalhe = detalhar(contexto["seq"])
    assert detalhe["situacao"] == 'C', detalhe["mensagem"]
    filho = detalhe["resultado"]["resultados_filho"][0]
    real = filho["modelos"]["MEDIA_HISTORICA"]["detalhes_por_ano"][0]["real"]
    assert sorted(int(m) for m in real) == list(range(m1, m2 + 1))
