"""Steps — concorrência real em PostgreSQL (cadastros-nucleo R36).

Cada "processo" é uma thread com a PRÓPRIA sessão (o `scoped_session` da
aplicação é por thread) e, portanto, a própria conexão e transação.
"""
import threading
import time

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("serializacao_exercicio.feature")

ESPERA = 1.0  # tempo em que a thread bloqueada TEM de continuar bloqueada


def _db():
    from fluxocaixa.models.base import db

    return db


def _limpar():
    from fluxocaixa.models import Exercicio, ExercicioHistorico, Qualificador

    sessao = _db().session
    sessao.rollback()
    from fluxocaixa.models.exercicio import RecuperacaoExercicio

    RecuperacaoExercicio.query.filter_by(num_ano_exercicio=2174).delete()
    anos = (2171, 2172, 2173)
    for q in sorted(Qualificador.query.filter(Qualificador.num_ano_exercicio.in_(anos)).all(),
                    key=lambda q: -len(q.num_qualificador)):
        sessao.delete(q)
        sessao.flush()
    ExercicioHistorico.query.filter(ExercicioHistorico.num_ano_exercicio.in_(anos)).delete(
        synchronize_session=False)
    Exercicio.query.filter(Exercicio.num_ano_exercicio.in_(anos)).delete(
        synchronize_session=False)
    sessao.commit()
    sessao.expunge_all()


@pytest.fixture()
def contexto():
    return {"eventos": {}, "resultados": {}, "threads": []}


@pytest.fixture(autouse=True)
def _estado_limpo(app, contexto):
    _limpar()
    yield
    # cenário que falhou antes de liberar deixaria threads vivas comitando
    # DEPOIS da limpeza e contaminando o seguinte: libera e espera todas
    for evento in contexto["eventos"].values():
        evento.set()
    for t in contexto["threads"]:
        t.join(15)
    _limpar()


class Processo(threading.Thread):
    """Thread com sessão própria; guarda resultado ou exceção e o instante
    em que terminou."""

    def __init__(self, contexto, nome, alvo):
        super().__init__(daemon=True, name=nome)
        self.contexto, self.nome, self.alvo = contexto, nome, alvo

    def run(self):
        try:
            self.contexto["resultados"][self.nome] = ("ok", self.alvo())
        except Exception as exc:  # noqa: BLE001 - o cenário afere o tipo
            _db().session.rollback()
            self.contexto["resultados"][self.nome] = ("erro", exc)
        finally:
            self.contexto["resultados"][self.nome + "_fim"] = time.monotonic()
            _db().session.remove()


def _evento(contexto, nome):
    return contexto["eventos"].setdefault(nome, threading.Event())


def _iniciar(contexto, nome, alvo):
    processo = Processo(contexto, nome, alvo)
    contexto["threads"].append(processo)
    processo.start()
    return processo


def _qualificador(ano, codigo):
    from fluxocaixa.models import Qualificador

    return Qualificador(num_qualificador=codigo, dsc_qualificador=f"Rubrica {codigo} {ano}",
                        num_ano_exercicio=ano, ind_status='A')


# --- cenário 1 ----------------------------------------------------------------

@given("uma gravação em 2171 que passou pela guarda e ainda não terminou")
def gravacao_em_andamento(contexto):
    passou, liberar = _evento(contexto, "passou"), _evento(contexto, "liberar")

    def gravar():
        from fluxocaixa.services.exercicio_service import exigir_aberto

        exigir_aberto(2171, "lançar")
        _db().session.add(_qualificador(2171, "1.971"))
        _db().session.flush()
        passou.set()
        liberar.wait(10)
        contexto["commit_gravacao"] = time.monotonic()
        _db().session.commit()

    _iniciar(contexto, "gravacao", gravar)
    assert passou.wait(10), "a gravação não passou pela guarda"


@when("outro processo fecha 2171")
def outro_fecha(contexto):
    def fechar():
        from fluxocaixa.services.exercicio_service import fechar_exercicio

        fechar_exercicio(2171, "Fechamento concorrente", confirmado=True, user_id=1)

    contexto["fechamento"] = _iniciar(contexto, "fechamento", fechar)
    if "sessao_que_leu" in contexto:
        contexto["fechamento"].join(10)


