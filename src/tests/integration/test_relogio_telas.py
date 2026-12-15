"""Telas leem o ano do relógio da aplicação (infraestrutura-banco R16).

Change: centralizar-relogio-e-fuso. O formulário de cenário tem dois pontos
que dependiam de relógio: o valor inicial do ano-base (servidor) e a reserva
do JavaScript quando o campo está vazio (navegador). Os dois vêm do servidor.
"""
import re
from datetime import datetime, timezone


def test_formulario_de_cenario_usa_o_ano_da_aplicacao(client, relogio_fixo, monkeypatch):
    monkeypatch.setenv("APP_TIMEZONE", "America/Sao_Paulo")
    relogio_fixo(datetime(2031, 1, 1, 2, 0, tzinfo=timezone.utc))  # 31/12/2030 local

    html = client.get("/simulador/novo").text

    campo = re.search(r'name="ano_base" id="input_ano_base"[^>]*value="(\d+)"', html, re.S)
    assert campo and campo.group(1) == "2030"
    assert "|| 2030);" in html, "a reserva do JavaScript não usa o ano do servidor"
    assert "new Date().getFullYear()" not in html
