"""Unitários — gravações serializadas por exercício (cadastros-nucleo R36).

Change: serializar-gravacoes-por-exercicio. A concorrência de verdade é
provada contra PostgreSQL em `src/tests/postgres/`; aqui, em SQLite: a trava é
dispensada, o SQL emitido no dialeto PostgreSQL, a leitura fresca e os
consumidores (extração, processamento). Ano-ilha 2171.
"""
from datetime import date
from decimal import Decimal

import pytest


@pytest.fixture()
def exercicio_2171(app):
    from fluxocaixa.models import Exercicio
    from fluxocaixa.models.base import db

    def limpar():
        db.session.rollback()
        Exercicio.query.filter_by(num_ano_exercicio=2171).delete()
        db.session.commit()
        db.session.expunge_all()

    limpar()
    db.session.add(Exercicio(num_ano_exercicio=2171, cod_situacao='A'))
    db.session.commit()
    yield
    limpar()


class _SessaoQueGrava:
    def __init__(self):
        self.sql = []

    def execute(self, clausula, parametros=None):
        self.sql.append((str(clausula), dict(parametros or {})))


def test_sqlite_nao_emite_trava(app, exercicio_2171):
    from sqlalchemy import event

    from fluxocaixa.models.base import db
    from fluxocaixa.services import exercicio_service

    emitidos = []
    motor = db.session.get_bind()
    ouvinte = lambda *a: emitidos.append(a[2])  # noqa: E731 - (conn, cursor, statement, ...)
    event.listen(motor, "before_cursor_execute", ouvinte)
    try:
        exercicio_service.exigir_aberto(2171, "lançar")
        exercicio_service.travar(2171, exclusiva=True)
    finally:
        event.remove(motor, "before_cursor_execute", ouvinte)
    assert not [s for s in emitidos if "pg_advisory" in s]


def test_postgresql_emite_compartilhada_e_exclusiva_em_ordem(monkeypatch):
    from fluxocaixa.services import exercicio_service

    sessao = _SessaoQueGrava()
    monkeypatch.setattr(exercicio_service, "_usa_trava", lambda: True)
    monkeypatch.setattr(exercicio_service.db, "session", sessao)

    exercicio_service.travar(2171)
    exercicio_service.travar(2171, exclusiva=True)
    exercicio_service.travar_anos([2173, None, 2171, 2173])

    funcoes = [s.split("(")[0].split()[-1] for s, _ in sessao.sql]
    anos = [p["ano"] for _, p in sessao.sql]
    assert funcoes == ["pg_advisory_xact_lock_shared", "pg_advisory_xact_lock",
                       "pg_advisory_xact_lock_shared", "pg_advisory_xact_lock_shared"]
    assert anos == [2171, 2171, 2171, 2173]
    assert {p["chave"] for _, p in sessao.sql} == {exercicio_service.CHAVE_TRAVA_EXERCICIO}


def test_guarda_le_a_situacao_do_banco_e_nao_da_sessao(app, exercicio_2171):
    """A sessão tem 2171 'A' em memória; outro processo fecha. A guarda tem
    de ver o fechamento — é o que acontece depois de esperar a trava."""
    from sqlalchemy import text

    from fluxocaixa.models import Exercicio
    from fluxocaixa.models.base import db
    from fluxocaixa.services import exercicio_service
    from fluxocaixa.services.validacao import RegraNegocioError

    em_memoria = db.session.get(Exercicio, 2171)
    assert em_memoria.cod_situacao == 'A'
    with db.session.get_bind().begin() as outra_conexao:
        outra_conexao.execute(text(
            "UPDATE fluxo_exercicio SET cod_situacao = 'F' WHERE num_ano_exercicio = 2171"))
    with pytest.raises(RegraNegocioError, match="2171 está fechado"):
        exercicio_service.exigir_aberto(2171, "lançar")