@then("o fechamento fica esperando enquanto a gravação não termina")
def fechamento_espera(contexto):
    time.sleep(ESPERA)
    assert contexto["fechamento"].is_alive(), "o fechamento não esperou a gravação"


@then("depois que a gravação termina o fechamento conclui")
def fechamento_conclui(contexto):
    _evento(contexto, "liberar").set()
    for t in contexto["threads"]:
        t.join(10)
    resultados = contexto["resultados"]
    assert resultados["gravacao"][0] == "ok", resultados["gravacao"]
    assert resultados["fechamento"][0] == "ok", resultados["fechamento"]
    assert resultados["fechamento_fim"] >= contexto["commit_gravacao"]


@then("a gravação foi confirmada com 2171 ainda aberto")
def gravacao_confirmada(contexto):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.exercicio_service import situacao

    _db().session.expire_all()
    assert Qualificador.query.filter_by(num_ano_exercicio=2171, num_qualificador="1.971").count() == 1
    assert situacao(2171, fresca=True) == 'F'


# --- cenário 2 ----------------------------------------------------------------

@given("um fechamento de 2171 em andamento com a trava exclusiva")
def fechamento_em_andamento(contexto):
    travou, liberar = _evento(contexto, "travou"), _evento(contexto, "liberar")

    def fechar_devagar():
        from fluxocaixa.models.exercicio import EVENTO_FECHAMENTO, SITUACAO_FECHADO
        from fluxocaixa.services import exercicio_service

        exercicio_service.travar(2171, exclusiva=True)
        exercicio_service._registrar(2171, EVENTO_FECHAMENTO, SITUACAO_FECHADO,
                                     "Fechamento lento", 1)
        travou.set()
        liberar.wait(10)
        _db().session.commit()

    _iniciar(contexto, "fechamento", fechar_devagar)
    assert travou.wait(10), "o fechamento não obteve a trava"


@when("outro processo tenta gravar em 2171")
def outro_grava(contexto):
    def gravar():
        from fluxocaixa.services.exercicio_service import exigir_aberto

        exigir_aberto(2171, "lançar")
        _db().session.add(_qualificador(2171, "1.972"))
        _db().session.commit()

    contexto["gravacao"] = _iniciar(contexto, "gravacao", gravar)


@then("a gravação fica esperando enquanto o fechamento não termina")
def gravacao_espera(contexto):
    time.sleep(ESPERA)
    assert contexto["gravacao"].is_alive(), "a gravação não esperou o fechamento"


@then("depois que o fechamento termina a gravação é recusada citando o exercício fechado")
def gravacao_recusada(contexto):
    from fluxocaixa.models import Qualificador
    from fluxocaixa.services.validacao import RegraNegocioError

    _evento(contexto, "liberar").set()
    for t in contexto["threads"]:
        t.join(10)
    tipo, valor = contexto["resultados"]["gravacao"]
    assert tipo == "erro" and isinstance(valor, RegraNegocioError), valor
    assert "2171 está fechado" in str(valor)
    _db().session.expire_all()
    assert Qualificador.query.filter_by(num_ano_exercicio=2171).count() == 0


# --- cenário 3 ----------------------------------------------------------------

@given(parsers.parse("o plano de 2172 com {qtd:d} qualificadores"))
def plano_2172(qtd):
    for i in range(qtd):
        _db().session.add(_qualificador(2172, f"1.97{i}"))
    _db().session.commit()


@when("dois processos abrem 2173 a partir de 2172 ao mesmo tempo")
def duas_aberturas(contexto):
    largada = threading.Barrier(2)

    def abrir():
        from fluxocaixa.services.qualificador_service import abrir_exercicio

        largada.wait(10)
        return abrir_exercicio(2172, 2173, confirmado=True)

    for nome in ("abertura_a", "abertura_b"):
        _iniciar(contexto, nome, abrir)
    for t in contexto["threads"]:
        t.join(30)


@then(parsers.parse("exatamente uma abertura copia os {qtd:d} qualificadores"))
def uma_copia(contexto, qtd):
    from fluxocaixa.models import Qualificador

    r = contexto["resultados"]
    sucessos = [r[n][1] for n in ("abertura_a", "abertura_b") if r[n][0] == "ok"]
    assert sucessos == [qtd], r
    _db().session.expire_all()
    assert Qualificador.query.filter_by(num_ano_exercicio=2173, ind_status='A').count() == qtd


