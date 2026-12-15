"""Concorrência real em PostgreSQL — processamento e gravação da staging
(change serializar-processamento-por-mapeamento, automacao R49, extracao R29).

Cada processo é uma thread com a própria sessão. Determinístico: o primeiro
processamento classifica e PARA antes de comitar; o segundo, sem a trava,
leria as mesmas linhas pendentes e duplicaria os lançamentos.
"""
import threading
import time
from datetime import date
from decimal import Decimal

ANO, SIGLA = 2251, "PG20"


def _preparar():
    from fluxocaixa.auth.contexto import definir_usuario_corrente
    from fluxocaixa.models import EtlStaging, ExecucaoExtracao
    from fluxocaixa.models.base import db
    from fluxocaixa.services.extracao_service import criar_fonte
    from fluxocaixa.services.mapeamento_service import criar_mapeamento

    from tests.features.conftest_extracao import (
        CONFIG_FAKE_VALIDO,
        fonte_por_nome,
        garantir_conector_fake,
    )
    from tests.features.steps import apoio_exercicio as apoio
    from tests.features.steps.conftest_regra import garantir_termos_padrao, sistema_por_sigla

    definir_usuario_corrente(1)
    garantir_termos_padrao()
    garantir_conector_fake()
    sistema = sistema_por_sigla(SIGLA)
    layout = {"campos": [{"caminho": "d", "destino": "dat_saldo"},
                         {"caminho": "v", "destino": "val_saldo"}], "capturar_atributos": True}
    fonte = fonte_por_nome("Fonte PG20") or criar_fonte(
        nom_fonte="Fonte PG20", cod_tipo_conector="FAKE", sigla_sistema=SIGLA,
        json_config=dict(CONFIG_FAKE_VALIDO), json_layout=layout, cod_destino="LANCAMENTO")
    execucao = ExecucaoExtracao(
        seq_fonte_extracao=fonte.seq_fonte_extracao, dat_inicio_execucao=date(ANO, 6, 1),
        cod_disparo="MANUAL", cod_status="SUCESSO",
        dat_janela_inicio=date(ANO, 6, 1), dat_janela_fim=date(ANO, 6, 1))
    db.session.add(execucao)
    db.session.flush()
    for natureza in ("11", "12"):
        db.session.add(EtlStaging(
            seq_fonte_extracao=fonte.seq_fonte_extracao,
            seq_execucao_extracao=execucao.seq_execucao_extracao, num_ano_exercicio=ANO,
            dat_referencia=date(ANO, 6, 1), val_referencia=Decimal("10.00"),
            json_atributos={"natureza": natureza}, ind_status_processamento='0'))
    db.session.commit()
    q = apoio.rubrica("1.85.1", ANO)
    from fluxocaixa.models import Classificacao

    existente = Classificacao.query.filter_by(dsc_mapeamento="PG20").first()
    if existente is not None:
        return existente.seq_mapeamento, q.seq_qualificador, fonte.seq_fonte_extracao
    m = criar_mapeamento(num_ano_exercicio=ANO, seq_sistema_origem=sistema.seq_sistema_origem,
                         dsc_mapeamento="PG20", itens=[{"seq_qualificador": q.seq_qualificador,
                                                        "txt_regra": "Natureza começa com '1'"}])
    return m.seq_mapeamento, q.seq_qualificador, fonte.seq_fonte_extracao