def test_extracao_trava_os_anos_das_linhas_antes_de_descartar(app, exercicio_2171, monkeypatch):
    from fluxocaixa.extracao.conector import Janela, LinhaExtraida
    from fluxocaixa.services import exercicio_service, extracao_service

    ordem = []
    original = exercicio_service.anos_fechados
    monkeypatch.setattr(exercicio_service, "travar_anos",
                        lambda anos, exclusiva=False: ordem.append(("trava", sorted(set(anos)))))
    monkeypatch.setattr(exercicio_service, "anos_fechados",
                        lambda: ordem.append(("leitura",)) or original())

    def linha(dia):
        return LinhaExtraida(cod_banco="001", num_agencia="0001", num_conta="12345-6",
                             cod_fundo="9999", dsc_fundo="Fundo", val_saldo=Decimal("1"),
                             dat_saldo=dia)

    janela = Janela(data_inicio=date(2171, 12, 30), data_fim=date(2172, 1, 2))
    # o alvo 2170 não tem linha, mas a substituição da janela o apagaria:
    # também é travado
    extracao_service._sem_exercicio_fechado([linha(date(2172, 1, 2)), linha(date(2171, 12, 31))],
                                            janela, alvos=[2170])
    assert ordem == [("trava", [2170, 2171, 2172]), ("leitura",)]


def test_extracao_nao_substitui_ano_que_fechou_durante_a_extracao(app, exercicio_2171):
    """Alvo 2171 fechou enquanto o conector rodava: as linhas dele são
    descartadas E o ano sai do conjunto que a substituição apaga."""
    from fluxocaixa.extracao.conector import Janela, LinhaExtraida
    from fluxocaixa.models import Exercicio
    from fluxocaixa.models.base import db
    from fluxocaixa.services import extracao_service

    db.session.get(Exercicio, 2171).cod_situacao = 'F'
    db.session.commit()
    linha = LinhaExtraida(cod_banco="001", num_agencia="0001", num_conta="12345-6",
                          cod_fundo="9999", dsc_fundo="Fundo", val_saldo=Decimal("1"),
                          dat_saldo=date(2172, 1, 2))
    janela = Janela(data_inicio=date(2171, 12, 30), data_fim=date(2172, 1, 2))
    linhas, avisos, abertos = extracao_service._sem_exercicio_fechado(
        [linha], janela, alvos=[2171, 2172])
    assert linhas == [linha] and avisos == []
    assert abertos == {2172}


def test_processamento_pula_mapeamento_cujo_ano_fechou_no_meio(app, monkeypatch):
    from types import SimpleNamespace

    from fluxocaixa.services import exercicio_service, processamento_service
    from fluxocaixa.services.validacao import RegraNegocioError

    mapeamentos = [SimpleNamespace(seq_mapeamento=1, num_ano_exercicio=2171),
                   SimpleNamespace(seq_mapeamento=2, num_ano_exercicio=2172)]

    class _Consulta:
        def filter_by(self, **_):
            return self

        def all(self):
            return mapeamentos

        def first(self):  # releitura: o mapeamento segue ativo
            return None

    monkeypatch.setattr(processamento_service, "Classificacao", SimpleNamespace(query=_Consulta()))
    monkeypatch.setattr(exercicio_service, "anos_fechados", lambda: set())

    def processar(seq, disparo):
        if seq == 1:
            raise RegraNegocioError("O exercício 2171 está fechado")
        return f"execucao-{seq}"

    monkeypatch.setattr(processamento_service, "processar_mapeamento", processar)
    monkeypatch.setattr(exercicio_service, "fechado", lambda ano, fresca=False: ano == 2171)
    assert processamento_service.processar_sistema_origem(99) == ["execucao-2"]

    # erro de negócio que NÃO é ano fechado continua subindo
    monkeypatch.setattr(exercicio_service, "fechado", lambda ano, fresca=False: False)
    with pytest.raises(RegraNegocioError):
        processamento_service.processar_sistema_origem(99)
