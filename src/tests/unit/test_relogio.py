"""Relógio único no fuso da aplicação (infraestrutura-banco R16/R17).

Change: centralizar-relogio-e-fuso.

Os testes pedem a fixture `app` só para garantir a ordem de import: importar
`fluxocaixa` antes de ela fixar o `DATABASE_URL` criaria o engine contra o
banco errado (armadilha registrada no CLAUDE.md).
"""
from datetime import date, datetime, timezone

import pytest

UTC = timezone.utc


def _relogio():
    from fluxocaixa.utils import relogio

    return relogio


def test_converte_utc_para_o_fuso_antes_da_meia_noite_local(app, monkeypatch):
    relogio = _relogio()
    monkeypatch.setenv("APP_TIMEZONE", "America/Sao_Paulo")
    with relogio.fixar(datetime(2026, 3, 11, 2, 59, tzinfo=UTC)):
        assert relogio.hoje() == date(2026, 3, 10)
        assert relogio.agora() == datetime(2026, 3, 10, 23, 59)


def test_converte_utc_para_o_fuso_depois_da_meia_noite_local(app, monkeypatch):
    relogio = _relogio()
    monkeypatch.setenv("APP_TIMEZONE", "America/Sao_Paulo")
    with relogio.fixar(datetime(2026, 3, 11, 3, 0, tzinfo=UTC)):
        assert relogio.hoje() == date(2026, 3, 11)
        assert relogio.agora() == datetime(2026, 3, 11, 0, 0)


def test_agora_devolve_hora_de_parede_sem_fuso(app, monkeypatch):
    """As colunas e as comparações do sistema são ingênuas: devolver com fuso
    quebraria toda comparação com o que já está gravado."""
    relogio = _relogio()
    monkeypatch.setenv("APP_TIMEZONE", "America/Sao_Paulo")
    assert relogio.agora().tzinfo is None


def test_relogio_livre_acompanha_o_instante_real(app, monkeypatch):
    relogio = _relogio()
    monkeypatch.setenv("APP_TIMEZONE", "UTC")
    antes = datetime.now(UTC).replace(tzinfo=None)
    meio = relogio.agora()
    depois = datetime.now(UTC).replace(tzinfo=None)
    assert antes <= meio <= depois


@pytest.mark.parametrize("referencia, esperado", [
    (date(2026, 1, 15), (2025, 12)),
    (date(2026, 1, 1), (2025, 12)),
    (date(2026, 4, 1), (2026, 3)),
    (date(2026, 12, 31), (2026, 11)),
])
def test_ultimo_mes_encerrado(app, referencia, esperado):
    assert _relogio().ultimo_mes_encerrado(referencia) == esperado


def test_ultimo_mes_encerrado_sem_referencia_usa_hoje(app, monkeypatch):
    relogio = _relogio()
    monkeypatch.setenv("APP_TIMEZONE", "America/Sao_Paulo")
    with relogio.fixar(datetime(2026, 4, 1, 1, 0, tzinfo=UTC)):  # 31/03 local
        assert relogio.ultimo_mes_encerrado() == (2026, 2)


def test_fixar_restaura_na_saida(app):
    relogio = _relogio()
    with relogio.fixar(datetime(2001, 1, 1, 12, tzinfo=UTC)):
        assert relogio.esta_fixado()
    assert not relogio.esta_fixado()
    assert relogio.hoje().year > 2001


def test_fixar_restaura_quando_ha_excecao(app):
    relogio = _relogio()
    with pytest.raises(RuntimeError):
        with relogio.fixar(datetime(2001, 1, 1, 12, tzinfo=UTC)):
            raise RuntimeError("falha no meio do teste")
    assert not relogio.esta_fixado()


def test_fixar_aninhado_volta_ao_anterior(app, monkeypatch):
    relogio = _relogio()
    monkeypatch.setenv("APP_TIMEZONE", "UTC")
    with relogio.fixar(datetime(2001, 1, 1, 12, tzinfo=UTC)):
        with relogio.fixar(datetime(2002, 2, 2, 12, tzinfo=UTC)):
            assert relogio.hoje() == date(2002, 2, 2)
        assert relogio.hoje() == date(2001, 1, 1)


def test_fixar_exige_instante_com_fuso(app):
    """Instante sem fuso seria interpretado no fuso de quem escreveu o teste —
    exatamente a ambiguidade que o relógio existe para eliminar."""
    with pytest.raises(ValueError):
        with _relogio().fixar(datetime(2026, 3, 11, 1, 30)):
            pass


@pytest.mark.parametrize("valor", [None, "", "   "])
def test_fuso_padrao_quando_nao_informado(app, monkeypatch, valor):
    relogio = _relogio()
    if valor is None:
        monkeypatch.delenv("APP_TIMEZONE", raising=False)
    else:
        monkeypatch.setenv("APP_TIMEZONE", valor)
    assert relogio.fuso().key == "America/Sao_Paulo"


def test_fuso_invalido_levanta_erro_de_configuracao(app, monkeypatch):
    from fluxocaixa.config_guarda import ConfiguracaoInseguraError

    relogio = _relogio()
    monkeypatch.setenv("APP_TIMEZONE", "Brasil/Capital")
    with pytest.raises(ConfiguracaoInseguraError) as erro:
        relogio.hoje()
    assert "Brasil/Capital" in str(erro.value)
    assert "America/Sao_Paulo" in str(erro.value)


def test_fuso_e_lido_a_cada_chamada(app, monkeypatch):
    relogio = _relogio()
    instante = datetime(2026, 3, 11, 3, 30, tzinfo=UTC)
    with relogio.fixar(instante):
        monkeypatch.setenv("APP_TIMEZONE", "America/Sao_Paulo")
        assert relogio.hoje() == date(2026, 3, 11)
        monkeypatch.setenv("APP_TIMEZONE", "America/Manaus")
        assert relogio.hoje() == date(2026, 3, 10)


def test_fuso_com_espacos_e_aparado(app, monkeypatch):
    relogio = _relogio()
    monkeypatch.setenv("APP_TIMEZONE", "  America/Manaus  ")
    assert relogio.fuso().key == "America/Manaus"


def test_horario_de_verao_historico(app, monkeypatch):
    """A base de fusos é consultada, não um deslocamento fixo: em 2018 havia
    horário de verão em Brasília (UTC−2)."""
    relogio = _relogio()
    monkeypatch.setenv("APP_TIMEZONE", "America/Sao_Paulo")
    with relogio.fixar(datetime(2018, 12, 1, 1, 30, tzinfo=UTC)):
        assert relogio.agora() == datetime(2018, 11, 30, 23, 30)