@then("a outra é recusada porque 2173 já possui plano")
def outra_recusada(contexto):
    from fluxocaixa.services.validacao import RegraNegocioError

    r = contexto["resultados"]
    erros = [r[n][1] for n in ("abertura_a", "abertura_b") if r[n][0] == "erro"]
    assert len(erros) == 1 and isinstance(erros[0], RegraNegocioError), erros
    assert "2173 já possui plano" in str(erros[0])


# --- cenário 4 ----------------------------------------------------------------

@given("uma sessão que leu 2171 aberto")
def sessao_leu(contexto):
    from fluxocaixa.models import Exercicio

    _db().session.add(Exercicio(num_ano_exercicio=2171, cod_situacao='A'))
    _db().session.commit()
    linha = _db().session.get(Exercicio, 2171)
    assert linha.cod_situacao == 'A'
    # referência FORTE: o mapa de identidade guarda referência fraca, e sem
    # esta o objeto sumiria e a guarda leria do banco por acidente
    contexto["sessao_que_leu"] = linha


@when("essa sessão passa de novo pela guarda")
def passa_guarda(contexto):
    from fluxocaixa.services.exercicio_service import exigir_aberto
    from fluxocaixa.services.validacao import RegraNegocioError

    assert contexto["resultados"]["fechamento"][0] == "ok", contexto["resultados"]
    try:
        exigir_aberto(2171, "lançar")
        contexto["guarda"] = None
    except RegraNegocioError as exc:
        _db().session.rollback()
        contexto["guarda"] = exc


@then("a gravação dessa sessão é recusada citando o exercício fechado")
def sessao_recusada(contexto):
    assert contexto["guarda"] is not None, "a guarda usou a situação em memória"
    assert "2171 está fechado" in str(contexto["guarda"])


# --- cenário 5 (R37) ----------------------------------------------------------

@given("uma recuperação pendente de 2174")
def recuperacao_pendente(contexto):
    from fluxocaixa.models.exercicio import RecuperacaoExercicio

    from tests import tempo

    r = RecuperacaoExercicio(num_ano_exercicio=2174, dat_inicio=tempo.hoje(), cod_situacao='P')
    _db().session.add(r)
    _db().session.commit()
    contexto["seq_recuperacao"] = r.seq_recuperacao_exercicio


@when("um processo executa a recuperação e fica reexecutando as fontes")
def primeiro_executa(contexto, monkeypatch):
    from types import SimpleNamespace

    from fluxocaixa.services import extracao_service
    from fluxocaixa.services import recuperacao_exercicio_service as svc

    rodando, liberar = _evento(contexto, "rodando"), _evento(contexto, "liberar")
    monkeypatch.setattr(svc, "_fontes_de_lancamento",
                        lambda: [SimpleNamespace(seq_fonte_extracao=1, nom_fonte="Fonte PG74")])

    def fonte_lenta(*_a, **_k):
        rodando.set()
        liberar.wait(10)
        return SimpleNamespace(cod_status="SUCESSO")

    monkeypatch.setattr(extracao_service, "executar_fonte", fonte_lenta)
    # devolve só a situação: a sessão da thread é fechada ao fim dela
    contexto["primeiro"] = _iniciar(
        contexto, "primeiro",
        lambda: svc.executar_recuperacao(contexto["seq_recuperacao"], user_id=1).cod_situacao)
    assert rodando.wait(10), "a primeira execução não começou"


@when("outro processo tenta executar a mesma recuperação")
def segundo_tenta(contexto):
    from fluxocaixa.services import recuperacao_exercicio_service as svc

    segundo = _iniciar(contexto, "segundo",
                       lambda: svc.executar_recuperacao(contexto["seq_recuperacao"], user_id=1))
    segundo.join(10)


@then("o segundo é recusado porque a recuperação já está em execução")
def segundo_recusado(contexto):
    from fluxocaixa.services.validacao import RegraNegocioError

    tipo, valor = contexto["resultados"]["segundo"]
    assert tipo == "erro" and isinstance(valor, RegraNegocioError), valor
    assert "em execução" in str(valor)


@then("o primeiro conclui a recuperação")
def primeiro_conclui(contexto):
    _evento(contexto, "liberar").set()
    contexto["primeiro"].join(10)
    tipo, valor = contexto["resultados"]["primeiro"]
    assert (tipo, valor) == ("ok", 'C'), valor