def test_dois_processamentos_do_mesmo_mapeamento_nao_duplicam(app, monkeypatch):
    from fluxocaixa.models import Movimento
    from fluxocaixa.models.base import db
    from fluxocaixa.services import processamento_service

    seq_mapeamento, seq_qualificador, _ = _preparar()
    classificou, liberar = threading.Event(), threading.Event()
    original = processamento_service._classificar_linhas

    def classificar_e_esperar(*args, **kwargs):
        resultado = original(*args, **kwargs)
        if threading.current_thread().name == "A":
            classificou.set()
            liberar.wait(15)  # parado DENTRO da transação, antes do commit
        return resultado

    monkeypatch.setattr(processamento_service, "_classificar_linhas", classificar_e_esperar)
    fim = {}

    def processa(nome):
        from fluxocaixa.auth.contexto import definir_usuario_corrente

        try:
            definir_usuario_corrente(1)
            fim[nome] = processamento_service.processar_mapeamento(seq_mapeamento).cod_status
        finally:
            db.session.remove()

    a = threading.Thread(target=processa, args=("A",), name="A", daemon=True)
    a.start()
    assert classificou.wait(10)
    b = threading.Thread(target=processa, args=("B",), name="B", daemon=True)
    b.start()
    time.sleep(1.0)
    assert "B" not in fim, "o segundo processamento não esperou o primeiro"
    liberar.set()
    a.join(15)
    b.join(15)

    db.session.expire_all()
    assert fim == {"A": "SUCESSO", "B": "SEM_DADOS"}, fim
    assert Movimento.query.filter_by(seq_qualificador=seq_qualificador).count() == 2


def test_duas_gravacoes_da_mesma_fonte_se_serializam(app):
    from fluxocaixa.models.base import db
    from fluxocaixa.services.exercicio_service import travar_fonte

    _, _, seq_fonte = _preparar()
    segurando, liberar, esperou = threading.Event(), threading.Event(), {}

    def segura():
        try:
            travar_fonte(seq_fonte)
            segurando.set()
            liberar.wait(15)
            db.session.commit()
        finally:
            db.session.remove()

    def tenta():
        try:
            inicio = time.monotonic()
            travar_fonte(seq_fonte)
            esperou["segundos"] = time.monotonic() - inicio
            db.session.commit()
        finally:
            db.session.remove()

    a = threading.Thread(target=segura, daemon=True)
    a.start()
    assert segurando.wait(10)
    b = threading.Thread(target=tenta, daemon=True)
    b.start()
    time.sleep(1.0)
    assert "segundos" not in esperou
    liberar.set()
    a.join(15)
    b.join(15)
    assert esperou["segundos"] >= 1.0



def _pausar_processamento(monkeypatch):
    """O processamento da thread "A" classifica e PARA antes de comitar."""
    from fluxocaixa.services import processamento_service

    classificou, liberar = threading.Event(), threading.Event()
    original = processamento_service._classificar_linhas

    def classificar_e_esperar(*args, **kwargs):
        resultado = original(*args, **kwargs)
        if threading.current_thread().name == "A":
            classificou.set()
            liberar.wait(15)
        return resultado

    monkeypatch.setattr(processamento_service, "_classificar_linhas", classificar_e_esperar)
    return classificou, liberar


def _thread(nome, alvo, fim):
    from fluxocaixa.models.base import db

    def corpo():
        from fluxocaixa.auth.contexto import definir_usuario_corrente

        try:
            definir_usuario_corrente(1)
            fim[nome] = alvo()
        except Exception as exc:  # noqa: BLE001
            fim[nome] = exc
        finally:
            db.session.remove()

    t = threading.Thread(target=corpo, name=nome, daemon=True)
    t.start()
    return t


def _programar_fake():
    from fluxocaixa.extracao.conector import LinhaExtraida

    from tests.features.conftest_extracao import garantir_conector_fake

    fake = garantir_conector_fake()
    fake.linhas = [LinhaExtraida(cod_banco="", num_agencia="", num_conta="", cod_fundo="",
                                 dsc_fundo="", val_saldo=Decimal("10.00"),
                                 dat_saldo=date(ANO, 6, 1), json_atributos={"natureza": n},
                                 num_ano_exercicio=ANO) for n in ("11", "12")]


def test_extracao_da_fonte_espera_o_processamento_do_escopo(app, monkeypatch):
    """Reextração durante o processamento da carga anterior: sem esperar, o
    DELETE da staging esbarrava nos lançamentos ainda não comitados (FK) e a
    carga nova terminava em ERRO."""
    from fluxocaixa.services import processamento_service
    from fluxocaixa.services.extracao_service import executar_fonte, montar_janela

    seq_mapeamento, _, seq_fonte = _preparar()
    classificou, liberar = _pausar_processamento(monkeypatch)
    fim = {}
    a = _thread("A", lambda: processamento_service.processar_mapeamento(seq_mapeamento).cod_status, fim)
    assert classificou.wait(10)
    _programar_fake()
    c = _thread("C", lambda: executar_fonte(seq_fonte, montar_janela(date(ANO, 6, 1),
                                                                     date(ANO, 6, 1))).cod_status, fim)
    time.sleep(1.0)
    assert "C" not in fim, "a extração não esperou o processamento do escopo"
    liberar.set()
    a.join(15)
    c.join(30)
    assert fim["A"] == "SUCESSO" and fim["C"] == "SUCESSO", fim


def test_duas_extracoes_da_mesma_fonte_pela_executar_fonte(app, monkeypatch):
    from fluxocaixa.services import staging_service
    from fluxocaixa.services.extracao_service import executar_fonte, montar_janela

    _, _, seq_fonte = _preparar()
    _programar_fake()
    gravando, liberar = threading.Event(), threading.Event()
    original = staging_service.substituir_janela

    def substituir_e_esperar(*args, **kwargs):
        if threading.current_thread().name == "A":
            gravando.set()
            liberar.wait(15)
        return original(*args, **kwargs)

    monkeypatch.setattr(staging_service, "substituir_janela", substituir_e_esperar)
    janela = montar_janela(date(ANO, 6, 1), date(ANO, 6, 1))
    fim = {}
    a = _thread("A", lambda: executar_fonte(seq_fonte, janela).cod_status, fim)
    assert gravando.wait(10)
    b = _thread("B", lambda: executar_fonte(seq_fonte, janela).cod_status, fim)
    time.sleep(1.0)
    assert "B" not in fim, "a segunda execução da fonte não esperou a primeira"
    liberar.set()
    a.join(30)
    b.join(30)
    assert fim["A"] == "SUCESSO" and fim["B"] == "SUCESSO", fim


def test_mapeamento_inativado_na_espera_e_pulado_pelo_disparo(app, monkeypatch):
    from fluxocaixa.services import processamento_service
    from fluxocaixa.services.mapeamento_service import inativar_mapeamento

    from tests.features.steps.conftest_regra import sistema_por_sigla

    seq_mapeamento, _, _ = _preparar()
    classificou, liberar = _pausar_processamento(monkeypatch)
    fim = {}
    a = _thread("A", lambda: processamento_service.processar_mapeamento(seq_mapeamento).cod_status, fim)
    assert classificou.wait(10)
    seq_sistema = sistema_por_sigla(SIGLA).seq_sistema_origem
    b = _thread("B", lambda: processamento_service.processar_sistema_origem(seq_sistema), fim)
    time.sleep(1.0)
    inativar_mapeamento(seq_mapeamento, confirmado=True)
    liberar.set()
    a.join(15)
    b.join(15)
    assert not isinstance(fim["B"], Exception), fim["B"]


def test_escopos_diferentes_nao_se_bloqueiam(app):
    from fluxocaixa.models.base import db
    from fluxocaixa.services.exercicio_service import travar_processamento

    from tests.features.steps.conftest_regra import sistema_por_sigla

    _preparar()
    seq_sistema = sistema_por_sigla(SIGLA).seq_sistema_origem
    segurando, liberar, fim = threading.Event(), threading.Event(), {}

    def segura():
        try:
            travar_processamento(seq_sistema, ANO)
            segurando.set()
            liberar.wait(15)
            db.session.commit()
        finally:
            db.session.remove()

    a = threading.Thread(target=segura, daemon=True)
    a.start()
    assert segurando.wait(10)
    b = _thread("B", lambda: travar_processamento(seq_sistema, ANO + 1) or "ok", fim)
    b.join(5)
    assert fim.get("B") == "ok", "escopo de outro exercício ficou bloqueado"
    liberar.set()
    a.join(15)
